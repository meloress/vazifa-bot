"""Bot, job va Mini App ishlatadigan baza so'rovlari. Har biri chaqiruvchining
sessiyasida ishlaydi; commit'ni chaqiruvchi qiladi (Checklist botdagi qoida).

Holatni o'zgartiradigan har amal (TZ §5): chaqiruvchi avval `lock_task` (SELECT ... FOR
UPDATE) qiladi, keyin shu yerdagi funksiya `logic.can_transition` ni tekshiradi, holatni
va `vazifa_events` qatorini yozadi. Ruxsat etilmagan o'tish — False/None qaytadi (xato emas).
Ball (`sync_penalties`) ham faqat qulflangan vazifa bilan chaqiriladi — ikki jarayon
(deploy) yoki handler + tick bir vaqtda bitta vazifaga ball yozmasin.
"""

import logging
from datetime import date, datetime, timezone

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.dialects.postgresql import insert as pg_insert

from db import (AppSetting, Brigade, Department, Employee, KpiLog, PenaltyRule, VazifaAssignee, VazifaClaim,
                VazifaEvent, VazifaGroup, VazifaMedia, VazifaMember, VazifaPenalty, VazifaSettings, VazifaTask,
                async_session)
import logic
from logic import ACCEPTED, CANCELLED, DONE, OPEN_STATUSES, REFUSED, REVIEW, RUNNING_STATUSES, SENT

logger = logging.getLogger(__name__)

# penalty_rules'da qator yo'q bo'lsa (logic.RuleNotConfigured) — soatlar shu yerga yig'iladi,
# jobs.tick adminlarga BIR marta aytadi (TZ §7.3). Yiqilmaydi, ball yozilmaydi.
RULE_ALERTS: set[int] = set()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- Xodim (TZ §6.1) ---------------------------------------------------------------

async def employee_by_tg(session, telegram_id: int) -> Employee | None:
    return await session.scalar(
        select(Employee).where(Employee.telegram_id == telegram_id, Employee.is_active.is_(True))
    )


def _phone_digits(col):
    return func.right(func.regexp_replace(col, r"\D", "", "g"), 9)


async def employee_by_phone(session, phone: str) -> Employee | None:
    """Faol xodim telefon bo'yicha (oxirgi 9 raqam — +998/bo'shliq farqisiz)."""
    norm = logic.normalize_phone(phone)
    if len(norm) < 9:
        return None
    return await session.scalar(
        select(Employee).where(Employee.is_active.is_(True), _phone_digits(Employee.phone_number) == norm).limit(1)
    )


async def add_member(session, employee_id: int) -> None:
    stmt = pg_insert(VazifaMember).values(employee_id=employee_id)
    await session.execute(stmt.on_conflict_do_update(index_elements=["employee_id"], set_={"blocked_at": None}))


async def mark_blocked(session, employee_id: int) -> None:
    stmt = pg_insert(VazifaMember).values(employee_id=employee_id, blocked_at=utcnow())
    await session.execute(stmt.on_conflict_do_update(index_elements=["employee_id"],
                                                     set_={"blocked_at": stmt.excluded.blocked_at}))


async def member_ids(session) -> set[int]:
    return set(await session.scalars(select(VazifaMember.employee_id).where(VazifaMember.blocked_at.is_(None))))


async def is_creator(session, employee: Employee) -> bool:
    """Vazifa bera oladimi: admin, rahbar, sotuvchi yoki Ustanovka bo'limi brigadiri (2026-11-30)."""
    if employee.role in logic.CREATOR_ROLES:
        return True
    return employee.role == "brigadier" and await is_installer(session, employee)


async def is_installer(session, employee: Employee) -> bool:
    """Ustanovka bo'limi xodimi yoki shu bo'lim brigadiri — montajchi da'vosini yubora oladi (3-modul)."""
    led = select(Brigade.department_id).where(Brigade.brigadier_id == employee.id)
    return await session.scalar(select(Department.id).where(
        func.lower(Department.name) == "ustanovka",
        or_(Department.id == employee.department_id, Department.id.in_(led))).limit(1)) is not None


async def install_brigadiers(session) -> list[Employee]:
    """Ustanovka bo'limining faol brigadirlari (bo'limi Ustanovka yoki shu bo'limdagi brigadaga rahbar) — baho
    so'raladiganlar (2026-12-09)."""
    ust = select(Department.id).where(func.lower(Department.name) == "ustanovka")
    led = select(Brigade.brigadier_id).where(Brigade.department_id.in_(ust), Brigade.brigadier_id.isnot(None))
    return list(await session.scalars(select(Employee).where(
        Employee.is_active.is_(True), Employee.role == "brigadier",
        or_(Employee.department_id.in_(ust), Employee.id.in_(led))).order_by(Employee.id)))


async def everyone(session, except_id: int) -> list[Employee]:
    """"📢 Barchaga": hamma faol xodim (o'zidan tashqari)."""
    return list(await session.scalars(select(Employee).where(Employee.is_active.is_(True), Employee.id != except_id)
                                      .order_by(Employee.full_name, Employee.id)))


def can_manage(employee: Employee, task: VazifaTask) -> bool:
    """Tekshiruvda qabul/qaytarish, bekor qilish, muddat, boshqaga berish — TZ §5."""
    return employee.id == task.creator_id or employee.role == "admin"


async def led_brigade_ids(session, employee_id: int) -> list[int]:
    """Brigadir boshqaradigan brigadalar (bir nechta bo'lishi mumkin — Kraska+Shkurka)."""
    return list(await session.scalars(select(Brigade.id).where(Brigade.brigadier_id == employee_id)))


