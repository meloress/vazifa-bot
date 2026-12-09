"""Web panel -> vazifa berish va boshqarish (`panel.py`, `/api/internal/*`): tekshiruvlar (bazasiz) +
uchidan-uchigacha (lokal Postgres, soxta Telegram — test_flow yordamchilari).

    set TEST_DATABASE_URL=postgresql://postgres:@127.0.0.1:PORT/vz_test
    python tests/test_panel.py
"""

import asyncio
import base64
from datetime import timedelta

import test_flow as tf  # noqa: E402  (TEST_DATABASE_URL yo'q bo'lsa — o'sha yerda SKIP)
import aiohttp
from aiogram.methods import CopyMessages
from aiogram.types import PhotoSize
from aiohttp import web
from sqlalchemy import select, text

import db
import logic
import panel
import service
import webapp
from db import VazifaAssignee, VazifaTask

fs = tf.fs


def check_pure(now):
    ok = {"title": "Stol yig'ish", "dep": "kroy", "assignee_id": 5,
          "deadline": (now + timedelta(hours=5)).isoformat(), "penalty_ball": 1, "penalty_sum": 0}
    form = panel.check_new_task(ok, now)
    assert form["title"] == "Stol yig'ish" and form["penalty_ball"] == 1.0 and form["file"] is None, form
    bad = [({"title": "ab"}, "Vazifa nomi"), ({"dep": "x"}, "Bo'lim"), ({"assignee_id": None}, "Kimga"),
           ({"assignee_id": "5"}, "Kimga"), ({"deadline": (now - timedelta(minutes=1)).isoformat()}, "o'tib"),
           ({"deadline": (now + timedelta(days=400)).isoformat()}, "bir yil"),
           ({"deadline": "2026-12-10T10:00"}, "noto'g'ri"), ({"penalty_ball": 4}, "bali"),
           ({"penalty_ball": True}, "bali"), ({"penalty_sum": 1000}, "summasi"),
           ({"text": "x" * (panel.jobs.DESC_LIMIT + 1)}, "Izoh"),
           ({"file": {"name": "a", "data": "@@@"}}, "Fayl"), ({"file": {"name": "a", "data": ""}}, "Fayl"),
           ({"file": {"name": "a", "data": base64.b64encode(b"x" * (panel.MAX_PANEL_FILE + 1)).decode()}}, "10 MB")]
    for patch, needle in bad:
        got = panel.check_new_task({**ok, **patch}, now)
        assert isinstance(got, str) and needle in got, (patch, got)
    assert isinstance(panel.check_new_task({**ok, "dep": "all", "assignee_id": None}, now), dict)
    assert panel.check_reason("  a   b  c ") == "a b c" and panel.check_reason("ab") is None
    assert panel.check_reason(5) is None and panel.check_reason("x" * 501) is None


