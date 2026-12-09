"""Xabar yuborish va fon ishlari (TZ.md §6.4, §8).

- `send` / `send_msg` — HTML xabar; bloklagan bo'lsa False/None.
- kartalar va tugmalar (ijrochi kartasi, boshqaruv kartasi) — handlers, tick va Mini App
  hammasi shu yerdan oladi (handlers shu modulni import qiladi, aksi emas).
- `deliver` — ijrochiga yetkazish (asl xabar nusxasi + karta).
- `tick` (har 5 daqiqa) va `send_stats` (kuniga `stats_times` marta).

Ikki nusxa bir vaqtda ishlamasin (deploy paytida eski + yangi jarayon): tick va
statistika `pg_advisory_xact_lock` bilan qulflanadi, belgilar (`warned_at`,
`last_overdue_notice_at`, `last_review_reminder_at`, `last_stats_key`) commit'dan
OLDIN qo'yiladi, xabarlar commit'dan KEYIN yuboriladi (TZ §8.7): xabar yo'qolishi
ikki marta yuborilishidan afzal.
"""

import asyncio
import logging
import re
from datetime import datetime, timedelta
from html import unescape

from aiogram import Bot
from aiogram.exceptions import (TelegramBadRequest, TelegramForbiddenError, TelegramMigrateToChat,
                                TelegramRetryAfter)
from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonDefault, MenuButtonWebApp,
                           Message, WebAppInfo)
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from config import settings
from db import Employee, VazifaAssignee, VazifaGroup, VazifaRating, VazifaTask, async_session
import logic
from logic import ACCEPTED, REFUSED, REVIEW, RUNNING_STATUSES, SENT, escape, fmt_ball, fmt_dt, fmt_left
import service
import trello

logger = logging.getLogger(__name__)
SEND_GAP = 0.05  # Telegram: ~30 xabar/soniya
GROUP_GAP = 3.5  # guruhga: ~20 xabar/daqiqa (Trello botdagi order_topics SEND_GAP_SECONDS)
TICK_MINUTES = 1  # qabul ogohlantirishi "10 daqiqadan keyin" — aniq bo'lsin
TOP_LATE = 10
SCHEDULER = None  # main.py o'rnatadi
BOT_USERNAME = ""  # main.py o'rnatadi (t.me/<bot>?start=v12 havolasi uchun)

_BG: set = set()  # fon vazifalariga havola (GC o'chirmasin)
_group_lock = asyncio.Lock()
_blocked_reported: set[tuple[int, int]] = set()  # (vazifa, xodim) — creator'ga BIR marta (TZ §8.3)
_rule_alerted: set[int] = set()


def background(coro) -> None:
    task = asyncio.create_task(coro)
    _BG.add(task)
    task.add_done_callback(_BG.discard)


# --- Yuborish ---------------------------------------------------------------------

async def send_msg(bot: Bot, chat_id: int, text: str, **kwargs) -> Message | None:
    """HTML xabar; HTML buzilsa — oddiy matn. Bloklagan/ochmagan bo'lsa None."""
    try:
        try:
            return await bot.send_message(chat_id, text, parse_mode="HTML", **kwargs)
        except TelegramRetryAfter as exc:  # limit — kutib bir marta qayta
            await asyncio.sleep(exc.retry_after + 1)
            return await bot.send_message(chat_id, text, parse_mode="HTML", **kwargs)
    except TelegramForbiddenError:
        return None
    except TelegramBadRequest as exc:
        if "chat not found" in str(exc).lower():
            return None
        try:
            return await bot.send_message(chat_id, unescape(re.sub(r"<[^>]+>", "", text)), **kwargs)
        except (TelegramBadRequest, TelegramForbiddenError):
            logger.exception("xabar yuborilmadi (chat %s)", chat_id)
            return None
    finally:
        await asyncio.sleep(SEND_GAP)


async def send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    """True — yetib bordi. False — bloklagan/ochmagan (chaqiruvchi service.mark_blocked
    qiladi va topshirgan odamga aytadi — TZ §8.6)."""
    return await send_msg(bot, chat_id, text, **kwargs) is not None


async def edit_markup(bot: Bot, chat_id: int | None, message_id: int | None, markup=None) -> None:
    """Eski kartadagi tugmalarni almashtirish/olib tashlash (qayta bosilmasin, TZ §6)."""
    if not chat_id or not message_id:
        return
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=message_id, reply_markup=markup)
    except (TelegramBadRequest, TelegramForbiddenError):
        pass  # xabar o'chirilgan / tugmalar o'sha / bloklagan — muhim emas


async def set_menu(bot: Bot, chat_id: int) -> None:
    """"Vazifalar" Mini App tugmasi — ro'yxatdan o'tgan HAR BIR xodimga (TZ §10)."""
    if not settings.miniapp_base_url:
        return
    try:
        await bot.set_chat_menu_button(chat_id=chat_id, menu_button=MenuButtonWebApp(
            text="Vazifalar", web_app=WebAppInfo(url=settings.miniapp_base_url)))
    except (TelegramBadRequest, TelegramForbiddenError):
        pass


async def reset_default_menu(bot: Bot) -> None:
    """Ro'yxatdan o'tmaganlarga Mini App tugmasi ko'rinmasin."""
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
    except TelegramBadRequest:
        logger.exception("umumiy menyu tugmasi o'rnatilmadi")


