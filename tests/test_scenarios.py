"""Qo'shimcha ssenariylar (test_flow.py da yo'q jarayonlar): chekka holatlar, ruxsatlar, sozlamalar,
guruh xabarlari, bloklash, qayta tayinlash, albom/video isbot va h.k.

    set TEST_DATABASE_URL=postgresql://postgres:@127.0.0.1:PORT/vz_test
    python tests/test_scenarios.py

test_flow.py ning yordamchilari (soxta Telegram, soat) qayta ishlatiladi; baza yana noldan quriladi.
"""

import asyncio
from datetime import datetime, timedelta

import test_flow as tf  # noqa: E402  (TEST_DATABASE_URL yo'q bo'lsa — o'sha yerda SKIP)
from aiogram.methods import AnswerCallbackQuery, CopyMessages
from aiogram.types import Chat, Contact, Document, Message, Update, Video, Voice
from sqlalchemy import select, text

import db
import handlers
import jobs
import logic
import service
from db import Employee, VazifaGroup, VazifaMedia, VazifaTask, async_session

fs, cb, msg, create, travel, q, one = tf.fs, tf.cb, tf.msg, tf.create, tf.travel, tf.q, tf.one
NO = handlers.NO_RIGHT


async def raw(uid, chat_id=None, chat_type="private", **fields):
    n = next(tf.UID)
    m = Message(message_id=n, date=datetime.now(), chat=Chat(id=chat_id or uid, type=chat_type, title="G"),
                from_user=tf._user(uid), **fields)
    await tf.dp.feed_update(tf.bot, Update(update_id=n, message=m))
    return n


def answers() -> list[tuple[str | None, bool]]:
    return [(c.text, bool(c.show_alert)) for c in fs.calls if isinstance(c, AnswerCallbackQuery)]


def labels(chat_id) -> list[str]:
    kb = fs.last(chat_id).reply_markup
    return [b.text for row in (kb.inline_keyboard if kb else []) for b in row]


def has(chat_id, needle) -> int:
    return sum(needle in t for t in fs.texts(chat_id))


async def status(t):
    return (await one(VazifaTask, t)).status


async def last_id():
    return (await q(select(VazifaTask.id).order_by(VazifaTask.id.desc()).limit(1)))[0][0]


async def ntasks():
    return len(await q(select(VazifaTask.id)))


async def kpi_for(emp, t):
    return [s for s, r in await tf.kpi(emp) if f"#{t} " in r]


def exp(hours):
    return logic.round_ball(logic.penalty_score(tf.logic_rules(), hours, 1.0))


async def tick():
    await jobs.tick(tf.bot)
    await tf.settle()


async def sql(stmt):
    async with async_session() as s:
        await s.execute(text(stmt))
        await s.commit()


async def media(t, purpose):
    return [r[0] for r in await q(select(VazifaMedia).where(VazifaMedia.task_id == t, VazifaMedia.purpose == purpose))]


