"""Web panel -> Vazifa bot: vazifa berish va boshqarish (2026-12-09, foydalanuvchi: "botdan emas butun web
paneldan bajarish kerak"). Yo'llar `/api/internal/*` — kalitni `webapp.auth` tekshiradi.

Hammasi `actions.py` orqali — chatdagi tugmalar bilan AYNAN bir yo'l (xabarlar, ball, guruh, topic).
Panel huquqni o'zi tekshiradi; bu yerda `actor_id` — panel loginiga bog'langan faol xodim: vazifa uning
nomidan beriladi (tekshiruvga kelganini Telegram'da ham, panelda ham qabul qiladi), tarixda u ko'rinadi.
"""

import base64
import binascii
import logging
from datetime import datetime, timedelta, timezone

from aiogram.types import BufferedInputFile
from aiohttp import web

import actions
import jobs
import logic
import service
from db import Employee, async_session

logger = logging.getLogger(__name__)
routes = web.RouteTableDef()

MAX_PANEL_FILE = 10 * 1024 * 1024
TITLE_MIN, TITLE_MAX = 3, 200
REASON_MIN, REASON_MAX = 3, 500
MAX_AHEAD = timedelta(days=365)
PHOTO_TYPES = ("image/jpeg", "image/png")


def _bad(text: str, status: int = 400):
    return web.json_response({"error": text}, status=status)