_SENDERS = {"photo": "send_photo", "video": "send_video", "document": "send_document", "voice": "send_voice",
            "video_note": "send_video_note", "audio": "send_audio", "animation": "send_animation"}


async def copy_or_resend(bot: Bot, chat_id: int, from_chat_id: int, message_ids: list[int], media) -> str:
    """Asl xabar(lar)ni aynan nusxalaydi (TZ §6.4 p.1). Nusxa olinmasa — `vazifa_media`
    file_id'lari bilan qayta yuboradi. "ok" | "missing" (ilova yetmadi) | "blocked"."""
    if not message_ids:
        return "ok"
    try:
        try:
            await bot.copy_messages(chat_id=chat_id, from_chat_id=from_chat_id, message_ids=sorted(message_ids))
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after + 1)
            await bot.copy_messages(chat_id=chat_id, from_chat_id=from_chat_id, message_ids=sorted(message_ids))
        return "ok"
    except TelegramForbiddenError:
        return "blocked"
    except TelegramBadRequest as exc:
        if "chat not found" in str(exc).lower():
            return "blocked"
        logger.info("copy_messages bo'lmadi (%s) — file_id bilan yuboriladi", exc)
    sent = 0
    for m in media:
        try:
            await getattr(bot, _SENDERS[m.file_type])(chat_id, m.file_id)
            sent += 1
        except TelegramForbiddenError:
            return "blocked"
        except (TelegramBadRequest, KeyError):
            logger.exception("media %s yuborilmadi", m.id)
        await asyncio.sleep(SEND_GAP)
    return "ok" if media and sent == len(media) else "missing"


def notify_group(bot: Bot, department_id: int | None, text: str) -> None:
    """Bo'lim (yoki umumiy) guruhiga bir qatorli xabar — fonda, guruhlar orasida GROUP_GAP."""
    background(_group_send(bot, department_id, text))


async def _group_send(bot: Bot, department_id: int | None, text: str) -> None:
    try:
        async with async_session() as session:
            chats = await service.group_chats(session, department_id)
        for chat_id in chats:
            await send_group_text(bot, chat_id, text)
    except Exception:
        logger.exception("guruh xabari yuborilmadi (bo'lim %s)", department_id)


def tname(task: VazifaTask) -> str:
    """Topic xabarlarida: "#12 «Eshik qiyshiq»" — bir topic'da ko'p vazifa bo'ladi."""
    return f"#{task.id} «{escape(task.title)}»"


def notify_topic(bot: Bot, creator_id: int, text: str, copy: tuple[int, list[int]] | None = None) -> None:
    """Vazifa bergan odamning topic'iga (service.CREATOR_TOPICS) — fonda, guruh navbatida (tartib saqlanadi).
    copy — (chat, [xabar]) — matndan keyin aynan nusxalanadigan rasm/video/ovoz."""
    where = service.CREATOR_TOPICS.get(creator_id)
    if where:
        background(_topic_send(bot, where[0], where[1], text, copy))


async def _topic_send(bot: Bot, chat_id: int, thread_id: int, text: str, copy) -> None:
    async with _group_lock:
        for attempt in (1, 2):
            try:
                await bot.send_message(chat_id, text, parse_mode="HTML", message_thread_id=thread_id)
                if copy and copy[1]:
                    await bot.copy_messages(chat_id=chat_id, from_chat_id=copy[0], message_ids=sorted(copy[1]),
                                            message_thread_id=thread_id)
                break
            except TelegramRetryAfter as exc:
                await asyncio.sleep(exc.retry_after + 1)
            except (TelegramBadRequest, TelegramForbiddenError) as exc:
                logger.warning("topic %s/%s ga yozib bo'lmadi: %s", chat_id, thread_id, exc)
                break
        await asyncio.sleep(GROUP_GAP)


async def send_group_text(bot: Bot, chat_id: int, text: str) -> None:
    """Guruh limiti uchun bitta navbat: har xabardan keyin GROUP_GAP. Guruh supergroup'ga
    aylangan bo'lsa — yangi chat_id ga yozib, bazani yangilaydi."""
    async with _group_lock:
        try:
            await bot.send_message(chat_id, text, parse_mode="HTML")
        except TelegramMigrateToChat as exc:
            async with async_session() as session:
                await service.migrate_group(session, chat_id, exc.migrate_to_chat_id)
                await session.commit()
            await send_msg(bot, exc.migrate_to_chat_id, text)
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after + 1)
            await send_msg(bot, chat_id, text)
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            logger.warning("guruh %s ga yozib bo'lmadi: %s", chat_id, exc)
        await asyncio.sleep(GROUP_GAP)


# --- Tugmalar (callback prefikslari — handlers.py boshida) ----------------------------------

def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def miniapp_url(task_id: int) -> str | None:
    base = settings.miniapp_base_url
    return f"{base.rstrip('/')}/?task={task_id}" if base else None


def _miniapp_row(task_id: int) -> list[list[InlineKeyboardButton]]:
    url = miniapp_url(task_id)
    return [[InlineKeyboardButton(text="📱 Batafsil", web_app=WebAppInfo(url=url))]] if url else []


