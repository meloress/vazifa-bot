"""Mini App serveri (TZ.md §10). Bot bilan BIR jarayonda (aiohttp), alohida servis emas.

Huquq (TZ §10.1): har bir endpoint O'ZI tekshiradi — "kirgan xodim" degani "shu
vazifani ko'ra oladi" degani EMAS (Trello botda shu xato audit'da topilgan):
- admin/supervisor/observer (logic.VIEWER_ROLES) — hamma vazifa; observer faqat o'qiydi (non-GET -> 403)
- brigadier — o'zi va o'z brigada(lar)i a'zolarining vazifalari
- qolganlar — faqat o'zi ijrochi bo'lgan (yoki bo'lgan) vazifalar
Mini App'da holatni o'zgartiruvchi tugma YO'Q (Q7) — faqat jarimani bekor qilish (admin),
sozlamalar (admin) va "Chatda boshqarish" (boshqaruv kartasini chatga yuborish).
"""

import hashlib
import hmac
import json
import logging
import mimetypes
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl

from aiogram.exceptions import TelegramBadRequest
from aiohttp import web
from sqlalchemy import delete, func, or_, select

from config import settings
from db import (Employee, VazifaAssignee, VazifaEvent, VazifaGroup, VazifaMedia, VazifaPenalty, VazifaSettings,
                VazifaTask, async_session)
import jobs
import logic
import panel
from logic import OPEN_STATUSES, REFUSED, REVIEW, RUNNING_STATUSES, fmt_ball, fmt_dt, fmt_left
import service

logger = logging.getLogger(__name__)
PUBLIC = Path(__file__).resolve().parent / "public"
INIT_DATA_MAX_AGE = 24 * 3600
MAX_FILE = 20 * 1024 * 1024  # Bot API getFile chegarasi
LIST_LIMIT = 300
# Web panel -> bot (2026-12-07, Trello botdagi `miniapp/internal.py` kabi): faqat `/api/internal/*`
# yo'llari, Mini App'ning O'SHA handlerlari "Web panel" nomidan ishlaydi. Kalit DATABASE_URL'dan —
# u barcha servislarda bir xil, uni bilgan odam baribir bazaga to'g'ridan-to'g'ri yoza oladi.
INTERNAL_HEADER = "X-Internal-Key"
PANEL = SimpleNamespace(id=None, role="admin", full_name="Web panel")


def internal_key(secret: str) -> str:
    return hmac.new(secret.encode(), b"melores-internal-api", hashlib.sha256).hexdigest()


KIND_LABELS = {"direct": "Ijrochi", "brigadier": "Brigadir", "delegated": "Brigadir bergan"}
STATUS_FILTERS = {"open": None, "overdue": None, "review": (REVIEW,), "refused": (REFUSED,),
                  "done": (logic.DONE,), "cancelled": (logic.CANCELLED,)}


def verify_init_data(init_data: str, bot_token: str, now: float | None = None) -> int:
    """Telegram WebApp initData imzosi (Trello bot: miniapp/auth.py). telegram_id qaytaradi."""
    pairs = dict(parse_qsl(init_data, strict_parsing=True))
    received = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    if not received or not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), received):
        raise ValueError("hash mos emas")
    if (now or time.time()) - int(pairs.get("auth_date", "0")) > INIT_DATA_MAX_AGE:
        raise ValueError("initData eskirgan")
    return int(json.loads(pairs["user"])["id"])


@web.middleware
async def auth(request: web.Request, handler):
    if not request.path.startswith("/api/"):
        return await handler(request)
    if request.path.startswith("/api/internal/"):
        given = request.headers.get(INTERNAL_HEADER, "")
        if not settings.database_url or not hmac.compare_digest(given, internal_key(settings.database_url)):
            return web.json_response({"error": "forbidden"}, status=403)
        request["me"] = PANEL
        return await handler(request)
    try:
        telegram_id = verify_init_data(request.headers.get("X-Telegram-Init-Data", ""), settings.bot_token)
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        logger.info("Mini App rad etildi: %s", exc)
        return web.json_response({"error": "unauthorized"}, status=401)
    async with async_session() as session:
        me = await service.employee_by_tg(session, telegram_id)
    if me is None:
        return web.json_response({"error": "not_registered"}, status=403)
    if me.role == "observer" and request.method != "GET":
        return web.json_response({"error": "read_only"}, status=403)
    request["me"] = me
    return await handler(request)