async def department_brigadiers(session, department_id: int) -> list[Employee]:
    """Bo'limning faol brigadirlari (brigades.brigadier_id orqali)."""
    return list(await session.scalars(
        select(Employee).join(Brigade, Brigade.brigadier_id == Employee.id)
        .where(Brigade.department_id == department_id, Employee.is_active.is_(True)).distinct()
        .order_by(Employee.full_name)
    ))


async def brigade_workers(session, brigadier_id: int) -> list[Employee]:
    """Brigadir taqsimlay oladigan ishchilar: role=worker, faol, o'z brigada(lar)ida (TZ §6.6)."""
    ids = await led_brigade_ids(session, brigadier_id)
    if not ids:
        return []
    return list(await session.scalars(
        select(Employee).where(Employee.role == "worker", Employee.is_active.is_(True), Employee.brigade_id.in_(ids))
        .order_by(Employee.full_name)))


async def departments(session) -> list[Department]:
    """Bo'lim tanlash ro'yxati: is_hidden=false, nom bo'yicha (TZ §6.2, §13 S6 — hammasi)."""
    return list(await session.scalars(
        select(Department).where(Department.is_hidden.is_(False)).order_by(Department.name, Department.id)))


async def department_employees(session, department_id: int | None) -> list[Employee]:
    """Bo'limning faol xodimlari (bo'limi yoki brigadasi shu bo'limda). None — bo'limsiz (ofis)."""
    q = select(Employee).where(Employee.is_active.is_(True))
    if department_id is None:
        q = q.where(Employee.department_id.is_(None))
    else:
        q = q.where(or_(Employee.department_id == department_id,
                        Employee.brigade_id.in_(select(Brigade.id).where(Brigade.department_id == department_id))))
    return list(await session.scalars(q.order_by(Employee.full_name, Employee.id)))


# "Kimga?" ro'yxati — foydalanuvchi tartibi (2026-11-30, TZ §6.2): (kalit, tugma, Trello bo'lim nomi)
PICKER = [("snab", "Snabjenes", "Snabjenes"), ("dast", "Dastavka", "Dastavka"), ("fasad", "Fasad Seh", "Fasad seh"),
          ("stol", "Stalyarka", "Shpon"), ("raspil", "Raspil", "Raspil Muborak"), ("ustan", "Ustanovka", "Ustanovka"),
          ("kroy", "Kroychi", "Kroychi"), ("zamer", "Kontrolniy zamer", "Kontrolniy zamer"),
          ("kraska", "Kraska", "Kraska"), ("sotuv", "Sotuvchi", None), ("dizayn", "Dizayner", "Dizayner"),
          ("rest", "Bo'limsiz", None)]
PICKER_LABEL = {k: label for k, label, _ in PICKER}
FASAD_BOSS_IDS = {166}  # Yusupkhojayev Jamshid — "Fasad Seh" umumiy boshlig'i (employees.id)
# Sotuvchi bergan vazifaning butun yo'li — uning guruh topic'iga (foydalanuvchi, 2026-12-02):
# employees.id -> (chat_id, message_thread_id). Bot shu guruhda bo'lishi shart.
CREATOR_TOPICS = {171: (-1002543807233, 22909),   # Jasur
                  173: (-1002543807233, 22930),   # Abdurahim Qodirov
                  172: (-1002543807233, 22927)}   # Husniddin Latipov


async def picker(session, key: str) -> tuple[int | None, list[Employee], list[Employee]]:
    """Tugma bo'yicha (vazifa bo'limi, brigadirlar, qolganlar). Fasad Seh — boshliq + mebel brigadirlari;
    Stalyarka — Shpon brigadiri; Sotuvchi — role=seller; Bo'limsiz — boshqa tugmalarda chiqmagan hamma.
    Bo'lim nomi Trello'da topilmasa — bo'sh (admin qo'shgach o'zi chiqadi)."""
    active = select(Employee).where(Employee.is_active.is_(True)).order_by(Employee.full_name, Employee.id)
    if key == "rest":
        shown = set()
        for k, _, _ in PICKER[:-1]:
            _, b, o = await picker(session, k)
            shown |= {e.id for e in b + o}
        return None, [], [e for e in await session.scalars(active) if e.id not in shown]
    if key == "sotuv":
        return None, [], list(await session.scalars(active.where(Employee.role == "seller")))
    name = next(n for k, _, n in PICKER if k == key)
    dep = await session.scalar(select(Department.id).where(func.lower(Department.name) == name.lower(),
                                                           Department.is_hidden.is_(False)).order_by(Department.id).limit(1))
    if key == "fasad":
        mebel = (select(Brigade.brigadier_id).join(Department, Department.id == Brigade.department_id)
                 .where(Department.module == "mebel"))
        return (dep, list(await session.scalars(active.where(Employee.id.in_(mebel)))),
                list(await session.scalars(active.where(Employee.id.in_(FASAD_BOSS_IDS)))))
    if dep is None:
        return None, [], []
    brig = await department_brigadiers(session, dep)
    if key == "stol":
        return dep, brig, []
    return dep, brig, [e for e in await department_employees(session, dep) if e.id not in {b.id for b in brig}]


async def admins(session) -> list[Employee]:
    return list(await session.scalars(select(Employee).where(
        Employee.role == "admin", Employee.is_active.is_(True), Employee.telegram_id.is_not(None))))