def assignee_kb(task_id: int, kind: str, accepted: bool, refusable: bool) -> InlineKeyboardMarkup:
    """Ijrochi kartasi: qabul qilinmagan — [Qabul] [Rad]; qabul qilingan — [📷 Bajarildi].
    Brigadirga (kind="brigadier") — [👥 Ishchiga berish] (TZ §6.4, §6.5)."""
    if accepted:
        rows = [[_b("📷 Bajarildi", f"vz:done:{task_id}")]]
    else:
        rows = [[_b("✅ Qabul qildim", f"vz:acc:{task_id}")] + ([_b("❌ Rad etaman", f"vz:ref:{task_id}")]
                                                               if refusable else [])]
    if kind == "brigadier":
        rows.append([_b("👥 Ishchiga berish", f"vz:dlg:{task_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows + _miniapp_row(task_id))


def controls_kb(task: VazifaTask) -> InlineKeyboardMarkup | None:
    """Boshqaruv kartasi (creator/admin) — holatga mos tugmalar (TZ §6.2, §6.7, §10.2)."""
    t = task.id
    if task.status in (SENT, ACCEPTED):
        rows = [[_b("⏱ Muddat", f"vz:chd:{t}"), _b("🔁 Boshqaga", f"vz:re:{t}"), _b("✖️ Bekor qilish", f"vz:cn:{t}")]]
    elif task.status == REVIEW:
        rows = [[_b("✅ Qabul", f"vz:ap:{t}"), _b("↩️ Qaytarish", f"vz:back:{t}")],
                [_b("⏱ Muddat", f"vz:chd:{t}"), _b("✖️ Bekor qilish", f"vz:cn:{t}")]]
    elif task.status == REFUSED:
        rows = [[_b("🔁 Boshqaga berish", f"vz:re:{t}"), _b("✖️ Bekor qilish", f"vz:cn:{t}")],
                [_b("⏱ Muddat", f"vz:chd:{t}")]]
    else:
        return None
    return InlineKeyboardMarkup(inline_keyboard=rows + _miniapp_row(t))


def review_kb(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_b("✅ Qabul", f"vz:ap:{task_id}"),
                                                  _b("↩️ Qaytarish", f"vz:back:{task_id}")]] + _miniapp_row(task_id))


def refused_kb(task_id: int, by_brigadier: bool) -> InlineKeyboardMarkup:
    """Rad etildi — topshirgan odamga (TZ §6.5)."""
    if by_brigadier:
        row = [_b("🔁 Boshqaga berish", f"vz:dlg:{task_id}"), _b("🙋 O'zim bajaraman", f"vz:self:{task_id}")]
    else:
        row = [_b("🔁 Boshqaga berish", f"vz:re:{task_id}"), _b("✖️ Bekor qilish", f"vz:cn:{task_id}")]
    return InlineKeyboardMarkup(inline_keyboard=[row])


# --- Kartalar matni -------------------------------------------------------------------

def _window(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return " ".join(p for p in (f"{h} soat" if h else "", f"{m} daqiqa" if m or not h else "") if p)


def _body(task: VazifaTask, limit: int) -> str:
    """Nom (qalin) + to'liq matn, agar nomdan uzun bo'lsa."""
    text = f"<b>{escape(task.title)}</b>"
    desc = (task.description or "").strip()
    if desc and desc != task.title.strip():
        text += "\n" + escape(desc if len(desc) <= limit else desc[:limit - 1] + "…")
    return text


DESC_LIMIT = logic.MESSAGE_LIMIT - 600  # kartaning qolgan qismi uchun joy


def assignee_card(task: VazifaTask, dept: str, creator: str, now: datetime, refuse_until: datetime | None,
                  window_min: int, new: bool = True, attach_missing: bool = False, silent: bool = False) -> str:
    """Ijrochi kartasi (TZ §6.4 p.2). Tanlangan jarima — silent bo'limda ko'rsatilmaydi."""
    lines = [f"{'🆕' if new else '📋'} <b>Vazifa #{task.id}</b> · {escape(dept)}",
             f"Berdi: {escape(creator)}",
             f"Muddat: {fmt_dt(task.deadline)} ({fmt_left(task.deadline, now)})"]
    if task.penalty_ball is not None and not silent and (task.penalty_ball or task.penalty_sum):
        lines.append(f"Kechiksa jarima: {logic.penalty_label(task.penalty_ball, task.penalty_sum)}")
    lines += ["", _body(task, DESC_LIMIT)]
    if attach_missing:
        lines.append("\n(ilova yuborilmadi — Mini App'da ko'ring)")
    if refuse_until is not None:
        lines.append(f"\nRad etish mumkin: {logic.local_now(refuse_until).strftime('%H:%M')} gacha "
                     f"({_window(window_min)}).")
    return "\n".join(lines)


def controls_text(task: VazifaTask, dept: str, assignees: list[str], now: datetime) -> str:
    """Boshqaruv kartasi (Mini App "Chatda boshqarish" va muddat/boshqaga o'zgargandan keyin)."""
    late = logic.is_overdue(task.status, task.deadline, now)
    return "\n".join([
        f"📋 <b>Vazifa #{task.id}</b> · {escape(dept)} — {logic.STATUS_LABELS.get(task.status, task.status)}",
        f"Nomi: {escape(task.title)}",
        f"Ijrochi: {escape(', '.join(assignees) or '—')}",
        f"Muddat: {fmt_dt(task.deadline)} ({'🔴 ' if late else ''}{fmt_left(task.deadline, now)})",
    ])


async def task_context(session, task: VazifaTask) -> tuple[str, str]:
    """(bo'lim nomi, creator ismi)."""
    creator = await session.get(Employee, task.creator_id)
    return await service.department_name(session, task.department_id), creator.full_name if creator else "?"


# --- Yetkazish (TZ §6.4) ----------------------------------------------------------------

async def deliver(bot: Bot, assignee_id: int, notify_creator_on_fail: bool = True) -> bool:
    """Ijrochiga: asl xabar(lar) nusxasi + karta. Muvaffaqiyat — delivered_at, card_message_id,
    event delivered. Bloklagan/ochmagan — delivered_at NULL qoladi, mark_blocked, creator'ga
    havola bilan ogohlantirish. Vazifa qulflanadi — ikki marta yetkazilmasin."""
    now = service.utcnow()
    async with async_session() as session:
        row = await session.get(VazifaAssignee, assignee_id)
        if row is None:
            return False
        task = await service.lock_task(session, row.task_id)
        await session.refresh(row)
        if row.removed_at is not None or row.delivered_at is not None or task.status not in RUNNING_STATUSES:
            return row.delivered_at is not None
        emp = await session.get(Employee, row.employee_id)
        creator = await session.get(Employee, task.creator_id)
        dept = await service.department_name(session, task.department_id)
        s = await service.get_settings(session)
        media = await service.task_media(session, task.id, "task")
        status, msg = "blocked", None
        if emp.telegram_id is not None and emp.is_active:
            status = "ok"
            if media or len((task.description or "").strip()) > DESC_LIMIT:
                status = await copy_or_resend(bot, emp.telegram_id, task.source_chat_id, task.source_message_ids, media)
            elif not (task.description or "").strip() and task.source_message_ids:
                # Matn ham, tanish media ham yo'q (masalan, joylashuv) — asl xabarning o'zi kerak
                status = await copy_or_resend(bot, emp.telegram_id, task.source_chat_id, task.source_message_ids, [])
            if status != "blocked":
                total = logic.accept_total_min(s.refuse_window_min)
                refuse_until = (now + timedelta(minutes=total)) if total > 0 else None
                msg = await send_msg(bot, emp.telegram_id,
                                     assignee_card(task, dept, creator.full_name, now, refuse_until,
                                                   total, attach_missing=status == "missing",
                                                   silent=await service.is_silent(session, task.department_id)),
                                     reply_markup=assignee_kb(task.id, row.kind, False, refuse_until is not None))
        if msg is not None:
            service.mark_delivered(session, row, msg.message_id, now)
            await service.add_member(session, emp.id)
        else:
            await service.mark_blocked(session, emp.id)
        await session.commit()
        task_id, creator_tg, emp_name = task.id, creator.telegram_id, emp.full_name
    if msg is None and notify_creator_on_fail and creator_tg:
        link = f"t.me/{BOT_USERNAME}?start=v{task_id}" if BOT_USERNAME else "botga /start"
        await send(bot, creator_tg, f"⚠️ {escape(emp_name)} botni ochmagan yoki bloklagan — #{task_id} yetib "
                                    f"bormadi. Unga havola yuboring: {link}")
        _blocked_reported.add((task_id, row.employee_id))
    return msg is not None


async def resend_card(bot: Bot, session, task: VazifaTask, row: VazifaAssignee, emp: Employee, header: str) -> None:
    """Qabul qilingan ijrochiga kartani qayta yuborish (qaytarilganda, "o'zim bajaraman").
    Chaqiruvchi commit qiladi (card_message_id)."""
    dept, creator = await task_context(session, task)
    now = service.utcnow()
    silent = await service.is_silent(session, task.department_id)
    text = (f"{header}\n\n" if header else "") + assignee_card(task, dept, creator, now, None, 0, new=False,
                                                               silent=silent)
    msg = await send_msg(bot, emp.telegram_id, text, reply_markup=assignee_kb(task.id, row.kind, True, False)) \
        if emp.telegram_id else None
    if msg is not None:
        row.card_message_id = msg.message_id
        if row.delivered_at is None:
            row.delivered_at = now


# --- Jadval ----------------------------------------------------------------------------

def schedule_all(bot: Bot) -> None:
    SCHEDULER.add_job(tick, "interval", minutes=TICK_MINUTES, args=[bot], id="vz-tick",
                      max_instances=1, coalesce=True, next_run_time=datetime.now(logic.TZ) + timedelta(seconds=30))
    SCHEDULER.add_job(ask_ratings, "interval", minutes=RATING_MINUTES, args=[bot], id="vz-ratings",
                      max_instances=1, coalesce=True, next_run_time=datetime.now(logic.TZ) + timedelta(minutes=2))


RATING_MINUTES = 10
# Shu oynadagi ko'chishlar o'qiladi; takror savol — vazifa_ratings unique (zakaz, brigadir) to'sadi.
RATING_LOOKBACK = timedelta(hours=24)


def rating_kb(rating_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=logic.RATING_ANSWERS["ok"], callback_data=f"vz:rt:ok:{rating_id}")],
        [InlineKeyboardButton(text=logic.RATING_ANSWERS["defect"], callback_data=f"vz:rt:defect:{rating_id}")]])