async def main():
    async with db.engine.begin() as conn:
        for stmt in tf.TRELLO_DDL.split(";"):
            if stmt.strip():
                await conn.execute(text(stmt))
    await db.init_db()
    # 4-bo'lim: 10 ta xodim (sahifalash uchun), hech biri botni ochmagan
    await sql("INSERT INTO departments (id, name) VALUES (4, 'Ko''p kishilik')")
    await sql("INSERT INTO employees (full_name, phone_number, role, department_id) SELECT 'Ishchi ' || g, "
              "'+99891000' || lpad(g::text, 4, '0'), 'worker', 4 FROM generate_series(1, 10) g")
    # "Kimga?" ro'yxati uchun (TZ §6.2): mebel — faqat Shpon; Fasad seh, Dastavka; yashirin ikkinchi "Shpon"
    await sql("UPDATE departments SET module = 'fasad_sex'")
    await sql("INSERT INTO departments (id, name, module, is_hidden) VALUES (5, 'Fasad seh', 'fasad_sex', false), "
              "(6, 'Shpon', 'mebel', false), (7, 'Dastavka', 'fasad_sex', false), (8, 'Shpon', 'fasad_sex', true)")
    await sql("INSERT INTO employees (id, full_name, phone_number, role, department_id) VALUES "
              "(31, 'Jamshid Boshliq', '+998930000031', 'supervisor', NULL), (32, 'Ilhom Brigadir', '+998930000032', "
              "'brigadier', 6), (33, 'Shpon Ishchi', '+998930000033', 'worker', 6), (34, 'Atham Fasad', "
              "'+998930000034', 'worker', 5), (35, 'Rinat Dastavka', '+998930000035', 'worker', 7)")
    await sql("INSERT INTO brigades (id, name, department_id, brigadier_id) VALUES (2, 'Shpon brigada', 6, 32)")
    await sql("UPDATE employees SET brigade_id = 2 WHERE id = 33")
    service.FASAD_BOSS_IDS = {31}
    async with async_session() as s:
        got = {k: await service.picker(s, k) for k, _, _ in service.PICKER}

    def ids(k):
        return [e.id for e in got[k][1]], [e.id for e in got[k][2]]
    assert ids("fasad") == ([32], [31]) and got["fasad"][0] == 5  # boshliq + mebel brigadiri, ishchi Atham emas
    assert ids("stol") == ([32], []) and got["stol"][0] == 6  # faqat Shpon brigadiri (yashirin "Shpon" emas)
    assert ids("dast") == ([], [35]) and ids("raspil") == ([], [8]) and got["raspil"][0] == 2
    assert ids("kroy") == ([4], [5, 10, 6, 7]), ids("kroy")
    assert ids("sotuv") == ([], [9]) and got["sotuv"][0] is None
    assert ids("snab") == ids("dizayn") == ids("ustan") == ([], []) and got["snab"][0] is None
    assert set(ids("rest")[1]) == {1, 2, 3, 33, 34} | set(range(11, 21)) and got["rest"][0] is None, ids("rest")
    for tg in (100, 101, 102, 103, 104, 105, 107, 108):
        await msg(tg, text="/start")

    # ---- A. Yaratish: chekka holatlar ------------------------------------------------------------
    loc = logic.local_now(tf.NOW[0])
    at19 = loc.replace(hour=19, minute=0, second=0, microsecond=0)
    if at19 <= loc:
        at19 += timedelta(days=1)
    travel(seconds=(at19 - loc).total_seconds())  # Toshkent 19:00 — "Bugun 18:00" o'tib ketgan

    await msg(101, text="Biror narsa")
    await cb(101, "vz:new:no")
    assert fs.texts(101)[-1] == "Yaxshi, vazifa yaratilmadi." and await ntasks() == 0
    fs.clear()
    await cb(101, "vz:new:yes")  # eski tugma
    assert answers()[-1] == (handlers.STALE, False)

    await msg(101, photo=True)  # matnsiz rasm — nom so'raladi
    await cb(101, "vz:new:yes")
    assert fs.texts(101)[-1] == "Vazifani qisqa yozing — nima qilish kerak?"
    await msg(101, text="ok")
    assert fs.texts(101)[-1].startswith("Nomi 3–200 belgi")
    await msg(101, text="x" * 201)
    assert fs.texts(101)[-1].startswith("Nomi 3–200 belgi")
    await msg(101, text="Stanok   moyini  almashtiring")
    assert fs.texts(101)[-1] == "Qaysi bo'lim?"
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:deps")  # bo'limga qaytish
    assert fs.texts(101)[-1] == "Qaysi bo'lim?"
    await cb(101, "vz:dep:raspil")
    assert fs.last(101).text.startswith("Kimga? (Raspil)")
    await cb(101, "vz:x")
    assert fs.texts(101)[-1] == "Bekor qilindi."
    fs.clear()
    await cb(101, "vz:emp:8")  # bekor qilingan oqimning eski tugmasi
    assert answers()[-1] == (handlers.STALE, False) and await ntasks() == 0

    await msg(101, text="Yana vazifa")
    await cb(101, "vz:new:yes")
    await msg(101, text="/bekor")
    assert fs.texts(101)[-1] == "Bekor qilindi."
    await msg(101, text="/bekor")
    assert fs.texts(101)[-1] == "Bekor qilinadigan narsa yo'q."
    await msg(101, text="/nimadir")
    assert fs.texts(101)[-1].startswith("Bunday buyruq yo'q")
    for tg in (102, 103):  # kuzatuvchi, (Ustanovka bo'lmagan) brigadir — vazifa bera olmaydi
        await msg(tg, text="Vazifa bor")
        assert "Vazifani faqat admin, rahbar" in fs.texts(tg)[-1], tg
    await msg(999, text="salom")
    assert fs.texts(999)[-1] == handlers.NOT_REGISTERED

    # sahifalash: Bo'limsiz'da 15 kishi -> 8 + 7
    await msg(101, text="Sahifali")
    await cb(101, "vz:new:yes")
    await cb(101, "vz:dep:rest")
    assert sum(b.startswith("vz:emp:") for b in fs.buttons(101)) == 8 and "vz:pg:1" in fs.buttons(101)
    assert "1/2" in labels(101) and all("⚠️" in x for x in labels(101) if x.startswith("Ishchi"))
    await cb(101, "vz:pg:1")
    assert sum(b.startswith("vz:emp:") for b in fs.buttons(101)) == 7 and "vz:pg:0" in fs.buttons(101)
    await cb(101, "vz:noop")
    await cb(101, "vz:emp:5")  # boshqa bo'lim xodimi ham id bo'yicha tanlansa — faqat o'zi (forge emas, oddiy)
    # o'tib ketgan "Bugun 18:00" ko'rinmaydi; eski tugmasi bosilsa — ogohlantirish
    assert "Bugun 18:00" not in labels(101) and "2 soat" in labels(101), labels(101)
    fs.clear()
    await cb(101, "vz:dl:2")
    assert answers()[-1] == ("Bu vaqt o'tib ketdi — boshqasini tanlang.", True)
    await cb(101, "vz:dl:m")
    assert fs.texts(101)[-1].startswith("Muddatni yozing")
    await msg(101, text="01.01.2020 10:00")
    assert fs.texts(101)[-1] == "Bu vaqt o'tib ketgan."
    await msg(101, text="31.02 10:00")
    assert fs.texts(101)[-1].startswith("Tushunmadim")
    future = logic.local_now(tf.NOW[0]) + timedelta(days=1)
    await msg(101, text=future.strftime("%d.%m 10:30"))
    assert fs.texts(101)[-1] == "Muddat o'tsa — jarima bali?"
    await cb(101, "vz:pb:0")
    await cb(101, "vz:pa:0")
    assert fs.texts(101)[-1].startswith("📋 <b>Yangi vazifa</b>")
    await sql("UPDATE employees SET is_active = false WHERE id = 5")  # tasdiq oldidan xodim bo'shatildi
    await cb(101, "vz:ok")
    assert fs.texts(101)[-1] == "Vazifa yaratilmadi: ruxsat yo'q yoki xodim faol emas." and await ntasks() == 0
    await sql("UPDATE employees SET is_active = true WHERE id = 5")

    # "⬅️ Orqaga" — har qadamda bir qadam orqaga, oxirida to'g'ri tanlov bilan yaratiladi
    await msg(101, photo=True)
    await cb(101, "vz:new:yes")
    assert fs.buttons(101) == ["vz:bk"]  # nom so'ralganda
    await cb(101, "vz:bk")
    assert fs.texts(101)[-1] == "Bundan vazifa yaratamizmi?"
    await cb(101, "vz:new:yes")
    await msg(101, text="Orqaga sinovi")
    assert "vz:bk" in fs.buttons(101) and fs.texts(101)[-1] == "Qaysi bo'lim?"
    await cb(101, "vz:bk")  # bo'limdan -> "yaratamizmi?"
    assert fs.texts(101)[-1] == "Bundan vazifa yaratamizmi?"
    await cb(101, "vz:new:yes")
    assert fs.texts(101)[-1] == "Vazifani qisqa yozing — nima qilish kerak?"  # matnsiz — nom qayta so'raladi
    await msg(101, text="Orqaga sinovi")
    await cb(101, "vz:dep:raspil")
    await cb(101, "vz:deps")  # ijrochidan -> bo'lim
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:emp:5")
    assert fs.texts(101)[-1] == "Muddat?" and "vz:bk" in fs.buttons(101)
    await cb(101, "vz:bk")  # muddatdan -> ijrochi
    assert fs.texts(101)[-1].startswith("Kimga? (Kroychi)")
    await cb(101, "vz:emp:6")
    await cb(101, "vz:dl:m")
    assert fs.buttons(101) == ["vz:bk", "vz:x"]
    await cb(101, "vz:bk")  # qo'lda yozishdan -> muddat tugmalari
    assert fs.texts(101)[-1] == "Muddat?"
    await cb(101, "vz:dl:0")
    assert fs.texts(101)[-1] == "Muddat o'tsa — jarima bali?" and "vz:bk" in fs.buttons(101)
    await cb(101, "vz:bk")  # baldan -> muddat
    assert fs.texts(101)[-1] == "Muddat?"
    await cb(101, "vz:dl:0")
    await cb(101, "vz:pb:2")
    await cb(101, "vz:pa:1")
    conf = fs.texts(101)[-1]
    assert "Ijrochi: Vali Sardorov" in conf and "Jarima (kechiksa): sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm)" in conf, conf
    await cb(101, "vz:bk")  # tasdiqdan -> summa
    assert fs.texts(101)[-1] == "Muddat o'tsa — jarima summasi?"
    await cb(101, "vz:bk")  # summadan -> ball
    assert fs.texts(101)[-1] == "Muddat o'tsa — jarima bali?"
    await cb(101, "vz:bk")  # baldan -> muddat
    assert fs.texts(101)[-1] == "Muddat?"
    await cb(101, "vz:dl:1")  # 4 soat
    await cb(101, "vz:pb:9")  # yo'q indeks (soxta tugma)
    assert answers()[-1] == (handlers.STALE, False)
    await cb(101, "vz:pb:0")
    await cb(101, "vz:pa:0")
    await cb(101, "vz:ok")
    await tf.settle()
    tbk = await one(VazifaTask, await last_id())
    assert tbk.title == "Orqaga sinovi" and tbk.department_id == 1
    assert abs((tbk.deadline - tf.NOW[0]).total_seconds() - 4 * 3600) < 2
    assert [r[0] for r in await q(select(db.VazifaAssignee.employee_id).where(db.VazifaAssignee.task_id == tbk.id))] == [6]
    fs.clear()
    await cb(101, "vz:bk")  # oqim tugagan — eski tugma
    assert answers()[-1] == (handlers.STALE, False)
    await cb(101, f"vz:chd:{tbk.id}")  # muddatni o'zgartirish — birinchi qadam, orqaga yo'q
    assert "vz:bk" not in fs.buttons(101) and "vz:x" in fs.buttons(101)
    await cb(101, "vz:x")
    await cb(101, f"vz:re:{tbk.id}")  # boshqaga berish — bo'lim birinchi qadam
    assert "vz:bk" not in fs.buttons(101)
    await cb(101, "vz:x")
    await cb(105, f"vz:acc:{tbk.id}")

    # "Kimga?" tugmalari: bo'sh bo'lim; vazifa bo'limi — tugmaniki, Bo'limsiz/Sotuvchi'da — xodimniki
    await msg(101, text="Snab vazifa")
    await cb(101, "vz:new:yes")
    await cb(101, "vz:dep:snab")
    assert fs.last(101).text == "Kimga? (Snabjenes)" + chr(10) + "Bu bo'limda faol xodim yo'q.", fs.last(101).text
    await cb(101, "vz:deps")
    await cb(101, "vz:dep:nimadir")  # eski / soxta kalit
    await cb(101, "vz:dep:fasad")
    assert "👷 Brigadir: Ilhom Brigadir ⚠️" in labels(101) and "Jamshid Boshliq ⚠️" in labels(101)
    assert "Atham Fasad ⚠️" not in labels(101)
    await cb(101, "vz:x")
    for key, pick, dep in (("fasad", "vz:emp:31", 5), ("fasad", "vz:brg:32", 5), ("stol", "vz:brg:32", 6),
                           ("rest", "vz:emp:33", 6), ("rest", "vz:emp:34", 5), ("sotuv", "vz:emp:9", None),
                           ("rest", "vz:emp:1", None)):
        t = await one(VazifaTask, await create(101, f"Ro'yxat {key} {pick}", key, pick))
        assert t.department_id == dep, (key, pick, t.department_id)
        kind = (await q(select(db.VazifaAssignee.kind).where(db.VazifaAssignee.task_id == t.id)))[0][0]
        assert kind == ("brigadier" if pick.startswith("vz:brg") else "direct")
        async with async_session() as s:
            service.cancel_task(s, await service.lock_task(s, t.id), 2, "test", tf.NOW[0])
            await s.commit()

    # video / hujjat / ovoz — asl xabar aynan nusxalanadi, media turi saqlanadi
    for field, obj, kind in (("video", Video(file_id="v1", file_unique_id="vu1", width=1, height=1, duration=1), "video"),
                             ("document", Document(file_id="d1", file_unique_id="du1"), "document"),
                             ("voice", Voice(file_id="o1", file_unique_id="ou1", duration=1), "voice")):
        fs.clear()
        await raw(100, caption=f"{kind} vazifa", **{field: obj})
        await cb(100, "vz:new:yes")
        await cb(100, "vz:dep:kroy")
        await cb(100, "vz:emp:5")
        await cb(100, "vz:dl:0")
        await cb(100, "vz:pb:0")
        await cb(100, "vz:pa:0")
        await cb(100, "vz:ok")
        await tf.settle()
        t = await last_id()
        assert [m.file_type for m in await media(t, "task")] == [kind], kind
        assert [c for c in fs.calls if isinstance(c, CopyMessages) and c.chat_id == 104], kind
        assert (await one(VazifaTask, t)).title == f"{kind} vazifa"

    # ---- B. Rad etish oynasi tugagan -----------------------------------------------------------
    tb = await create(101, "Oyna tugadi", "kroy", "vz:emp:6")
    travel(minutes=189)  # ogohlantirishdan keyin ham (10 daqiqa ichida) rad etsa bo'ladi
    fs.clear()
    await cb(105, f"vz:ref:{tb}")
    assert fs.texts(105)[-1].startswith(f"#{tb} — sababini yozing")
    await msg(105, text="/bekor")
    travel(minutes=1)  # 3 soat 10 daqiqa — tick hali ishlamagan bo'lsa ham rad etib bo'lmaydi
    await cb(105, f"vz:ref:{tb}")
    assert answers()[-1] == ("Rad etish vaqti o'tgan (3 soat 10 daqiqa).", True) and await status(tb) == "sent"
    await cb(105, f"vz:acc:{tb}")
    await cb(105, f"vz:acc:{tb}")
    assert answers()[-1] == ("Siz allaqachon qabul qilgansiz.", False) and await status(tb) == "accepted"

    # ---- C. To'g'ridan rad -> creator qaror -> boshqaga; rad etilgan vaqt ball emas -------------
    fs.clear()
    tc = await create(101, "Rad va boshqaga", "kroy", "vz:emp:5", preset=0)
    await cb(104, f"vz:ref:{tc}")
    await msg(104, text="ab")
    assert fs.texts(104)[-1].startswith("Sababini matn bilan yozing (3–500")
    await msg(104, text="Bu boshqa bo'lim ishi")
    assert await status(tc) == "refused" and fs.texts(104)[-1].startswith(f"❌ Rad etildi. #{tc}")
    assert f"❌ Ali Valiyev vazifa #{tc} ni rad etdi." in fs.last(101).text
    assert fs.buttons(101) == [f"vz:re:{tc}", f"vz:cn:{tc}"], fs.buttons(101)
    travel(hours=5)  # muddat rad etilgan paytda o'tdi
    fs.clear()
    await tick()
    assert not has(104, f"#{tc} ") and not has(101, f"#{tc} muddati") and await kpi_for(5, tc) == []
    dl = (await one(VazifaTask, tc)).deadline
    await cb(101, f"vz:re:{tc}")
    assert fs.texts(101)[-1] == f"#{tc} — kimga beramiz? Qaysi bo'lim?"
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:emp:6")
    await tf.settle()
    assert await status(tc) == "sent" and (await one(VazifaTask, tc)).deadline == dl  # muddat o'zgarmaydi
    assert has(105, f"🆕 <b>Vazifa #{tc}</b>") == 1 and has(101, f"✅ #{tc} endi — Vali Sardorov.")
    assert not has(104, f"#{tc} boshqa xodimga berildi")  # rad etgan — allaqachon chiqib ketgan
    travel(hours=1)
    await tick()
    assert await kpi_for(6, tc) == [exp(1)], await kpi_for(6, tc)  # faqat qayta berilgandan keyingi 1 soat
    assert await kpi_for(5, tc) == []

    # ---- D. Qabul qilingandan keyin boshqaga; o'sha odamning o'ziga — yo'q -----------------------
    td = await create(101, "Qabuldan keyin boshqaga", "kroy", "vz:emp:5")
    await cb(104, f"vz:acc:{td}")
    await cb(101, f"vz:re:{td}")
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:emp:5")
    assert fs.last(101).text == f"Ali Valiyev allaqachon #{td} ijrochisi."
    fs.clear()
    await cb(101, f"vz:re:{td}")
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:emp:6")
    await tf.settle()
    assert has(104, f"#{td} boshqa xodimga berildi — endi sizda emas.") == 1 and await status(td) == "sent"
    fs.clear()
    await cb(104, f"vz:done:{td}")
    assert answers()[-1] == (NO, True)
    await cb(101, f"vz:re:{td}")  # brigadirga ham berish mumkin -> unda [Ishchiga berish]
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:brg:4")
    await tf.settle()
    assert f"vz:dlg:{td}" in fs.buttons(103) and has(105, f"#{td} boshqa xodimga berildi")

    # ---- E. Ruxsatlar ---------------------------------------------------------------------------
    te = await create(101, "Ruxsat sinovi", "kroy", "vz:emp:6")
    for tg, data in ((105, "cn"), (105, "chd"), (105, "re"), (105, "ap"), (102, "cn"), (103, "chd"), (104, "acc"),
                     (104, "ref"), (104, "done"), (104, "dlg"), (999, "acc")):
        fs.clear()
        await cb(tg, f"vz:{data}:{te}")
        assert answers()[-1] == (NO, True), (tg, data, answers())
    ta = await create(100, "Admin vazifasi", "kroy", "vz:emp:6")
    fs.clear()
    await cb(101, f"vz:cn:{ta}")  # rahbar — admin bergan vazifani boshqarolmaydi
    assert answers()[-1] == (NO, True)
    await cb(100, f"vz:chd:{te}")  # admin — boshqa rahbarnikini boshqaradi
    assert fs.texts(100)[-1].startswith(f"#{te} uchun yangi muddat?")
    await cb(100, "vz:x")
    fs.clear()
    await cb(101, f"vz:ap:{te}")  # tekshiruvda emas
    assert answers()[-1] == ("Bu vazifa allaqachon yuborilgan.", True)
    await cb(105, f"vz:acc:{ta}")

    # ---- F. Ogohlantirish (muddatga 1 soat) — bir marta, muddat o'zgarsa yana -------------------
    tw = await create(101, "Ogohlantirish", "kroy", "vz:emp:6", preset=0)  # +2 soat
    travel(minutes=59)
    fs.clear()
    await tick()
    assert not has(105, f"⏰ #{tw} ")
    travel(minutes=2)
    await tick()
    assert has(105, f"⏰ #{tw} muddatiga") == 1, fs.texts(105)
    travel(minutes=5)
    await tick()
    assert has(105, f"⏰ #{tw} ") == 1
    await cb(101, f"vz:chd:{tw}")
    await cb(101, "vz:dl:1")  # +4 soat
    assert has(105, f"⏱ #{tw} muddati o'zgardi") == 1
    travel(hours=3, minutes=1)
    await tick()
    assert has(105, f"⏰ #{tw} ") == 2

    # ---- G. Guruh: e'lon, muddat o'tdi, yopildi, bekor; supergroup'ga o'tish ---------------------
    await msg(101, text="/ulash", chat_type="group", chat_id=-600)
    await cb(101, "vz:gl:1", chat_type="group", chat_id=-600)
    await msg(101, text="/ulash", chat_type="group", chat_id=-601)
    await cb(101, "vz:gl:0", chat_type="group", chat_id=-601)
    await msg(101, text="/ulash")
    assert fs.texts(101)[-1].startswith("/ulash bo'lim guruhida")
    fs.clear()
    tg_ = await create(101, "Guruh sinovi", "kroy", "vz:emp:6", preset=0)
    assert has(-600, f"🆕 #{tg_} Guruh sinovi → Vali Sardorov") == 1 and not has(-601, f"#{tg_} ")
    n600 = len(fs.texts(-600))
    await msg(101, text="oddiy gap", chat_type="group", chat_id=-600)  # guruhda vazifa ochilmaydi
    assert len(fs.texts(-600)) == n600
    to = await create(100, "Ofis ishi", "sotuv", "vz:emp:9")
    assert has(-601, f"🆕 #{to} Ofis ishi") == 1 and not has(-600, f"#{to} ")
    await raw(101, chat_id=-600, chat_type="group", migrate_to_chat_id=-100600)
    assert (await q(select(VazifaGroup.chat_id).where(VazifaGroup.department_id == 1)))[0][0] == -100600
    travel(hours=2, minutes=5)
    fs.clear()
    await tick()
    assert has(-100600, f"🔴 #{tg_} kechikmoqda — Vali Sardorov") == 1 and not has(-600, f"#{tg_}")
    await cb(105, f"vz:done:{tg_}")
    await msg(105, photo=True)
    await cb(101, f"vz:ap:{tg_}")
    await tf.settle()
    assert has(-100600, f"✅ #{tg_} yopildi — Vali Sardorov (1 soat kech)") == 1, fs.texts(-100600)
    await cb(100, f"vz:cn:{to}")
    await msg(100, text="Kerak emas")
    await tf.settle()
    assert has(-601, f"✖️ #{to} bekor qilindi — Ofis ishi") == 1
    fs.clear()
    await cb(101, f"vz:ap:{tg_}")
    assert answers()[-1] == ("Bu vazifa allaqachon yopilgan.", True)

    # ---- H. Isbot: /bekor, video, albom; qaytarish rasm bilan; eslatma takrori; admin qabuli -----
    th = await create(101, "Video isbot", "kroy", "vz:emp:5")
    await cb(104, f"vz:done:{th}")
    await msg(104, text="/bekor")
    assert fs.texts(104)[-1] == "Bekor qilindi." and await status(th) == "sent"
    await msg(104, photo=True)  # holatsiz rasm — isbot emas
    assert "Vazifani faqat admin, rahbar" in fs.texts(104)[-1] and await status(th) == "sent"
    await cb(104, f"vz:done:{th}")
    await raw(104, video=Video(file_id="pv", file_unique_id="pvu", width=1, height=1, duration=1))
    assert await status(th) == "review" and [m.file_type for m in await media(th, "proof")] == ["video"]
    tal = await create(101, "Albom isbot", "kroy", "vz:emp:5")
    await cb(104, f"vz:done:{tal}")
    fs.clear()
    await asyncio.gather(msg(104, photo=True, media_group_id="p1"), msg(104, photo=True, media_group_id="p1"))
    assert await status(tal) == "review" and len(await media(tal, "proof")) == 2
    assert has(101, f"📷 #{tal} bajarildi deb yuborildi") == 1
    assert [c for c in fs.calls if isinstance(c, CopyMessages) and c.chat_id == 101][-1].message_ids.__len__() == 2
    await cb(101, f"vz:back:{tal}")
    await msg(101, photo=True)  # izohsiz rasm — saqlanadi, sabab so'raladi
    assert fs.texts(101)[-1] == "Rasm saqlandi. Endi sababini yozing (3–500 belgi):"
    fs.clear()
    await msg(101, text="Burchagi chiqib qolgan")
    assert await status(tal) == "accepted" and len(await media(tal, "return")) == 1
    assert [c for c in fs.calls if isinstance(c, CopyMessages) and c.chat_id == 104]
    assert has(104, f"↩️ #{tal} qaytarildi.") == 1 and fs.buttons(104)[0] == f"vz:done:{tal}"
    fs.clear()
    for _ in range(4):  # 2 soatda bir eslatma: 1-, 3-soat o'tkazib, 2- va 4-soatda
        travel(hours=1)
        await tick()
    assert has(101, f"📷 #{th} tekshiruvingizni kutyapti") == 2, fs.texts(101)
    await cb(102, f"vz:ap:{th}")
    assert answers()[-1] == (NO, True)
    await cb(100, f"vz:ap:{th}")  # admin — creator bo'lmasa ham qabul qiladi
    assert await status(th) == "done"

    # ---- I. Ijrochi keyin botni bloklasa — creator'ga BIR marta; picker'da ⚠️ ------------------------
    ti = await create(101, "Bloklash", "kroy", "vz:emp:6", preset=0)
    tf.BLOCKED.add(105)
    travel(hours=2, minutes=5)
    fs.clear()
    await tick()
    assert has(101, f"Vali Sardorov botni bloklagan — xabarlar yetmayapti (#{ti})") == 1, fs.texts(101)
    travel(hours=3)
    await tick()
    assert has(101, f"(#{ti})") == 1
    await msg(101, text="Kimga?")
    await cb(101, "vz:new:yes")
    await cb(101, "vz:dep:kroy")
    assert "Vali Sardorov ⚠️" in labels(101)
    await cb(101, "vz:x")
    tf.BLOCKED.discard(105)
    await msg(105, text="/start")  # qayta ochdi
    await msg(101, text="Kimga?")
    await cb(101, "vz:new:yes")
    await cb(101, "vz:dep:kroy")
    assert "Vali Sardorov" in labels(101) and "Vali Sardorov ⚠️" not in labels(101)
    await cb(101, "vz:x")

    # ---- J. /ball -------------------------------------------------------------------------------
    await msg(105, text="/ball")
    assert fs.texts(105)[-1].startswith("📉 <b>") and f"#{tc} " in fs.texts(105)[-1], fs.texts(105)[-1]
    await msg(102, text="/ball")
    assert fs.texts(102)[-1].endswith("vazifa bo'yicha jarima yo'q. ✅")
    await msg(999, text="/ball")
    assert fs.texts(999)[-1] == handlers.NOT_REGISTERED

    # ---- K. Bekor qilish — yozilgan ball qoladi (S9), ijrochiga jami aytiladi -----------------------
    tk = await create(101, "Bekor va ball", "kroy", "vz:emp:5", preset=0)
    travel(hours=5)
    await tick()
    assert await kpi_for(5, tk) == [exp(3)]
    fs.clear()
    await cb(101, f"vz:cn:{tk}")
    await msg(101, text="no")
    assert fs.texts(101)[-1].startswith("Sababini matn bilan yozing") and await status(tk) != "cancelled"
    await msg(101, text="Kerak emas")
    assert await status(tk) == "cancelled"
    assert has(104, f"✖️ #{tk} bekor qilindi. Sabab: Kerak emas\nJarima: {logic.fmt_ball(exp(3))} ball.") == 1
    travel(hours=5)
    await tick()
    assert await kpi_for(5, tk) == [exp(3)]  # bekor qilingandan keyin o'smaydi, o'chmaydi

    # ---- L. Brigadir: ishchi rad etsa — boshqa ishchiga; begona ishchi tanlanmaydi -------------------
    tl = await create(101, "Brigada ishi", "kroy", "vz:brg:4")
    await cb(103, f"vz:dlg:{tl}")
    await cb(103, "vz:dw:5")
    await cb(103, "vz:dok")
    await tf.settle()
    await cb(104, f"vz:ref:{tl}")
    await msg(104, text="Qila olmayman")
    assert await status(tl) == "refused" and fs.buttons(103) == [f"vz:dlg:{tl}", f"vz:self:{tl}"]
    fs.clear()
    await cb(103, f"vz:dlg:{tl}")
    await cb(103, "vz:dw:6")
    await cb(103, "vz:dok")
    await tf.settle()
    assert await status(tl) == "sent" and has(105, f"🆕 <b>Vazifa #{tl}</b>") == 1
    tl2 = await create(101, "Begona ishchi", "kroy", "vz:brg:4")
    await cb(103, f"vz:dlg:{tl2}")
    await cb(103, "vz:dw:8")  # boshqa bo'lim ishchisi (soxta tugma)
    await cb(103, "vz:dok")
    assert fs.texts(103)[-1] == "Tanlanganlar allaqachon ijrochi — o'zgarish yo'q."
    assert await status(tl2) == "sent"
    fs.clear()
    await cb(105, f"vz:self:{tl2}")
    assert answers()[-1] == (NO, True)

    # ---- M. Sozlamalar: rad etish oynasi 0, ogohlantirish 0, takror 0 -------------------------------
    await sql("UPDATE vazifa_settings SET refuse_window_min = 0, warn_before_min = 0, overdue_repeat_hours = 0")
    fs.clear()
    tm = await create(101, "Oynasiz", "kroy", "vz:emp:6", preset=0)
    card = fs.last(105)
    assert "Rad etish mumkin" not in card.text and f"vz:ref:{tm}" not in fs.buttons(105), card.text
    await cb(105, f"vz:ref:{tm}")
    assert answers()[-1] == ("Rad etish o'chirilgan — vazifani qabul qilib, bajaring.", True), answers()[-1]
    await tick()
    assert await status(tm) == "accepted"  # darhol avtomatik qabul
    travel(hours=1, minutes=50)
    await tick()
    assert not has(105, f"⏰ #{tm} ")
    travel(hours=1)
    await tick()
    travel(hours=5)
    await tick()
    assert has(105, f"🔴 #{tm} muddati o'tdi") == 1 and not has(105, f"🔴 #{tm} hali yopilmagan")
    await sql("UPDATE vazifa_settings SET refuse_window_min = 180, warn_before_min = 60, overdue_repeat_hours = 3")

    # ---- N. Ro'yxatdan o'tish chekkalari ------------------------------------------------------------
    await msg(998, contact=Contact(phone_number="+998 99 999 99 99", first_name="X", user_id=998))
    assert fs.texts(998)[-1].startswith("Bu raqam ro'yxatda yo'q.")
    await msg(997, contact=Contact(phone_number="+998900000104", first_name="X", user_id=997))
    assert fs.texts(997)[-1] == "Bu raqam boshqa Telegram akkauntga ulangan. Adminga murojaat qiling."
    assert (await one(Employee, 5)).telegram_id == 104
    await msg(104, text=f"/start v{tl}")
    assert fs.texts(104)[-1].startswith("Assalomu alaykum, Ali Valiyev!")
    await msg(997, text="/vazifalar")
    assert fs.texts(997)[-1] == handlers.NOT_REGISTERED

    # ---- P. Tanlangan jarima: SUTKALIK ball + summa, har kechikkan soatga 1/24 (2026-12-02) -----------
    async def amounts(t):
        async with async_session() as s:
            return await service.penalty_amounts(s, [t])

    async def got(emp, t):  # (jami ball, jami summa) — oy almashsa ham (bir nechta qator) yig'indi
        return logic.round_ball(sum(await kpi_for(emp, t))), sum((await amounts(t)).values())

    def per(hours):  # 1 ball / 50 000 so'm sutkasiga
        return logic.fixed_penalty(1, 50000, hours)

    fs.clear()
    tp = await create(101, "Jarimali vazifa", "kroy", "vz:emp:5", preset=0, ball=2, amount=1, old=False)  # 1 / 50 000
    task_p = await one(VazifaTask, tp)
    assert task_p.penalty_ball == 1.0 and task_p.penalty_sum == 50000
    assert "Kechiksa jarima: sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm)" in fs.last(104).text, fs.last(104).text
    assert any("Jarima (kechiksa): sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm)" in t for t in fs.texts(101))
    await cb(104, f"vz:acc:{tp}")
    travel(hours=1, minutes=59)
    await tick()
    assert await kpi_for(5, tp) == [] and await amounts(tp) == {}  # hali o'z vaqtida
    fs.clear()
    travel(minutes=2)
    await tick()
    assert await got(5, tp) == per(1) == (-0.04, 2083), await got(5, tp)  # 1 boshlangan soat
    assert has(104, f"🔴 #{tp} muddati o'tdi. Har boshlangan soat uchun jarima yoziladi — sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm).") == 1, fs.texts(104)
    for _ in range(3):  # soatlar o'tadi — jarima soat sayin o'sadi
        travel(hours=10)
        await tick()
    assert await got(5, tp) == per(31) == (-1.29, 64583), await got(5, tp)  # 30 soat 1 daqiqa — 31 soat
    assert has(104, f"🔴 #{tp} hali yopilmagan") and all(
        "Hozircha jarima: -" in t for t in fs.texts(104) if t.startswith(f"🔴 #{tp} hali"))
    await msg(104, text="/ball")
    assert "💰 Jarima summasi: <b>" in fs.texts(104)[-1], fs.texts(104)[-1]
    await cb(101, f"vz:chd:{tp}")  # muddat uzaytirildi — kechikish yo'q: ball ham, summa ham olinadi (S8)
    await cb(101, "vz:dl:1")
    assert await got(5, tp) == (0.0, 0)
    travel(hours=5)  # yangi muddatdan 1 soat o'tdi — qaytadan soat sayin
    await tick()
    assert await got(5, tp) == per(1)
    await cb(104, f"vz:done:{tp}")
    await msg(104, photo=True)
    assert any(f"📷 #{tp} bajarildi" in t and "1 soat kechikdi · -0,04 ball · 2 083 so'm" in t for t in fs.texts(101))
    travel(hours=10)
    await tick()
    assert await got(5, tp) == per(1)  # tekshiruvda — o'smaydi
    fs.clear()
    await cb(101, f"vz:ap:{tp}")
    assert fs.texts(104) == [f"✅ #{tp} qabul qilindi. Jarima: -0,04 ball · 2 083 so'm."], fs.texts(104)

    t_ok = await create(101, "O'z vaqtida", "kroy", "vz:emp:5", preset=1, ball=6, amount=4, old=False)  # 3 / 200 000
    await cb(104, f"vz:acc:{t_ok}")
    await cb(104, f"vz:done:{t_ok}")
    await msg(104, photo=True)
    fs.clear()
    await cb(101, f"vz:ap:{t_ok}")
    travel(hours=10)
    await tick()
    assert await kpi_for(5, t_ok) == [] and await amounts(t_ok) == {}
    assert [t for t in fs.texts(104) if f"#{t_ok} " in t] == [f"✅ #{t_ok} qabul qilindi."], fs.texts(104)

    t_sum = await create(101, "Faqat summa", "kroy", "vz:emp:5", preset=0, ball=0, amount=2, old=False)  # 0 / 75 000
    travel(hours=3)
    await tick()
    assert await kpi_for(5, t_sum) == [] and await amounts(t_sum) == {(t_sum, 5): 3125}  # 75 000 / 24
    pen_rows = await q(select(db.VazifaPenalty).where(db.VazifaPenalty.task_id == t_sum))
    assert len(pen_rows) == 1 and pen_rows[0][0].score == 0 and pen_rows[0][0].hours == 1  # kechikish qayd qilindi

    fs.clear()  # silent bo'lim (Raspil): yoziladi, lekin xodimga aytilmaydi
    t_sil = await create(101, "Raspil jarima", "raspil", "vz:emp:8", preset=0, ball=2, amount=1, old=False)
    assert "Kechiksa jarima" not in fs.last(107).text
    travel(hours=3)
    await tick()
    assert await got(8, t_sil) == per(1)
    assert has(107, f"🔴 #{t_sil} muddati o'tdi.") == 1 and not any("Jarima" in t for t in fs.texts(107))

    import webapp
    from aiohttp.test_utils import TestClient, TestServer
    cl = TestClient(TestServer(webapp.create_app(tf.bot, "testbot")))
    await cl.start_server()

    async def api_p(tg, method, path):
        r = await cl.request(method, "/api" + path, headers={"X-Telegram-Init-Data": tf.init_data(tg)})
        return r.status, await r.json()

    st, card = await api_p(104, "GET", f"/tasks/{tp}")
    assert st == 200 and card["penalty_choice"] == "sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm)"
    live = [p for p in card["penalties"] if not p["cancelled"] and (p["score"] or p["amount"])]
    assert [(p["score"], p["amount"]) for p in live] == [(-0.04, 2083)], card["penalties"]
    st, sil = await api_p(107, "GET", f"/tasks/{t_sil}")
    assert sil["penalty_choice"] is None and sil["penalties"] == []
    st, stats_ = await api_p(100, "GET", "/stats")
    ali = next(p for p in stats_["people"] if p["name"] == "Ali Valiyev")
    assert ali["amount"] >= 2083 + 3125, ali
    assert any(d["amount"] >= 2083 + 3125 for d in stats_["departments"]), stats_["departments"]
    fs.clear()
    st, _ = await api_p(100, "POST", f"/penalties/{live[0]['id']}/cancel")
    assert st == 200 and await amounts(tp) == {} and await kpi_for(5, tp) == []
    assert has(104, f"✅ #{tp} bo'yicha jarima (-0,04 ball · 2 083 so'm) bekor qilindi") == 1, fs.texts(104)
    await cl.close()
    fs.clear()  # guruh statistikasi: oy jarimasi + summa
    await jobs.send_stats(tf.bot, "23:59")
    assert any("so'm" in t for t in fs.texts(-601) + fs.texts(100)), fs.texts(100)

    # ---- Q. Kim vazifa beradi (2026-11-30); "📢 Barchaga" — har biriga alohida vazifa --------------
    await sql("INSERT INTO departments (id, name, module) VALUES (9, 'Ustanovka', 'fasad_sex')")
    await sql("INSERT INTO employees (id, telegram_id, full_name, phone_number, role, department_id) VALUES "
              "(36, 136, 'Ustanovka Brigadir', '+998930000036', 'brigadier', 9)")
    await sql("INSERT INTO brigades (id, name, department_id, brigadier_id) VALUES (3, 'Ustanovka brigada', 9, 36)")
    await msg(136, text="/start")
    async with async_session() as s:
        who_can = {i: await service.is_creator(s, await s.get(Employee, i)) for i in (1, 2, 3, 4, 5, 9, 36)}
    assert who_can == {1: True, 2: True, 3: False, 4: False, 5: False, 9: True, 36: True}, who_can
    for tg in (108, 136):  # sotuvchi, Ustanovka brigadiri — beradi, lekin "Barchaga" yo'q
        await msg(tg, text=f"Vazifa {tg}")
        assert fs.texts(tg)[-1] == ("Bu vazifami yoki obyektdagi kamchilik (da'vo)?" if tg == 136  # da'vo ham (3-modul)
                                    else "Bundan vazifa yaratamizmi?"), (tg, fs.texts(tg)[-1:])
        await cb(tg, "vz:new:yes")
        assert "vz:dep:all" not in fs.buttons(tg) and "vz:dep:kroy" in fs.buttons(tg)
        fs.clear()
        await cb(tg, "vz:dep:all")  # soxta tugma
        assert answers()[-1] == (NO, True)
        await cb(tg, "vz:x")
    ts = await create(108, "Sotuvchidan", "kroy", "vz:emp:6", old=False)
    tu = await create(136, "Ustanovkadan", "kroy", "vz:emp:6", old=False)
    assert (await one(VazifaTask, ts)).creator_id == 9 and (await one(VazifaTask, tu)).creator_id == 36
    await msg(103, text="Kroychi brigadiri vazifa bermoqchi")
    assert fs.texts(103)[-1].startswith("Vazifani faqat admin, rahbar")
    await msg(108, text="/ulash", chat_type="group", chat_id=-700)  # guruhni faqat admin/rahbar ulaydi
    assert fs.texts(-700) == []

    async with async_session() as s:
        expected = {e.id for e in await service.everyone(s, 2)}
    assert 2 not in expected and {1, 5, 6, 9, 36} <= expected
    fs.clear()
    await msg(101, text="Ertaga 09:00 majlis — hamma kelsin")
    await cb(101, "vz:new:yes")
    assert fs.buttons(101)[0] == "vz:dep:all"
    await cb(101, "vz:dep:all")
    assert fs.texts(101)[-1] == "Muddat?"
    await cb(101, "vz:bk")  # muddatdan -> bo'lim (ijrochi qadami yo'q)
    assert fs.texts(101)[-1] == "Qaysi bo'lim?"
    await cb(101, "vz:dep:all")
    await cb(101, "vz:dl:0")
    await cb(101, "vz:pb:2")
    await cb(101, "vz:pa:1")
    conf = fs.texts(101)[-1]
    assert f"Ijrochi: 📢 Barchaga — {len(expected)} kishi" in conf and "Bo'lim:" not in conf, conf
    assert "Botni hali ochmagan:" in conf and "Jarima (kechiksa): sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm)" in conf
    await asyncio.gather(cb(101, "vz:ok"), cb(101, "vz:ok"))  # ikki marta bosildi — bir marta yaratiladi
    await tf.settle()
    made = [r[0] for r in await q(select(VazifaTask).where(VazifaTask.title == "Ertaga 09:00 majlis — hamma kelsin"))]
    assert len(made) == len(expected), (len(made), len(expected))
    rows_ = {r[0].task_id: r[0] for r in await q(select(db.VazifaAssignee).where(
        db.VazifaAssignee.task_id.in_([t.id for t in made])))}
    assert len(rows_) == len(made) and {r.employee_id for r in rows_.values()} == expected  # har biriga bitta
    emps = {i: await one(Employee, i) for i in expected}
    for t in made:
        e = emps[rows_[t.id].employee_id]
        assert t.creator_id == 2 and t.penalty_ball == 1.0 and t.penalty_sum == 50000 and t.status == "sent"
        assert t.department_id == e.department_id
    summary = [x for x in fs.texts(101) if x.startswith("✅ 📢 Barchaga yuborildi:")]
    assert len(summary) == 1 and f"{len(made)} ta vazifa" in summary[0] and "Yetib bormadi" in summary[0], summary
    assert "Bloklagan Qodir" in summary[0] and not any(x.startswith("✅ Vazifa #") for x in fs.texts(101))
    assert not any("yetib bormadi. Unga havola" in x for x in fs.texts(101))  # har biri uchun alohida emas
    assert has(-601, "→ barchaga (") == 1 and not any("majlis" in x for x in fs.texts(-100600))
    assert has(104, "🆕 <b>Vazifa #") == 1 and has(105, "🆕 <b>Vazifa #") == 1 and has(136, "🆕 <b>Vazifa #") == 1
    ali_t = next(t.id for t in made if rows_[t.id].employee_id == 5)
    vali_t = next(t.id for t in made if rows_[t.id].employee_id == 6)
    await cb(104, f"vz:done:{ali_t}")  # har biri mustaqil
    await msg(104, photo=True)
    assert await status(ali_t) == "review" and await status(vali_t) == "sent"
    for t in made + [await one(VazifaTask, ts), await one(VazifaTask, tu)]:
        async with async_session() as s:
            service.cancel_task(s, await service.lock_task(s, t.id), 2, "test", tf.NOW[0])
            await s.commit()

    # ---- R. Sotuvchi topic'i (2026-12-02): bergan vazifasining butun yo'li, rasmlari bilan ----------
    service.CREATOR_TOPICS = {9: (-800, 55)}  # Sotuvchi Zarina -> guruh -800, topic 55

    def topic():
        return [m for m in fs.calls if type(m).__name__ in ("SendMessage", "CopyMessages") and m.chat_id == -800]

    def ttexts():
        return [m.text for m in topic() if type(m).__name__ == "SendMessage"]

    fs.clear()
    tr = await create(108, "Mijoz eshigi\nOshxona eshigi chiqib ketgan", "kroy", "vz:emp:5", photo=True,
                      ball=2, amount=1, old=False)
    await tf.settle()
    assert all(m.message_thread_id == 55 for m in topic()) and topic(), topic()
    first = ttexts()[0]
    assert first.startswith(f"🆕 <b>Vazifa #{tr}</b> · Kroychi") and "Ijrochi: Ali Valiyev" in first, first
    assert "Oshxona eshigi chiqib ketgan" in first and "Jarima (kechiksa): sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball · 2 083 so'm)" in first
    assert [type(m).__name__ for m in topic()] == ["SendMessage", "CopyMessages"]  # asl rasm ham
    name = f"#{tr} «Mijoz eshigi»"
    await cb(104, f"vz:acc:{tr}")
    await cb(104, f"vz:done:{tr}")
    await msg(104, photo=True)
    await cb(108, f"vz:back:{tr}")
    await msg(108, text="Rangi boshqa")
    await cb(104, f"vz:done:{tr}")
    await msg(104, photo=True)
    await cb(108, f"vz:ap:{tr}")
    await tf.settle()
    assert ttexts()[1:] == [f"✅ {name} qabul qildi — Ali Valiyev",
                            f"📷 {name} bajarildi — Ali Valiyev · o'z vaqtida",
                            f"↩️ {name} qaytarildi. Sabab: Rangi boshqa",
                            f"📷 {name} bajarildi — Ali Valiyev · o'z vaqtida",
                            f"✅ {name} yopildi — Ali Valiyev (o'z vaqtida)"], ttexts()
    assert sum(type(m).__name__ == "CopyMessages" for m in topic()) == 3  # asl rasm + 2 isbot

    fs.clear()
    tr2 = await create(108, "Ikkinchi", "kroy", "vz:emp:5", preset=0, old=False)
    await cb(104, f"vz:ref:{tr2}")
    await msg(104, text="Bu Kroychi ishi emas")
    await cb(108, f"vz:re:{tr2}")
    await cb(108, "vz:dep:kroy")
    await cb(108, "vz:emp:6")
    await cb(108, f"vz:chd:{tr2}")
    await cb(108, "vz:dl:1")  # +4 soat
    travel(minutes=190)
    await tick()  # avtomatik qabul
    travel(hours=1)
    await tick()  # muddat o'tdi
    await cb(108, f"vz:cn:{tr2}")
    await msg(108, text="Mijoz bekor qildi")
    await tf.settle()
    n2 = f"#{tr2} «Ikkinchi»"
    assert ttexts()[1:] == [f"❌ {n2} rad etdi — Ali Valiyev\nSabab: Bu Kroychi ishi emas",
                            f"🔁 {n2} endi — Vali Sardorov",
                            f"⏱ {n2} muddati o'zgardi: {logic.fmt_dt((await one(VazifaTask, tr2)).deadline)}",
                            f"✅ {n2} avtomatik qabul qilindi — Vali Sardorov",
                            f"🔴 {n2} muddati o'tdi — Vali Sardorov",
                            f"✖️ {n2} bekor qilindi. Sabab: Mijoz bekor qildi"], ttexts()
    assert ttexts()[0].startswith(f"🆕 <b>Vazifa #{tr2}</b>") and not any(
        type(m).__name__ == "CopyMessages" for m in topic())  # matnli vazifa — nusxa yo'q
    fs.clear()
    t_other = await create(101, "Rahbardan", "kroy", "vz:emp:6", old=False)  # topic'i yo'q odam — hech narsa
    await tf.settle()
    assert topic() == []
    async with async_session() as s:
        service.cancel_task(s, await service.lock_task(s, t_other), 2, "test", tf.NOW[0])
        await s.commit()
    service.CREATOR_TOPICS = {}

    # ---- O. Mini App: sahifa, statik, ruxsatlar -----------------------------------------------------
    import webapp
    from aiohttp.test_utils import TestClient, TestServer
    client = TestClient(TestServer(webapp.create_app(tf.bot, "testbot")))
    await client.start_server()

    async def api(tg, method, path, **kw):
        r = await client.request(method, "/api" + path, headers={"X-Telegram-Init-Data": tf.init_data(tg)}, **kw)
        return r.status, await r.json()

    r = await client.get("/")
    assert r.status == 200 and "<html" in (await r.text()).lower()
    r = await client.get("/js/app.js")
    assert r.status == 200
    st, deps = await api(104, "GET", "/departments")
    assert st == 200 and "Yashirin" not in str(deps), deps
    st, all_ = await api(102, "GET", "/tasks")  # kuzatuvchi — hammasini ko'radi
    assert st == 200 and {tl, tl2, tm} <= {t["id"] for t in all_}, all_
    for tg, path in ((104, "/settings"), (104, "/stats"), (104, "/groups"), (102, "/settings")):
        st, _ = await api(tg, "GET", path)
        assert st == 403, (tg, path, st)
    st, _ = await api(104, "GET", "/tasks/999999")
    assert st == 404
    st, _ = await api(997, "GET", "/me")  # Telegram'da bor, bazada yo'q
    assert st in (401, 403)
    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
    print("test_scenarios: OK")
