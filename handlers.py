"""Chat (TZ.md §6).

Router tartibi MUHIM (Trello botda bir marta bo'lgan xato: catch-all oldinroq turib,
boshqa oqim xabarlarini yutib yuborgan): buyruqlar — avval, aniq state'li handlerlar —
keyin, holatsiz catch-all (`other`) — ENG OXIRIDA.

FSM'ning yakuniy qadamlarida `get_data()` + `clear()` orasida await (tarmoq/baza) yo'q —
MemoryStorage'da bu atomar, shuning uchun ikki marta bosilgan "Yuborish" ikkita vazifa
ochmaydi (ikkinchisi holatni bo'sh ko'radi).
"""

import asyncio
import logging
from datetime import datetime
from types import SimpleNamespace

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup, ReplyKeyboardRemove, WebAppInfo)
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from config import settings
from db import Employee, VazifaAssignee, VazifaClaim, VazifaRating, VazifaTask, async_session
import jobs
from jobs import (assignee_kb, controls_kb, edit_markup, notify_group, refused_kb, review_kb, send, send_msg)
import logic
from logic import (ACCEPTED, OPEN_STATUSES, REFUSED, REVIEW, RUNNING_STATUSES, SENT, escape, fmt_ball, fmt_dt,
                   fmt_left)
import service
import trello

router = Router()
private = Router()
groups = Router()
private.message.filter(F.chat.type == "private")
groups.message.filter(F.chat.type.in_({"group", "supergroup"}))
logger = logging.getLogger(__name__)

NOT_REGISTERED = "Siz hali ro'yxatdan o'tmagansiz. /start bosing va telefon raqamingizni ulashing."
NO_RIGHT = "Ruxsat yo'q"
STALE = "Bu qadam eskirgan — qaytadan boshlang."
CONTACT_KB = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Raqamni ulashish", request_contact=True)]],
                                 resize_keyboard=True, one_time_keyboard=True)
PAGE = 8  # ijrochi tanlashda bir sahifada
REASON_MIN, REASON_MAX = 3, 500


class NewTask(StatesGroup):
    """Vazifa yaratish qadamlari — TZ §6.2. Shu qadamlar "boshqaga berish" (mode="re",
    bo'lim -> ijrochi) va "muddatni o'zgartirish" (mode="chd", faqat muddat) uchun ham."""
    ask = State()
    title = State()
    department = State()
    assignee = State()
    deadline = State()
    deadline_manual = State()
    ball = State()      # jarima bali (2026-11-30)
    amount = State()    # jarima summasi
    confirm = State()


class Reason(StatesGroup):
    """Sabab so'raladigan joylar: rad etish, qaytarish, bekor qilish — TZ §6.5, §6.7."""
    refuse = State()
    send_back = State()
    cancel = State()


class Proof(StatesGroup):
    """"Bajarildi" bosilgandan keyin tasdiq foto/video kutiladi — TZ §6.7."""
    waiting = State()


class Delegate(StatesGroup):
    """Brigadir ishchi(lar)ni tanlaydi — TZ §6.6."""
    pick = State()


class Claim(StatesGroup):
    """Montajchi da'vosi (3-modul): zakaz raqami, kamchilik turi; ko'rib chiquvchining rad etish sababi."""
    order = State()
    kind = State()
    reject = State()


# Callback data prefikslari (64 bayt chegarasi — faqat id va qisqa kalitlar):
#   vz:new:yes|no   vz:dep:<kalit> vz:deps   vz:emp:<id>   vz:brg:<id>   vz:pg:<sahifa>   vz:noop
#   vz:dl:<preset_index|m>   vz:pb:<ball_index>   vz:pa:<summa_index>   vz:ok   vz:x   vz:bk (bir qadam orqaga)                                 (yaratish / boshqaga / muddat)
#   vz:acc:<task>  vz:ref:<task>  vz:done:<task>                          (ijrochi)
#   vz:dlg:<task>  vz:dw:<xodim>  vz:dok  vz:self:<task>                  (brigadir)
#   vz:ap:<task>   vz:back:<task> vz:cn:<task>  vz:re:<task>  vz:chd:<task>  (topshirgan odam / admin)
#   vz:gl:<bo'lim|0>                                                       (guruhni ulash)
#   vz:cl  vz:ck:<tur> (montajchi)   vz:cv:<da'vo>  vz:cr:<da'vo> (ko'rib chiquvchi)        (da'vo, 3-modul)
#   vz:rt:ok|defect:<baho>  (ustanovka brigadiri — zakaz bahosi, 2026-12-09)


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _pairs(buttons: list[InlineKeyboardButton]) -> list[list[InlineKeyboardButton]]:
    return [buttons[i:i + 2] for i in range(0, len(buttons), 2)]


BACK = "⬅️ Orqaga"


def _ask_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_b("✅ Ha", "vz:new:yes"), _b("✖️ Yo'q", "vz:new:no")]])


def _tid(callback: CallbackQuery) -> int:
    return int(callback.data.rsplit(":", 1)[1])


def _names(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " va " + items[-1]


async def _me(telegram_id: int) -> Employee | None:
    async with async_session() as session:
        return await service.employee_by_tg(session, telegram_id)


async def _creator(emp: Employee | None) -> bool:
    if emp is None:
        return False
    async with async_session() as session:
        return await service.is_creator(session, emp)


async def _drop_markup(callback: CallbackQuery) -> None:
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass


async def _edit(callback: CallbackQuery, text: str, markup=None) -> None:
    """Qadam xabarini joyida yangilaydi (yangi xabar emas — chat toza qoladi)."""
    try:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=markup)
    except Exception:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=markup)


def _miniapp_kb() -> InlineKeyboardMarkup | None:
    if not settings.miniapp_base_url:
        return None
    return _kb([[InlineKeyboardButton(text="📱 Vazifalar", web_app=WebAppInfo(url=settings.miniapp_base_url))]])


# --- Albom va media (TZ §6.2) ------------------------------------------------------------

_albums: dict[str, list[Message]] = {}


async def collect(message: Message) -> list[Message] | None:
    """Albom (media_group_id) qismlarini yig'adi: birinchi qism ALBUM_WAIT_SEC kutib hammasini
    qaytaradi, qolgan qismlar uchun None (ular birinchisiga qo'shildi)."""
    if not message.media_group_id:
        return [message]
    key = f"{message.chat.id}:{message.media_group_id}"
    if key in _albums:
        _albums[key].append(message)
        return None
    _albums[key] = [message]
    await asyncio.sleep(logic.ALBUM_WAIT_SEC)
    return sorted(_albums.pop(key), key=lambda m: m.message_id)


def media_of(m: Message) -> dict | None:
    # animation xabarida document ham bo'ladi — animation avval tekshiriladi
    for kind in ("photo", "video", "animation", "document", "voice", "video_note", "audio"):
        f = getattr(m, kind)
        if f:
            f = f[-1] if kind == "photo" else f
            return {"file_type": kind, "file_id": f.file_id, "file_unique_id": f.file_unique_id,
                    "file_size": f.file_size, "message_id": m.message_id}
    return None


def text_of(msgs: list[Message]) -> str:
    return "\n".join(t.strip() for t in ((m.text or m.caption or "") for m in msgs) if t.strip())


# --- /start va ro'yxatdan o'tish (TZ §6.1) -------------------------------------------------

@private.message(CommandStart())
async def start(message: Message, state: FSMContext | None = None) -> None:
    """Trello botda ro'yxatdan o'tgan xodim shu zahoti taniladi (telegram_id umumiy).
    Tanilmasa — telefon so'raladi. Deep link `?start=v12` — oddiy /start kabi."""
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        if emp is None:
            await message.answer("Assalomu alaykum! Ro'yxatdan o'tish uchun pastdagi tugma bilan telefon "
                                 "raqamingizni ulashing — admin sizni shu raqam bilan qo'shgan bo'lishi kerak.",
                                 reply_markup=CONTACT_KB)
            return
        await service.add_member(session, emp.id)
        await session.commit()
        pending = await service.undelivered_for(session, emp.id)
    await jobs.set_menu(message.bot, message.chat.id)
    hint = ("Vazifa berish: rasm, video yoki matnni shu yerga yuboring (forward ham bo'ladi)."
            if await _creator(emp) else "Sizga vazifa berilsa, shu yerga keladi.")
    await message.answer(f"Assalomu alaykum, {escape(emp.full_name)}!\n{hint}\n"
                         "Ro'yxat: pastdagi «Vazifalar» tugmasi yoki /vazifalar", parse_mode="HTML")
    # Ochmagan paytida yetkazilmay qolgan vazifalar — hozir (TZ §6.1, §8.6)
    for task, row in pending:
        if await jobs.deliver(message.bot, row.id, notify_creator_on_fail=False):
            async with async_session() as session:
                creator = await session.get(Employee, task.creator_id)
            if creator and creator.telegram_id and creator.id != emp.id:
                await send(message.bot, creator.telegram_id,
                           f"✅ {escape(emp.full_name)} botni ochdi, #{task.id} yetib bordi.")