async def leaders(session) -> list[Employee]:
    """Statistika shaxsan boradiganlar: admin/rahbar/kuzatuvchi, botni ochgan (TZ §8.5)."""
    members = select(VazifaMember.employee_id).where(VazifaMember.blocked_at.is_(None))
    return list(await session.scalars(select(Employee).where(
        Employee.role.in_(logic.VIEWER_ROLES), Employee.is_active.is_(True), Employee.telegram_id.is_not(None),
        Employee.id.in_(members))))


async def names(session, ids) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return dict((await session.execute(select(Employee.id, Employee.full_name).where(Employee.id.in_(ids)))).all())


async def department_name(session, department_id: int | None) -> str:
    if department_id is None:
        return "Bo'limsiz (ofis)"
    return await session.scalar(select(Department.name).where(Department.id == department_id)) or "?"


async def dept_names(session) -> dict[int, str]:
    return dict((await session.execute(select(Department.id, Department.name))).all())


async def silent_departments(session) -> set[int]:
    return set(await session.scalars(select(Department.id).where(Department.silent_penalty.is_(True))))


# --- Sozlama va ball qoidalari (TZ §7, §9) ------------------------------------------

async def get_settings(session) -> VazifaSettings:
    return await session.get(VazifaSettings, 1)


def settings_dict(s: VazifaSettings) -> dict:
    return {"refuse_window_min": s.refuse_window_min, "deadline_presets": list(s.deadline_presets),
            "warn_before_min": s.warn_before_min, "overdue_repeat_hours": s.overdue_repeat_hours,
            "review_remind_hours": s.review_remind_hours, "stats_times": list(s.stats_times)}


async def penalty_rules(session, department_id: int | None) -> list[PenaltyRule]:
    """Bo'limga xos + global qatorlar (Trello: PenaltyRuleRepository.list_for_department)."""
    return list(await session.scalars(select(PenaltyRule).where(
        or_(PenaltyRule.department_id == department_id, PenaltyRule.department_id.is_(None)))))


async def app_numbers(session) -> tuple[float, int]:
    """(default_penalty_multiplier, balls_per_day_shift) — Trello app_settings'dan."""
    row = (await session.execute(select(AppSetting.default_penalty_multiplier,
                                        AppSetting.balls_per_day_shift).limit(1))).one()
    return float(row[0]), int(row[1])


async def is_silent(session, department_id: int | None) -> bool:
    if department_id is None:
        return False
    return bool(await session.scalar(select(Department.silent_penalty).where(Department.id == department_id)))


# --- Vazifa: o'qish -------------------------------------------------------------------

async def lock_task(session, task_id: int) -> VazifaTask | None:
    """SELECT ... FOR UPDATE — holat o'zgartirishdan va ball yozishdan oldin (TZ §5)."""
    return await session.scalar(
        select(VazifaTask).where(VazifaTask.id == task_id).with_for_update().execution_options(populate_existing=True))


async def active_assignees(session, task_id: int) -> list[VazifaAssignee]:
    return list(await session.scalars(select(VazifaAssignee).where(
        VazifaAssignee.task_id == task_id, VazifaAssignee.removed_at.is_(None)).order_by(VazifaAssignee.id)))


async def active_row(session, task_id: int, employee_id: int) -> VazifaAssignee | None:
    return await session.scalar(select(VazifaAssignee).where(
        VazifaAssignee.task_id == task_id, VazifaAssignee.employee_id == employee_id,
        VazifaAssignee.removed_at.is_(None)).order_by(VazifaAssignee.id.desc()).limit(1))


async def active_map(session, task_ids) -> dict[int, list[tuple[VazifaAssignee, Employee]]]:
    """Har vazifaning faol ijrochilari (qator + xodim)."""
    out: dict[int, list] = {}
    if not task_ids:
        return out
    rows = await session.execute(
        select(VazifaAssignee, Employee).join(Employee, Employee.id == VazifaAssignee.employee_id)
        .where(VazifaAssignee.task_id.in_(task_ids), VazifaAssignee.removed_at.is_(None))
        .order_by(VazifaAssignee.id))
    for a, e in rows:
        out.setdefault(a.task_id, []).append((a, e))
    return out


async def undelivered_for(session, employee_id: int) -> list[tuple[VazifaTask, VazifaAssignee]]:
    """Xodimga hali yetkazilmagan ochiq vazifalar (TZ §6.1 TODO, §8.6)."""
    rows = await session.execute(
        select(VazifaTask, VazifaAssignee).join(VazifaAssignee, VazifaAssignee.task_id == VazifaTask.id)
        .where(VazifaAssignee.employee_id == employee_id, VazifaAssignee.removed_at.is_(None),
               VazifaAssignee.delivered_at.is_(None), VazifaTask.status.in_((SENT, ACCEPTED)))
        .order_by(VazifaTask.id))
    return list(rows.tuples())


async def task_media(session, task_id: int, purpose: str | None = None) -> list[VazifaMedia]:
    q = select(VazifaMedia).where(VazifaMedia.task_id == task_id)
    if purpose:
        q = q.where(VazifaMedia.purpose == purpose)
    return list(await session.scalars(q.order_by(VazifaMedia.id)))


async def review_started_at(session, task_id: int) -> datetime | None:
    return await session.scalar(select(func.max(VazifaEvent.at)).where(
        VazifaEvent.task_id == task_id, VazifaEvent.kind == "review"))


# --- Vazifa: yozish (TZ §6) -------------------------------------------------------------

def _jsonable(data: dict | None) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in (data or {}).items()}