async def ask_ratings(bot: Bot) -> int:
    """Ustanovka tugagan zakaz uchun o'sha brigada brigadiriga savol (3-modul, 2026-12-09). Qaytaradi: yuborilganlar."""
    now = service.utcnow()
    async with async_session() as session:
        brigadiers = [e for e in await service.install_brigadiers(session) if e.telegram_id]
    if not brigadiers:
        return 0
    actions = await trello.list_moves(now - RATING_LOOKBACK)
    if not actions:
        return 0
    installs = logic.finished_installs(actions, [(e.id, e.full_name) for e in brigadiers])
    if not installs:
        return 0
    by_id = {e.id: e for e in brigadiers}
    async with async_session() as session:
        # ON CONFLICT: bir zakaz + bir brigadir faqat BIR marta (ikki jarayon bir vaqtda ishlasa ham)
        new = (await session.execute(pg_insert(VazifaRating).values([
            {k: r[k] for k in ("order_number", "card_name", "brigadier_id", "list_name")} | {"finished_at": r["at"]}
            for r in installs]).on_conflict_do_nothing(constraint="uq_vazifa_ratings_order_brigadier").returning(
            VazifaRating.id, VazifaRating.brigadier_id, VazifaRating.order_number, VazifaRating.card_name))).all()
        await session.commit()
    sent = 0
    for rid, bid, order, card_name in new:
        if await send(bot, by_id[bid].telegram_id, logic.rating_question(order, card_name or ""),
                      reply_markup=rating_kb(rid)):
            sent += 1
            async with async_session() as session:
                await session.execute(update(VazifaRating).where(VazifaRating.id == rid).values(asked_at=service.utcnow()))
                await session.commit()
    if new:
        logger.info("brigadir bahosi: %s ta yangi, %s ta yuborildi", len(new), sent)
    return sent