async def _body(request) -> dict | None:
    try:
        data = await request.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _int(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def check_deadline(raw, now: datetime) -> datetime | str:
    """ISO vaqt (zona bilan) -> UTC; xato bo'lsa — matn."""
    if not isinstance(raw, str):
        return "Muddat kiritilmagan"
    try:
        at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return "Muddat noto'g'ri"
    if at.tzinfo is None:
        return "Muddat noto'g'ri"
    at = at.astimezone(timezone.utc)
    if at <= now:
        return "Bu vaqt o'tib ketgan"
    if at > now + MAX_AHEAD:
        return "Muddat bir yildan uzoq bo'lmasin"
    return at


def check_reason(raw) -> str | None:
    text = " ".join(raw.split()) if isinstance(raw, str) else ""
    return text if REASON_MIN <= len(text) <= REASON_MAX else None


def check_new_task(data: dict, now: datetime) -> dict | str:
    """Yangi vazifa formasi -> tekshirilgan qiymatlar yoki xato matni (bazaga tegmaydi)."""
    title = " ".join(data.get("title", "").split()) if isinstance(data.get("title"), str) else ""
    if not TITLE_MIN <= len(title) <= TITLE_MAX:
        return f"Vazifa nomi {TITLE_MIN}–{TITLE_MAX} belgi bo'lsin"
    text = data.get("text") or ""
    if not isinstance(text, str):
        return "Izoh noto'g'ri"
    text = text.strip()
    if len(text) > jobs.DESC_LIMIT:
        return f"Izoh {jobs.DESC_LIMIT} belgidan oshmasin"
    dep = data.get("dep")
    if dep != "all" and dep not in service.PICKER_LABEL:
        return "Bo'lim tanlanmagan"
    assignee = _int(data.get("assignee_id"))
    if dep != "all" and assignee is None:
        return "Kimga berilishi tanlanmagan"
    deadline = check_deadline(data.get("deadline"), now)
    if isinstance(deadline, str):
        return deadline
    ball, amount = data.get("penalty_ball"), data.get("penalty_sum")
    if isinstance(ball, bool) or ball not in logic.PENALTY_BALLS:
        return "Jarima bali ro'yxatdan tanlansin"
    if isinstance(amount, bool) or amount not in logic.PENALTY_SUMS:
        return "Jarima summasi ro'yxatdan tanlansin"
    file = data.get("file")
    if file is not None:
        if not isinstance(file, dict) or not isinstance(file.get("data"), str) or not isinstance(file.get("name"), str):
            return "Fayl noto'g'ri"
        try:
            raw = base64.b64decode(file["data"], validate=True)
        except (binascii.Error, ValueError):
            return "Fayl noto'g'ri"
        if not raw:
            return "Fayl bo'sh"
        if len(raw) > MAX_PANEL_FILE:
            return "Fayl 10 MB dan katta"
        file = {"name": file["name"].strip()[:100] or "fayl", "mime": str(file.get("mime") or ""), "bytes": raw}
    return {"title": title, "text": text, "dep": dep, "assignee_id": assignee, "deadline": deadline,
            "penalty_ball": float(ball), "penalty_sum": int(amount), "file": file}


async def _actor(data: dict) -> Employee | None:
    actor_id = _int(data.get("actor_id"))
    if actor_id is None:
        return None
    async with async_session() as session:
        emp = await session.get(Employee, actor_id)
    return emp if emp is not None and emp.is_active else None


NO_ACTOR = "Panel loginingiz faol xodimga bog'lanmagan — vazifa kimning nomidan berilishi noma'lum"


# --- Tanlov ro'yxatlari ----------------------------------------------------------------------------

@routes.get("/api/internal/options")
async def options(request):
    """Chatdagi "Kimga?" bilan bir xil ro'yxat (service.picker) + jarima tanlovlari."""
    out = []
    async with async_session() as session:
        members = await service.member_ids(session)
        for key, label, _ in service.PICKER:
            _, brigadiers, others = await service.picker(session, key)

            def person(e, kind):
                return {"id": e.id, "name": e.full_name, "kind": kind,
                        "opened": e.id in members and e.telegram_id is not None}
            out.append({"key": key, "label": label,
                        "people": [person(e, "brigadier") for e in brigadiers] + [person(e, "direct") for e in others]})
    return web.json_response({"departments": out, "balls": logic.PENALTY_BALLS, "sums": logic.PENALTY_SUMS,
                              "desc_limit": jobs.DESC_LIMIT})


# --- Yangi vazifa ----------------------------------------------------------------------------------

async def _upload(bot, actor: Employee, file: dict, title: str) -> tuple[int, list[int], list[dict]] | str:
    """Faylni vazifa berganning o'z chatiga yuboradi — ijrochiga o'sha xabar nusxalanadi (chatdagidek)."""
    if not actor.telegram_id:
        return "Fayl ilova qilish uchun siz botni ochgan bo'lishingiz kerak (Telegram'da /start)"
    from handlers import media_of  # chatdagi bilan bir xil media yozuvi
    caption = f"📎 Web paneldan berilgan vazifa fayli: {logic.escape(title)}"
    inp = BufferedInputFile(file["bytes"], filename=file["name"])
    try:
        if file["mime"] in PHOTO_TYPES:
            msg = await bot.send_photo(actor.telegram_id, inp, caption=caption)
        else:
            msg = await bot.send_document(actor.telegram_id, inp, caption=caption)
    except Exception:  # noqa: BLE001 — Telegram rad etdi (bloklagan, fayl turi): vazifa yaratilmaydi
        logger.exception("panel fayli yuborilmadi (xodim %s)", actor.id)
        return "Faylni Telegram'ga yuborib bo'lmadi — botni bloklamaganingizni tekshiring"
    m = media_of(msg)
    return actor.telegram_id, [msg.message_id], [m] if m else []


@routes.post("/api/internal/tasks")
async def create(request):
    data = await _body(request)
    if data is None:
        return _bad("bad_json")
    actor = await _actor(data)
    if actor is None:
        return _bad(NO_ACTOR, 409)
    form = check_new_task(data, service.utcnow())
    if isinstance(form, str):
        return _bad(form)
    dep_id, kind = None, "direct"
    if form["dep"] != "all":
        async with async_session() as session:
            dep_id, brigadiers, others = await service.picker(session, form["dep"])
        if form["assignee_id"] in {e.id for e in brigadiers}:
            kind = "brigadier"
        elif form["assignee_id"] not in {e.id for e in others}:
            return _bad("Bu xodim tanlangan bo'limda yo'q yoki faol emas", 409)
    bot = request.config_dict.get("bot")
    if bot is None:
        return _bad("Bot ishlamayapti", 503)
    chat_id, message_ids, media = actor.telegram_id or 0, [], []
    if form["file"]:
        up = await _upload(bot, actor, form["file"], form["title"])
        if isinstance(up, str):
            return _bad(up, 409)
        chat_id, message_ids, media = up
    try:
        if form["dep"] == "all":
            made, failed = await actions.create_all(
                bot, actor, form["title"], form["text"], form["deadline"], chat_id, message_ids, media,
                form["penalty_ball"], form["penalty_sum"], panel=True)
            if not made:
                return _bad("Faol xodim yo'q — vazifa yaratilmadi", 409)
            return web.json_response({"ids": [m[0] for m in made], "failed": failed}, status=201)
        task, name, delivered = await actions.create_one(
            bot, actor, dep_id, form["title"], form["text"], form["deadline"], chat_id, message_ids, media,
            form["assignee_id"], kind, form["penalty_ball"], form["penalty_sum"], panel=True)
    except actions.ActionError as exc:
        return _bad(str(exc), 409)
    return web.json_response({"ids": [task.id], "failed": [] if delivered else [name]}, status=201)


# --- Boshqarish ------------------------------------------------------------------------------------

async def _control(request, run):
    data = await _body(request)
    if data is None:
        return _bad("bad_json")
    actor = await _actor(data)
    if actor is None:
        return _bad(NO_ACTOR, 409)
    bot = request.config_dict.get("bot")
    if bot is None:
        return _bad("Bot ishlamayapti", 503)
    try:
        result = await run(bot, actor, int(request.match_info["id"]), data)
    except actions.ActionError as exc:
        return _bad(str(exc), 404 if str(exc) == actions.NOT_FOUND else 409)
    return result if isinstance(result, web.Response) else web.json_response({"ok": True})


@routes.post("/api/internal/tasks/{id:\\d+}/approve")
async def approve(request):
    return await _control(request, lambda bot, actor, tid, d: actions.approve(bot, actor, tid, panel=True))


@routes.post("/api/internal/tasks/{id:\\d+}/back")
async def send_back(request):
    async def run(bot, actor, tid, d):
        reason = check_reason(d.get("reason"))
        if reason is None:
            return _bad(f"Sababini yozing ({REASON_MIN}–{REASON_MAX} belgi)")
        await actions.send_back(bot, actor, tid, reason, panel=True)
    return await _control(request, run)


@routes.post("/api/internal/tasks/{id:\\d+}/cancel")
async def cancel(request):
    async def run(bot, actor, tid, d):
        reason = check_reason(d.get("reason"))
        if reason is None:
            return _bad(f"Sababini yozing ({REASON_MIN}–{REASON_MAX} belgi)")
        await actions.cancel(bot, actor, tid, reason, panel=True)
    return await _control(request, run)


@routes.post("/api/internal/tasks/{id:\\d+}/deadline")
async def deadline(request):
    async def run(bot, actor, tid, d):
        at = check_deadline(d.get("deadline"), service.utcnow())
        if isinstance(at, str):
            return _bad(at)
        await actions.change_deadline(bot, actor, tid, at, panel=True)
    return await _control(request, run)


@routes.post("/api/internal/tasks/{id:\\d+}/reassign")
async def reassign(request):
    async def run(bot, actor, tid, d):
        dep, emp_id = d.get("dep"), _int(d.get("employee_id"))
        if dep not in service.PICKER_LABEL or emp_id is None:
            return _bad("Kimga berilishi tanlanmagan")
        async with async_session() as session:
            _, brigadiers, others = await service.picker(session, dep)
        if emp_id in {e.id for e in brigadiers}:
            kind = "brigadier"
        elif emp_id in {e.id for e in others}:
            kind = "direct"
        else:
            return _bad("Bu xodim tanlangan bo'limda yo'q yoki faol emas", 409)
        await actions.reassign(bot, actor, tid, emp_id, kind, panel=True)
    return await _control(request, run)