def add_event(session, task_id: int, actor_id: int | None, kind: str, status: str | None = None,
              data: dict | None = None, at: datetime | None = None) -> None:
    session.add(VazifaEvent(task_id=task_id, actor_id=actor_id, kind=kind, status=status,
                            data=_jsonable(data), at=at or utcnow()))


def set_status(session, task: VazifaTask, new: str, actor_id: int | None, kind: str, data: dict | None = None,
               now: datetime | None = None) -> bool:
    """Holat o'tishi + event. Ruxsat etilmagan bo'lsa — False, hech narsa yozilmaydi."""
    if not logic.can_transition(task.status, new):
        return False
    now = now or utcnow()
    task.status = new
    if new in (DONE, CANCELLED):
        task.closed_at = now
    add_event(session, task.id, actor_id, kind, status=new, data=data, at=now)
    return True


def _to_sent(session, task: VazifaTask, actor_id: int, kind: str, data: dict, now: datetime) -> None:
    """Yangi ijrochi(lar) qo'shildi: holat SENT (allaqachon SENT bo'lsa — event status=NULL)."""
    if task.status == SENT:
        add_event(session, task.id, actor_id, kind, data=data, at=now)
    else:
        set_status(session, task, SENT, actor_id, kind, data, now)


def add_media(session, task_id: int, purpose: str, items: list[dict], chat_id: int, uploaded_by: int | None) -> None:
    for m in items:
        session.add(VazifaMedia(task_id=task_id, purpose=purpose, file_type=m["file_type"], file_id=m["file_id"],
                                file_unique_id=m["file_unique_id"], file_size=m.get("file_size"), chat_id=chat_id,
                                message_id=m["message_id"], uploaded_by=uploaded_by))


async def create_task(session, creator: Employee, department_id: int | None, title: str, description: str | None,
                      deadline: datetime, source_chat_id: int, message_ids: list[int], media: list[dict],
                      assignee_id: int, kind: str, penalty_ball: float | None = None,
                      penalty_sum: int = 0) -> tuple[VazifaTask, VazifaAssignee]:
    """Bitta tranzaksiyada: vazifa (sent) + ijrochi + media + "created" event (TZ §6.2)."""
    now = utcnow()
    task = VazifaTask(creator_id=creator.id, department_id=department_id, title=title, description=description,
                      deadline=deadline, status=SENT, created_at=now, source_chat_id=source_chat_id,
                      source_message_ids=list(message_ids), penalty_ball=penalty_ball, penalty_sum=penalty_sum)
    session.add(task)
    await session.flush()
    row = VazifaAssignee(task_id=task.id, employee_id=assignee_id, kind=kind, assigned_by=creator.id, assigned_at=now)
    session.add(row)
    add_media(session, task.id, "task", media, source_chat_id, creator.id)
    add_event(session, task.id, creator.id, "created", status=SENT, data={"employee_id": assignee_id, "kind": kind},
              at=now)
    await session.flush()
    return task, row


def mark_delivered(session, row: VazifaAssignee, card_message_id: int, now: datetime | None = None) -> None:
    now = now or utcnow()
    row.delivered_at = now
    row.card_message_id = card_message_id
    add_event(session, row.task_id, None, "delivered", data={"employee_id": row.employee_id}, at=now)


def accept(session, task: VazifaTask, row: VazifaAssignee, auto: bool = False, now: datetime | None = None) -> bool:
    """Qabul (yoki rad etish oynasi o'tdi — avtomatik). Vazifa SENT bo'lsa -> ACCEPTED."""
    if row.accepted_at is not None or row.removed_at is not None or task.status not in RUNNING_STATUSES:
        return False
    now = now or utcnow()
    row.accepted_at = now
    kind = "auto_accepted" if auto else "accepted"
    actor = None if auto else row.employee_id
    data = {"employee_id": row.employee_id}
    if task.status == SENT:
        set_status(session, task, ACCEPTED, actor, kind, data, now)
    else:
        add_event(session, task.id, actor, kind, data=data, at=now)
    return True


async def refuse(session, task: VazifaTask, row: VazifaAssignee, reason: str, now: datetime | None = None) -> bool | None:
    """Rad etish (TZ §6.5). None — endi mumkin emas (qabul qilingan/olib tashlangan);
    True — boshqa faol ijrochi qolmadi, vazifa REFUSED; False — boshqalar davom etadi."""
    if row.removed_at is not None or row.accepted_at is not None or task.status not in RUNNING_STATUSES:
        return None
    now = now or utcnow()
    row.refused_at, row.refuse_reason, row.removed_at = now, reason, now
    await session.flush()
    left = await active_assignees(session, task.id)
    data = {"employee_id": row.employee_id, "reason": reason}
    if not left and set_status(session, task, REFUSED, row.employee_id, "refused", data, now):
        return True
    add_event(session, task.id, row.employee_id, "refused", data=data, at=now)
    return False


async def reassign(session, task: VazifaTask, actor_id: int, employee_id: int, kind: str,
                   now: datetime | None = None) -> tuple[VazifaAssignee | None, list[VazifaAssignee]]:
    """Boshqaga berish (TZ §6.5, §6.7): hozirgi faol ijrochilar olib tashlanadi, yangi qator,
    holat SENT, muddat o'zgarmaydi. (None, []) — holat ruxsat bermaydi."""
    if task.status not in (SENT, ACCEPTED, REFUSED):
        return None, []
    now = now or utcnow()
    removed = await active_assignees(session, task.id)
    for r in removed:
        r.removed_at = now
    row = VazifaAssignee(task_id=task.id, employee_id=employee_id, kind=kind, assigned_by=actor_id, assigned_at=now)
    session.add(row)
    _to_sent(session, task, actor_id, "reassigned",
             {"employee_id": employee_id, "kind": kind, "from": [r.employee_id for r in removed]}, now)
    await session.flush()
    return row, removed


