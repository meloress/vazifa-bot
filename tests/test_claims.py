"""Montajchi da'vosi (3-modul, 2026-12-02): Ustanovka xodimi kamchilik yuboradi -> ko'rib chiquvchi (observer)
aybdorni tanlaydi -> oddiy vazifa; yoki asossiz. Kodeks: dostavkadan 3 soat o'tsa — "kech" belgisi.

    set TEST_DATABASE_URL=postgresql://postgres:@127.0.0.1:PORT/vz_test
    python tests/test_claims.py

test_flow.py ning yordamchilari (soxta Telegram, soat) qayta ishlatiladi; baza noldan quriladi.
Trello o'rniga `trello.delivered_at` almashtiriladi (tarmoq yo'q).
"""

import asyncio
from datetime import timedelta

import test_flow as tf  # noqa: E402  (TEST_DATABASE_URL yo'q bo'lsa — o'sha yerda SKIP)
from aiogram.methods import AnswerCallbackQuery, CopyMessages
from sqlalchemy import select, text

import db
import handlers
import service
import trello
from db import VazifaAssignee, VazifaClaim, VazifaTask, async_session

fs, cb, msg, q, one, settle = tf.fs, tf.cb, tf.msg, tf.q, tf.one, tf.settle
DELIVERED = [None]


async def fake_delivered(order, before):
    return DELIVERED[0]


trello.delivered_at = fake_delivered


async def sql(stmt):
    async with async_session() as s:
        for part in stmt.split(";"):
            await s.execute(text(part))
        await s.commit()


def alerts():
    return [c.text for c in fs.calls if isinstance(c, AnswerCallbackQuery) and c.show_alert]


async def claim(cid):
    return await one(VazifaClaim, cid)