@web.middleware
async def no_cache(request: web.Request, handler):
    # Telegram WebView statik fayllarni qattiq keshlaydi (Trello botda kuzatilgan).
    response = await handler(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


def _err(status: int, key: str):
    cls = {400: web.HTTPBadRequest, 403: web.HTTPForbidden, 404: web.HTTPNotFound, 409: web.HTTPConflict,
           413: web.HTTPRequestEntityTooLarge}[status]
    kw = {"max_size": MAX_FILE, "actual_size": 0} if status == 413 else {}
    return cls(text=json.dumps({"error": key}), content_type="application/json", **kw)


def _sees_all(request) -> None:
    if request["me"].role not in logic.VIEWER_ROLES:
        raise _err(403, "forbidden")


def _admin(request) -> None:
    if request["me"].role != "admin":
        raise _err(403, "admin_only")


async def _body(request) -> dict:
    try:
        data = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise _err(400, "bad_json")
    if not isinstance(data, dict):
        raise _err(400, "bad_json")
    return data


def _int(value, key: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise _err(400, key)


routes = web.RouteTableDef()


@routes.get("/api/me")
async def me(request):
    m = request["me"]
    async with async_session() as session:
        brigades = await service.led_brigade_ids(session, m.id)
        silent = await service.is_silent(session, m.department_id)
        creator = await service.is_creator(session, m)
    return web.json_response({
        "id": m.id, "full_name": m.full_name, "role": m.role,
        "sees_all": m.role in logic.VIEWER_ROLES,
        "is_admin": m.role == "admin",
        "is_creator": creator,
        "is_brigadier": bool(brigades),
        "silent": silent and m.role not in logic.VIEWER_ROLES,
        "bot_username": request.config_dict.get("bot_username", ""),
    })


@routes.get("/api/departments")
async def departments(request):
    async with async_session() as session:
        deps = await service.departments(session)
    return web.json_response([{"id": d.id, "name": d.name} for d in deps])


# --- Vazifalar (TZ §10.2) -------------------------------------------------------------------

async def _visible(session, request, task: VazifaTask | None) -> VazifaTask:
    """Vazifa id bo'yicha so'rov: huquqqa mos kelmasa — 403 (TZ §10.1)."""
    if task is None:
        raise _err(404, "not_found")
    scope = await service.visible_scope(session, request["me"])
    if scope is not None and not await session.scalar(select(VazifaAssignee.id).where(
            VazifaAssignee.task_id == task.id, VazifaAssignee.employee_id.in_(scope)).limit(1)):
        raise _err(403, "forbidden")
    return task


def _ball_for(task_id: int, scores: dict, scope: set[int] | None, hidden: bool) -> float | None:
    if hidden:
        return None
    return logic.round_ball(sum(v for (t, e), v in scores.items() if t == task_id and (scope is None or e in scope)))


async def _items(session, tasks: list[VazifaTask], scope: set[int] | None, now: datetime) -> list[dict]:
    ids = [t.id for t in tasks]
    active = await service.active_map(session, ids)
    scores = await service.penalty_sums(session, ids)
    deps = await service.dept_names(session)
    silent = await service.silent_departments(session) if scope is not None else set()
    creators = await service.names(session, {t.creator_id for t in tasks})
    out = []
    for t in tasks:
        out.append({
            "id": t.id, "title": t.title, "status": t.status, "status_label": logic.STATUS_LABELS[t.status],
            "overdue": logic.is_overdue(t.status, t.deadline, now), "deadline": t.deadline.isoformat(),
            "deadline_text": fmt_dt(t.deadline),
            "left_text": fmt_left(t.deadline, now) if t.status in OPEN_STATUSES else "",
            "department": deps.get(t.department_id, "Bo'limsiz (ofis)") if t.department_id else "Bo'limsiz (ofis)",
            "assignees": [{"id": e.id, "name": e.full_name} for a, e in active.get(t.id, [])],
            "creator": creators.get(t.creator_id, "?"),
            "ball": _ball_for(t.id, scores, scope, t.department_id in silent),
        })
    return out


@routes.get("/api/tasks")
async def tasks(request):
    """?status=open|overdue|review|refused|done|cancelled&department_id=&employee_id=&mine=given&q=&month="""
    qs = request.query
    status = qs.get("status", "open")
    if status not in STATUS_FILTERS:
        raise _err(400, "status")
    now = service.utcnow()
    async with async_session() as session:
        scope = await service.visible_scope(session, request["me"])
        query = select(VazifaTask)
        cond = service.scope_filter(scope)
        if cond is not None:
            query = query.where(cond)
        if status == "open":
            query = query.where(VazifaTask.status.in_(OPEN_STATUSES))
        elif status == "overdue":
            query = query.where(VazifaTask.status.in_(RUNNING_STATUSES), VazifaTask.deadline < now)
        else:
            query = query.where(VazifaTask.status.in_(STATUS_FILTERS[status]))
        if qs.get("department_id"):
            dep = _int(qs["department_id"], "department_id")
            query = query.where(VazifaTask.department_id.is_(None) if dep == 0 else VazifaTask.department_id == dep)
        if qs.get("employee_id"):
            query = query.where(VazifaTask.id.in_(select(VazifaAssignee.task_id).where(
                VazifaAssignee.employee_id == _int(qs["employee_id"], "employee_id"))))
        if qs.get("mine") == "given":
            query = query.where(VazifaTask.creator_id == request["me"].id)
        if qs.get("q", "").strip():
            term = qs["q"].strip().lstrip("#")[:100]
            like = VazifaTask.title.ilike("%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
            query = query.where(or_(like, VazifaTask.id == int(term)) if term.isdigit() and len(term) < 10 else like)
        if qs.get("month"):
            try:
                start, end = logic.local_month_bounds(logic.parse_month(qs["month"]))
            except ValueError:
                raise _err(400, "month")
            query = query.where(VazifaTask.created_at >= start, VazifaTask.created_at < end)
        order = (VazifaTask.closed_at.desc().nulls_last(),) if status in ("done", "cancelled") else (VazifaTask.deadline,)
        rows = list(await session.scalars(query.order_by(*order, VazifaTask.id.desc()).limit(LIST_LIMIT)))
        return web.json_response(await _items(session, rows, scope, now))


def _ts(dt: datetime | None) -> str | None:
    return fmt_dt(dt) if dt else None


def _event_text(ev: VazifaEvent, who: dict[int, str]) -> str:
    d = ev.data or {}
    label = logic.EVENT_LABELS.get(ev.kind, ev.kind)
    name = who.get(d.get("employee_id"), "")
    if ev.kind in ("delivered", "auto_accepted"):
        return f"{label} — {name}"
    if ev.kind in ("refused", "returned", "cancelled") and d.get("reason"):
        return f"{label}{f' ({name})' if ev.kind == 'refused' else ''}. Sabab: {d['reason']}"
    if ev.kind == "reassigned":
        return f"{label} → {name}" + (" (o'zi oldi)" if d.get("self") else "")
    if ev.kind == "delegated":
        return f"{label} → {', '.join(who.get(i, '?') for i in d.get('employees', []))}"
    if ev.kind == "created":
        return f"{label} → {name}"
    if ev.kind == "deadline_changed":
        try:
            return f"{label}: {fmt_dt(datetime.fromisoformat(d['old']))} → {fmt_dt(datetime.fromisoformat(d['new']))}"
        except (KeyError, ValueError):
            return label
    if ev.kind == "penalty_cancelled":
        return f"{label} — {name}: {fmt_ball(d.get('score', 0))}"
    return label


@routes.get("/api/tasks/{id:\\d+}")
async def task_detail(request):
    me_ = request["me"]
    now = service.utcnow()
    async with async_session() as session:
        task = await _visible(session, request, await session.get(VazifaTask, int(request.match_info["id"])))
        scope = await service.visible_scope(session, me_)
        hidden = scope is not None and await service.is_silent(session, task.department_id)
        rows = list(await session.scalars(select(VazifaAssignee).where(VazifaAssignee.task_id == task.id)
                                          .order_by(VazifaAssignee.id)))
        events = list(await session.scalars(select(VazifaEvent).where(VazifaEvent.task_id == task.id)
                                            .order_by(VazifaEvent.at, VazifaEvent.id)))
        media = await service.task_media(session, task.id)
        pens = list(await session.scalars(select(VazifaPenalty).where(VazifaPenalty.task_id == task.id)
                                          .order_by(VazifaPenalty.month, VazifaPenalty.employee_id)))
        ids = {r.employee_id for r in rows} | {e.actor_id for e in events} | {task.creator_id}
        ids |= {i for e in events for i in ([e.data.get("employee_id")] + list(e.data.get("employees", [])))
                if isinstance(i, int)}
        ids |= {p.cancelled_by for p in pens}
        who = await service.names(session, ids)
        scores = await service.penalty_sums(session, [task.id])
        hours = await service.late_by_employee(session, task, now) if task.status in RUNNING_STATUSES else {}
        dept = await service.department_name(session, task.department_id)
    final_hours = {p.employee_id: p.hours for p in pens}
    return web.json_response({
        "id": task.id, "title": task.title, "description": task.description, "status": task.status,
        "status_label": logic.STATUS_LABELS[task.status], "overdue": logic.is_overdue(task.status, task.deadline, now),
        "deadline_text": fmt_dt(task.deadline),
        "left_text": fmt_left(task.deadline, now) if task.status in OPEN_STATUSES else "",
        "created_text": fmt_dt(task.created_at), "closed_text": _ts(task.closed_at), "department": dept,
        "creator": who.get(task.creator_id, "?"),
        "can_control": service.can_manage(me_, task) and task.status in OPEN_STATUSES and me_.role != "observer",
        "ball_hidden": hidden,
        "penalty_choice": None if hidden or task.penalty_ball is None
        else logic.penalty_label(task.penalty_ball, task.penalty_sum),
        "assignees": [{
            "employee_id": r.employee_id, "name": who.get(r.employee_id, "?"), "kind": KIND_LABELS.get(r.kind, r.kind),
            "active": r.removed_at is None, "assigned_text": _ts(r.assigned_at), "delivered_text": _ts(r.delivered_at),
            "accepted_text": _ts(r.accepted_at), "refused_text": _ts(r.refused_at), "refuse_reason": r.refuse_reason,
            "removed_text": _ts(r.removed_at),
            "hours": hours.get(r.employee_id, final_hours.get(r.employee_id, 0)),
            "ball": None if hidden else scores.get((task.id, r.employee_id), 0.0),
        } for r in rows if scope is None or r.employee_id in scope or r.removed_at is None],
        "media": [{"id": m.id, "purpose": m.purpose, "file_type": m.file_type} for m in media],
        "events": [{"at_text": fmt_dt(e.at), "actor": who.get(e.actor_id, "Tizim") if e.actor_id else (e.data or {}).get("by") or "Tizim",
                    "text": _event_text(e, who)} for e in events],
        "penalties": [] if hidden else [{
            "id": p.id, "employee": who.get(p.employee_id, "?"), "month": logic.month_label(p.month),
            "score": p.score, "amount": p.amount, "hours": p.hours, "cancelled": p.cancelled_at is not None,
            "cancelled_by": who.get(p.cancelled_by) if p.cancelled_by else None,
            "can_cancel": me_.role == "admin" and p.cancelled_at is None and (p.score < 0 or p.amount > 0),
        } for p in pens if scope is None or p.employee_id in scope],
    })


@routes.post("/api/tasks/{id:\\d+}/controls")
async def task_controls(request):
    """Boshqaruv kartasini so'ragan odamning chatiga yuboradi (creator yoki admin) — TZ §10.2."""
    me_ = request["me"]
    now = service.utcnow()
    async with async_session() as session:
        task = await session.get(VazifaTask, int(request.match_info["id"]))
        if task is None:
            raise _err(404, "not_found")
        if not service.can_manage(me_, task):
            raise _err(403, "forbidden")
        if task.status not in OPEN_STATUSES:
            raise _err(409, "closed")
        dept = await service.department_name(session, task.department_id)
        people = [e.full_name for a, e in (await service.active_map(session, [task.id])).get(task.id, [])]
    bot = request.config_dict.get("bot")
    if bot is None or not me_.telegram_id or not await jobs.send(
            bot, me_.telegram_id, jobs.controls_text(task, dept, people, now), reply_markup=jobs.controls_kb(task)):
        raise _err(409, "blocked")
    return web.json_response({"ok": True})


# --- Media (TZ §10.4) -------------------------------------------------------------------------

_CT = {"photo": "image/jpeg", "video": "video/mp4", "video_note": "video/mp4", "voice": "audio/ogg",
       "audio": "audio/mpeg", "animation": "video/mp4"}


@routes.get("/api/media/{id:\\d+}")
async def media_file(request):
    async with async_session() as session:
        m = await session.get(VazifaMedia, int(request.match_info["id"]))
        if m is None:
            raise _err(404, "not_found")
        await _visible(session, request, await session.get(VazifaTask, m.task_id))
    if m.file_size and m.file_size > MAX_FILE:
        raise _err(413, "too_big")
    bot = request.config_dict.get("bot")
    try:
        f = await bot.get_file(m.file_id)
    except TelegramBadRequest as exc:
        if "too big" in str(exc).lower():
            raise _err(413, "too_big")
        logger.warning("media %s: get_file xato: %s", m.id, exc)
        raise _err(404, "not_found")
    if f.file_size and f.file_size > MAX_FILE:
        raise _err(413, "too_big")
    data = await bot.download_file(f.file_path)
    ctype = mimetypes.guess_type(f.file_path or "")[0] or _CT.get(m.file_type, "application/octet-stream")
    return web.Response(body=data.read(), content_type=ctype, headers={"Cache-Control": "private, max-age=3600"})


# --- Bosh sahifa va statistika (TZ §10.3) ---------------------------------------------------------

@routes.get("/api/dashboard")
async def dashboard(request):
    _sees_all(request)
    now = service.utcnow()
    async with async_session() as session:
        data = await service.overview(session, now)
        s = await service.get_settings(session)
        open_ = data["open"]
        overdue = sorted((t for t in open_ if logic.is_overdue(t.status, t.deadline, now)), key=lambda t: t.deadline)
        refused = [t for t in open_ if t.status == REFUSED]
        stale = []
        if s.review_remind_hours > 0:
            for t in (t for t in open_ if t.status == REVIEW):
                since = await service.review_started_at(session, t.id)
                if since and (now - since).total_seconds() >= s.review_remind_hours * 3600:
                    stale.append((t, int((now - since).total_seconds() // 3600)))
        items = {i["id"]: i for i in await _items(session, overdue + refused + [t for t, _ in stale], None, now)}
    return web.json_response({
        "tiles": {"open": len(open_), "overdue": len(overdue), "review": sum(1 for t in open_ if t.status == REVIEW),
                  "refused": len(refused), "closed_today": sum(data["closed_today"].values())},
        "attention": [dict(items[t.id], reason=f"🔴 {fmt_left(t.deadline, now)}") for t in overdue]
        + [dict(items[t.id], reason="❌ rad etildi — qaror kutilmoqda") for t in refused]
        + [dict(items[t.id], reason=f"📷 {h} soatdan beri tekshiruvda") for t, h in stale],
    })


@routes.get("/api/stats")
async def stats(request):
    """Oy bo'yicha xodimlar (TZ §10.3): berilgan, o'z vaqtida, kechikib yopilgan, ochiq,
    rad etgan, jami ball. Eng ko'p jarima yuqorida. Bo'limlar bo'yicha jami."""
    _sees_all(request)
    current = logic.local_now().date().replace(day=1)
    try:
        month = logic.parse_month(request.query["month"]) if request.query.get("month") else current
    except ValueError:
        raise _err(400, "month")
    start, end = logic.local_month_bounds(month)
    async with async_session() as session:
        tasks_ = {t.id: t for t in await session.scalars(
            select(VazifaTask).where(VazifaTask.created_at >= start, VazifaTask.created_at < end))}
        rows = list((await session.execute(select(VazifaAssignee.task_id, VazifaAssignee.employee_id,
                                                  VazifaAssignee.refused_at)
                                           .where(VazifaAssignee.task_id.in_(list(tasks_) or [0])))).tuples())
        hours = dict(((t, e), h) for t, e, h in (await session.execute(
            select(VazifaPenalty.task_id, VazifaPenalty.employee_id, func.max(VazifaPenalty.hours))
            .where(VazifaPenalty.task_id.in_(list(tasks_) or [0]))
            .group_by(VazifaPenalty.task_id, VazifaPenalty.employee_id))).tuples())
        refused = dict((await session.execute(
            select(VazifaAssignee.employee_id, func.count()).where(VazifaAssignee.refused_at >= start,
                                                                   VazifaAssignee.refused_at < end)
            .group_by(VazifaAssignee.employee_id))).all())
        pen_emp = list((await session.execute(
            select(VazifaPenalty.employee_id, func.sum(VazifaPenalty.score), func.sum(VazifaPenalty.amount))
            .where(VazifaPenalty.month == month, VazifaPenalty.cancelled_at.is_(None))
            .group_by(VazifaPenalty.employee_id))).tuples())
        balls = {e: s for e, s, _ in pen_emp}
        amounts = {e: int(a or 0) for e, _, a in pen_emp}
        pen_dep = list((await session.execute(
            select(VazifaTask.department_id, func.sum(VazifaPenalty.score), func.sum(VazifaPenalty.amount))
            .join(VazifaTask, VazifaTask.id == VazifaPenalty.task_id)
            .where(VazifaPenalty.month == month, VazifaPenalty.cancelled_at.is_(None))
            .group_by(VazifaTask.department_id))).tuples())
        dep_balls = {d: s for d, s, _ in pen_dep}
        dep_amounts = {d: int(a or 0) for d, _, a in pen_dep}
        deps = await service.dept_names(session)
        emp_rows = {e.id: e for e in await session.scalars(select(Employee).where(
            Employee.id.in_({e for _, e, _ in rows} | set(refused) | set(balls) or {0})))}
    per: dict[int, dict] = {}

    def acc(emp_id):
        return per.setdefault(emp_id, {"given": 0, "on_time": 0, "late": 0, "open": 0, "refused": 0, "ball": 0.0,
                                       "amount": 0})

    seen = set()
    for task_id, emp_id, refused_at in rows:
        if refused_at is not None or (task_id, emp_id) in seen:
            continue
        seen.add((task_id, emp_id))
        t, a = tasks_[task_id], acc(emp_id)
        a["given"] += 1
        if t.status == logic.DONE:
            a["late" if hours.get((task_id, emp_id), 0) else "on_time"] += 1
        elif t.status in OPEN_STATUSES:
            a["open"] += 1
    for emp_id, n in refused.items():
        acc(emp_id)["refused"] = n
    for emp_id, s in balls.items():
        acc(emp_id)["ball"] = logic.round_ball(s or 0)
        acc(emp_id)["amount"] = amounts.get(emp_id, 0)
    people = [dict(v, id=k, name=emp_rows[k].full_name if k in emp_rows else "?",
                   department=deps.get(emp_rows[k].department_id, "") if k in emp_rows else "")
              for k, v in per.items()]
    people.sort(key=lambda p: (p["ball"], -p["late"], -p["open"], p["name"]))
    dep_tot: dict = {}
    for t in tasks_.values():
        d = dep_tot.setdefault(t.department_id, {"given": 0, "on_time": 0, "late": 0, "open": 0, "cancelled": 0})
        d["given"] += 1
        if t.status == logic.DONE:
            late = any(hours.get((t.id, e), 0) for tid, e, r in rows if tid == t.id and r is None)
            d["late" if late else "on_time"] += 1
        elif t.status in OPEN_STATUSES:
            d["open"] += 1
        else:
            d["cancelled"] += 1
    for dep in dep_balls:
        dep_tot.setdefault(dep, {"given": 0, "on_time": 0, "late": 0, "open": 0, "cancelled": 0})
    departments_ = [dict(v, name=deps.get(k, "Bo'limsiz (ofis)") if k else "Bo'limsiz (ofis)",
                         ball=logic.round_ball(dep_balls.get(k) or 0), amount=dep_amounts.get(k, 0))
                    for k, v in dep_tot.items()]
    departments_.sort(key=lambda d: (d["ball"], d["name"]))
    return web.json_response({"month": month.strftime("%Y-%m"), "current": current.strftime("%Y-%m"),
                              "label": logic.month_label(month), "people": people, "departments": departments_})


@routes.post("/api/penalties/{id:\\d+}/cancel")
@routes.post("/api/internal/penalties/{id:\\d+}/cancel")  # web panel
async def cancel_penalty(request):
    """Faqat admin (TZ §7.7). kpi_logs'dan o'chiriladi, oylik kuni qayta hisoblanadi, xodimga xabar."""
    _admin(request)
    me_ = request["me"]
    async with async_session() as session:
        row = await session.get(VazifaPenalty, int(request.match_info["id"]))
        if row is None:
            raise _err(404, "not_found")
        task = await service.lock_task(session, row.task_id)  # sync_penalties bilan bir vaqtda emas
        await session.refresh(row)
        if row.cancelled_at is not None or (row.score >= 0 and not row.amount):  # faqat summali ham bekor bo'ladi
            raise _err(409, "nothing_to_cancel")
        await service.cancel_penalty(session, row, me_)
        await session.commit()
        emp = await session.get(Employee, row.employee_id)
        silent = await service.is_silent(session, task.department_id)
    logger.info("vazifa jarima bekor qilindi: #%s xodim %s %s ball (admin %s)", task.id, emp.id, row.score, me_.id)
    bot = request.config_dict.get("bot")
    if bot and emp.telegram_id and not silent:
        await jobs.send(bot, emp.telegram_id,
                        f"✅ #{task.id} bo'yicha jarima ({logic.penalty_text(row.score, row.amount)}) bekor qilindi "
                        f"({logic.escape(me_.full_name)})")
    return web.json_response({"ok": True})


# --- Sozlamalar va guruhlar (TZ §9, §10.5) ----------------------------------------------------

@routes.get("/api/settings")
@routes.get("/api/internal/settings")  # web panel
async def get_settings(request):
    _admin(request)
    async with async_session() as session:
        return web.json_response(service.settings_dict(await service.get_settings(session)))


@routes.put("/api/settings")
@routes.put("/api/internal/settings")  # web panel
async def put_settings(request):
    _admin(request)
    data = await _body(request)
    async with async_session() as session:
        s = await session.get(VazifaSettings, 1, with_for_update=True)
        old = service.settings_dict(s)
        try:
            new = logic.check_settings(data, old)
        except ValueError as exc:
            raise _err(400, f"bad_{exc}")
        for k, v in new.items():
            setattr(s, k, v)
        await session.commit()
    logger.info("vazifa sozlamalari o'zgardi: %s (xodim %s)", new, request["me"].id)
    bot = request.config_dict.get("bot")
    if new["stats_times"] != old["stats_times"] and bot is not None and jobs.SCHEDULER is not None:
        jobs.reschedule_stats(bot, new["stats_times"])
    return web.json_response(new)


@routes.get("/api/groups")
@routes.get("/api/internal/groups")  # web panel
async def groups(request):
    _admin(request)
    async with async_session() as session:
        rows = list(await session.scalars(select(VazifaGroup).order_by(VazifaGroup.created_at)))
        deps = await service.dept_names(session)
    return web.json_response([{"id": g.id, "title": g.title, "department": deps.get(g.department_id, "?")
                               if g.department_id else "Umumiy (hamma bo'lim)"} for g in rows])


@routes.delete("/api/groups/{id:\\d+}")
@routes.delete("/api/internal/groups/{id:\\d+}")  # web panel
async def delete_group(request):
    _admin(request)
    async with async_session() as session:
        await session.execute(delete(VazifaGroup).where(VazifaGroup.id == int(request.match_info["id"])))
        await session.commit()
    return web.json_response({"ok": True})


async def _index(request):
    return web.FileResponse(PUBLIC / "index.html")


def create_app(bot=None, bot_username: str = "") -> web.Application:
    # 15 MB: web paneldan vazifa fayli (10 MB) base64 bilan keladi; Mini App so'rovlari kichik
    app = web.Application(middlewares=[no_cache, auth], client_max_size=15 * 1024 * 1024)
    app["bot"] = bot  # handlerlarda: request.config_dict["bot"] (request.app["bot"] EMAS)
    app["bot_username"] = bot_username
    app.add_routes(routes)
    app.add_routes(panel.routes)  # web panel: vazifa berish/boshqarish
    app.router.add_get("/", _index)  # add_static "/" ga index.html bermaydi
    app.router.add_static("/", PUBLIC, show_index=False)
    return app


async def run(bot, bot_username: str) -> None:
    runner = web.AppRunner(create_app(bot, bot_username))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", settings.port).start()
    logger.info("Mini App :%s da ishlayapti", settings.port)