def reschedule_stats(bot: Bot, times: list[str]) -> None:
    """Statistika cron'larini sozlamaga moslaydi (ishga tushishda va Sozlamalar saqlanganda)."""
    for job in SCHEDULER.get_jobs():
        if job.id.startswith("vz-stats-"):
            job.remove()
    for hhmm in times:
        hour, minute = (int(p) for p in hhmm.split(":"))
        SCHEDULER.add_job(send_stats, "cron", hour=hour, minute=minute, args=[bot, f"{hour:02d}:{minute:02d}"],
                          misfire_grace_time=3600, id=f"vz-stats-{hour:02d}{minute:02d}")


# --- tick (TZ §8.2) ----------------------------------------------------------------------

class _Out:
    """Commit'dan keyin yuboriladigan narsalar."""

    def __init__(self):
        self.msgs: list[tuple[int, str, dict, tuple | None]] = []  # (chat, matn, kwargs, (vazifa, xodim) | None)
        self.edits: list[tuple[int, int, InlineKeyboardMarkup | None]] = []
        self.groups: list[tuple[int | None, str]] = []
        self.cards: list[tuple[int, int, str, InlineKeyboardMarkup, tuple]] = []  # (qator, chat, matn, tugma, meta)
        self.topics: list[tuple[int, str]] = []  # (creator, matn) — notify_topic


async def _locked_tasks(session, *where) -> list[VazifaTask]:
    ids = list(await session.scalars(select(VazifaTask.id).where(*where).order_by(VazifaTask.id)))
    tasks = []
    for tid in ids:
        t = await service.lock_task(session, tid)
        if t is not None:
            tasks.append(t)
    return tasks


async def _delivered_active(session, task_id: int) -> list[tuple[VazifaAssignee, Employee]]:
    """Eslatmalar faqat yetib borgan ijrochilarga (ochmaganiga vazifa /start bosganda boradi)."""
    m = await service.active_map(session, [task_id])
    return [(a, e) for a, e in m.get(task_id, []) if a.delivered_at is not None and e.telegram_id and e.is_active]


async def _pending_rows(session, *where) -> list[tuple[VazifaAssignee, VazifaTask]]:
    """Yetib borgan, hali qabul/rad qilinmagan faol ijrochilar (vazifasi qulflangan)."""
    ids = list(await session.scalars(select(VazifaAssignee.id).join(VazifaTask, VazifaTask.id == VazifaAssignee.task_id)
                                     .where(VazifaAssignee.removed_at.is_(None), VazifaAssignee.accepted_at.is_(None),
                                            VazifaAssignee.delivered_at.is_not(None),
                                            VazifaTask.status.in_(RUNNING_STATUSES), *where)
                                     .order_by(VazifaAssignee.id)))
    out = []
    for aid in ids:
        row = await session.get(VazifaAssignee, aid)
        task = await service.lock_task(session, row.task_id)
        await session.refresh(row)
        if row.removed_at is None and row.accepted_at is None and task.status in RUNNING_STATUSES:
            out.append((row, task))
    return out