async def delegate(session, task: VazifaTask, brigadier_id: int, worker_ids: list[int],
                   now: datetime | None = None) -> tuple[list[VazifaAssignee], VazifaAssignee | None] | None:
    """Brigadir ishchi(lar)ga beradi (TZ §6.6). Brigadir qatori olib tashlanadi (bo'lsa),
    har ishchiga kind="delegated", assigned_by=brigadir. None — holat ruxsat bermaydi."""
    if task.status not in (SENT, ACCEPTED, REFUSED):
        return None
    now = now or utcnow()
    own = await active_row(session, task.id, brigadier_id)
    if own is not None:
        own.removed_at = now
    already = {r.employee_id for r in await active_assignees(session, task.id)}
    rows = []
    for wid in worker_ids:
        if wid in already or wid == brigadier_id:
            continue
        r = VazifaAssignee(task_id=task.id, employee_id=wid, kind="delegated", assigned_by=brigadier_id,
                           assigned_at=now)
        session.add(r)
        rows.append(r)
    if not rows:
        if own is not None:
            own.removed_at = None  # hech kim qo'shilmadi — brigadir javobgarligicha qoladi
        return [], None
    _to_sent(session, task, brigadier_id, "delegated", {"employees": [r.employee_id for r in rows]}, now)
    await session.flush()
    return rows, own


async def refused_by_brigadier(session, task_id: int, brigadier_id: int) -> bool:
    """Shu brigadir topshirgan (assigned_by) qatorlardan biri rad etilganmi — "boshqaga berish"
    yoki "o'zim bajaraman" huquqi (TZ §5: rad etilgan qatorning assigned_by i)."""
    return bool(await session.scalar(select(VazifaAssignee.id).where(
        VazifaAssignee.task_id == task_id, VazifaAssignee.assigned_by == brigadier_id,
        VazifaAssignee.refused_at.is_not(None)).limit(1)))


async def self_take(session, task: VazifaTask, brigadier_id: int, now: datetime | None = None) -> VazifaAssignee | None:
    """"🙋 O'zim bajaraman" — brigadir yana faol ijrochi (kind="brigadier", yangi qator),
    o'zi tanlagani uchun darhol qabul qilingan (TZ §6.6)."""
    if task.status not in (SENT, ACCEPTED, REFUSED) or await active_row(session, task.id, brigadier_id):
        return None
    now = now or utcnow()
    first = await session.scalar(select(VazifaAssignee).where(
        VazifaAssignee.task_id == task.id, VazifaAssignee.employee_id == brigadier_id,
        VazifaAssignee.kind == "brigadier").order_by(VazifaAssignee.id).limit(1))
    by = first.assigned_by if first else task.creator_id
    row = VazifaAssignee(task_id=task.id, employee_id=brigadier_id, kind="brigadier", assigned_by=by,
                         assigned_at=now, delivered_at=now, accepted_at=now)
    session.add(row)
    _to_sent(session, task, brigadier_id, "reassigned", {"employee_id": brigadier_id, "self": True}, now)
    if task.status == SENT:
        set_status(session, task, ACCEPTED, brigadier_id, "accepted", {"employee_id": brigadier_id}, now)
    await session.flush()
    return row


def submit_review(session, task: VazifaTask, row: VazifaAssignee, media: list[dict], chat_id: int,
                  now: datetime | None = None) -> bool:
    """Tasdiq foto/video (TZ §6.7): holat REVIEW — ball shu paytda to'xtaydi."""
    if row.removed_at is not None:
        return False
    now = now or utcnow()
    if not set_status(session, task, REVIEW, row.employee_id, "review", {"employee_id": row.employee_id}, now):
        return False
    if row.accepted_at is None:
        row.accepted_at = now
    add_media(session, task.id, "proof", media, chat_id, row.employee_id)
    task.last_review_reminder_at = None
    return True


def approve(session, task: VazifaTask, actor_id: int, now: datetime | None = None) -> bool:
    if task.status != REVIEW:
        return False
    return set_status(session, task, DONE, actor_id, "done", None, now)


def send_back(session, task: VazifaTask, actor_id: int, reason: str, media: list[dict], chat_id: int,
              now: datetime | None = None) -> bool:
    """Qaytarish: REVIEW -> ACCEPTED, ball shu paytdan davom etadi (TZ §6.7)."""
    if task.status != REVIEW:
        return False
    set_status(session, task, ACCEPTED, actor_id, "returned", {"reason": reason}, now)
    add_media(session, task.id, "return", media, chat_id, actor_id)
    return True


def cancel_task(session, task: VazifaTask, actor_id: int, reason: str, now: datetime | None = None) -> bool:
    return set_status(session, task, CANCELLED, actor_id, "cancelled", {"reason": reason}, now)


def change_deadline(session, task: VazifaTask, actor_id: int, new_deadline: datetime,
                    now: datetime | None = None) -> datetime | None:
    """Muddatni o'zgartirish (TZ §6.7). Eski muddatni qaytaradi; yopiq vazifa — None."""
    if task.status not in OPEN_STATUSES:
        return None
    old = task.deadline
    task.deadline = new_deadline
    task.warned_at = task.last_overdue_notice_at = None
    add_event(session, task.id, actor_id, "deadline_changed", data={"old": old, "new": new_deadline}, at=now)
    return old