async def main():
    async with db.engine.begin() as conn:
        for stmt in tf.TRELLO_DDL.split(";"):
            if stmt.strip():
                await conn.execute(text(stmt))
    await db.init_db()
    now = service.utcnow()
    check_pure(now)

    app = webapp.create_app(bot=tf.bot)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="127.0.0.1", port=0)
    await site.start()
    url = f"http://127.0.0.1:{runner.addresses[0][1]}/api/internal"
    key = {webapp.INTERNAL_HEADER: webapp.internal_key(tf.URL)}
    later = lambda **kw: (now + timedelta(**kw)).isoformat()  # noqa: E731
    base = {"actor_id": 2, "title": "Stol yig'ish", "text": "Stol yig'ish\n2 ta", "dep": "kroy", "assignee_id": 5,
            "deadline": later(hours=5), "penalty_ball": 1, "penalty_sum": 50000}
    try:
        async with aiohttp.ClientSession() as s:
            async def call(method, path, body=None, headers=key):
                async with s.request(method, url + path, json=body, headers=headers) as r:
                    return r.status, await r.json()

            assert (await call("GET", "/options", headers={}))[0] == 403
            st, opt = await call("GET", "/options")
            kroy = next(d for d in opt["departments"] if d["key"] == "kroy")
            assert {p["id"]: p["kind"] for p in kroy["people"]} == {4: "brigadier", 5: "direct", 6: "direct",
                                                                   7: "direct", 10: "direct"}, kroy
            assert next(p for p in kroy["people"] if p["id"] == 7)["opened"] is False
            assert opt["balls"] == logic.PENALTY_BALLS and opt["sums"] == logic.PENALTY_SUMS

            # kimning nomidan — bog'lanmagan/faol emas login vazifa bera olmaydi
            assert (await call("POST", "/tasks", {**base, "actor_id": None}))[0] == 409
            assert (await call("POST", "/tasks", {**base, "actor_id": 999}))[0] == 409
            assert (await call("POST", "/tasks", {**base, "title": "x"})) == (400, {"error": "Vazifa nomi 3–200 belgi bo'lsin"})
            # tanlangan bo'limda yo'q xodim (Raspil) — rad
            assert (await call("POST", "/tasks", {**base, "assignee_id": 8}))[0] == 409

            st, res = await call("POST", "/tasks", base)
            assert st == 201 and res["failed"] == [], res
            t1 = res["ids"][0]
            task = await tf.one(VazifaTask, t1)
            assert (task.creator_id, task.department_id, task.penalty_ball, task.penalty_sum) == (2, 1, 1.0, 50000)
            rows = (await tf.q(select(VazifaAssignee).where(VazifaAssignee.task_id == t1)))
            assert [(r[0].employee_id, r[0].kind, r[0].delivered_at is not None) for r in rows] == [(5, "direct", True)]
            assert any("Stol yig'ish" in (t or "") for t in fs.texts(104)), "ijrochiga karta bormadi"

            # brigadir tugmasi — kind=brigadier (chatdagi "👷 Brigadir" kabi)
            st, res = await call("POST", "/tasks", {**base, "assignee_id": 4})
            assert st == 201
            rows = await tf.q(select(VazifaAssignee.kind).where(VazifaAssignee.task_id == res["ids"][0]))
            assert rows == [("brigadier",)]

            # ochmagan xodim — yaratiladi, "failed"da ko'rinadi
            st, res = await call("POST", "/tasks", {**base, "assignee_id": 7})
            assert st == 201 and res["failed"] == ["Xurshid Ochmagan"], res

            # fayl: avval vazifa berganning chatiga, keyin ijrochiga nusxa
            fs.calls.clear()
            plain = fs.make_request

            async def with_photo(bot, method, timeout=None):  # haqiqiy Telegram kabi: yuborilgan rasm qaytadi
                out = await plain(bot, method, timeout)
                if type(method).__name__ == "SendPhoto":
                    out = out.model_copy(update={"photo": [PhotoSize(file_id="webph", file_unique_id="wu", width=1,
                                                                     height=1, file_size=8)]})
                return out
            fs.make_request = with_photo
            png ={"name": "chizma.png", "mime": "image/png", "data": base64.b64encode(b"\x89PNG....").decode()}
            st, res = await call("POST", "/tasks", {**base, "file": png})
            assert st == 201, res
            sent = [c for c in fs.calls if type(c).__name__ == "SendPhoto"]
            assert len(sent) == 1 and sent[0].chat_id == 101, sent
            copies = [c for c in fs.calls if isinstance(c, CopyMessages) and c.chat_id == 104]
            assert copies and copies[0].from_chat_id == 101, "fayl ijrochiga nusxalanmadi"
            media = await tf.q(select(db.VazifaMedia.file_id).where(db.VazifaMedia.task_id == res["ids"][0]))
            assert media == [("webph",)], media
            fs.make_request = plain
            # fayl, lekin vazifa beruvchi botni ochmagan — rad, vazifa yaratilmaydi
            n = len(await tf.q(select(VazifaTask.id)))
            st, res = await call("POST", "/tasks", {**base, "actor_id": 7, "file": png})
            assert st == 409 and "botni ochgan" in res["error"], res
            assert len(await tf.q(select(VazifaTask.id))) == n

            # boshqarish
            assert (await call("POST", "/tasks/99999/cancel", {"actor_id": 2, "reason": "kerak emas"}))[0] == 404
            assert (await call("POST", f"/tasks/{t1}/cancel", {"actor_id": 2, "reason": "x"}))[0] == 400
            assert (await call("POST", f"/tasks/{t1}/deadline", {"actor_id": 2, "deadline": later(hours=-1)}))[0] == 400
            assert (await call("POST", f"/tasks/{t1}/deadline", {"actor_id": 2, "deadline": later(hours=30)})) \
                == (200, {"ok": True})
            assert abs(((await tf.one(VazifaTask, t1)).deadline - (now + timedelta(hours=30))).total_seconds()) < 1
            assert any("muddati o'zgardi" in (t or "") for t in fs.texts(104))
            # panelda huquqni panel hal qiladi: vazifani bermagan, admin bo'lmagan login ham boshqaradi
            assert (await call("POST", f"/tasks/{t1}/deadline", {"actor_id": 9, "deadline": later(hours=30)})) \
                == (200, {"ok": True})
            # qabul — faqat tekshiruvdagi vazifa
            st, res = await call("POST", f"/tasks/{t1}/approve", {"actor_id": 2})
            assert st == 409 and res["error"] == logic.already_text(logic.SENT), res
            # boshqaga: boshqa bo'lim xodimi — rad; o'z bo'limidan — o'tadi
            assert (await call("POST", f"/tasks/{t1}/reassign", {"actor_id": 2, "dep": "kroy", "employee_id": 8}))[0] == 409
            assert (await call("POST", f"/tasks/{t1}/reassign", {"actor_id": 2, "dep": "kroy", "employee_id": 6})) \
                == (200, {"ok": True})
            active = await tf.q(select(VazifaAssignee.employee_id).where(
                VazifaAssignee.task_id == t1, VazifaAssignee.removed_at.is_(None)))
            assert active == [(6,)], active
            assert any("boshqa xodimga berildi" in (t or "") for t in fs.texts(104))
            # o'sha xodimga qayta — rad (allaqachon ijrochi)
            assert (await call("POST", f"/tasks/{t1}/reassign", {"actor_id": 2, "dep": "kroy", "employee_id": 6}))[0] == 409

            # tekshiruvdagi vazifa: qaytarish, keyin qabul
            async with db.async_session() as ss:
                await ss.execute(text(f"UPDATE vazifa_tasks SET status = '{logic.REVIEW}' WHERE id = {t1}"))
                await ss.commit()
            assert (await call("POST", f"/tasks/{t1}/back", {"actor_id": 2, "reason": "rasm yo'q"})) == (200, {"ok": True})
            assert (await tf.one(VazifaTask, t1)).status == logic.ACCEPTED
            assert any("qaytarildi" in (t or "") and "rasm yo'q" in (t or "") for t in fs.texts(105))
            async with db.async_session() as ss:
                await ss.execute(text(f"UPDATE vazifa_tasks SET status = '{logic.REVIEW}' WHERE id = {t1}"))
                await ss.commit()
            assert (await call("POST", f"/tasks/{t1}/approve", {"actor_id": 2})) == (200, {"ok": True})
            assert (await tf.one(VazifaTask, t1)).status == logic.DONE
            # yopilgan — bekor qilinmaydi
            assert (await call("POST", f"/tasks/{t1}/cancel", {"actor_id": 2, "reason": "kerak emas"}))[0] == 409

            # bekor qilish
            st, res = await call("POST", "/tasks", base)
            t2 = res["ids"][0]
            assert (await call("POST", f"/tasks/{t2}/cancel", {"actor_id": 2, "reason": "kerak emas"})) == (200, {"ok": True})
            assert (await tf.one(VazifaTask, t2)).status == logic.CANCELLED
            assert any("bekor qilindi" in (t or "") for t in fs.texts(104))

            # barchaga — har faol xodimga alohida (o'zidan tashqari)
            n_active = len(await tf.q(select(db.Employee.id).where(db.Employee.is_active.is_(True))))
            st, res = await call("POST", "/tasks", {**base, "actor_id": 1, "dep": "all", "assignee_id": None})
            assert st == 201 and len(res["ids"]) == n_active - 1, res

            # sozlamalar va guruhlar — Mini App'ning o'sha handlerlari
            st, cur = await call("GET", "/settings")
            assert st == 200 and "deadline_presets" in cur
            st, new = await call("PUT", "/settings", {"review_remind_hours": cur["review_remind_hours"] + 1})
            assert st == 200 and new["review_remind_hours"] == cur["review_remind_hours"] + 1
            assert (await call("GET", "/groups")) == (200, [])
    finally:
        await runner.cleanup()
        await tf.bot.session.close()
    print("test_panel: OK")


if __name__ == "__main__":
    asyncio.run(main())