async def _phase_nudge(session, s, now, out: _Out) -> None:
    """0) Qabul qilinmagan vazifa: oyna ichida har soatda yangi xabar, oyna tugaganda "10 daqiqadan keyin
    avtomatik qabul qilinadi" (foydalanuvchi, 2026-11-30). Har xabarda [Qabul] [Rad]; eskisidan olinadi.
    Kechikkan tick — faqat oxirgi bosqich xabari (bir nechtasi birdan emas)."""
    if s.refuse_window_min <= 0:
        return
    first = now - timedelta(minutes=min(logic.ACCEPT_REMIND_MIN, s.refuse_window_min))
    for row, task in await _pending_rows(session, VazifaAssignee.delivered_at <= first):
        stage, total = logic.accept_stage(row.delivered_at, s.refuse_window_min, now)
        if stage <= row.nudges:
            continue
        row.nudges = stage
        emp = await session.get(Employee, row.employee_id)
        if not (emp and emp.telegram_id):
            continue
        at = logic.local_now(row.delivered_at + timedelta(minutes=logic.accept_total_min(s.refuse_window_min)))
        head = (f"⚠️ #{task.id} — {logic.ACCEPT_GRACE_MIN} daqiqadan keyin avtomatik qabul qilinadi."
                if stage == total else f"🔔 #{task.id} — vazifani hali qabul qilmadingiz.")
        tail = ("Rad etmoqchi bo'lsangiz — hozir bosing." if stage == total
                else f"Qabul qiling yoki rad eting. Avtomatik qabul: {at.strftime('%H:%M')}.")
        text = (f"{head}\n<b>{escape(task.title)}</b>\n"
                f"Muddat: {fmt_dt(task.deadline)} ({fmt_left(task.deadline, now)})\n\n{tail}")
        out.edits.append((emp.telegram_id, row.card_message_id, None))
        out.cards.append((row.id, emp.telegram_id, text, assignee_kb(task.id, row.kind, False, True), (task.id, emp.id)))


async def _phase_auto_accept(session, s, now, out: _Out) -> None:
    """1) Avtomatik qabul: oyna + 10 daqiqa o'tdi, hech narsa bosilmadi (TZ §6.5)."""
    cutoff = now - timedelta(minutes=logic.accept_total_min(s.refuse_window_min))
    for row, task in await _pending_rows(session, VazifaAssignee.delivered_at <= cutoff):
        if service.accept(session, task, row, auto=True, now=now):
            emp = await session.get(Employee, row.employee_id)
            out.edits.append((emp.telegram_id, row.card_message_id, assignee_kb(task.id, row.kind, True, False)))
            out.topics.append((task.creator_id, f"✅ {tname(task)} avtomatik qabul qilindi — {escape(emp.full_name)}"))
            if emp.telegram_id and s.refuse_window_min > 0:  # 0 — darhol qabul, ogohlantirish ham bo'lmagan
                out.msgs.append((emp.telegram_id, f"✅ #{task.id} avtomatik qabul qilindi. Bajargach — «📷 Bajarildi».",
                                 {}, (task.id, emp.id)))


def _at_text(deadline: datetime, now: datetime) -> str:
    d, n = logic.local_now(deadline), logic.local_now(now)
    return d.strftime("%H:%M") if d.date() == n.date() else fmt_dt(deadline)


async def _phase_warn(session, s, now, out: _Out) -> None:
    """2) Muddatga `warn_before_min` qoldi — bir marta ogohlantirish."""
    if s.warn_before_min <= 0:
        return
    for task in await _locked_tasks(session, VazifaTask.status.in_(RUNNING_STATUSES), VazifaTask.warned_at.is_(None),
                                    VazifaTask.deadline <= now + timedelta(minutes=s.warn_before_min)):
        task.warned_at = now
        if now >= task.deadline:
            continue  # allaqachon o'tib ketgan — "muddat o'tdi" xabari yetarli
        for a, e in await _delivered_active(session, task.id):
            out.msgs.append((e.telegram_id, f"⏰ #{task.id} muddatiga {fmt_left(task.deadline, now)} "
                                            f"({_at_text(task.deadline, now)}).", {}, (task.id, e.id)))