# --- Ball (TZ §7) -----------------------------------------------------------------------

async def _history(session, task_id: int) -> list[tuple[datetime, str]]:
    return list((await session.execute(
        select(VazifaEvent.at, VazifaEvent.status).where(VazifaEvent.task_id == task_id,
                                                         VazifaEvent.status.is_not(None))
        .order_by(VazifaEvent.at, VazifaEvent.id))).tuples())


async def late_by_employee(session, task: VazifaTask, now: datetime) -> dict[int, int]:
    """Har ijrochining jami kechikish soati (boshlangan soat) — TZ §7.2."""
    spans = logic.running_spans(await _history(session, task.id))
    rows = await session.scalars(select(VazifaAssignee).where(VazifaAssignee.task_id == task.id))
    secs: dict[int, float] = {}
    for r in rows:
        secs[r.employee_id] = secs.get(r.employee_id, 0.0) + logic.late_seconds(
            task.deadline, spans, r.assigned_at, r.removed_at, now)
    return {e: logic.late_hours(s) for e, s in secs.items()}


async def sync_penalties(session, task: VazifaTask, now: datetime | None = None) -> list[int]:
    """kpi_logs'ni vazifaning hozirgi kechikishiga moslaydi (TZ §7.3). Ball o'zgargan
    xodimlar ro'yxatini qaytaradi. Chaqiruvchi vazifani qulflagan bo'lishi SHART."""
    now = now or utcnow()
    hours_of = await late_by_employee(session, task, now)
    if not any(hours_of.values()) and not await session.scalar(
            select(VazifaPenalty.id).where(VazifaPenalty.task_id == task.id).limit(1)):
        return []
    fixed = task.penalty_ball is not None  # yaratishda tanlangan (2026-11-30); NULL — eski soatlik formula
    if not fixed:
        rules = await penalty_rules(session, task.department_id)
        multiplier, _ = await app_numbers(session)
    month = logic.kpi_month(now)
    changed = []
    for emp_id, hours in hours_of.items():
        amount = 0
        if fixed:
            total, amount = logic.fixed_penalty(task.penalty_ball, task.penalty_sum, hours)
        else:
            try:
                total = logic.penalty_score(rules, hours, multiplier)
            except logic.RuleNotConfigured:
                logger.error("vazifa #%s: penalty_rules'da %s soat uchun qator yo'q — ball yozilmadi", task.id, hours)
                RULE_ALERTS.add(hours)
                continue
        rows = list(await session.scalars(select(VazifaPenalty).where(
            VazifaPenalty.task_id == task.id, VazifaPenalty.employee_id == emp_id)))
        if any(r.cancelled_at is not None for r in rows):
            continue  # admin bu vazifa uchun jarimani bekor qilgan — qayta yozilmaydi (TZ §7.7)
        cur = next((r for r in rows if r.month == month), None)
        written = sum(r.score for r in rows)
        current = cur.score if cur else 0.0
        delta = logic.round_ball(total - written)
        new = logic.month_row_score(total, written, current)
        if delta > 0 and (new is None or logic.round_ball(current + delta) > 0):
            # Muddat uzaytirildi, lekin kamayish joriy oy qatoridan katta — o'tgan oylar o'zgarmaydi (TZ §7.3 p.5)
            logger.warning("vazifa #%s xodim %s: ball %s ga kamayishi kerak edi, joriy oyda faqat %s bor",
                           task.id, emp_id, delta, current)
        cur_amount = cur.amount if cur else 0
        new_amount = max(0, cur_amount + amount - sum(r.amount for r in rows))  # ball kabi: joriy oy qatori
        # tanlangan jarimada 0 ball bo'lsa ham kechikish qayd qilinadi (statistika: "kechikib yopildi")
        hours_moved = fixed and (cur.hours if cur else 0) != hours and (cur is not None or hours > 0)
        if new is None and new_amount == cur_amount and not hours_moved:
            continue
        if cur is None:
            cur = VazifaPenalty(task_id=task.id, employee_id=emp_id, month=month, score=0.0, hours=hours)
            session.add(cur)
        cur.hours, cur.amount = hours, new_amount
        if new is not None:
            cur.score = new
            await _write_kpi(session, cur, emp_id, logic.kpi_reason(task.id, task.title, hours), now)
            changed.append(emp_id)
    await session.flush()
    for emp_id in changed:
        await recompute_payment_date(session, emp_id, now)
    return changed


async def _write_kpi(session, row: VazifaPenalty, employee_id: int, reason: str, now: datetime) -> None:
    """vazifa_penalties qatorini kpi_logs bilan moslaydi: 0 — o'chiriladi; aks holda
    yangilanadi yoki yaratiladi (Trello'da qo'lda o'chirilgan bo'lsa — qayta yaratiladi).
    created_at/updated_at — shu `now` (Trello modelida onupdate yo'q; oy = row.month bilan bir xil)."""
    if row.score == 0:
        if row.kpi_log_id is not None:
            await session.execute(delete(KpiLog).where(KpiLog.id == row.kpi_log_id))
            row.kpi_log_id = None
        return
    if row.kpi_log_id is not None:
        found = await session.scalar(update(KpiLog).where(KpiLog.id == row.kpi_log_id).values(
            score=row.score, reason=reason, updated_at=now).returning(KpiLog.id))
        if found is not None:
            return
        logger.warning("kpi_logs #%s topilmadi (Trello'da o'chirilganmi?) — qayta yaratiladi", row.kpi_log_id)
    log = KpiLog(employee_id=employee_id, score=row.score, reason=reason, created_at=now, updated_at=now)
    session.add(log)
    await session.flush()
    row.kpi_log_id = log.id


