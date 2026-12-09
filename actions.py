"""Vazifa amallari — chat (handlers.py) va web panel (webapp.py `/api/internal/*`) BIR yo'ldan o'tadi.

Har funksiya: bazadagi o'zgarish + ijrochilarga, guruhga, topic'ka xabar. Chatning o'ziga xos javobi
(creator'ga "✅ ...", kartadagi tugmalarni olib tashlash) chaqiruvchida qoladi. Rad — `ActionError(matn)`.

`panel=True` — web panel: huquqni panel o'zi tekshirgan (admin/rahbar yoki `vazifa.manage`), shu sabab
`service.can_manage` (creator yoki admin) bu yerda so'ralmaydi; harakat qilgan odam — panel loginiga
bog'langan xodim (`actor`), tarixda u ko'rinadi.
"""

import logging
from datetime import datetime

from aiogram import Bot

import jobs
import logic
import service
from db import Employee, VazifaTask, async_session
from jobs import edit_markup, notify_group, send
from logic import escape, fmt_dt, fmt_left

logger = logging.getLogger(__name__)

NO_RIGHT = "Ruxsat yo'q"
NOT_FOUND = "Vazifa topilmadi"


class ActionError(Exception):
    """Foydalanuvchiga ko'rsatiladigan rad sababi."""


async def _locked(session, task_id: int, actor: Employee, panel: bool) -> VazifaTask:
    task = await service.lock_task(session, task_id)
    if task is None:
        raise ActionError(NOT_FOUND)
    if not panel and not service.can_manage(actor, task):
        raise ActionError(NO_RIGHT)
    return task


# --- Yaratish (TZ §6.2) ---------------------------------------------------------------------------

async def create_one(bot: Bot, creator: Employee, dep_id: int | None, title: str, text: str | None,
                     deadline: datetime, chat_id: int | None, message_ids: list[int], media: list[dict],
                     assignee_id: int, kind: str, penalty_ball: float, penalty_sum: int,
                     claim_id: int | None = None, panel: bool = False) -> tuple[VazifaTask, str, bool]:
    """Bitta ijrochiga vazifa: bitta tranzaksiyada yaratiladi, keyin yetkaziladi (TZ §6.4).
    (vazifa, ijrochi ismi, yetib bordimi)."""
    claimant = None
    async with async_session() as session:
        target = await session.get(Employee, assignee_id)
        creator = await session.get(Employee, creator.id)
        if creator is None or not creator.is_active or target is None or not target.is_active or not (
                panel or await service.is_creator(session, creator)
                or (claim_id and creator.role in service.CLAIM_REVIEWER_ROLES)):
            raise ActionError("Vazifa yaratilmadi: ruxsat yo'q yoki xodim faol emas.")
        claim = await service.lock_claim(session, claim_id) if claim_id else None
        if claim_id and (claim is None or claim.status != "new"):
            raise ActionError(f"Da'vo #{claim_id} allaqachon ko'rib chiqilgan — vazifa yaratilmadi.")
        task, row = await service.create_task(
            session, creator, dep_id or target.department_id, title, text or None, deadline,
            chat_id, message_ids, media, target.id, kind, penalty_ball=penalty_ball, penalty_sum=penalty_sum)
        if claim is not None:
            claim.status, claim.reviewer_id, claim.task_id, claim.closed_at = "assigned", creator.id, task.id, task.created_at
            claimant = await session.get(Employee, claim.employee_id)
        await session.commit()
        task_id, row_id, name = task.id, row.id, target.full_name
    if claimant is not None and claimant.telegram_id:
        await send(bot, claimant.telegram_id, f"✅ Da'vo #{claim_id} ko'rib chiqildi: vazifa #{task_id} — {escape(name)}.")
    logger.info("vazifa #%s yaratildi: %s -> %s%s", task_id, creator.id, target.id, " (web panel)" if panel else "")
    delivered = await jobs.deliver(bot, row_id)
    async with async_session() as session:
        task = await session.get(VazifaTask, task_id)
        dep_name = await service.department_name(session, task.department_id)
    desc = (task.description or "").strip()
    jobs.notify_topic(bot, task.creator_id, "\n".join(
        [f"🆕 <b>Vazifa #{task_id}</b> · {escape(dep_name)}", f"<b>{escape(task.title)}</b>"]
        + ([escape(desc[:2000])] if desc and desc != task.title.strip() else [])
        + [f"Ijrochi: {escape(name)}" + (" (brigadir)" if kind == "brigadier" else ""),
           f"Muddat: {fmt_dt(deadline)}",
           f"Jarima (kechiksa): {logic.penalty_label(task.penalty_ball, task.penalty_sum)}"]
        + ([] if delivered else [f"⚠️ {escape(name)} botni ochmagan — /start bosganda yetib boradi."])),
        (task.source_chat_id, task.source_message_ids) if media else None)
    notify_group(bot, task.department_id, f"🆕 #{task_id} {escape(task.title)} → {escape(name)} · muddat {fmt_dt(deadline)}")
    return task, name, delivered