async def _phase_overdue(session, s, now, out: _Out) -> None:
    """3) Muddat o'tdi — birinchi xabar (ijrochi, creator, guruh) + har `overdue_repeat_hours`
    faqat ijrochilarga (TZ §8.2 p.3, §7.6)."""
    silent = await service.silent_departments(session)
    for task in await _locked_tasks(session, VazifaTask.status.in_(RUNNING_STATUSES), VazifaTask.deadline < now):
        people = await _delivered_active(session, task.id)
        hide = task.department_id in silent
        if task.last_overdue_notice_at is None:
            task.last_overdue_notice_at = now
            service.add_event(session, task.id, None, "overdue", at=now)
            if hide:
                note = ""
            elif task.penalty_ball is None:  # eski vazifa — soatlik formula
                note = " Har boshlangan soat uchun jarima ball yoziladi."
            elif task.penalty_ball or task.penalty_sum:
                note = f" Har boshlangan soat uchun jarima yoziladi — {logic.penalty_label(task.penalty_ball, task.penalty_sum)}."
            else:
                note = ""
            for a, e in people:
                out.msgs.append((e.telegram_id, f"🔴 #{task.id} muddati o'tdi.{note}", {}, (task.id, e.id)))
            active = (await service.active_map(session, [task.id])).get(task.id, [])
            names = ", ".join(e.full_name for a, e in active)
            creator = await session.get(Employee, task.creator_id)
            # o'ziga vazifa bergan bo'lsa — ijrochi xabari yetarli (TZ §3: bir hodisaga bir odamga bitta xabar)
            if creator and creator.telegram_id and creator.id not in {e.id for a, e in people}:
                out.msgs.append((creator.telegram_id, f"🔴 #{task.id} muddati o'tdi — {escape(names or '—')}",
                                 {"reply_markup": controls_kb(task)}, None))
            out.groups.append((task.department_id, f"🔴 #{task.id} kechikmoqda — {escape(names or '—')}"))
            out.topics.append((task.creator_id, f"🔴 {tname(task)} muddati o'tdi — {escape(names or '—')}"))
        elif s.overdue_repeat_hours > 0 and now - task.last_overdue_notice_at >= timedelta(hours=s.overdue_repeat_hours):
            task.last_overdue_notice_at = now
            scores = await service.penalty_sums(session, [task.id])
            amounts = await service.penalty_amounts(session, [task.id])
            for a, e in people:
                got = logic.penalty_text(scores.get((task.id, e.id), 0.0), amounts.get((task.id, e.id), 0))
                ball = "" if hide or not got else f" Hozircha jarima: {got}"
                out.msgs.append((e.telegram_id, f"🔴 #{task.id} hali yopilmagan — {fmt_left(task.deadline, now)}.{ball}",
                                 {}, (task.id, e.id)))


async def _phase_penalties(session, s, now, out: _Out) -> None:
    """4) Kechikayotgan vazifalar — ball real vaqtda (TZ §7.4)."""
    for task in await _locked_tasks(session, VazifaTask.status.in_(RUNNING_STATUSES), VazifaTask.deadline < now):
        await service.sync_penalties(session, task, now)


async def _phase_review(session, s, now, out: _Out) -> None:
    """5) Tekshiruvda yotgan vazifa — creator'ga eslatma (TZ §8.2 p.5)."""
    if s.review_remind_hours <= 0:
        return
    gap = timedelta(hours=s.review_remind_hours)
    for task in await _locked_tasks(session, VazifaTask.status == REVIEW):
        since = await service.review_started_at(session, task.id) or now
        if now - (task.last_review_reminder_at or since) < gap:
            continue
        task.last_review_reminder_at = now
        creator = await session.get(Employee, task.creator_id)
        if not (creator and creator.telegram_id):
            continue
        names = ", ".join(e.full_name for a, e in (await service.active_map(session, [task.id])).get(task.id, []))
        hours = int((now - since).total_seconds() // 3600)
        out.msgs.append((creator.telegram_id, f"📷 #{task.id} tekshiruvingizni kutyapti ({escape(names or '—')}, "
                                              f"{hours} soatdan beri)", {"reply_markup": review_kb(task.id)}, None))


PHASES = [_phase_auto_accept, _phase_nudge, _phase_warn, _phase_overdue, _phase_penalties, _phase_review]


async def tick(bot: Bot) -> None:
    """Har daqiqa (TICK_MINUTES). Har faza alohida SAVEPOINT + try/except (biri yiqilsa qolganlari ishlasin)."""
    now = service.utcnow()
    out = _Out()
    async with async_session() as session:
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext("vazifa-tick"))))
        s = await service.get_settings(session)
        for phase in PHASES:
            part = _Out()
            try:
                async with session.begin_nested():
                    await phase(session, s, now, part)
            except Exception:
                logger.exception("tick: %s yiqildi", phase.__name__)
                continue
            out.msgs += part.msgs
            out.edits += part.edits
            out.groups += part.groups
            out.cards += part.cards
            out.topics += part.topics
        await session.commit()
    await flush(bot, out)


async def flush(bot: Bot, out: _Out) -> None:
    for chat_id, message_id, markup in out.edits:
        await edit_markup(bot, chat_id, message_id, markup)
    blocked = []
    for row_id, chat_id, text, markup, meta in out.cards:  # yangi karta — tugmalar endi shu xabarda
        msg = await send_msg(bot, chat_id, text, reply_markup=markup)
        if msg is None:
            blocked.append(meta)
            continue
        async with async_session() as session:
            await session.execute(update(VazifaAssignee).where(VazifaAssignee.id == row_id)
                                  .values(card_message_id=msg.message_id))
            await session.commit()
    for chat_id, text, kwargs, meta in out.msgs:
        if not await send(bot, chat_id, text, **kwargs) and meta:
            blocked.append(meta)
    for dep, text in out.groups:
        notify_group(bot, dep, text)
    for creator_id, text in out.topics:
        notify_topic(bot, creator_id, text)
    if blocked:
        await report_blocked(bot, blocked)
    await alert_rules(bot)