@private.message(F.contact)
async def on_contact(message: Message) -> None:
    """Telefon bo'yicha topadi. Faqat O'Z raqami (boshqaning kontakt kartasi emas).
    `employees.telegram_id` faqat NULL bo'lsa yoziladi — TZ §6.1."""
    if message.contact.user_id != message.from_user.id:
        await message.answer("Iltimos, tugma bilan o'zingizning raqamingizni ulashing.", reply_markup=CONTACT_KB)
        return
    async with async_session() as session:
        if await service.employee_by_tg(session, message.from_user.id) is None:
            emp = await service.employee_by_phone(session, message.contact.phone_number)
            if emp is None:
                await message.answer("Bu raqam ro'yxatda yo'q. Adminga murojaat qiling — u sizni Trello botda "
                                     "shu raqam bilan qo'shsin, keyin /start bosing.", reply_markup=ReplyKeyboardRemove())
                return
            if emp.telegram_id is not None and emp.telegram_id != message.from_user.id:
                await message.answer("Bu raqam boshqa Telegram akkauntga ulangan. Adminga murojaat qiling.",
                                     reply_markup=ReplyKeyboardRemove())
                return
            emp.telegram_id = message.from_user.id
            try:
                await session.commit()
            except IntegrityError:  # employees.telegram_id UNIQUE — bu Telegram boshqa xodimda
                await message.answer("Bu Telegram akkaunt boshqa xodimga ulangan. Adminga murojaat qiling.",
                                     reply_markup=ReplyKeyboardRemove())
                return
            logger.info("vazifa: xodim %s Telegram'ga ulandi", emp.id)
    await message.answer("✅ Ro'yxatdan o'tdingiz.", reply_markup=ReplyKeyboardRemove())
    await start(message)


# --- Buyruqlar (TZ §6.8) ----------------------------------------------------------------------