async def create_all(bot: Bot, creator: Employee, title: str, text: str | None, deadline: datetime,
                     chat_id: int | None, message_ids: list[int], media: list[dict], penalty_ball: float,
                     penalty_sum: int, panel: bool = False) -> tuple[list[tuple[int, int, str]], list[str]]:
    """"📢 Barchaga" (rahbar/admin): har faol xodimga ALOHIDA vazifa — bitta tranzaksiyada.
    (yaratilganlar [(task_id, row_id, ism)], yetib bormaganlar [ism])."""
    async with async_session() as session:
        creator = await session.get(Employee, creator.id)
        if creator is None or not creator.is_active or not (panel or creator.role in logic.MANAGER_ROLES):
            raise ActionError("Vazifa yaratilmadi: ruxsat yo'q.")
        made = []
        for e in await service.everyone(session, creator.id):
            task, row = await service.create_task(
                session, creator, e.department_id, title, text or None, deadline,
                chat_id, message_ids, media, e.id, "direct", penalty_ball=penalty_ball, penalty_sum=penalty_sum)
            made.append((task.id, row.id, e.full_name))
        await session.commit()
    if not made:
        return [], []
    logger.info("vazifa barchaga: #%s–#%s (%s ta) — %s", made[0][0], made[-1][0], len(made), creator.id)
    failed = [name for task_id, row_id, name in made
              if not await jobs.deliver(bot, row_id, notify_creator_on_fail=False)]
    span = f"#{made[0][0]}–#{made[-1][0]}" if len(made) > 1 else f"#{made[0][0]}"
    notify_group(bot, None, f"📢 {span} {escape(title)} → barchaga ({len(made)} kishi) · muddat {fmt_dt(deadline)}")
    return made, failed


# --- Tekshiruv: qabul / qaytarish (TZ §6.7) ------------------------------------------------------

async def approve(bot: Bot, actor: Employee, task_id: int, panel: bool = False) -> VazifaTask:
    now = service.utcnow()
    async with async_session() as session:
        task = await _locked(session, task_id, actor, panel)
        if not service.approve(session, task, actor.id, now):
            raise ActionError(logic.already_text(task.status))
        await service.sync_penalties(session, task, now)
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
        hours = await service.late_by_employee(session, task, now)
        scores = await service.penalty_sums(session, [task.id])
        amounts = await service.penalty_amounts(session, [task.id])
        silent = await service.is_silent(session, task.department_id)
    for a, e in people:
        got = logic.penalty_text(scores.get((task.id, e.id), 0.0), amounts.get((task.id, e.id), 0))
        if e.telegram_id:
            await send(bot, e.telegram_id, f"✅ #{task.id} qabul qilindi." + (f" Jarima: {got}." if got and not silent else ""))
    late = max((hours.get(e.id, 0) for a, e in people), default=0)
    who = ", ".join(e.full_name for a, e in people) or "—"
    when = f"{late} soat kech" if late else "o'z vaqtida"
    notify_group(bot, task.department_id, f"✅ #{task.id} yopildi — {escape(who)} ({when})")
    total = logic.penalty_text(sum(scores.get((task.id, e.id), 0.0) for a, e in people),
                               sum(amounts.get((task.id, e.id), 0) for a, e in people))
    jobs.notify_topic(bot, task.creator_id, f"✅ {jobs.tname(task)} yopildi — {escape(who)} ({when})"
                      + (f" · jarima: {total}" if total else ""))
    return task