async def recompute_payment_date(session, employee_id: int, now: datetime | None = None) -> date | None:
    """Trello bot qoidasi bilan bir xil (`penalty_service.update_payment_date_if_needed`,
    Checklist `service.recompute_payment_date` nusxasi): joriy oyning BARCHA minus ballari
    yig'indisidan oylik kuni noldan hisoblanadi (TZ §7.5)."""
    emp = await session.get(Employee, employee_id)
    if emp is None:
        return None
    start, end = logic.month_bounds((now or utcnow()).date())
    total_minus = await session.scalar(
        select(func.coalesce(func.sum(-KpiLog.score), 0))
        .where(KpiLog.employee_id == emp.id, KpiLog.score < 0, KpiLog.created_at >= start, KpiLog.created_at < end))
    _, bps = await app_numbers(session)
    new = logic.payment_date(start.date(), float(total_minus), bps)
    if emp.next_payment_date != new:
        emp.next_payment_date = new
    return new


async def penalty_sums(session, task_ids) -> dict[tuple[int, int], float]:
    """(vazifa, xodim) -> jami ball (bekor qilinmagan)."""
    if not task_ids:
        return {}
    rows = await session.execute(
        select(VazifaPenalty.task_id, VazifaPenalty.employee_id, func.sum(VazifaPenalty.score))
        .where(VazifaPenalty.task_id.in_(task_ids), VazifaPenalty.cancelled_at.is_(None))
        .group_by(VazifaPenalty.task_id, VazifaPenalty.employee_id))
    return {(t, e): logic.round_ball(s or 0) for t, e, s in rows}


async def penalty_amounts(session, task_ids) -> dict[tuple[int, int], int]:
    """(vazifa, xodim) -> jarima summasi, so'm (bekor qilinmagan)."""
    if not task_ids:
        return {}
    rows = await session.execute(
        select(VazifaPenalty.task_id, VazifaPenalty.employee_id, func.sum(VazifaPenalty.amount))
        .where(VazifaPenalty.task_id.in_(task_ids), VazifaPenalty.cancelled_at.is_(None))
        .group_by(VazifaPenalty.task_id, VazifaPenalty.employee_id))
    return {(t, e): int(s) for t, e, s in rows if s}


async def month_amount(session, employee_id: int, now: datetime) -> int:
    """/ball: joriy (UTC) oydagi jarima summasi."""
    return int(await session.scalar(select(func.coalesce(func.sum(VazifaPenalty.amount), 0)).where(
        VazifaPenalty.employee_id == employee_id, VazifaPenalty.month == logic.kpi_month(now),
        VazifaPenalty.cancelled_at.is_(None))) or 0)


async def employee_task_score(session, task_id: int, employee_id: int) -> float:
    return (await penalty_sums(session, [task_id])).get((task_id, employee_id), 0.0)


async def cancel_penalty(session, row: VazifaPenalty, by: Employee, now: datetime | None = None) -> date | None:
    """Faqat admin (TZ §7.7): kpi_logs qatori o'chiriladi, oylik kuni qayta hisoblanadi.
    `row.score` tarix uchun qoladi; bekor qilingan juftlikka keyingi delta ham yozilmaydi."""
    now = now or utcnow()
    if row.kpi_log_id is not None:
        await session.execute(delete(KpiLog).where(KpiLog.id == row.kpi_log_id, KpiLog.employee_id == row.employee_id))
    row.kpi_log_id = None
    row.cancelled_by, row.cancelled_at = by.id, now
    add_event(session, row.task_id, by.id, "penalty_cancelled",
              data={"employee_id": row.employee_id, "score": row.score, "month": row.month.isoformat(),
                    "by": by.full_name}, at=now)
    await session.flush()
    return await recompute_payment_date(session, row.employee_id, now)


async def month_task_penalties(session, employee_id: int, now: datetime) -> list[tuple[float, str, datetime, bool]]:
    """/ball: joriy oydagi "Vazifa:" kpi_logs qatorlari (yangisi oldin) + silent belgisi (TZ §6.8)."""
    start, end = logic.month_bounds(now.date())
    silent = select(VazifaPenalty.kpi_log_id).join(VazifaTask, VazifaTask.id == VazifaPenalty.task_id).join(
        Department, Department.id == VazifaTask.department_id).where(
        Department.silent_penalty.is_(True), VazifaPenalty.kpi_log_id.is_not(None))
    rows = await session.execute(
        select(KpiLog.score, KpiLog.reason, KpiLog.updated_at, KpiLog.id.in_(silent))
        .where(KpiLog.employee_id == employee_id, KpiLog.reason.like(f"{logic.REASON_PREFIX}%"),
               KpiLog.created_at >= start, KpiLog.created_at < end)
        .order_by(KpiLog.updated_at.desc(), KpiLog.id.desc()))
    return [(float(s), r, u, bool(x)) for s, r, u, x in rows]


# --- Guruhlar (TZ §8.4) ---------------------------------------------------------------

async def link_group(session, chat_id: int, title: str, department_id: int | None, by: int) -> None:
    stmt = pg_insert(VazifaGroup).values(chat_id=chat_id, title=title[:255], department_id=department_id, linked_by=by)
    await session.execute(stmt.on_conflict_do_update(index_elements=["chat_id"], set_={
        "title": stmt.excluded.title, "department_id": stmt.excluded.department_id, "linked_by": by}))