@private.message(Command("bekor"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    if await state.get_state() is None:
        await message.answer("Bekor qilinadigan narsa yo'q.")
        return
    await state.clear()
    await message.answer("Bekor qilindi.")


@private.message(Command("vazifalar"))
async def my_tasks(message: Message) -> None:
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        if emp is None:
            await message.answer(NOT_REGISTERED)
            return
        mine = list(await session.scalars(
            select(VazifaTask).join(VazifaAssignee, VazifaAssignee.task_id == VazifaTask.id)
            .where(VazifaAssignee.employee_id == emp.id, VazifaAssignee.removed_at.is_(None),
                   VazifaTask.status.in_(OPEN_STATUSES)).order_by(VazifaTask.deadline).distinct()))
        creator = await service.is_creator(session, emp)
        given = list(await session.scalars(
            select(VazifaTask).where(VazifaTask.creator_id == emp.id, VazifaTask.status.in_(OPEN_STATUSES))
            .order_by(VazifaTask.deadline))) if creator else []
    lines = ["📋 <b>Ochiq vazifalarim</b>"]
    lines += [logic.task_line(t.id, t.title, t.status, t.deadline, now) for t in mine] or ["Sizda ochiq vazifa yo'q."]
    if creator:
        lines += ["", "📤 <b>Men bergan ochiq vazifalar</b>"]
        lines += [logic.task_line(t.id, t.title, t.status, t.deadline, now) for t in given] or ["Yo'q."]
    parts = logic.split_text("\n".join(lines))
    for i, part in enumerate(parts):
        await message.answer(part, parse_mode="HTML", reply_markup=_miniapp_kb() if i == len(parts) - 1 else None)


@private.message(Command("ball"))
async def my_ball(message: Message) -> None:
    """Joriy oy vazifa jarimalari (kpi_logs, "Vazifa:"). silent_penalty — ko'rsatilmaydi (TZ §7.6)."""
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        if emp is None:
            await message.answer(NOT_REGISTERED)
            return
        if await service.is_silent(session, emp.department_id):
            await message.answer("Bu bo'limda ball ko'rsatilmaydi.")
            return
        rows = [r for r in await service.month_task_penalties(session, emp.id, now) if not r[3]]
        amount = await service.month_amount(session, emp.id, now)
    month = logic.MONTHS[now.month]
    if not rows and not amount:
        await message.answer(f"{month}: vazifa bo'yicha jarima yo'q. ✅")
        return
    total = logic.round_ball(sum(r[0] for r in rows))
    lines = [f"📉 <b>{month} — vazifa jarimalari: {fmt_ball(total)} ball</b>"]
    lines += ([f"💰 Jarima summasi: <b>{logic.fmt_sum(amount)}</b>"] if amount else []) + [""]
    lines += [f"• {fmt_ball(s)} — {escape(r[len(logic.REASON_PREFIX):].strip())}" for s, r, _, _ in rows[:10]]
    if len(rows) > 10:
        lines.append(f"… va yana {len(rows) - 10} ta")
    await message.answer("\n".join(lines), parse_mode="HTML")


# --- Guruhlar (TZ §8.4) ------------------------------------------------------------------------

@groups.message(Command("ulash"))
async def link_group(message: Message) -> None:
    emp = await _me(message.from_user.id) if message.from_user else None
    if emp is None or emp.role not in logic.MANAGER_ROLES:
        return  # boshqalar yozsa — javob yo'q
    async with async_session() as session:
        deps = await service.departments(session)
    rows = _pairs([_b(d.name, f"vz:gl:{d.id}") for d in deps]) + [[_b("Umumiy (hamma bo'lim)", "vz:gl:0")]]
    await message.answer("Bu guruh qaysi bo'limniki?", reply_markup=_kb(rows))


@private.message(Command("ulash"))
async def link_group_private(message: Message) -> None:
    await message.answer("/ulash bo'lim guruhida yoziladi (bot guruhga qo'shilgandan keyin).")


@router.callback_query(F.data.startswith("vz:gl:"))
async def on_link_group(callback: CallbackQuery) -> None:
    emp = await _me(callback.from_user.id)
    if emp is None or emp.role not in logic.MANAGER_ROLES:
        await callback.answer(NO_RIGHT, show_alert=True)
        return
    dep = _tid(callback) or None
    chat = callback.message.chat
    async with async_session() as session:
        await service.link_group(session, chat.id, chat.title or str(chat.id), dep, emp.id)
        await session.commit()
        name = await service.department_name(session, dep) if dep else None
    await callback.answer()
    await _edit(callback, f"✅ Bu guruh «{escape(name)}» bo'limiga ulandi." if name
                else "✅ Bu guruh umumiy (hamma bo'lim) guruh sifatida ulandi.")


@groups.message(F.migrate_to_chat_id)
async def on_migrate(message: Message) -> None:
    async with async_session() as session:
        await service.migrate_group(session, message.chat.id, message.migrate_to_chat_id)
        await session.commit()


# --- Vazifa yaratish (TZ §6.2) -------------------------------------------------------------------

@private.callback_query(F.data.in_({"vz:new:yes", "vz:new:no"}))
async def on_new(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != NewTask.ask.state:
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    if callback.data == "vz:new:no":
        await state.clear()
        await callback.answer()
        await _edit(callback, "Yaxshi, vazifa yaratilmadi.")
        return
    await callback.answer()
    data = await state.get_data()
    title = data["title"] if data.get("claim_id") else logic.title_from(data.get("text"))  # da'vo: nomi tayyor
    if len(title) < 3:
        await state.set_state(NewTask.title)
        await _edit(callback, "Vazifani qisqa yozing — nima qilish kerak?", _kb([[_b(BACK, "vz:bk")]]))
        return
    await state.update_data(title=title)
    await _ask_department(callback, state)


@private.message(NewTask.title, F.text)
async def on_title(message: Message, state: FSMContext) -> None:
    title = " ".join(message.text.split())
    if message.text.startswith("/") or not 3 <= len(title) <= 200:
        await message.answer("Nomi 3–200 belgi bo'lsin. Vazifani qisqa yozing — nima qilish kerak?")
        return
    await state.update_data(title=title)
    await _ask_department(message, state)


async def _ask_department(target, state: FSMContext, fresh: bool = False) -> None:
    """fresh=True — bosilgan xabar o'zgarmaydi, savol yangi xabar bo'lib keladi (da'vo kartasi qolsin)."""
    await state.set_state(NewTask.department)
    rows = _pairs([_b(label, f"vz:dep:{key}") for key, label, _ in service.PICKER])
    data = await state.get_data()
    if data.get("mode") == "new" and not data.get("claim_id") \
            and (await _me(target.from_user.id)).role in logic.MANAGER_ROLES:
        rows = [[_b("📢 Barchaga", "vz:dep:all")]] + rows  # majlis va h.k. — har biriga alohida vazifa
    rows += [([_b(BACK, "vz:bk")] if data.get("mode") == "new" else []) + [_b("✖️ Bekor", "vz:x")]]
    text = f"#{data['task_id']} — kimga beramiz? Qaysi bo'lim?" if data.get("mode") == "re" else "Qaysi bo'lim?"
    if data.get("claim_id"):
        text = f"Da'vo #{data['claim_id']} — aybdor qaysi bo'limda?"
    if fresh:
        await target.message.answer(text, reply_markup=_kb(rows))
    elif isinstance(target, CallbackQuery):
        await _edit(target, text, _kb(rows))
    else:
        await target.answer(text, reply_markup=_kb(rows))


@private.callback_query(F.data == "vz:x")
async def on_flow_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    await _edit(callback, "Bekor qilindi.")


@private.callback_query(F.data == "vz:bk")
async def on_back(callback: CallbackQuery, state: FSMContext) -> None:
    """Bir qadam orqaga (xato tanlov tuzatilsin): nom/bo'lim -> "yaratamizmi?", muddat -> ijrochi,
    qo'lda muddat / tasdiq -> muddat tugmalari. Tanlangan narsalar holatda qoladi."""
    st = await state.get_state()
    mode = (await state.get_data()).get("mode")
    if st in (NewTask.title.state, NewTask.department.state) and mode == "new":
        await state.set_state(NewTask.ask)
        await callback.answer()
        await _edit(callback, "Bundan vazifa yaratamizmi?", _ask_kb())
    elif st == NewTask.deadline.state and mode == "new":
        await callback.answer()
        if (await state.get_data()).get("dep") == "all":
            await _ask_department(callback, state)
            return
        await state.set_state(NewTask.assignee)
        await _show_assignees(callback, state)
    elif st in (NewTask.deadline_manual.state, NewTask.ball.state):
        await callback.answer()
        await _ask_deadline(callback, state)
    elif st == NewTask.amount.state:
        await callback.answer()
        await _ask_ball(callback, state)
    elif st == NewTask.confirm.state:
        await callback.answer()
        await _ask_amount(callback, state)
    else:
        await callback.answer(STALE)
        await _drop_markup(callback)


@private.callback_query(F.data == "vz:noop")
async def on_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@private.callback_query(F.data == "vz:deps")
async def on_back_to_deps(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != NewTask.assignee.state:
        await callback.answer(STALE)
        return
    await callback.answer()
    await _ask_department(callback, state)


@private.callback_query(F.data.startswith("vz:dep:"))
async def on_department(callback: CallbackQuery, state: FSMContext) -> None:
    key = callback.data.split(":", 2)[2]
    if await state.get_state() != NewTask.department.state or key not in service.PICKER_LABEL and key != "all":
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    if key == "all":
        data = await state.get_data()
        if data.get("mode") != "new" or data.get("claim_id") \
                or (await _me(callback.from_user.id)).role not in logic.MANAGER_ROLES:
            await callback.answer(NO_RIGHT, show_alert=True)
            return
        await state.update_data(dep="all", assignee_id=None, kind="direct")
        await callback.answer()
        await _ask_deadline(callback, state)
        return
    await state.update_data(dep=key, page=0)
    await state.set_state(NewTask.assignee)
    await callback.answer()
    await _show_assignees(callback, state)


async def _show_assignees(callback: CallbackQuery, state: FSMContext) -> None:
    """Brigadir(lar) alohida qatorda, keyin qolganlar 8 tadan; ⚠️ — botni ochmagan (ro'yxat — service.picker)."""
    data = await state.get_data()
    async with async_session() as session:
        dep_id, brigadiers, emps = await service.picker(session, data["dep"])
        members = await service.member_ids(session)
    await state.update_data(dep_id=dep_id)
    dep_name = service.PICKER_LABEL[data["dep"]]

    def label(e: Employee) -> str:
        return e.full_name + ("" if e.id in members and e.telegram_id else " ⚠️")

    pages = max(1, -(-len(emps) // PAGE))
    page = min(max(data.get("page", 0), 0), pages - 1)
    rows = [[_b(f"👷 Brigadir: {label(b)}", f"vz:brg:{b.id}")] for b in brigadiers]
    rows += _pairs([_b(label(e), f"vz:emp:{e.id}") for e in emps[page * PAGE:(page + 1) * PAGE]])
    if pages > 1:
        rows.append([_b("◀️", f"vz:pg:{page - 1}" if page else "vz:noop"), _b(f"{page + 1}/{pages}", "vz:noop"),
                     _b("▶️", f"vz:pg:{page + 1}" if page + 1 < pages else "vz:noop")])
    rows.append([_b("⬅️ Bo'limga qaytish", "vz:deps"), _b("✖️ Bekor", "vz:x")])
    text = f"Kimga? ({escape(dep_name)})"
    if not brigadiers and not emps:
        text += "\nBu bo'limda faol xodim yo'q."
    elif any(e.id not in members or not e.telegram_id for e in brigadiers + emps):
        text += "\n⚠️ — botni hali ochmagan"
    await _edit(callback, text, _kb(rows))


@private.callback_query(F.data.startswith("vz:pg:"))
async def on_page(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != NewTask.assignee.state:
        await callback.answer(STALE)
        return
    await state.update_data(page=_tid(callback))
    await callback.answer()
    await _show_assignees(callback, state)


@private.callback_query(F.data.startswith("vz:emp:") | F.data.startswith("vz:brg:"))
async def on_assignee(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != NewTask.assignee.state:
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    kind = "brigadier" if callback.data.startswith("vz:brg:") else "direct"
    await state.update_data(assignee_id=_tid(callback), kind=kind)
    await callback.answer()
    if (await state.get_data()).get("mode") == "re":
        await _do_reassign(callback, state)
        return
    await _ask_deadline(callback, state)


async def _ask_deadline(target, state: FSMContext) -> None:
    await state.set_state(NewTask.deadline)
    now = service.utcnow()
    async with async_session() as session:
        presets = list((await service.get_settings(session)).deadline_presets)
    buttons = [_b(logic.preset_label(p), f"vz:dl:{i}") for i, p in enumerate(presets)
               if logic.preset_deadline(p, now) is not None]
    data = await state.get_data()
    rows = _pairs(buttons) + [[_b("✍️ O'zim yozaman", "vz:dl:m")],
                              ([_b(BACK, "vz:bk")] if data.get("mode") == "new" else []) + [_b("✖️ Bekor", "vz:x")]]
    text = "Muddat?"
    if data.get("mode") == "chd":
        text = f"#{data['task_id']} uchun yangi muddat? (hozir: {data['old_deadline']})"
    if isinstance(target, CallbackQuery):
        await _edit(target, text, _kb(rows))
    else:
        await target.answer(text, reply_markup=_kb(rows))


@private.callback_query(F.data.startswith("vz:dl:"))
async def on_deadline(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != NewTask.deadline.state:
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    key = callback.data.rsplit(":", 1)[1]
    if key == "m":
        await state.set_state(NewTask.deadline_manual)
        await callback.answer()
        await _edit(callback, "Muddatni yozing: 18:00 yoki 29.11 18:00 yoki 29.11.2026 18:00",
                    _kb([[_b(BACK, "vz:bk"), _b("✖️ Bekor", "vz:x")]]))
        return
    now = service.utcnow()
    async with async_session() as session:
        presets = list((await service.get_settings(session)).deadline_presets)
    deadline = logic.preset_deadline(presets[int(key)], now) if int(key) < len(presets) else None
    if deadline is None:
        await callback.answer("Bu vaqt o'tib ketdi — boshqasini tanlang.", show_alert=True)
        await _ask_deadline(callback, state)
        return
    await callback.answer()
    await _deadline_chosen(callback, state, deadline)


@private.message(NewTask.deadline_manual, F.text)
async def on_deadline_text(message: Message, state: FSMContext) -> None:
    try:
        deadline = logic.parse_deadline(message.text, service.utcnow())
    except ValueError as exc:
        await message.answer("Bu vaqt o'tib ketgan." if str(exc) == "past"
                             else "Tushunmadim. Masalan: 18:00 yoki 29.11 18:00")
        return
    await _deadline_chosen(message, state, deadline)


async def _deadline_chosen(target, state: FSMContext, deadline: datetime) -> None:
    await state.update_data(deadline=deadline.isoformat())
    if (await state.get_data()).get("mode") == "chd":
        await _do_change_deadline(target, state, deadline)
        return
    await _ask_ball(target, state)


async def _ask_choice(target, text: str, rows) -> None:
    rows = rows + [[_b(BACK, "vz:bk"), _b("✖️ Bekor", "vz:x")]]
    if isinstance(target, CallbackQuery):
        await _edit(target, text, _kb(rows))
    else:
        await target.answer(text, reply_markup=_kb(rows))


async def _ask_ball(target, state: FSMContext) -> None:
    """Jarima bali — muddat o'tsa bir marta yoziladi (2026-11-30)."""
    await state.set_state(NewTask.ball)
    labels = [("0" if b == 0 else logic.fmt_ball(-b)) for b in logic.PENALTY_BALLS]
    rows = [[_b(x, f"vz:pb:{i}") for i, x in enumerate(labels)][j:j + 4] for j in range(0, len(labels), 4)]
    await _ask_choice(target, "Muddat o'tsa — jarima bali?", rows)


async def _ask_amount(target, state: FSMContext) -> None:
    await state.set_state(NewTask.amount)
    rows = _pairs([_b("0" if a == 0 else logic.fmt_sum(a), f"vz:pa:{i}") for i, a in enumerate(logic.PENALTY_SUMS)])
    await _ask_choice(target, "Muddat o'tsa — jarima summasi?", rows)


@private.callback_query(F.data.startswith("vz:pb:") | F.data.startswith("vz:pa:"))
async def on_penalty_choice(callback: CallbackQuery, state: FSMContext) -> None:
    ball = callback.data.startswith("vz:pb:")
    values = logic.PENALTY_BALLS if ball else logic.PENALTY_SUMS
    i = _tid(callback)
    if await state.get_state() != (NewTask.ball if ball else NewTask.amount).state or not 0 <= i < len(values):
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    await callback.answer()
    if ball:
        await state.update_data(penalty_ball=values[i])
        await _ask_amount(callback, state)
    else:
        await state.update_data(penalty_sum=values[i])
        await _show_confirm(callback, state)


async def _show_confirm(target, state: FSMContext) -> None:
    await state.set_state(NewTask.confirm)
    data = await state.get_data()
    deadline = datetime.fromisoformat(data["deadline"])
    everyone = data["dep"] == "all"
    async with async_session() as session:
        emp = await session.get(Employee, data["assignee_id"]) if not everyone else None
        people = await service.everyone(session, (await service.employee_by_tg(session, target.from_user.id)).id) \
            if everyone else []
        members = await service.member_ids(session)
    who = (f"📢 Barchaga — {len(people)} kishi (har biriga alohida vazifa)" if everyone
           else escape(emp.full_name) + (" (brigadir)" if data["kind"] == "brigadier" else ""))
    lines = ["📋 <b>Yangi vazifa</b>", f"Nomi: {escape(data['title'])}"]
    lines += [] if everyone else [f"Bo'lim: {escape(service.PICKER_LABEL[data['dep']])}"]
    lines += [f"Ijrochi: {who}",
              f"Muddat: {fmt_dt(deadline)} ({fmt_left(deadline, service.utcnow())})",
              f"Jarima (kechiksa): {logic.penalty_label(data['penalty_ball'], data['penalty_sum'])}"]
    closed = [p for p in people if p.id not in members or not p.telegram_id]
    if closed:
        lines.append(f"\n⚠️ Botni hali ochmagan: {len(closed)} kishi — ularga /start bosganda yetib boradi.")
    elif emp is not None and (emp.id not in members or not emp.telegram_id):
        first = escape(emp.full_name.split()[0])
        lines.append(f"\n⚠️ {first} botni hali ochmagan — vazifa u ochganda yetib boradi, muddat esa hozirdan sanaladi.")
    kb = _kb([[_b("✅ Yuborish", "vz:ok")], [_b(BACK, "vz:bk"), _b("✖️ Bekor", "vz:x")]])
    if isinstance(target, CallbackQuery):
        await _edit(target, "\n".join(lines), kb)
    else:
        await target.answer("\n".join(lines), parse_mode="HTML", reply_markup=kb)


@private.callback_query(F.data == "vz:ok")
async def on_submit(callback: CallbackQuery, state: FSMContext) -> None:
    """Bitta tranzaksiyada vazifa yaratiladi, keyin yetkaziladi (TZ §6.2 p.5, §6.4)."""
    if await state.get_state() != NewTask.confirm.state:
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    data = await state.get_data()
    await state.clear()
    await callback.answer()
    await _drop_markup(callback)
    deadline = datetime.fromisoformat(data["deadline"])
    if data["dep"] == "all":
        await _submit_all(callback, data, deadline)
        return
    claim_id, claimant = data.get("claim_id"), None
    async with async_session() as session:
        creator = await service.employee_by_tg(session, callback.from_user.id)
        target = await session.get(Employee, data["assignee_id"])
        if creator is None or target is None or not target.is_active or not (
                await service.is_creator(session, creator)
                or (claim_id and creator.role in service.CLAIM_REVIEWER_ROLES)):
            await callback.message.answer("Vazifa yaratilmadi: ruxsat yo'q yoki xodim faol emas.")
            return
        claim = await service.lock_claim(session, claim_id) if claim_id else None
        if claim_id and (claim is None or claim.status != "new"):
            await callback.message.answer(f"Da'vo #{claim_id} allaqachon ko'rib chiqilgan — vazifa yaratilmadi.")
            return
        task, row = await service.create_task(
            session, creator, data.get("dep_id") or target.department_id, data["title"], data.get("text") or None, deadline,
            data["chat_id"], data["message_ids"], data["media"], target.id, data["kind"],
            penalty_ball=data["penalty_ball"], penalty_sum=data["penalty_sum"])
        if claim is not None:
            claim.status, claim.reviewer_id, claim.task_id, claim.closed_at = "assigned", creator.id, task.id, task.created_at
            claimant = await session.get(Employee, claim.employee_id)
        await session.commit()
        task_id, row_id, name = task.id, row.id, target.full_name
    if claimant is not None and claimant.telegram_id:
        await send(callback.bot, claimant.telegram_id,
                   f"✅ Da'vo #{claim_id} ko'rib chiqildi: vazifa #{task_id} — {escape(name)}.")
    logger.info("vazifa #%s yaratildi: %s -> %s", task_id, creator.id, target.id)
    delivered = await jobs.deliver(callback.bot, row_id)
    async with async_session() as session:
        task = await session.get(VazifaTask, task_id)
        dep_name = await service.department_name(session, task.department_id)
    desc = (task.description or "").strip()
    jobs.notify_topic(callback.bot, task.creator_id, "\n".join(
        [f"🆕 <b>Vazifa #{task_id}</b> · {escape(dep_name)}", f"<b>{escape(task.title)}</b>"]
        + ([escape(desc[:2000])] if desc and desc != task.title.strip() else [])
        + [f"Ijrochi: {escape(name)}" + (" (brigadir)" if data["kind"] == "brigadier" else ""),
           f"Muddat: {fmt_dt(deadline)}",
           f"Jarima (kechiksa): {logic.penalty_label(task.penalty_ball, task.penalty_sum)}"]
        + ([] if delivered else [f"⚠️ {escape(name)} botni ochmagan — /start bosganda yetib boradi."])),
        (task.source_chat_id, task.source_message_ids) if data["media"] else None)
    await callback.message.answer(f"✅ Vazifa #{task_id} yuborildi — {escape(name)}. Muddat: {fmt_dt(deadline)}.",
                                  parse_mode="HTML", reply_markup=controls_kb(task))
    notify_group(callback.bot, task.department_id,
                 f"🆕 #{task_id} {escape(task.title)} → {escape(name)} · muddat {fmt_dt(deadline)}")


async def _submit_all(callback: CallbackQuery, data: dict, deadline: datetime) -> None:
    """"📢 Barchaga" (rahbar/admin): har faol xodimga ALOHIDA oddiy vazifa (qabul/rad, isbot, jarima) —
    bitta tranzaksiyada; creator'ga bitta yig'ma xabar, umumiy guruhga bitta e'lon (shovqin bo'lmasin)."""
    async with async_session() as session:
        creator = await service.employee_by_tg(session, callback.from_user.id)
        if creator is None or creator.role not in logic.MANAGER_ROLES:
            await callback.message.answer("Vazifa yaratilmadi: ruxsat yo'q.")
            return
        made = []
        for e in await service.everyone(session, creator.id):
            task, row = await service.create_task(
                session, creator, e.department_id, data["title"], data.get("text") or None, deadline,
                data["chat_id"], data["message_ids"], data["media"], e.id, "direct",
                penalty_ball=data["penalty_ball"], penalty_sum=data["penalty_sum"])
            made.append((task.id, row.id, e.full_name))
        await session.commit()
    if not made:
        await callback.message.answer("Faol xodim yo'q — vazifa yaratilmadi.")
        return
    logger.info("vazifa barchaga: #%s–#%s (%s ta) — %s", made[0][0], made[-1][0], len(made), creator.id)
    failed = [name for task_id, row_id, name in made
              if not await jobs.deliver(callback.bot, row_id, notify_creator_on_fail=False)]
    span = f"#{made[0][0]}–#{made[-1][0]}" if len(made) > 1 else f"#{made[0][0]}"
    text = (f"✅ 📢 Barchaga yuborildi: {len(made)} ta vazifa ({span}). Muddat: {fmt_dt(deadline)}.\n"
            "Har biri alohida: tekshiruvga kelganini shu yerda qabul qilasiz; ro'yxat — /vazifalar yoki Mini App.")
    if failed:
        text += (f"\n\n⚠️ Yetib bormadi ({len(failed)}) — botni ochmagan yoki bloklagan, /start bosganda boradi:\n"
                 + escape(", ".join(failed)))
    for part in logic.split_text(text):
        await callback.message.answer(part, parse_mode="HTML")
    notify_group(callback.bot, None, f"📢 {span} {escape(data['title'])} → barchaga ({len(made)} kishi) · "
                                     f"muddat {fmt_dt(deadline)}")


# --- Qabul va rad etish (TZ §6.5) -----------------------------------------------------------------

@private.callback_query(F.data.startswith("vz:acc:"))
async def on_accept(callback: CallbackQuery) -> None:
    task_id = _tid(callback)
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await service.lock_task(session, task_id)
        row = await service.active_row(session, task_id, emp.id) if emp and task else None
        if row is None:
            await callback.answer(NO_RIGHT, show_alert=True)
            return
        if row.accepted_at is not None:
            await callback.answer("Siz allaqachon qabul qilgansiz.")
        elif not service.accept(session, task, row):
            await callback.answer(logic.already_text(task.status), show_alert=True)
            await _drop_markup(callback)
            return
        else:
            await callback.answer("✅ Qabul qilindi")
            jobs.notify_topic(callback.bot, task.creator_id, f"✅ {jobs.tname(task)} qabul qildi — "
                                                             f"{escape(emp.full_name)}")
        await session.commit()
        kind = row.kind
    await edit_markup(callback.bot, callback.message.chat.id, callback.message.message_id,
                      assignee_kb(task_id, kind, True, False))


@private.callback_query(F.data.startswith("vz:ref:"))
async def on_refuse(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = _tid(callback)
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await session.get(VazifaTask, task_id)
        row = await service.active_row(session, task_id, emp.id) if emp and task else None
        s = await service.get_settings(session)
    if row is None:
        await callback.answer(NO_RIGHT, show_alert=True)
        return
    if task.status not in RUNNING_STATUSES:
        await callback.answer(logic.already_text(task.status), show_alert=True)
        return
    if not logic.can_refuse(row.delivered_at, row.accepted_at, s.refuse_window_min, service.utcnow()):
        await callback.answer(f"Rad etish vaqti o'tgan ({jobs._window(logic.accept_total_min(s.refuse_window_min))})."
                              if s.refuse_window_min else "Rad etish o'chirilgan — vazifani qabul qilib, bajaring.",
                              show_alert=True)
        return
    await state.clear()
    await state.set_state(Reason.refuse)
    await state.update_data(task_id=task_id, row_id=row.id)
    await callback.answer()
    await callback.message.answer(f"#{task_id} — sababini yozing (nega rad etasiz?). Bekor qilish: /bekor")


def _reason(message: Message) -> str | None:
    text = " ".join((message.text or message.caption or "").split())
    return text if REASON_MIN <= len(text) <= REASON_MAX else None


@private.message(Reason.refuse)
async def on_refuse_reason(message: Message, state: FSMContext) -> None:
    reason = _reason(message)
    if reason is None or not message.text:
        await message.answer(f"Sababini matn bilan yozing ({REASON_MIN}–{REASON_MAX} belgi). Bekor qilish: /bekor")
        return
    data = await state.get_data()
    await state.clear()
    now = service.utcnow()
    async with async_session() as session:
        task = await service.lock_task(session, data["task_id"])
        row = await session.get(VazifaAssignee, data["row_id"])
        await session.refresh(row)
        result = await service.refuse(session, task, row, reason, now)
        if result is None:
            await message.answer("Rad etib bo'lmaydi: vazifa allaqachon qabul qilingan yoki sizdan olingan.")
            return
        await service.sync_penalties(session, task, now)
        await session.commit()
        emp = await session.get(Employee, row.employee_id)
        by = await session.get(Employee, row.assigned_by)
    await edit_markup(message.bot, message.chat.id, row.card_message_id, None)
    await message.answer(f"❌ Rad etildi. #{task.id} {escape(by.full_name if by else '')} ga qaytdi.", parse_mode="HTML")
    logger.info("vazifa #%s: %s rad etdi", task.id, emp.id)
    jobs.notify_topic(message.bot, task.creator_id, f"❌ {jobs.tname(task)} rad etdi — {escape(emp.full_name)}\n"
                                                    f"Sabab: {escape(reason)}")
    if by and by.telegram_id:
        await send(message.bot, by.telegram_id,
                   f"❌ {escape(emp.full_name)} vazifa #{task.id} ni rad etdi.\n<b>{escape(task.title)}</b>\n"
                   f"Sabab: {escape(reason)}", reply_markup=refused_kb(task.id, row.kind == "delegated"))


# --- Brigadir (TZ §6.6) -----------------------------------------------------------------------------

async def _may_delegate(session, task: VazifaTask, emp: Employee) -> bool:
    """Faol ijrochi bo'lgan brigadir yoki o'zi topshirgan qatori rad etilgan brigadir."""
    if task.status not in (SENT, ACCEPTED, REFUSED):
        return False
    row = await service.active_row(session, task.id, emp.id)
    return (row is not None and row.kind == "brigadier") or await service.refused_by_brigadier(session, task.id, emp.id)


def _workers_kb(workers: list[Employee], selected: set[int]) -> InlineKeyboardMarkup:
    rows = _pairs([_b(("☑️ " if w.id in selected else "☐ ") + w.full_name, f"vz:dw:{w.id}") for w in workers])
    return _kb(rows + [[_b("✅ Tayyor", "vz:dok"), _b("✖️ Bekor", "vz:x")]])


@private.callback_query(F.data.startswith("vz:dlg:"))
async def on_delegate(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = _tid(callback)
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await session.get(VazifaTask, task_id)
        if emp is None or task is None or not await _may_delegate(session, task, emp):
            await callback.answer(NO_RIGHT if task is None or task.status in (SENT, ACCEPTED, REFUSED)
                                  else logic.already_text(task.status), show_alert=True)
            return
        workers = await service.brigade_workers(session, emp.id)
    if not workers:
        await callback.answer("Brigadangizda faol ishchi yo'q.", show_alert=True)
        return
    await state.clear()
    await state.set_state(Delegate.pick)
    await state.update_data(task_id=task_id, sel=[])
    await callback.answer()
    await callback.message.answer(f"#{task_id} — kimga berasiz? (bir nechtasini tanlash mumkin)",
                                  reply_markup=_workers_kb(workers, set()))


@private.callback_query(Delegate.pick, F.data.startswith("vz:dw:"))
async def on_delegate_toggle(callback: CallbackQuery, state: FSMContext) -> None:
    wid = _tid(callback)
    sel = set((await state.get_data()).get("sel", []))
    sel ^= {wid}
    await state.update_data(sel=sorted(sel))
    async with async_session() as session:
        workers = await service.brigade_workers(session, (await service.employee_by_tg(session, callback.from_user.id)).id)
    await callback.answer()
    await edit_markup(callback.bot, callback.message.chat.id, callback.message.message_id, _workers_kb(workers, sel))


@private.callback_query(F.data.startswith("vz:dw:") | (F.data == "vz:dok"))
async def on_delegate_done(callback: CallbackQuery, state: FSMContext) -> None:
    """"Tayyor" (vz:dw: bu yerga faqat holat eskirgan bo'lsa keladi — yuqoridagi toggle ushlaydi)."""
    if await state.get_state() != Delegate.pick.state or callback.data != "vz:dok":
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    data = await state.get_data()
    if not data.get("sel"):
        await callback.answer("Kamida bitta ishchini tanlang.", show_alert=True)
        return
    await state.clear()
    await callback.answer()
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await service.lock_task(session, data["task_id"])
        if emp is None or task is None or not await _may_delegate(session, task, emp):
            await _edit(callback, logic.already_text(task.status) if task else NO_RIGHT)
            return
        allowed = {w.id for w in await service.brigade_workers(session, emp.id)}
        result = await service.delegate(session, task, emp.id, [w for w in data["sel"] if w in allowed], now)
        if not result or not result[0]:
            await _edit(callback, "Tanlanganlar allaqachon ijrochi — o'zgarish yo'q.")
            return
        rows, own = result
        await service.sync_penalties(session, task, now)
        await session.commit()
        got = await service.names(session, [r.employee_id for r in rows])
    if own is not None:
        await edit_markup(callback.bot, callback.message.chat.id, own.card_message_id, None)
    await _edit(callback, f"✅ #{task.id} {escape(_names([got[r.employee_id] for r in rows]))}ga berildi.")
    jobs.notify_topic(callback.bot, task.creator_id, f"👥 {jobs.tname(task)} {escape(emp.full_name)} → "
                                                     f"{escape(_names([got[r.employee_id] for r in rows]))}")
    for r in rows:
        await jobs.deliver(callback.bot, r.id)


@private.callback_query(F.data.startswith("vz:self:"))
async def on_self_take(callback: CallbackQuery) -> None:
    task_id = _tid(callback)
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await service.lock_task(session, task_id)
        if emp is None or task is None or not await service.refused_by_brigadier(session, task_id, emp.id):
            await callback.answer(NO_RIGHT, show_alert=True)
            return
        row = await service.self_take(session, task, emp.id, now)
        if row is None:
            await callback.answer("Siz allaqachon ijrochisiz." if task.status in OPEN_STATUSES
                                  else logic.already_text(task.status), show_alert=True)
            await _drop_markup(callback)
            return
        await service.sync_penalties(session, task, now)
        await jobs.resend_card(callback.bot, session, task, row, emp, "🙋 Vazifa yana sizda.")
        jobs.notify_topic(callback.bot, task.creator_id, f"🙋 {jobs.tname(task)} {escape(emp.full_name)} o'zi bajaradi")
        await session.commit()
    await callback.answer("✅")
    await _drop_markup(callback)


# --- Bajarildi -> tekshiruv (TZ §6.7) -------------------------------------------------------------

@private.callback_query(F.data.startswith("vz:done:"))
async def on_done(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = _tid(callback)
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await session.get(VazifaTask, task_id)
        row = await service.active_row(session, task_id, emp.id) if emp and task else None
    if row is None:
        await callback.answer(NO_RIGHT, show_alert=True)
        return
    if task.status not in RUNNING_STATUSES:
        await callback.answer(logic.already_text(task.status), show_alert=True)
        return
    await state.clear()
    await state.set_state(Proof.waiting)
    await state.update_data(task_id=task_id)
    await callback.answer()
    await callback.message.answer(f"#{task_id} — tuzatilgan ishning rasmini yoki videosini yuboring. "
                                  "Bekor qilish: /bekor")


@private.message(Proof.waiting)
async def on_proof(message: Message, state: FSMContext) -> None:
    if not (message.photo or message.video):
        await message.answer("Rasm yoki video kerak. Bekor qilish: /bekor")
        return
    msgs = await collect(message)
    if msgs is None:
        return
    media = [m for m in (media_of(x) for x in msgs) if m and m["file_type"] in ("photo", "video")]
    data = await state.get_data()
    if not data.get("task_id"):
        return  # boshqa albom qismi holatni allaqachon tozalagan
    await state.clear()
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        task = await service.lock_task(session, data["task_id"])
        row = await service.active_row(session, task.id, emp.id) if emp else None
        if row is None or not service.submit_review(session, task, row, media, message.chat.id, now):
            await message.answer(logic.already_text(task.status) if row else "Siz bu vazifaning ijrochisi emassiz.")
            return
        await service.sync_penalties(session, task, now)  # yakuniy hisob — ball shu paytda to'xtadi
        await session.commit()
        creator = await session.get(Employee, task.creator_id)
        hours = (await service.late_by_employee(session, task, now)).get(emp.id, 0)
        score = await service.employee_task_score(session, task.id, emp.id)
        amount = (await service.penalty_amounts(session, [task.id])).get((task.id, emp.id), 0)
    await edit_markup(message.bot, message.chat.id, row.card_message_id, None)
    await message.answer(f"✅ Yuborildi. {escape(creator.full_name)} tekshiradi.", parse_mode="HTML")
    got = logic.penalty_text(score, amount)
    late = f"{hours} soat kechikdi" + (f" · {got}" if got else "") if hours else "o'z vaqtida"
    jobs.notify_topic(message.bot, task.creator_id, f"📷 {jobs.tname(task)} bajarildi — {escape(emp.full_name)} · {late}",
                      (message.chat.id, [m["message_id"] for m in media]))
    if creator and creator.telegram_id:
        await jobs.copy_or_resend(message.bot, creator.telegram_id, message.chat.id, [m["message_id"] for m in media],
                                  [])
        await send(message.bot, creator.telegram_id,
                   f"📷 #{task.id} bajarildi deb yuborildi — {escape(emp.full_name)}\n<b>{escape(task.title)}</b>\n"
                   f"Muddat: {fmt_dt(task.deadline)} · {late}", reply_markup=review_kb(task.id))


async def _manage(callback: CallbackQuery, statuses) -> tuple[Employee, VazifaTask] | None:
    """Creator yoki admin + holat tekshiruvi (callback'ga javob shu yerda)."""
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await session.get(VazifaTask, _tid(callback))
    if emp is None or task is None or not service.can_manage(emp, task):
        await callback.answer(NO_RIGHT, show_alert=True)
        return None
    if task.status not in statuses:
        await callback.answer(logic.already_text(task.status), show_alert=True)
        await _drop_markup(callback)
        return None
    return emp, task


@private.callback_query(F.data.startswith("vz:ap:"))
async def on_approve(callback: CallbackQuery) -> None:
    got = await _manage(callback, (REVIEW,))
    if got is None:
        return
    emp, _ = got
    now = service.utcnow()
    async with async_session() as session:
        task = await service.lock_task(session, _tid(callback))
        if not service.approve(session, task, emp.id, now):
            await callback.answer(logic.already_text(task.status), show_alert=True)
            await _drop_markup(callback)
            return
        await service.sync_penalties(session, task, now)
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
        hours = await service.late_by_employee(session, task, now)
        scores = await service.penalty_sums(session, [task.id])
        amounts = await service.penalty_amounts(session, [task.id])
        silent = await service.is_silent(session, task.department_id)
    await callback.answer("✅ Yopildi")
    await _drop_markup(callback)
    await callback.message.answer(f"✅ #{task.id} qabul qilindi va yopildi.")
    for a, e in people:
        got = logic.penalty_text(scores.get((task.id, e.id), 0.0), amounts.get((task.id, e.id), 0))
        if e.telegram_id:
            await send(callback.bot, e.telegram_id, f"✅ #{task.id} qabul qilindi."
                       + (f" Jarima: {got}." if got and not silent else ""))
    late = max((hours.get(e.id, 0) for a, e in people), default=0)
    who = ", ".join(e.full_name for a, e in people) or "—"
    when = f"{late} soat kech" if late else "o'z vaqtida"
    notify_group(callback.bot, task.department_id, f"✅ #{task.id} yopildi — {escape(who)} ({when})")
    total = logic.penalty_text(sum(scores.get((task.id, e.id), 0.0) for a, e in people),
                               sum(amounts.get((task.id, e.id), 0) for a, e in people))
    jobs.notify_topic(callback.bot, task.creator_id, f"✅ {jobs.tname(task)} yopildi — {escape(who)} ({when})"
                      + (f" · jarima: {total}" if total else ""))


@private.callback_query(F.data.startswith("vz:back:"))
async def on_send_back(callback: CallbackQuery, state: FSMContext) -> None:
    got = await _manage(callback, (REVIEW,))
    if got is None:
        return
    await state.clear()
    await state.set_state(Reason.send_back)
    await state.update_data(task_id=got[1].id, media=[], card=callback.message.message_id)
    await callback.answer()
    await callback.message.answer(f"#{got[1].id} — nima uchun qaytaryapsiz? Sababini yozing (rasm ham bo'ladi — "
                                  "izohiga yozing). Bekor qilish: /bekor")


@private.message(Reason.send_back)
async def on_send_back_reason(message: Message, state: FSMContext) -> None:
    media: list[dict] = []
    if message.photo or message.video:
        msgs = await collect(message)
        if msgs is None:
            return
        media = [m for m in (media_of(x) for x in msgs) if m and m["file_type"] in ("photo", "video")]
        text = text_of(msgs)
    elif message.text:
        text = message.text
    else:
        await message.answer("Sababini matn bilan yozing (rasm ham bo'ladi). Bekor qilish: /bekor")
        return
    data = await state.get_data()
    if not data.get("task_id"):
        return
    media = data.get("media", []) + media
    reason = " ".join(text.split())
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        await state.update_data(media=media)
        await message.answer(("Rasm saqlandi. " if media and not reason else "")
                             + f"Endi sababini yozing ({REASON_MIN}–{REASON_MAX} belgi):")
        return
    await state.clear()
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        task = await service.lock_task(session, data["task_id"])
        if emp is None or not service.can_manage(emp, task):
            await message.answer(NO_RIGHT)
            return
        if not service.send_back(session, task, emp.id, reason, media, message.chat.id, now):
            await message.answer(logic.already_text(task.status))
            return
        await service.sync_penalties(session, task, now)
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
        for a, e in people:
            if not e.telegram_id:
                continue
            await send(message.bot, e.telegram_id,
                       f"↩️ #{task.id} qaytarildi.\nSabab: {escape(reason)}\n"
                       f"Muddat: {fmt_dt(task.deadline)} ({fmt_left(task.deadline, now)})")
            if media:
                await jobs.copy_or_resend(message.bot, e.telegram_id, message.chat.id,
                                          [m["message_id"] for m in media], [])
            await edit_markup(message.bot, e.telegram_id, a.card_message_id, None)
            await jobs.resend_card(message.bot, session, task, a, e, "")
        await session.commit()
    await edit_markup(message.bot, message.chat.id, data.get("card"), None)
    await message.answer(f"↩️ #{task.id} qaytarildi.", reply_markup=controls_kb(task))
    jobs.notify_topic(message.bot, task.creator_id, f"↩️ {jobs.tname(task)} qaytarildi. Sabab: {escape(reason)}",
                      (message.chat.id, [m["message_id"] for m in media]) if media else None)


# --- Boshqaruv kartasi: muddat, boshqaga, bekor (TZ §6.7) ----------------------------------------------

@private.callback_query(F.data.startswith("vz:cn:"))
async def on_cancel_task(callback: CallbackQuery, state: FSMContext) -> None:
    got = await _manage(callback, OPEN_STATUSES)
    if got is None:
        return
    await state.clear()
    await state.set_state(Reason.cancel)
    await state.update_data(task_id=got[1].id, card=callback.message.message_id)
    await callback.answer()
    await callback.message.answer(f"#{got[1].id} — bekor qilish sababini yozing. Qaytish: /bekor")


@private.message(Reason.cancel)
async def on_cancel_reason(message: Message, state: FSMContext) -> None:
    reason = _reason(message)
    if reason is None or not message.text:
        await message.answer(f"Sababini matn bilan yozing ({REASON_MIN}–{REASON_MAX} belgi). Qaytish: /bekor")
        return
    data = await state.get_data()
    await state.clear()
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        task = await service.lock_task(session, data["task_id"])
        if emp is None or not service.can_manage(emp, task):
            await message.answer(NO_RIGHT)
            return
        await service.sync_penalties(session, task, now)  # bekor qilish paytigacha (yozilgan ball qoladi, S9)
        if not service.cancel_task(session, task, emp.id, reason, now):
            await message.answer(logic.already_text(task.status))
            return
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
        scores = await service.penalty_sums(session, [task.id])
        amounts = await service.penalty_amounts(session, [task.id])
        silent = await service.is_silent(session, task.department_id)
    await edit_markup(message.bot, message.chat.id, data.get("card"), None)
    await message.answer(f"✖️ #{task.id} bekor qilindi.")
    for a, e in people:
        await edit_markup(message.bot, e.telegram_id, a.card_message_id, None)
        got = logic.penalty_text(scores.get((task.id, e.id), 0.0), amounts.get((task.id, e.id), 0))
        if e.telegram_id:
            await send(message.bot, e.telegram_id, f"✖️ #{task.id} bekor qilindi. Sabab: {escape(reason)}"
                       + (f"\nJarima: {got}." if got and not silent else ""))
    notify_group(message.bot, task.department_id, f"✖️ #{task.id} bekor qilindi — {escape(task.title)}")
    jobs.notify_topic(message.bot, task.creator_id, f"✖️ {jobs.tname(task)} bekor qilindi. Sabab: {escape(reason)}")


@private.callback_query(F.data.startswith("vz:re:"))
async def on_reassign(callback: CallbackQuery, state: FSMContext) -> None:
    got = await _manage(callback, (SENT, ACCEPTED, REFUSED))
    if got is None:
        return
    await state.clear()
    await state.update_data(mode="re", task_id=got[1].id)
    await callback.answer()
    await _ask_department(callback.message, state)


async def _do_reassign(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    now = service.utcnow()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        task = await service.lock_task(session, data["task_id"])
        target = await session.get(Employee, data["assignee_id"])
        if emp is None or task is None or not service.can_manage(emp, task) or target is None or not target.is_active:
            await _edit(callback, NO_RIGHT)
            return
        if any(r.employee_id == target.id for r in await service.active_assignees(session, task.id)):
            await _edit(callback, f"{escape(target.full_name)} allaqachon #{task.id} ijrochisi.")
            return
        row, removed = await service.reassign(session, task, emp.id, target.id, data["kind"], now)
        if row is None:
            await _edit(callback, logic.already_text(task.status))
            return
        await service.sync_penalties(session, task, now)
        await session.commit()
        old = [(r, await session.get(Employee, r.employee_id)) for r in removed]
    for r, e in old:
        await edit_markup(callback.bot, e.telegram_id, r.card_message_id, None)
        if e.telegram_id and r.delivered_at:
            await send(callback.bot, e.telegram_id, f"#{task.id} boshqa xodimga berildi — endi sizda emas.")
    await jobs.deliver(callback.bot, row.id)
    await _edit(callback, f"✅ #{task.id} endi — {escape(target.full_name)}. Muddat: {fmt_dt(task.deadline)}.",
                controls_kb(task))
    logger.info("vazifa #%s boshqaga berildi: -> %s (%s)", task.id, target.id, emp.id)
    jobs.notify_topic(callback.bot, task.creator_id, f"🔁 {jobs.tname(task)} endi — {escape(target.full_name)}")


@private.callback_query(F.data.startswith("vz:chd:"))
async def on_change_deadline(callback: CallbackQuery, state: FSMContext) -> None:
    got = await _manage(callback, OPEN_STATUSES)
    if got is None:
        return
    await state.clear()
    await state.update_data(mode="chd", task_id=got[1].id, old_deadline=fmt_dt(got[1].deadline))
    await callback.answer()
    await _ask_deadline(callback.message, state)


async def _do_change_deadline(target, state: FSMContext, deadline: datetime) -> None:
    data = await state.get_data()
    await state.clear()
    now = service.utcnow()
    user = target.from_user
    reply = target.message if isinstance(target, CallbackQuery) else target
    async with async_session() as session:
        emp = await service.employee_by_tg(session, user.id)
        task = await service.lock_task(session, data["task_id"])
        if emp is None or task is None or not service.can_manage(emp, task):
            await reply.answer(NO_RIGHT)
            return
        if service.change_deadline(session, task, emp.id, deadline, now) is None:
            await reply.answer(logic.already_text(task.status))
            return
        await service.sync_penalties(session, task, now)  # uzaytirilsa — joriy oy bali kamayadi (S8)
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
    for a, e in people:
        if e.telegram_id and a.delivered_at:
            await send(reply.bot, e.telegram_id, f"⏱ #{task.id} muddati o'zgardi: {fmt_dt(deadline)}")
    text = f"⏱ #{task.id} yangi muddat: {fmt_dt(deadline)} ({fmt_left(deadline, now)})."
    jobs.notify_topic(reply.bot, task.creator_id, f"⏱ {jobs.tname(task)} muddati o'zgardi: {fmt_dt(deadline)}")
    if isinstance(target, CallbackQuery):
        await _edit(target, text, controls_kb(task))
    else:
        await reply.answer(text, reply_markup=controls_kb(task))


# --- Montajchi da'vosi (3-modul, 2026-12-02) ----------------------------------------------------------
# Montajchi (Ustanovka bo'limi) foto/video yuboradi -> "Da'vo" -> zakaz raqami -> turi -> ko'rib chiquvchiga
# (observer — Bahrom). U "Aybdorga vazifa" bosadi -> oddiy yaratish qadamlari (bo'lim, ijrochi, muddat,
# jarima) da'vo fotosi va matni bilan; yoki "Asossiz" -> sabab montajchiga boradi.

def _claim_kb(claim_id: int) -> InlineKeyboardMarkup:
    return _kb([[_b("🧑‍🔧 Aybdorga vazifa", f"vz:cv:{claim_id}")], [_b("✖️ Asossiz", f"vz:cr:{claim_id}")]])


def claim_card(claim: VazifaClaim, who: str, packing: str | None) -> str:
    lines = [f"⚠️ <b>Da'vo #{claim.id}</b> · zakaz {claim.order_number}",
             f"Turi: {logic.CLAIM_KIND_LABEL[claim.kind]}", f"Montajchi: {escape(who)}",
             logic.claim_delivery_text(claim.delivered_at, claim.late, claim.created_at),
             packing or "📦 Upakovka ma'lumoti yo'q"]
    if claim.text:
        lines += ["", escape(claim.text[:1500])]
    return "\n".join(lines + ["", "Aybdorni tanlang — vazifa unga boradi."])


async def _ask_claim_kind(target, state: FSMContext) -> None:
    await state.set_state(Claim.kind)
    order = (await state.get_data())["order"]
    rows = [[_b(label, f"vz:ck:{key}")] for key, label in logic.CLAIM_KINDS] + [[_b("✖️ Bekor", "vz:x")]]
    if isinstance(target, CallbackQuery):
        await _edit(target, f"Zakaz {order} — kamchilik turi?", _kb(rows))
    else:
        await target.answer(f"Zakaz {order} — kamchilik turi?", reply_markup=_kb(rows))


@private.callback_query(F.data == "vz:cl")
async def on_claim(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != NewTask.ask.state:
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    emp = await _me(callback.from_user.id)
    async with async_session() as session:
        if emp is None or not await service.is_installer(session, emp):
            await callback.answer(NO_RIGHT, show_alert=True)
            return
    await callback.answer()
    order = logic.order_number((await state.get_data()).get("text"))
    await state.update_data(order=order)
    if order is None:
        await state.set_state(Claim.order)
        await _edit(callback, "Zakaz raqamini yozing (masalan: 2239)", _kb([[_b("✖️ Bekor", "vz:x")]]))
        return
    await _ask_claim_kind(callback, state)


@private.message(Claim.order, F.text)
async def on_claim_order(message: Message, state: FSMContext) -> None:
    order = logic.order_number(message.text)
    if order is None:
        await message.answer("Zakaz raqami 3–6 xonali son bo'lsin, masalan: 2239. Bekor qilish: /bekor")
        return
    await state.update_data(order=order)
    await _ask_claim_kind(message, state)


@private.callback_query(F.data.startswith("vz:ck:"))
async def on_claim_kind(callback: CallbackQuery, state: FSMContext) -> None:
    key = callback.data.split(":", 2)[2]
    if await state.get_state() != Claim.kind.state or key not in logic.CLAIM_KIND_LABEL:
        await callback.answer(STALE)
        await _drop_markup(callback)
        return
    data = await state.get_data()
    await state.clear()
    await callback.answer()
    await _edit(callback, "⏳ Yuborilmoqda…")
    now = service.utcnow()
    delivered = await trello.delivered_at(data["order"], now)  # tranzaksiyadan tashqarida (tarmoq)
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        if emp is None or not await service.is_installer(session, emp):
            await _edit(callback, "Da'vo yuborilmadi: ruxsat yo'q.")
            return
        claim = VazifaClaim(employee_id=emp.id, order_number=data["order"], kind=key, text=data.get("text") or None,
                            source_chat_id=data["chat_id"], source_message_ids=data["message_ids"],
                            media=data["media"], delivered_at=delivered, late=logic.claim_late(delivered, now),
                            created_at=now)
        session.add(claim)
        await session.commit()
        reviewers = [r for r in await service.claim_reviewers(session) if r.id != emp.id]
    logger.info("da'vo #%s: %s, zakaz %s, kech=%s", claim.id, emp.id, claim.order_number, claim.late)
    card = claim_card(claim, emp.full_name, await service.packing_summary(claim.order_number))
    media = [SimpleNamespace(id=0, **m) for m in claim.media]
    got = []
    for r in reviewers:
        if await jobs.copy_or_resend(callback.bot, r.telegram_id, claim.source_chat_id, claim.source_message_ids,
                                     media) == "blocked":
            continue
        if await send(callback.bot, r.telegram_id, card, reply_markup=_claim_kb(claim.id)):
            got.append(r.full_name)
    text = (f"✅ Da'vo #{claim.id} (zakaz {claim.order_number}) yuborildi — {escape(_names(got))}. "
            "Aybdor aniqlangach sizga xabar keladi." if got else
            f"⚠️ Da'vo #{claim.id} saqlandi, lekin ko'rib chiquvchi botni ochmagan — Bahrom akaga ayting.")
    if claim.late:
        text += (f"\n⏰ Dostavkadan {logic.CLAIM_LATE_HOURS} soatdan ko'p o'tgan — kodeks bo'yicha kech da'vo, "
                 "javobgarlik sizda bo'lishi mumkin.")
    await _edit(callback, text)


async def _claim_for_review(callback: CallbackQuery) -> tuple[Employee, VazifaClaim] | None:
    async with async_session() as session:
        emp = await service.employee_by_tg(session, callback.from_user.id)
        claim = await session.get(VazifaClaim, _tid(callback))
    if emp is None or emp.role not in service.CLAIM_REVIEWER_ROLES or claim is None:
        await callback.answer(NO_RIGHT, show_alert=True)
        return None
    if claim.status != "new":
        await callback.answer("Bu da'vo allaqachon ko'rib chiqilgan.", show_alert=True)
        return None
    return emp, claim


@private.callback_query(F.data.startswith("vz:rt:"))
async def on_rating(callback: CallbackQuery) -> None:
    """Brigadir bahosi: faqat savol yuborilgan brigadirning o'zi, faqat bir marta (UPDATE ... answer IS NULL)."""
    _, _, answer, rid = callback.data.split(":")
    if answer not in logic.RATING_ANSWERS:
        await callback.answer(STALE)
        return
    emp = await _me(callback.from_user.id)
    async with async_session() as session:
        row = (await session.execute(update(VazifaRating).where(
            VazifaRating.id == int(rid), VazifaRating.brigadier_id == (emp.id if emp else -1),
            VazifaRating.answer.is_(None)).values(answer=answer, answered_at=service.utcnow()).returning(
            VazifaRating.order_number))).first()
        await session.commit()
        rating = await session.get(VazifaRating, int(rid)) if row is None else None
    if row is None:
        await callback.answer("Bu zakazga baho allaqachon qo'yilgan." if rating and emp and rating.brigadier_id == emp.id
                              else NO_RIGHT, show_alert=True)
        await _drop_markup(callback)
        return
    order = row[0]
    await callback.answer()
    logger.info("brigadir bahosi: %s zakaz %s — %s", emp.id, order, answer)
    text = f"{callback.message.html_text}\n\n<b>Javobingiz:</b> {logic.RATING_ANSWERS[answer]}"
    if answer == "defect":
        text += (f"\n\nKamchilikni <b>rasm yoki video</b> bilan shu chatga yuboring (izohga {escape(order)} deb "
                 "yozing), keyin «⚠️ Da'vo» tugmasini bosing — Bahrom akaga boradi.")
    await _edit(callback, text)


@private.callback_query(F.data.startswith("vz:cv:"))
async def on_claim_assign(callback: CallbackQuery, state: FSMContext) -> None:
    got = await _claim_for_review(callback)
    if got is None:
        return
    claim = got[1]
    async with async_session() as session:
        who = await session.get(Employee, claim.employee_id)
    await callback.answer()
    await state.clear()
    await state.update_data(
        mode="new", claim_id=claim.id, chat_id=claim.source_chat_id, message_ids=list(claim.source_message_ids),
        media=list(claim.media), title=f"Da'vo #{claim.id}: zakaz {claim.order_number} — "
                                       f"{logic.CLAIM_KIND_LABEL[claim.kind]}",
        text="\n".join(x for x in (f"Montajchi: {who.full_name}" if who else "", claim.text or "") if x))
    await _ask_department(callback, state, fresh=True)


@private.callback_query(F.data.startswith("vz:cr:"))
async def on_claim_reject(callback: CallbackQuery, state: FSMContext) -> None:
    got = await _claim_for_review(callback)
    if got is None:
        return
    await callback.answer()
    await state.clear()
    await state.set_state(Claim.reject)
    await state.update_data(claim_id=got[1].id)
    await callback.message.answer(f"Da'vo #{got[1].id} — nega asossiz? Sababini yozing (montajchiga boradi).",
                                  reply_markup=_kb([[_b("✖️ Bekor", "vz:x")]]))


@private.message(Claim.reject)
async def on_claim_reject_reason(message: Message, state: FSMContext) -> None:
    reason = _reason(message)
    if reason is None or not message.text:
        await message.answer(f"Sababini matn bilan yozing ({REASON_MIN}–{REASON_MAX} belgi). Bekor qilish: /bekor")
        return
    claim_id = (await state.get_data())["claim_id"]
    await state.clear()
    async with async_session() as session:
        emp = await service.employee_by_tg(session, message.from_user.id)
        claim = await service.lock_claim(session, claim_id)
        if emp is None or emp.role not in service.CLAIM_REVIEWER_ROLES or claim is None:
            await message.answer(NO_RIGHT)
            return
        if claim.status != "new":
            await message.answer(f"Da'vo #{claim_id} allaqachon ko'rib chiqilgan.")
            return
        claim.status, claim.reviewer_id, claim.reason, claim.closed_at = "rejected", emp.id, reason, service.utcnow()
        claimant = await session.get(Employee, claim.employee_id)
        await session.commit()
    await message.answer(f"✖️ Da'vo #{claim_id} asossiz deb yopildi.")
    if claimant and claimant.telegram_id:
        await send(message.bot, claimant.telegram_id,
                   f"✖️ Da'vo #{claim_id} (zakaz {claim.order_number}) asossiz deb topildi — "
                   f"{escape(emp.full_name)}.\nSabab: {escape(reason)}")


# --- Catch-all: vazifa yaratish taklifi (ENG OXIRIDA) -------------------------------------------------

@private.message()
async def other(message: Message, state: FSMContext) -> None:
    """ENG OXIRGI handler. Creator holatsiz (yoki yaratish qadamida) xabar yuborsa — yangi
    vazifa taklifi (TZ §6.2). Albom bitta vazifaga yig'iladi."""
    emp = await _me(message.from_user.id)
    if emp is None:
        await message.answer(NOT_REGISTERED)
        return
    if (message.text or "").startswith("/"):
        await message.answer("Bunday buyruq yo'q. /vazifalar, /ball, /bekor")
        return
    async with async_session() as session:
        creator = await service.is_creator(session, emp)
        installer = await service.is_installer(session, emp)
    if not creator and not installer:
        await message.answer("Vazifani faqat admin, rahbar, sotuvchilar va Ustanovka brigadiri beradi. "
                             "Sizning vazifalaringiz: /vazifalar")
        return
    msgs = await collect(message)
    if msgs is None:
        return
    text = text_of(msgs)
    media = [m for m in (media_of(x) for x in msgs) if m]
    if not text and not media:
        await message.answer("Vazifa uchun rasm, video, ovoz, hujjat yoki matn yuboring.")
        return
    await state.clear()
    await state.set_state(NewTask.ask)
    await state.update_data(mode="new", chat_id=message.chat.id, message_ids=[m.message_id for m in msgs],
                            media=media, text=text)
    if installer:  # montajchi: obyektdagi kamchilik — da'vo (3-modul)
        rows = ([[_b("📋 Vazifa", "vz:new:yes")]] if creator else []) + [[_b("⚠️ Da'vo (kamchilik)", "vz:cl")],
                                                                         [_b("✖️ Yo'q", "vz:new:no")]]
        await message.answer("Bu vazifami yoki obyektdagi kamchilik (da'vo)?" if creator
                             else "Obyektdagi kamchilik — da'vo sifatida yuboramizmi?", reply_markup=_kb(rows))
        return
    await message.answer("Bundan vazifa yaratamizmi?", reply_markup=_ask_kb())


router.include_routers(groups, private)