async def report_blocked(bot: Bot, pairs: list[tuple[int, int]]) -> None:
    """Ijrochi botni bloklagan — mark_blocked + vazifa creator'iga BIR marta (TZ §8.3)."""
    notes = []
    async with async_session() as session:
        for task_id, emp_id in pairs:
            await service.mark_blocked(session, emp_id)
            if (task_id, emp_id) in _blocked_reported:
                continue
            _blocked_reported.add((task_id, emp_id))
            task = await session.get(VazifaTask, task_id)
            creator = await session.get(Employee, task.creator_id) if task else None
            emp = await session.get(Employee, emp_id)
            if creator and creator.telegram_id and emp:
                notes.append((creator.telegram_id, f"⚠️ {escape(emp.full_name)} botni bloklagan — xabarlar yetmayapti "
                                                   f"(#{task_id})"))
        await session.commit()
    for chat_id, text in notes:
        await send(bot, chat_id, text)


async def alert_rules(bot: Bot) -> None:
    """penalty_rules'da qator yo'q — adminlarga BIR marta (TZ §7.3)."""
    fresh = sorted(service.RULE_ALERTS - _rule_alerted)
    if not fresh:
        return
    _rule_alerted.update(fresh)
    async with async_session() as session:
        chats = [a.telegram_id for a in await service.admins(session)]
    for h in fresh:
        for chat_id in chats:
            await send(bot, chat_id, f"⚠️ penalty_rules'da {h} soat uchun qator yo'q — Trello bot Sozlamalar → "
                                     "Jarima qoidalari. Ball yozilmayapti.")


# --- Statistika (TZ §8.5) -----------------------------------------------------------------

def build_stats(data: dict, depts: dict[int, str], visible: set[int], silent: set[int], now: datetime,
                ) -> tuple[dict[int | None, str], str]:
    """(bo'lim -> bo'lim guruhi matni, umumiy matn). data — service.overview; depts — HAMMA bo'lim
    nomlari (yashiringan bo'limdagi eski vazifa ham o'z nomi bilan chiqsin); visible — har doim
    ko'rsatiladigan bo'limlar (TZ §8.5: hamma bo'lim bir qatordan), qolganlari — faqat vazifasi bo'lsa."""
    by_dep: dict[int | None, list[VazifaTask]] = {}
    for t in data["open"]:
        by_dep.setdefault(t.department_id, []).append(t)
    dep_ids = set(by_dep) | set(data["closed_today"]) | set(data["penalty"]) | set(visible)
    per_dept, rows = {}, []
    for dep in sorted(dep_ids, key=lambda d: (d is None, depts.get(d, ""))):
        tasks = by_dep.get(dep, [])
        overdue = [t for t in tasks if logic.is_overdue(t.status, t.deadline, now)]
        review = sum(1 for t in tasks if t.status == REVIEW)
        people: dict[str, list[int]] = {}
        for t in tasks:
            for a, e in data["active"].get(t.id, []):
                c = people.setdefault(e.full_name, [0, 0])
                c[0] += 1
                c[1] += t in overdue
        name = depts.get(dep, "?") if dep is not None else "Bo'limsiz (ofis)"
        penalty = data["penalty"].get(dep, 0.0)
        amount = data.get("amount", {}).get(dep, 0)
        per_dept[dep] = logic.dept_stats_text(
            name, now, len(tasks), len(overdue), review, data["closed_today"].get(dep, 0),
            None if dep in silent else penalty,
            sorted(((n, c, o) for n, (c, o) in people.items()), key=lambda x: (-x[1], x[0])),
            0 if dep in silent else amount)
        rows.append((name, len(tasks), len(overdue), review, data["closed_today"].get(dep, 0), penalty, amount))
    late = sorted((t for t in data["open"] if logic.is_overdue(t.status, t.deadline, now)), key=lambda t: t.deadline)
    top = [(t.id, t.title, ", ".join(e.full_name for a, e in data["active"].get(t.id, [])) or "—",
            fmt_left(t.deadline, now)) for t in late[:TOP_LATE]]
    return per_dept, logic.general_stats_text(now, rows, top)


async def send_stats(bot: Bot, hhmm: str | None = None) -> None:
    """Bo'lim guruhlariga (shu bo'lim), umumiy guruhga va admin/rahbar/kuzatuvchiga
    (hamma bo'lim). Ikki nusxa bir slotni ikki marta yubormaydi (TZ §8.7)."""
    now = service.utcnow()
    local = logic.local_now(now)
    key = logic.stats_key(local.date(), hhmm or local.strftime("%H:%M"))
    async with async_session() as session:
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext("vazifa-stats"))))
        s = await service.get_settings(session)
        if s.last_stats_key == key:
            return
        data = await service.overview(session, now)
        depts = await service.dept_names(session)
        visible = {d.id for d in await service.departments(session)}
        silent = await service.silent_departments(session)
        groups = list((await session.execute(select(VazifaGroup.chat_id, VazifaGroup.department_id))).tuples())
        people = [e.telegram_id for e in await service.leaders(session)]
        s.last_stats_key = key
        await session.commit()
    per_dept, general = build_stats(data, depts, visible, silent, now)
    for chat_id, dep in groups:
        text = general if dep is None else per_dept.get(dep) or logic.dept_stats_text(
            depts.get(dep, "?"), now, 0, 0, 0, 0, None if dep in silent else 0.0, [])
        for part in logic.split_text(text):
            await send_group_text(bot, chat_id, part)
    for chat_id in people:
        for part in logic.split_text(general):
            await send(bot, chat_id, part)
    logger.info("statistika %s: %s guruh, %s odam", key, len(groups), len(people))