async def migrate_group(session, old_chat_id: int, new_chat_id: int) -> None:
    """Guruh supergroup'ga aylandi — chat_id o'zgaradi."""
    exists = await session.scalar(select(VazifaGroup.id).where(VazifaGroup.chat_id == new_chat_id))
    if exists:
        await session.execute(delete(VazifaGroup).where(VazifaGroup.chat_id == old_chat_id))
    else:
        await session.execute(update(VazifaGroup).where(VazifaGroup.chat_id == old_chat_id).values(chat_id=new_chat_id))


async def group_chats(session, department_id: int | None) -> list[int]:
    """Vazifa xabari qaysi guruhlarga: bo'lim vazifasi — bo'lim guruhi; bo'limsiz — umumiy."""
    q = select(VazifaGroup.chat_id)
    q = q.where(VazifaGroup.department_id.is_(None) if department_id is None
                else VazifaGroup.department_id == department_id)
    return list(await session.scalars(q))


# --- Statistika va ko'rinish (TZ §8.5, §10) ----------------------------------------------

async def overview(session, now: datetime) -> dict:
    """Ochiq vazifalar + bugun yopilganlar + oy jarimalari — guruh statistikasi va Bosh sahifa uchun."""
    open_tasks = list(await session.scalars(select(VazifaTask).where(VazifaTask.status.in_(OPEN_STATUSES))
                                            .order_by(VazifaTask.deadline)))
    day_start, day_end = logic.local_day_bounds(now)
    closed_today = list((await session.execute(
        select(VazifaTask.department_id, func.count()).where(
            VazifaTask.status == DONE, VazifaTask.closed_at >= day_start, VazifaTask.closed_at < day_end)
        .group_by(VazifaTask.department_id))).tuples())
    month_pen = list((await session.execute(
        select(VazifaTask.department_id, func.coalesce(func.sum(VazifaPenalty.score), 0),
               func.coalesce(func.sum(VazifaPenalty.amount), 0))
        .join(VazifaTask, VazifaTask.id == VazifaPenalty.task_id)
        .where(VazifaPenalty.month == logic.kpi_month(now), VazifaPenalty.cancelled_at.is_(None))
        .group_by(VazifaTask.department_id))).tuples())
    return {"open": open_tasks, "active": await active_map(session, [t.id for t in open_tasks]),
            "closed_today": {d: int(n) for d, n in closed_today},
            "penalty": {d: logic.round_ball(s) for d, s, _ in month_pen},
            "amount": {d: int(a) for d, _, a in month_pen if a}}


async def visible_scope(session, me: Employee) -> set[int] | None:
    """Mini App huquqi (TZ §10.1): None — hammasi; aks holda shu xodimlar ijrochi bo'lgan
    (yoki bo'lgan) vazifalar. Brigadir — o'zi + o'z brigada(lar)i a'zolari."""
    if me.role in logic.VIEWER_ROLES:
        return None
    scope = {me.id}
    brigades = await led_brigade_ids(session, me.id)
    if brigades:
        scope |= set(await session.scalars(select(Employee.id).where(Employee.brigade_id.in_(brigades))))
    return scope


def scope_filter(scope: set[int] | None):
    if scope is None:
        return None
    return VazifaTask.id.in_(select(VazifaAssignee.task_id).where(VazifaAssignee.employee_id.in_(scope)))


# --- Montajchi da'vosi (3-modul, 2026-12-02) -----------------------------------------------------

CLAIM_REVIEWER_ROLES = ("observer", "admin")  # Bahrom (observer) ko'rib chiqadi; admin — zaxira


async def claim_reviewers(session) -> list[Employee]:
    """Da'vo boradiganlar: faol kuzatuvchilar (bugun — Bahrom, Ustanovka boshlig'i); yo'q bo'lsa — adminlar."""
    rows = list(await session.scalars(select(Employee).where(
        Employee.role == "observer", Employee.is_active.is_(True), Employee.telegram_id.is_not(None))))
    return rows or await admins(session)


async def lock_claim(session, claim_id: int) -> VazifaClaim | None:
    return await session.scalar(select(VazifaClaim).where(VazifaClaim.id == claim_id).with_for_update())


async def packing_summary(order: str) -> str | None:
    """Trello botning upakovka jadvallaridan (FAQAT o'qish): kim nechta detal belgilagan. Jadval hali
    yo'q (migratsiya qilinmagan) yoki zakaz skaner qilinmagan — None."""
    try:
        async with async_session() as session:
            rows = (await session.execute(text(
                "SELECT o.packed_at, e.full_name, count(*) AS n, bool_or(s.manual) FROM packing_orders o "
                "JOIN packing_parts p ON p.order_id = o.id JOIN packing_scans s ON s.part_id = p.id "
                "JOIN employees e ON e.id = s.employee_id WHERE o.order_number = :n "
                "GROUP BY o.packed_at, e.full_name ORDER BY n DESC"), {"n": order})).all()
    except DBAPIError:
        return None
    if not rows:
        return None
    packed = rows[0][0]
    who = ", ".join(f"{logic.escape(name)} — {n}" for _, name, n, _ in rows)
    head = f"qadoqlangan {logic.fmt_dt(packed)}" if packed else "hali qadoqlanmagan"
    return f"📦 Upakovka: {head} · belgilaganlar: {who}" + (" (qo'lda belgilar bor)" if any(r[3] for r in rows) else "")
