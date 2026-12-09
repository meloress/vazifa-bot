"""Ustanovka brigadirining bahosi (3-modul, 2026-12-09): brigada ro'yxatidan chiqqan zakaz -> o'sha brigadirga
savol -> "100% zo'r" yoki "Kamchilik bor" (bir marta, faqat o'zi). Pul — tariflar bilan keyin.

    set TEST_DATABASE_URL=postgresql://postgres:@127.0.0.1:PORT/vz_test
    python tests/test_ratings.py

Baza noldan quriladi (test_claims.py kabi). Trello o'rniga `trello.list_moves` almashtiriladi.
"""

import asyncio

import test_flow as tf  # noqa: E402  (TEST_DATABASE_URL yo'q bo'lsa — o'sha yerda SKIP)
from aiogram.methods import AnswerCallbackQuery
from sqlalchemy import select, text

import db
import handlers
import jobs
import trello
from db import VazifaRating, async_session

fs, cb = tf.fs, tf.cb
MOVES = [[]]


async def fake_moves(since):
    return MOVES[0]


trello.list_moves = fake_moves


def mv(card, before, after, at="2026-12-09T09:00:00.000Z"):
    return {"date": at, "data": {"card": {"name": card}, "listBefore": {"name": before}, "listAfter": {"name": after}}}


async def sql(stmt):
    async with async_session() as s:
        for part in stmt.split(";"):
            await s.execute(text(part))
        await s.commit()


def alerts():
    return [c.text for c in fs.calls if isinstance(c, AnswerCallbackQuery) and c.show_alert]


async def ratings():
    async with async_session() as s:
        return [(r.order_number, r.brigadier_id, r.answer, r.asked_at is not None)
                for r in await s.scalars(select(VazifaRating).order_by(VazifaRating.id))]


async def main():
    async with db.engine.begin() as conn:
        for stmt in tf.TRELLO_DDL.split(";"):
            if stmt.strip():
                await conn.execute(text(stmt))
    await db.init_db()
    await sql("INSERT INTO departments (id, name, module) VALUES (9, 'Ustanovka', 'fasad_sex')")
    await sql("INSERT INTO employees (id, telegram_id, full_name, phone_number, role, department_id) VALUES "
              "(21, 121, 'Mirodilla Karimov', '+998930000121', 'brigadier', NULL), "
              "(22, 122, 'Olim Po''latov', '+998930000122', 'brigadier', 9), "
              "(23, NULL, 'Sardor Aliyev', '+998930000123', 'brigadier', 9), "
              "(24, 124, 'Jasur Ishchi', '+998930000124', 'worker', 9)")
    await sql("INSERT INTO brigades (id, name, department_id, brigadier_id) VALUES (3, 'Ustanovka — Mirodilla', 9, 21)")

    # brigadir yo'q / Trello bo'sh — hech narsa
    assert await jobs.ask_ratings(tf.bot) == 0 and await ratings() == []

    MOVES[0] = [
        mv("2645 Anvar aka Chilonzor kuxnya", "Mirodilla ustanovka", "yopilgan zakazlar(punkti kop zakazlar)"),
        mv("FASAD 2645 Anvar aka", "Mirodilla ustanovka", "yopilgan zakazlar(punkti kop zakazlar)"),
        mv("2646 Bobur aka", "Olim brigada", "yopilgan zakazlar"),
        mv("2647 Vali aka", "Sardor brigada", "yopilgan zakazlar"),  # telegrami yo'q — so'ralmaydi
        mv("2648 Ali aka", "Jasur brigada", "yopilgan zakazlar"),    # ishchi — brigadir emas
        mv("2649 Hasan aka", "Olim brigada", "ustanovka stop"),     # pauza
    ]
    fs.clear()
    assert await jobs.ask_ratings(tf.bot) == 2
    assert await ratings() == [("2645", 21, None, True), ("2646", 22, None, True)], await ratings()
    assert "2645-zakaz</b> ustanovkasi tugadi" in fs.texts(121)[-1] and len(fs.texts(121)) == 1
    assert fs.buttons(121) == ["vz:rt:ok:1", "vz:rt:defect:1"]
    assert fs.buttons(122) == ["vz:rt:ok:2", "vz:rt:defect:2"]
    assert fs.texts(124) == []

    # takroriy ishga tushish (yoki ikkinchi jarayon) — qayta so'ralmaydi
    fs.clear()
    assert await jobs.ask_ratings(tf.bot) == 0 and fs.texts(121) == []

    # boshqa brigadir boshqaning savoliga javob bera olmaydi
    await cb(122, "vz:rt:ok:1")
    assert alerts()[-1] == handlers.NO_RIGHT and (await ratings())[0][2] is None
    await cb(121, "vz:rt:ok:1")
    assert (await ratings())[0][2] == "ok" and "100% zo'r" in fs.last(121).text
    await cb(121, "vz:rt:defect:1")  # ikkinchi marta — o'zgarmaydi
    assert alerts()[-1] == "Bu zakazga baho allaqachon qo'yilgan." and (await ratings())[0][2] == "ok"
    await cb(122, "vz:rt:defect:2")
    assert (await ratings())[1][2] == "defect" and "«⚠️ Da'vo»" in fs.last(122).text
    await cb(122, "vz:rt:zzz:2")
    assert (await ratings())[1][2] == "defect"


if __name__ == "__main__":
    asyncio.run(main())
    print("test_ratings: OK")