async def main():
    async with db.engine.begin() as conn:
        for stmt in tf.TRELLO_DDL.split(";"):
            if stmt.strip():
                await conn.execute(text(stmt))
    await db.init_db()
    await sql("INSERT INTO departments (id, name, module) VALUES (9, 'Ustanovka', 'fasad_sex')")
    await sql("INSERT INTO employees (id, telegram_id, full_name, phone_number, role, department_id) VALUES "
              "(20, 120, 'Montajchi Mansur', '+998930000120', 'worker', 9), "
              "(21, 121, 'Ustanovka Brigadir', '+998930000121', 'brigadier', NULL)")
    await sql("INSERT INTO brigades (id, name, department_id, brigadier_id) VALUES (3, 'Ustanovka brigada', 9, 21)")
    for tg in (100, 101, 102, 104, 120, 121):
        await msg(tg, text="/start")
    async with async_session() as s:
        m, b, w = [await s.get(db.Employee, i) for i in (20, 21, 5)]
        assert await service.is_installer(s, m) and await service.is_installer(s, b)  # bo'lim / boshqargan brigada
        assert not await service.is_installer(s, w)
        assert await service.is_creator(s, b) and not await service.is_creator(s, m)
        assert [e.id for e in await service.claim_reviewers(s)] == [3]  # observer (Bahrom)

    # ---- 1. Montajchi (vazifa bera olmaydi): da'vo, raqam matnda, 3 soatdan kech --------------------
    assert await service.packing_summary("2239") is None  # upakovka jadvallari hali yo'q — yiqilmaydi
    fs.clear()
    await msg(120, photo=True, caption="2239 shkaf eshigi singan")
    assert fs.texts(120)[-1] == "Obyektdagi kamchilik — da'vo sifatida yuboramizmi?"
    assert fs.buttons(120) == ["vz:cl", "vz:new:no"]
    await cb(120, "vz:cl")
    assert fs.last(120).text == "Zakaz 2239 — kamchilik turi?"
    assert fs.buttons(120) == ["vz:ck:miss", "vz:ck:broken", "vz:ck:wrong", "vz:ck:other", "vz:x"]
    DELIVERED[0] = tf.NOW[0] - timedelta(hours=4)
    await cb(120, "vz:ck:broken")
    c1 = await claim(1)
    assert (c1.order_number, c1.kind, c1.late, c1.status, c1.employee_id) == ("2239", "broken", True, "new", 20)
    assert c1.text == "2239 shkaf eshigi singan" and len(c1.media) == 1 and c1.source_chat_id == 120
    copies = [c for c in fs.calls if isinstance(c, CopyMessages)]
    assert [(c.chat_id, c.from_chat_id) for c in copies] == [(102, 120)]  # foto ko'rib chiquvchiga, adminga emas
    card = fs.last(102).text
    assert card.startswith("⚠️ <b>Da'vo #1</b> · zakaz 2239") and "Turi: Singan / shikastlangan" in card
    assert "Montajchi: Montajchi Mansur" in card and "3 soatdan kech" in card and "Upakovka ma'lumoti yo'q" in card
    assert fs.buttons(102) == ["vz:cv:1", "vz:cr:1"] and fs.texts(100) == []
    assert "✅ Da'vo #1 (zakaz 2239) yuborildi — Kuzatuvchi Ko'ruvchi" in fs.texts(120)[-1]
    assert "kech da'vo" in fs.texts(120)[-1]
    await cb(120, "vz:ck:broken")  # eski tugma — ikkinchi da'vo yo'q
    assert len(await q(select(VazifaClaim.id))) == 1

    # ---- 2. Ko'rib chiquvchi aybdorga vazifa beradi (oddiy yaratish qadamlari) ------------------------
    fs.clear()
    await cb(104, "vz:cv:1")  # oddiy ishchi — ruxsat yo'q
    await cb(101, "vz:cv:1")  # rahbar ham emas (faqat observer/admin)
    assert alerts() == [handlers.NO_RIGHT, handlers.NO_RIGHT]
    await cb(102, "vz:cv:1")
    assert fs.last(102).text == "Da'vo #1 — aybdor qaysi bo'limda?"
    assert "vz:dep:all" not in fs.buttons(102) and "vz:dep:kroy" in fs.buttons(102)
    await cb(102, "vz:dep:all")  # qo'lda yuborilgan "Barchaga" ham yo'q
    await cb(102, "vz:dep:kroy")
    await cb(102, "vz:emp:5")
    await cb(102, "vz:dl:0")
    await cb(102, "vz:pb:2")
    await cb(102, "vz:pa:1")
    confirm = fs.last(102).text
    assert "Nomi: Da'vo #1: zakaz 2239 — Singan / shikastlangan" in confirm and "Ijrochi: Ali Valiyev" in confirm
    await asyncio.gather(cb(102, "vz:ok"), cb(102, "vz:ok"))
    await settle()
    tasks = [r[0] for r in await q(select(VazifaTask))]
    assert len(tasks) == 1, tasks
    t = tasks[0]
    assert (t.creator_id, t.title, t.source_chat_id, t.penalty_ball, t.penalty_sum) == \
        (3, "Da'vo #1: zakaz 2239 — Singan / shikastlangan", 120, 1, 50000)
    assert t.description == "Montajchi: Montajchi Mansur\n2239 shkaf eshigi singan"
    rows = [r[0] for r in await q(select(VazifaAssignee).where(VazifaAssignee.task_id == t.id))]
    assert [r.employee_id for r in rows] == [5] and rows[0].delivered_at is not None
    assert any(c.chat_id == 104 and c.from_chat_id == 120 for c in fs.calls if isinstance(c, CopyMessages))
    c1 = await claim(1)
    assert (c1.status, c1.task_id, c1.reviewer_id) == ("assigned", t.id, 3) and c1.closed_at is not None
    assert fs.texts(120)[-1] == f"✅ Da'vo #1 ko'rib chiqildi: vazifa #{t.id} — Ali Valiyev."
    fs.clear()
    await cb(102, "vz:cv:1")
    await cb(102, "vz:cr:1")
    assert alerts() == ["Bu da'vo allaqachon ko'rib chiqilgan."] * 2

    # ---- 3. Ustanovka brigadiri (vazifa ham bera oladi): raqamsiz da'vo, upakovka ma'lumoti bilan ------
    await sql("CREATE TABLE packing_orders (id serial PRIMARY KEY, order_number varchar(10), packed_at timestamptz);"
              "CREATE TABLE packing_parts (id serial PRIMARY KEY, order_id int);"
              "CREATE TABLE packing_scans (id serial PRIMARY KEY, part_id int, employee_id int, manual boolean);"
              "INSERT INTO packing_orders (id, order_number, packed_at) VALUES (1, '2240', now());"
              "INSERT INTO packing_parts (id, order_id) VALUES (1, 1), (2, 1);"
              "INSERT INTO packing_scans (part_id, employee_id, manual) VALUES (1, 6, false), (2, 6, true), (2, 5, false)")
    summary = await service.packing_summary("2240")
    assert summary.startswith("📦 Upakovka: qadoqlangan") and "Vali Sardorov — 2, Ali Valiyev — 1" in summary
    assert "qo'lda belgilar bor" in summary and await service.packing_summary("2239") is None
    DELIVERED[0] = None
    fs.clear()
    await msg(121, text="Polka detali yo'q")
    assert fs.texts(121)[-1] == "Bu vazifami yoki obyektdagi kamchilik (da'vo)?"
    assert fs.buttons(121) == ["vz:new:yes", "vz:cl", "vz:new:no"]
    await cb(121, "vz:cl")
    assert fs.last(121).text == "Zakaz raqamini yozing (masalan: 2239)"
    await msg(121, text="bilmayman")
    assert fs.texts(121)[-1].startswith("Zakaz raqami 3–6 xonali son")
    await msg(121, text="AA2240")
    assert fs.texts(121)[-1] == "Zakaz 2240 — kamchilik turi?"
    await cb(121, "vz:ck:miss")
    c2 = await claim(2)
    assert (c2.order_number, c2.kind, c2.late, c2.delivered_at, c2.media) == ("2240", "miss", None, None, [])
    card = fs.last(102).text
    assert "Dostavka vaqti: noma'lum" in card and "Vali Sardorov — 2" in card and "kech" not in card
    assert "kech da'vo" not in fs.texts(121)[-1]

    # ---- 4. Asossiz: sabab montajchiga boradi --------------------------------------------------------
    fs.clear()
    await cb(102, "vz:cr:2")
    assert fs.texts(102)[-1].startswith("Da'vo #2 — nega asossiz?")
    await msg(102, text="ok")
    assert fs.texts(102)[-1].startswith("Sababini matn bilan yozing")
    await msg(102, text="Polka joyida, qutida turibdi")
    c2 = await claim(2)
    assert (c2.status, c2.reason, c2.reviewer_id, c2.task_id) == ("rejected", "Polka joyida, qutida turibdi", 3, None)
    assert fs.texts(121)[-1] == ("✖️ Da'vo #2 (zakaz 2240) asossiz deb topildi — Kuzatuvchi Ko'ruvchi.\n"
                                 "Sabab: Polka joyida, qutida turibdi")

    # ---- 5. Ko'rib chiqish paytida da'vo yopilgan bo'lsa — vazifa ochilmaydi (qulf) -----------------------
    DELIVERED[0] = tf.NOW[0] - timedelta(hours=2, minutes=59)
    await msg(120, text="2241 rang noto'g'ri")
    await cb(120, "vz:cl")
    await cb(120, "vz:ck:wrong")
    assert (await claim(3)).late is False
    await cb(102, "vz:cv:3")
    for data in ("vz:dep:kroy", "vz:emp:5", "vz:dl:0", "vz:pb:0", "vz:pa:0"):
        await cb(102, data)
    await sql("UPDATE vazifa_claims SET status = 'rejected' WHERE id = 3")
    await cb(102, "vz:ok")
    assert fs.texts(102)[-1] == "Da'vo #3 allaqachon ko'rib chiqilgan — vazifa yaratilmadi."
    assert len(await q(select(VazifaTask.id))) == 1

    # ---- 6. O'zgarmagan yo'llar: oddiy ishchi, oddiy rahbar ----------------------------------------------
    await msg(104, text="salom")
    assert "Vazifani faqat admin, rahbar" in fs.texts(104)[-1]
    await msg(101, text="Oddiy vazifa")
    assert fs.texts(101)[-1] == "Bundan vazifa yaratamizmi?"
    await cb(101, "vz:new:yes")
    assert fs.buttons(101)[0] == "vz:dep:all" and fs.last(101).text == "Qaysi bo'lim?"
    await cb(101, "vz:x")

    # ---- 7. Kuzatuvchi yo'q bo'lsa — adminlarga ---------------------------------------------------------
    await sql("UPDATE employees SET is_active = false WHERE id = 3")
    async with async_session() as s:
        assert [e.id for e in await service.claim_reviewers(s)] == [1]
    fs.clear()
    await msg(120, text="2242 eshik ilgagi yo'q")
    await cb(120, "vz:cl")
    await cb(120, "vz:ck:miss")
    assert fs.buttons(100) == ["vz:cv:4", "vz:cr:4"] and fs.texts(102) == []
    await cb(100, "vz:cv:4")  # admin ko'rib chiquvchi: da'vodan "Barchaga" vazifa ochib bo'lmaydi
    assert "vz:dep:all" not in fs.buttons(100) and fs.last(100).text == "Da'vo #4 — aybdor qaysi bo'limda?"
    await cb(100, "vz:dep:all")
    assert alerts()[-1] == handlers.NO_RIGHT


if __name__ == "__main__":
    asyncio.run(main())
    print("test_claims: OK")