async def send_back(bot: Bot, actor: Employee, task_id: int, reason: str, media: list[dict] | None = None,
                    chat_id: int | None = None, panel: bool = False) -> VazifaTask:
    """REVIEW -> ACCEPTED: ijrochiga sabab (+ rasm) va karta qayta boradi."""
    media = media or []
    now = service.utcnow()
    async with async_session() as session:
        task = await _locked(session, task_id, actor, panel)
        if not service.send_back(session, task, actor.id, reason, media, chat_id, now):
            raise ActionError(logic.already_text(task.status))
        await service.sync_penalties(session, task, now)
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
        for a, e in people:
            if not e.telegram_id:
                continue
            await send(bot, e.telegram_id, f"↩️ #{task.id} qaytarildi.\nSabab: {escape(reason)}\n"
                                           f"Muddat: {fmt_dt(task.deadline)} ({fmt_left(task.deadline, now)})")
            if media:
                await jobs.copy_or_resend(bot, e.telegram_id, chat_id, [m["message_id"] for m in media], [])
            await edit_markup(bot, e.telegram_id, a.card_message_id, None)
            await jobs.resend_card(bot, session, task, a, e, "")
        await session.commit()
    jobs.notify_topic(bot, task.creator_id, f"↩️ {jobs.tname(task)} qaytarildi. Sabab: {escape(reason)}",
                      (chat_id, [m["message_id"] for m in media]) if media else None)
    return task


# --- Boshqaruv: bekor, boshqaga, muddat (TZ §6.7) --------------------------------------------------

async def cancel(bot: Bot, actor: Employee, task_id: int, reason: str, panel: bool = False) -> VazifaTask:
    now = service.utcnow()
    async with async_session() as session:
        task = await _locked(session, task_id, actor, panel)
        await service.sync_penalties(session, task, now)  # bekor qilish paytigacha (yozilgan ball qoladi, S9)
        if not service.cancel_task(session, task, actor.id, reason, now):
            raise ActionError(logic.already_text(task.status))
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
        scores = await service.penalty_sums(session, [task.id])
        amounts = await service.penalty_amounts(session, [task.id])
        silent = await service.is_silent(session, task.department_id)
    for a, e in people:
        await edit_markup(bot, e.telegram_id, a.card_message_id, None)
        got = logic.penalty_text(scores.get((task.id, e.id), 0.0), amounts.get((task.id, e.id), 0))
        if e.telegram_id:
            await send(bot, e.telegram_id, f"✖️ #{task.id} bekor qilindi. Sabab: {escape(reason)}"
                       + (f"\nJarima: {got}." if got and not silent else ""))
    notify_group(bot, task.department_id, f"✖️ #{task.id} bekor qilindi — {escape(task.title)}")
    jobs.notify_topic(bot, task.creator_id, f"✖️ {jobs.tname(task)} bekor qilindi. Sabab: {escape(reason)}")
    return task


async def reassign(bot: Bot, actor: Employee, task_id: int, employee_id: int, kind: str,
                   panel: bool = False) -> tuple[VazifaTask, Employee]:
    now = service.utcnow()
    async with async_session() as session:
        task = await _locked(session, task_id, actor, panel)
        target = await session.get(Employee, employee_id)
        if target is None or not target.is_active:
            raise ActionError(NO_RIGHT)
        if any(r.employee_id == target.id for r in await service.active_assignees(session, task.id)):
            raise ActionError(f"{escape(target.full_name)} allaqachon #{task.id} ijrochisi.")
        row, removed = await service.reassign(session, task, actor.id, target.id, kind, now)
        if row is None:
            raise ActionError(logic.already_text(task.status))
        await service.sync_penalties(session, task, now)
        await session.commit()
        old = [(r, await session.get(Employee, r.employee_id)) for r in removed]
    for r, e in old:
        await edit_markup(bot, e.telegram_id, r.card_message_id, None)
        if e.telegram_id and r.delivered_at:
            await send(bot, e.telegram_id, f"#{task.id} boshqa xodimga berildi — endi sizda emas.")
    await jobs.deliver(bot, row.id)
    logger.info("vazifa #%s boshqaga berildi: -> %s (%s)", task.id, target.id, actor.id)
    jobs.notify_topic(bot, task.creator_id, f"🔁 {jobs.tname(task)} endi — {escape(target.full_name)}")
    return task, target


async def change_deadline(bot: Bot, actor: Employee, task_id: int, deadline: datetime,
                          panel: bool = False) -> VazifaTask:
    now = service.utcnow()
    async with async_session() as session:
        task = await _locked(session, task_id, actor, panel)
        if service.change_deadline(session, task, actor.id, deadline, now) is None:
            raise ActionError(logic.already_text(task.status))
        await service.sync_penalties(session, task, now)  # uzaytirilsa — joriy oy bali kamayadi (S8)
        await session.commit()
        people = (await service.active_map(session, [task.id])).get(task.id, [])
    for a, e in people:
        if e.telegram_id and a.delivered_at:
            await send(bot, e.telegram_id, f"⏱ #{task.id} muddati o'zgardi: {fmt_dt(deadline)}")
    jobs.notify_topic(bot, task.creator_id, f"⏱ {jobs.tname(task)} muddati o'zgardi: {fmt_dt(deadline)}")
    return task

