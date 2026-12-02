"""Uchidan-uchigacha: haqiqiy Postgres + haqiqiy aiogram dispetcheri + soxta Telegram sessiyasi.

    set TEST_DATABASE_URL=postgresql://postgres:@127.0.0.1:PORT/vz_test
    python tests/test_flow.py

Baza HAR SAFAR noldan quriladi (public sxema o'chiriladi) — shuning uchun faqat localhost'dagi
`vz_test*` nomli baza qabul qilinadi (prod bazaga adashib ulanib qolmasin). Trello jadvallari —
Trello bot modellaridagi NOT NULL/UNIQUE cheklovlari bilan nusxa (2026-11-29).
O'zgaruvchi berilmasa — SKIP (bazasiz tekshiruv: tests/test_logic.py).
"""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

URL = os.environ.get("TEST_DATABASE_URL", "")
if not URL:
    print("test_flow: SKIP (TEST_DATABASE_URL yo'q)")
    sys.exit(0)
_u = urlparse(URL)
assert _u.hostname in ("127.0.0.1", "localhost") and _u.path.lstrip("/").startswith("vz_test"), \
    "faqat localhost'dagi vz_test* baza!"
os.environ["DATABASE_URL"] = URL
os.environ["BOT_TOKEN"] = "123456:TEST"
os.environ["MINIAPP_BASE_URL"] = "https://vz.example"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.exceptions import TelegramForbiddenError  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.methods import CopyMessages, GetFile  # noqa: E402
from aiogram.types import (CallbackQuery, Chat, Contact, File, Message, MessageId, PhotoSize, Update,  # noqa: E402
                           User)
from sqlalchemy import select, text  # noqa: E402

import db  # noqa: E402
import handlers  # noqa: E402
import jobs  # noqa: E402
import logic  # noqa: E402
import service  # noqa: E402
from db import (Employee, KpiLog, VazifaAssignee, VazifaEvent, VazifaGroup, VazifaPenalty,  # noqa: E402
                VazifaSettings, VazifaTask, async_session)

jobs.SEND_GAP = jobs.GROUP_GAP = 0
logic.ALBUM_WAIT_SEC = 0.2

TRELLO_DDL = """
DROP SCHEMA public CASCADE; CREATE SCHEMA public;
CREATE TABLE departments (id serial PRIMARY KEY, name varchar(100) NOT NULL, module varchar(20) NOT NULL DEFAULT 'mebel',
  is_hidden boolean NOT NULL DEFAULT false, silent_penalty boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE brigades (id serial PRIMARY KEY, name varchar(100) NOT NULL, department_id int NOT NULL REFERENCES departments(id),
  brigadier_id int, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE employees (id serial PRIMARY KEY, telegram_id bigint UNIQUE, full_name varchar(150) NOT NULL,
  phone_number varchar(20) UNIQUE, role varchar(20) NOT NULL, department_id int REFERENCES departments(id),
  brigade_id int REFERENCES brigades(id), next_payment_date date, is_active boolean NOT NULL DEFAULT true,
  language varchar(2) NOT NULL DEFAULT 'uz', created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now());
ALTER TABLE brigades ADD FOREIGN KEY (brigadier_id) REFERENCES employees(id);
CREATE TABLE kpi_logs (id serial PRIMARY KEY, employee_id int NOT NULL REFERENCES employees(id), score numeric(8,2) NOT NULL,
  reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE penalty_rules (id serial PRIMARY KEY, department_id int REFERENCES departments(id), min_hours_late int NOT NULL,
  max_hours_late int, score int NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE app_settings (id serial PRIMARY KEY, default_penalty_multiplier float NOT NULL, balls_per_day_shift int NOT NULL,
  brigade_share_ratio float NOT NULL DEFAULT 0.5, created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now());
INSERT INTO departments (id, name, silent_penalty, is_hidden) VALUES
  (1, 'Kroychi', false, false), (2, 'Raspil Muborak', true, false), (3, 'Yashirin', false, true);
INSERT INTO brigades (id, name, department_id) VALUES (1, 'Kroychi brigada', 1);
INSERT INTO employees (id, telegram_id, full_name, phone_number, role, department_id, brigade_id) VALUES
  (1, 100, 'Admin Adminov', '+998900000100', 'admin', NULL, NULL),
  (2, 101, 'Habibulla Rahbar', '+998900000101', 'supervisor', NULL, NULL),
  (3, 102, 'Kuzatuvchi Ko''ruvchi', '+998900000102', 'observer', NULL, NULL),
  (4, 103, 'Brigadir Bek', '+998900000103', 'brigadier', 1, NULL),
  (5, 104, 'Ali Valiyev', '+998900000104', 'worker', 1, 1),
  (6, 105, 'Vali Sardorov', '+998900000105', 'worker', 1, 1),
  (7, NULL, 'Xurshid Ochmagan', '+998 90 111-22-33', 'worker', 1, 1),
  (8, 107, 'Raspilchi Rustam', '+998900000107', 'worker', 2, NULL),
  (9, 108, 'Sotuvchi Zarina', '+998900000108', 'seller', NULL, NULL),
  (10, 109, 'Bloklagan Qodir', '+998900000109', 'worker', 1, NULL);
UPDATE brigades SET brigadier_id = 4 WHERE id = 1;
SELECT setval('employees_id_seq', 10); SELECT setval('departments_id_seq', 3); SELECT setval('brigades_id_seq', 1);
INSERT INTO penalty_rules (department_id, min_hours_late, max_hours_late, score) VALUES
  (NULL, 0, 24, -1), (NULL, 24, 48, -1), (NULL, 48, 72, -3), (NULL, 72, 96, -3), (NULL, 96, NULL, -5);
INSERT INTO app_settings (default_penalty_multiplier, balls_per_day_shift) VALUES (1.0, 5);
"""

BLOCKED = {109}


class FakeSession(BaseSession):
    """Telegram API o'rniga: har chaqiruvni yozib oladi va mos javob qaytaradi."""

    def __init__(self):
        super().__init__()
        self.calls: list = []
        self.mid = 1000

    async def make_request(self, bot, method, timeout=None):
        await asyncio.sleep(0.01)  # haqiqiy tarmoq kabi — boshqa handlerlarga navbat beradi (poyga sinovi)
        chat_id = getattr(method, "chat_id", None)
        if chat_id in BLOCKED:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        self.calls.append(method)
        if isinstance(method, CopyMessages):
            out = []
            for _ in method.message_ids:
                self.mid += 1
                out.append(MessageId(message_id=self.mid))
            return out
        if isinstance(method, GetFile):
            return File(file_id=method.file_id, file_unique_id="u", file_size=10, file_path="photos/a.jpg")
        name = type(method).__name__
        if name.startswith("Send") or name == "EditMessageText":
            self.mid += 1
            return Message(message_id=self.mid, date=datetime.now(), chat=Chat(id=chat_id or 0, type="private"),
                           text=getattr(method, "text", None))
        return True

    async def stream_content(self, *a, **kw):
        yield b"x"

    async def close(self):
        pass

    # --- yordamchilar ---
    def texts(self, chat_id) -> list[str]:
        return [m.text for m in self.calls if type(m).__name__ in ("SendMessage", "EditMessageText")
                and m.chat_id == chat_id]

    def last(self, chat_id):
        return [m for m in self.calls if type(m).__name__ in ("SendMessage", "EditMessageText")
                and m.chat_id == chat_id][-1]

    def buttons(self, chat_id) -> list[str]:
        kb = self.last(chat_id).reply_markup
        return [b.callback_data or b.text for row in (kb.inline_keyboard if kb else []) for b in row]

    def clear(self):
        self.calls.clear()


fs = FakeSession()
bot = Bot(token="123456:TEST", session=fs)
dp = Dispatcher(storage=MemoryStorage())
dp.include_router(handlers.router)
jobs.BOT_USERNAME = "testbot"
UID = iter(range(1, 10 ** 6))
# oy o'rtasidan boshlanadi: test vaqtni ~3 kun suradi, oy almashib ball ikkiga bo'linmasin (oy almashishi — 7-bo'limda)
NOW = [datetime.now(timezone.utc).replace(day=10, hour=6, minute=0, second=0, microsecond=0)]
service.utcnow = lambda: NOW[0]


def travel(**kw):
    NOW[0] = NOW[0] + timedelta(**kw)


def _user(uid):
    return User(id=uid, is_bot=False, first_name=f"u{uid}")


async def msg(uid, text=None, photo=None, caption=None, contact=None, chat_type="private", chat_id=None,
              media_group_id=None):
    n = next(UID)
    m = Message(message_id=n, date=datetime.now(), chat=Chat(id=chat_id or uid, type=chat_type, title="G"),
                from_user=_user(uid), text=text, caption=caption, contact=contact, media_group_id=media_group_id,
                photo=[PhotoSize(file_id=f"ph{n}", file_unique_id=f"u{n}", width=1, height=1, file_size=100)]
                if photo else None)
    await dp.feed_update(bot, Update(update_id=n, message=m))
    return n


async def cb(uid, data, message_id=1, chat_type="private", chat_id=None):
    n = next(UID)
    q = CallbackQuery(id=str(n), from_user=_user(uid), chat_instance="ci", data=data,
                      message=Message(message_id=message_id, date=datetime.now(),
                                      chat=Chat(id=chat_id or uid, type=chat_type, title="G"), text="..."))
    await dp.feed_update(bot, Update(update_id=n, callback_query=q))


async def settle():
    while jobs._BG:
        await asyncio.gather(*list(jobs._BG))


async def q(stmt):
    async with async_session() as s:
        return (await s.execute(stmt)).all()


async def one(model, id_):
    async with async_session() as s:
        return await s.get(model, id_)


async def kpi(emp_id):
    rows = await q(select(KpiLog.score, KpiLog.reason).where(KpiLog.employee_id == emp_id).order_by(KpiLog.id))
    return [(float(s), r) for s, r in rows]


async def penalties(task_id):
    return [r[0] for r in await q(select(VazifaPenalty).where(VazifaPenalty.task_id == task_id)
                                  .order_by(VazifaPenalty.month))]


async def legacy(task_id):
    """Eski (2026-11-30 gacha) vazifa: tanlangan jarima yo'q — soatlik formula (TZ §7)."""
    async with async_session() as s:
        await s.execute(text(f"UPDATE vazifa_tasks SET penalty_ball = NULL WHERE id = {int(task_id)}"))
        await s.commit()


async def create(creator_tg, content, dep, pick, preset=0, photo=False, ball=0, amount=0, old=True):
    """Yaratish oqimi: xabar -> Ha -> bo'lim -> ijrochi -> muddat -> jarima bali -> summa -> Yuborish.
    old=True — keyin eski vazifaga aylantiriladi (soatlik formula testlari uchun)."""
    if photo:
        await msg(creator_tg, photo=True, caption=content)
    else:
        await msg(creator_tg, text=content)
    assert fs.texts(creator_tg)[-1] in ("Bundan vazifa yaratamizmi?",  # Ustanovka brigadiri — da'vo tugmasi ham
                                        "Bu vazifami yoki obyektdagi kamchilik (da'vo)?"), fs.texts(creator_tg)[-1:]
    await cb(creator_tg, "vz:new:yes")
    await cb(creator_tg, f"vz:dep:{dep}")
    await cb(creator_tg, pick)
    await cb(creator_tg, f"vz:dl:{preset}")
    await cb(creator_tg, f"vz:pb:{ball}")
    await cb(creator_tg, f"vz:pa:{amount}")
    await cb(creator_tg, "vz:ok")
    await settle()
    async with async_session() as s:
        tid = await s.scalar(select(VazifaTask.id).order_by(VazifaTask.id.desc()).limit(1))
    if old:
        await legacy(tid)
    return tid


async def main():
    async with db.engine.begin() as conn:
        for stmt in TRELLO_DDL.split(";"):
            if stmt.strip():
                await conn.execute(text(stmt))
    await db.init_db()
    await db.init_db()  # idempotent

    # ---- /start: Trello'da ro'yxatdan o'tganlar darhol taniladi --------------------------
    for tg in (100, 101, 102, 103, 104, 105, 107, 108):
        await msg(tg, text="/start")
        assert "Assalomu alaykum" in fs.texts(tg)[-1], fs.texts(tg)
    await msg(999, text="/start")
    assert "telefon" in fs.texts(999)[-1]
    await msg(104, text="salom")  # oddiy ishchi vazifa ocholmaydi
    assert "Vazifani faqat admin, rahbar" in fs.texts(104)[-1]

    # ---- 1. Rasmli vazifa: yaratish -> yetkazish -> qabul -> kechikish -> ball ------------------
    fs.clear()
    await msg(101, photo=True, caption="Eshik qiyshiq — tuzatish\nChap eshik 2 sm pastda")
    await cb(101, "vz:new:yes")
    deps = fs.buttons(101)
    assert deps == ["vz:dep:all"] + [f"vz:dep:{k}" for k, _, _ in service.PICKER] + ["vz:bk", "vz:x"], deps  # TZ §6.2 ro'yxati
    await cb(101, "vz:dep:kroy")
    picker = fs.last(101)
    assert "Kimga? (Kroychi)" in picker.text and "⚠️" in picker.text
    labels = [b.text for row in picker.reply_markup.inline_keyboard for b in row]
    assert "👷 Brigadir: Brigadir Bek" in labels and "Xurshid Ochmagan ⚠️" in labels, labels
    assert "Ali Valiyev" in labels and "Brigadir Bek" not in labels  # brigadir faqat alohida qatorda
    await cb(101, "vz:emp:5")
    assert fs.last(101).text == "Muddat?"
    await cb(101, "vz:dl:0")  # +2h
    assert fs.last(101).text == "Muddat o'tsa — jarima bali?"
    assert fs.buttons(101) == [f"vz:pb:{i}" for i in range(7)] + ["vz:bk", "vz:x"], fs.buttons(101)
    await cb(101, "vz:pb:0")
    assert fs.last(101).text == "Muddat o'tsa — jarima summasi?"
    assert fs.buttons(101) == [f"vz:pa:{i}" for i in range(5)] + ["vz:bk", "vz:x"], fs.buttons(101)
    await cb(101, "vz:pa:0")
    confirm = fs.last(101).text
    assert "Jarima (kechiksa): yo'q" in confirm, confirm
    assert "Nomi: Eshik qiyshiq — tuzatish" in confirm and "Ijrochi: Ali Valiyev" in confirm and "⚠️" not in confirm
    await asyncio.gather(cb(101, "vz:ok"), cb(101, "vz:ok"))  # bir vaqtda ikki marta — ikkinchi vazifa YO'Q
    await settle()
    tasks = await q(select(VazifaTask))
    assert len(tasks) == 1, tasks
    t1 = tasks[0][0]
    await legacy(t1.id)
    assert t1.status == "sent" and t1.title == "Eshik qiyshiq — tuzatish" and t1.department_id == 1
    assert abs((t1.deadline - NOW[0]).total_seconds() - 7200) < 2
    copies = [c for c in fs.calls if isinstance(c, CopyMessages)]
    assert len(copies) == 1 and copies[0].chat_id == 104  # rasm aynan nusxalandi
    card = fs.last(104)
    assert card.text.startswith(f"🆕 <b>Vazifa #{t1.id}</b> · Kroychi") and "Berdi: Habibulla Rahbar" in card.text
    assert "Chap eshik 2 sm pastda" in card.text and "Rad etish mumkin:" in card.text
    assert fs.buttons(104)[:2] == [f"vz:acc:{t1.id}", f"vz:ref:{t1.id}"], fs.buttons(104)
    row = (await q(select(VazifaAssignee).where(VazifaAssignee.task_id == t1.id)))[0][0]
    assert row.delivered_at is not None and row.card_message_id
    assert any(f"✅ Vazifa #{t1.id} yuborildi — Ali Valiyev" in t for t in fs.texts(101))
    assert fs.buttons(101)[:3] == [f"vz:chd:{t1.id}", f"vz:re:{t1.id}", f"vz:cn:{t1.id}"]

    await cb(104, f"vz:acc:{t1.id}")
    assert (await one(VazifaTask, t1.id)).status == "accepted"
    await cb(104, f"vz:ref:{t1.id}")  # qabul qilgach rad etib bo'lmaydi
    assert (await one(VazifaTask, t1.id)).status == "accepted"
    async with async_session() as s:  # servis darajasida ham (handler chetlab o'tilsa)
        task = await service.lock_task(s, t1.id)
        r = await service.active_row(s, t1.id, 5)
        assert await service.refuse(s, task, r, "sabab", NOW[0]) is None and r.removed_at is None
        await s.rollback()

    # 10 soat kechikish: tick -> birinchi "muddat o'tdi" + ball -0,42
    travel(hours=12)
    fs.clear()
    await jobs.tick(bot)
    await settle()
    assert any("muddati o'tdi. Har boshlangan soat" in t for t in fs.texts(104)), fs.texts(104)
    assert any(f"🔴 #{t1.id} muddati o'tdi — Ali Valiyev" in t for t in fs.texts(101))
    assert await kpi(5) == [(-0.42, f"Vazifa: #{t1.id} «Eshik qiyshiq — tuzatish» — muddatdan 10 soat kech")]
    emp5 = await one(Employee, 5)
    assert emp5.next_payment_date.day == 15
    # ikki tick parallel (deploy: ikki jarayon) — takroriy xabar ham, ball ham YO'Q
    before = await kpi(5)
    fs.clear()
    await asyncio.gather(jobs.tick(bot), jobs.tick(bot))
    assert fs.texts(104) == [] and fs.texts(101) == [] and await kpi(5) == before

    # takroriy eslatma (3 soatdan keyin) — joriy ball bilan
    travel(hours=3)
    fs.clear()
    await jobs.tick(bot)
    rep = [t for t in fs.texts(104) if "hali yopilmagan" in t]
    assert len(rep) == 1 and "Hozircha jarima: -0,42 ball" in rep[0], rep
    assert fs.texts(101) == []  # creator'ga takror yo'q
    assert (await kpi(5))[0][0] == -0.54  # 13 soat

    # ---- Bajarildi -> rasm -> tekshiruv (ball to'xtaydi) -> qaytarish -> qabul ------------------
    await cb(104, f"vz:done:{t1.id}")
    await msg(104, text="tayyor")
    assert fs.texts(104)[-1].startswith("Rasm yoki video kerak")
    fs.clear()
    await msg(104, photo=True)
    assert (await one(VazifaTask, t1.id)).status == "review"
    review_card = fs.last(101)
    assert f"📷 #{t1.id} bajarildi deb yuborildi — Ali Valiyev" in review_card.text
    assert "13 soat kechikdi · -0,54 ball" in review_card.text, review_card.text
    travel(hours=5)
    await jobs.tick(bot)  # tekshiruvda — ball o'smaydi; 2 soatdan ko'p — eslatma
    assert (await kpi(5))[0][0] == -0.54
    assert any("tekshiruvingizni kutyapti (Ali Valiyev, 5 soatdan beri)" in t for t in fs.texts(101)), fs.texts(101)
    await cb(105, f"vz:ap:{t1.id}")  # begona — ruxsat yo'q
    assert (await one(VazifaTask, t1.id)).status == "review"
    await cb(101, f"vz:back:{t1.id}")
    await msg(101, text="ok")  # juda qisqa
    await msg(101, text="Rang mos emas, qayta bo'yang")
    assert (await one(VazifaTask, t1.id)).status == "accepted"
    assert any("↩️" in t and "Rang mos emas" in t for t in fs.texts(104))
    assert fs.buttons(104)[0] == f"vz:done:{t1.id}"  # yangi karta [📷 Bajarildi]
    travel(hours=2)
    await jobs.tick(bot)
    assert (await kpi(5))[0][0] == -0.63  # 13 + 2 = 15 soat (tekshiruvdagi 5 soat yozilmadi)
    await cb(104, f"vz:done:{t1.id}")
    await msg(104, photo=True)
    fs.clear()
    await cb(101, f"vz:ap:{t1.id}")
    await cb(101, f"vz:ap:{t1.id}")  # ikki marta
    await settle()
    t1r = await one(VazifaTask, t1.id)
    assert t1r.status == "done" and t1r.closed_at is not None
    assert fs.texts(104) == [f"✅ #{t1.id} qabul qilindi. Jarima: -0,63 ball."], fs.texts(104)
    assert len(await q(select(VazifaEvent).where(VazifaEvent.task_id == t1.id, VazifaEvent.kind == "done"))) == 1

    # ---- 2. Brigadirga -> ishchilarga taqsimlash -> rad -> "o'zim bajaraman" -> muddat -> bekor ----------
    fs.clear()
    t2 = await create(101, "Polni yuving", "kroy", "vz:brg:4", preset=1)
    assert fs.buttons(103)[:3] == [f"vz:acc:{t2}", f"vz:ref:{t2}", f"vz:dlg:{t2}"]
    assert not [c for c in fs.calls if isinstance(c, CopyMessages)]  # faqat matn — nusxa kerak emas
    await cb(104, f"vz:dlg:{t2}")  # ishchi taqsimlay olmaydi
    await cb(103, f"vz:dlg:{t2}")
    assert [b for b in fs.buttons(103) if b.startswith("vz:dw:")] == ["vz:dw:5", "vz:dw:6", "vz:dw:7"]
    await cb(103, "vz:dok")
    assert (await one(VazifaTask, t2)).status == "sent"  # hech kim tanlanmagan — o'zgarish yo'q
    await cb(103, "vz:dw:5")
    await cb(103, "vz:dw:6")
    await cb(103, "vz:dok")
    await settle()
    act = {r[0].employee_id: r[0] for r in await q(select(VazifaAssignee).where(VazifaAssignee.task_id == t2))}
    assert act[4].removed_at is not None and act[5].kind == act[6].kind == "delegated" and act[5].assigned_by == 4
    assert act[5].delivered_at and act[6].delivered_at
    assert any("Ali Valiyev va Vali Sardorov" in t for t in fs.texts(103)), fs.texts(103)
    await cb(105, f"vz:ref:{t2}")
    await msg(105, text="Bu mening ishim emas")
    assert (await one(VazifaTask, t2)).status == "sent"  # Ali hali faol
    assert "rad etdi" in fs.last(103).text and fs.buttons(103) == [f"vz:dlg:{t2}", f"vz:self:{t2}"]
    await cb(104, f"vz:ref:{t2}")
    await msg(104, text="Vaqtim yo'q")
    assert (await one(VazifaTask, t2)).status == "refused"
    await cb(103, f"vz:self:{t2}")
    t2r = await one(VazifaTask, t2)
    assert t2r.status == "accepted", t2r.status
    assert fs.buttons(103)[:2] == [f"vz:done:{t2}", f"vz:dlg:{t2}"]
    await cb(103, f"vz:self:{t2}")  # ikkinchi marta — yangi qator yo'q
    assert len(await q(select(VazifaAssignee).where(VazifaAssignee.task_id == t2,
                                                    VazifaAssignee.removed_at.is_(None)))) == 1
    # muddatni o'zgartirish (qo'lda)
    await cb(101, f"vz:chd:{t2}")
    await cb(101, "vz:dl:m")
    await msg(101, text="25:00")
    assert fs.texts(101)[-1].startswith("Tushunmadim")
    await msg(101, text="09:00 x")
    future = logic.local_now(NOW[0]) + timedelta(days=2)
    await msg(101, text=future.strftime("%d.%m.%Y 18:00"))
    assert logic.local_now((await one(VazifaTask, t2)).deadline).strftime("%d.%m %H:%M") == future.strftime("%d.%m 18:00")
    assert any("muddati o'zgardi" in t for t in fs.texts(103))
    # bekor qilish
    await cb(101, f"vz:cn:{t2}")
    await msg(101, text="Kerak emas bo'ldi")
    assert (await one(VazifaTask, t2)).status == "cancelled"
    assert any("bekor qilindi. Sabab: Kerak emas bo'ldi" in t for t in fs.texts(103))
    await cb(103, f"vz:done:{t2}")  # yopiq vazifa — hech narsa
    assert (await one(VazifaTask, t2)).status == "cancelled"

    # ---- 3. Botni ochmagan ijrochi: ogohlantirish, keyin telefon bilan ulanadi -> yetkaziladi ---------
    fs.clear()
    await msg(101, text="Stanokni tozalang")
    await cb(101, "vz:new:yes")
    await cb(101, "vz:dep:kroy")
    await cb(101, "vz:emp:7")
    await cb(101, "vz:dl:0")
    await cb(101, "vz:pb:0")
    await cb(101, "vz:pa:0")
    assert "botni hali ochmagan" in fs.last(101).text
    await cb(101, "vz:ok")
    t3 = (await q(select(VazifaTask.id).order_by(VazifaTask.id.desc()).limit(1)))[0][0]
    await legacy(t3)
    assert any(f"#{t3} yetib bormadi. Unga havola yuboring: t.me/testbot?start=v{t3}" in t for t in fs.texts(101))
    r3 = (await q(select(VazifaAssignee).where(VazifaAssignee.task_id == t3)))[0][0]
    assert r3.delivered_at is None
    await msg(106, contact=Contact(phone_number="998901112233", first_name="X", user_id=999))  # boshqaning kontakti
    assert (await one(Employee, 7)).telegram_id is None
    await msg(106, contact=Contact(phone_number="+998 90 111 22 33", first_name="X", user_id=106))
    assert (await one(Employee, 7)).telegram_id == 106
    assert fs.last(106).text.startswith(f"🆕 <b>Vazifa #{t3}</b>")
    assert any(f"Xurshid Ochmagan botni ochdi, #{t3} yetib bordi" in t for t in fs.texts(101))

    # ---- 4. Bloklagan ijrochi --------------------------------------------------------------------
    fs.clear()
    t4 = await create(101, "Qodirga vazifa", "kroy", "vz:emp:10")
    assert any(f"#{t4} yetib bormadi" in t for t in fs.texts(101))

    # ---- 5. Ofis xodimi (S7), muddat uzaytirilsa ball kamayadi (S8), oylik kuni qaytadi -------------
    async with async_session() as s:
        await s.execute(text("UPDATE app_settings SET balls_per_day_shift = 1"))
        await s.commit()
    t5 = await create(100, "Hisobot tayyorlang", "sotuv", "vz:emp:9")
    travel(hours=32, minutes=1)  # muddatdan 30 soat 1 daqiqa — boshlangan 31 soat
    await jobs.tick(bot)
    assert await kpi(9) == [(-1.29, f"Vazifa: #{t5} «Hisobot tayyorlang» — muddatdan 31 soat kech")], await kpi(9)
    assert (await one(Employee, 9)).next_payment_date.day == 16  # 1,29 ball / 1 -> 1 kun
    await cb(100, f"vz:chd:{t5}")
    await cb(100, "vz:dl:0")  # +2h — kechikish yo'q bo'ldi
    assert await kpi(9) == []  # kpi_logs qatori o'chdi
    (p5,) = await penalties(t5)
    assert p5.score == 0 and p5.kpi_log_id is None and p5.cancelled_at is None
    assert (await one(Employee, 9)).next_payment_date.day == 15
    assert any("muddati o'zgardi" in t for t in fs.texts(108))

    # ---- 6. Admin jarimani bekor qiladi — keyin qayta yozilmaydi (TZ §7.7) ----------------------------
    travel(hours=5)  # yangi muddatdan 3 soat kech
    await jobs.tick(bot)
    assert await kpi(9) == [(-0.13, f"Vazifa: #{t5} «Hisobot tayyorlang» — muddatdan 3 soat kech")], await kpi(9)
    async with async_session() as s:
        await service.lock_task(s, t5)
        row = await s.get(VazifaPenalty, p5.id)
        await service.cancel_penalty(s, row, await s.get(Employee, 1))
        await s.commit()
    assert await kpi(9) == []
    travel(hours=10)
    await jobs.tick(bot)
    assert await kpi(9) == []
    assert (await one(Employee, 9)).next_payment_date.day == 15

    # ---- 7. Silent bo'lim (raspil): ball yoziladi, lekin xodimga aytilmaydi; oy almashishi -------------
    fs.clear()
    t6 = await create(101, "Raspil xatosi", "raspil", "vz:emp:8")
    travel(hours=7)  # 5 soat kech
    await jobs.tick(bot)
    over = [t for t in fs.texts(107) if "muddati o'tdi" in t]
    assert over == [f"🔴 #{t6} muddati o'tdi."], over
    assert (await kpi(8))[0][0] == -0.21
    await msg(107, text="/ball")
    assert fs.texts(107)[-1] == "Bu bo'limda ball ko'rsatilmaydi."
    nxt = logic.shift_month(logic.kpi_month(NOW[0]), 1)
    later = datetime(nxt.year, nxt.month, 1, 3, tzinfo=timezone.utc)
    async with async_session() as s:
        task = await service.lock_task(s, t6)
        await service.sync_penalties(s, task, later)
        await s.commit()
    p6 = await penalties(t6)
    assert [p.month for p in p6] == [logic.kpi_month(NOW[0]), nxt] and p6[0].score == -0.21
    hours = int(((later - (await one(VazifaTask, t6)).deadline).total_seconds() + 3599) // 3600)
    total = logic.penalty_score(logic_rules(), hours, 1.0)
    assert logic.round_ball(p6[0].score + p6[1].score) == total, (p6, total)  # har oy o'z ulushini oladi
    assert len(await kpi(8)) == 2
    async with async_session() as s:  # test vaqti orqaga qaytmasin: t6 ni yopamiz
        task = await service.lock_task(s, t6)
        service.cancel_task(s, task, 2, "test", later)
        await s.commit()

    # ---- 8. Guruh: /ulash, yangi vazifa e'loni, statistika ikki marta yuborilmaydi ----------------------
    fs.clear()
    await msg(104, text="/ulash", chat_type="group", chat_id=-500)
    assert fs.texts(-500) == []  # ishchiga javob yo'q
    await msg(101, text="/ulash", chat_type="group", chat_id=-500)
    assert "vz:gl:1" in fs.buttons(-500) and "vz:gl:0" in fs.buttons(-500)
    await cb(101, "vz:gl:1", chat_type="group", chat_id=-500)
    assert (await q(select(VazifaGroup.department_id).where(VazifaGroup.chat_id == -500)))[0][0] == 1
    assert "«Kroychi» bo'limiga ulandi" in fs.texts(-500)[-1]
    await cb(101, "vz:gl:0", chat_type="group", chat_id=-501)
    t7 = await create(101, "Guruhli vazifa", "kroy", "vz:emp:6")
    assert any(t.startswith(f"🆕 #{t7} Guruhli vazifa → Vali Sardorov") for t in fs.texts(-500)), fs.texts(-500)
    assert not any(f"#{t7}" in t for t in fs.texts(-501))  # bo'lim vazifasi umumiy guruhga emas
    fs.clear()
    async with async_session() as s:  # yashirin bo'limdagi (eski) vazifa — o'z nomi bilan chiqsin
        await service.create_task(s, await s.get(Employee, 2), 3, "Yashirin bo'lim vazifasi", None,
                                  NOW[0] + timedelta(hours=5), 101, [], [], 6, "direct")
        await s.commit()
    await asyncio.gather(jobs.send_stats(bot, "18:00"), jobs.send_stats(bot, "18:00"))
    dept_msgs = fs.texts(-500)
    assert len(dept_msgs) == 1 and dept_msgs[0].startswith("📊 <b>Vazifalar — Kroychi</b>"), dept_msgs
    assert "• Vali Sardorov — 1" in dept_msgs[0] and "jarimasi" in dept_msgs[0]
    gen = fs.texts(-501)
    assert len(gen) == 1 and "hamma bo'limlar" in gen[0] and "Raspil" in gen[0], gen
    assert "• Yashirin — 1" in gen[0] and "• Kroychi —" in gen[0], gen  # TZ §8.5: hamma bo'lim bir qatordan
    assert "• Bo'limsiz (ofis) — 1" in gen[0], gen
    for tg in (100, 101, 102):
        assert len([t for t in fs.texts(tg) if t.startswith("📊")]) == 1, tg
    assert not [t for t in fs.texts(104) if t.startswith("📊")]
    st = await one(VazifaSettings, 1)
    assert st.last_stats_key.endswith(" 18:00")

    # ---- 9. Albom: ikki rasm -> bitta savol, bitta vazifa ---------------------------------------
    fs.clear()
    n_before = len(await q(select(VazifaTask.id)))
    await asyncio.gather(msg(100, photo=True, caption="Albomli vazifa", media_group_id="g1"),
                         msg(100, photo=True, media_group_id="g1"))
    assert fs.texts(100).count("Bundan vazifa yaratamizmi?") == 1
    await cb(100, "vz:new:yes")
    await cb(100, "vz:dep:kroy")
    await cb(100, "vz:emp:5")
    await cb(100, "vz:dl:0")
    await cb(100, "vz:pb:0")
    await cb(100, "vz:pa:0")
    await cb(100, "vz:ok")
    await settle()
    assert len(await q(select(VazifaTask.id))) == n_before + 1
    await legacy((await q(select(VazifaTask.id).order_by(VazifaTask.id.desc()).limit(1)))[0][0])
    t8 = await one(VazifaTask, (await q(select(VazifaTask.id).order_by(VazifaTask.id.desc()).limit(1)))[0][0])
    assert len(t8.source_message_ids) == 2 and t8.title == "Albomli vazifa"
    copies = [c for c in fs.calls if isinstance(c, CopyMessages) and c.chat_id == 104]
    assert len(copies) == 1 and len(copies[0].message_ids) == 2

    # ---- 10. Qabul jarayoni (2026-11-30): 1- va 2-soatda yangi xabar, 3-soatda "10 daqiqadan keyin", 3:10 da qabul ----
    async def r8():
        return (await q(select(VazifaAssignee).where(VazifaAssignee.task_id == t8.id)))[0][0]

    def mine8(prefix):
        return [m for m in fs.calls if type(m).__name__ == "SendMessage" and m.chat_id == 104
                and m.text.startswith(prefix)]

    first_card = (await r8()).card_message_id
    assert "Rad etish mumkin:" in fs.last(104).text and "(3 soat 10 daqiqa)" in fs.last(104).text, fs.last(104).text
    fs.clear()
    travel(minutes=59)
    await jobs.tick(bot)
    assert not mine8(f"🔔 #{t8.id}")
    travel(minutes=1)
    await jobs.tick(bot)
    await jobs.tick(bot)  # ikkinchi tick — takror yo'q
    n1 = mine8(f"🔔 #{t8.id} — vazifani hali qabul qilmadingiz.")
    assert len(n1) == 1 and [b.callback_data for b in n1[0].reply_markup.inline_keyboard[0]] ==         [f"vz:acc:{t8.id}", f"vz:ref:{t8.id}"], n1
    old = [c for c in fs.calls if type(c).__name__ == "EditMessageReplyMarkup" and c.chat_id == 104
           and c.message_id == first_card]
    assert old and old[-1].reply_markup is None  # eski xabardagi tugmalar olindi
    assert (await r8()).card_message_id != first_card and (await r8()).nudges == 1
    travel(hours=1)
    await jobs.tick(bot)
    assert len(mine8(f"🔔 #{t8.id}")) == 2
    travel(hours=1)
    await jobs.tick(bot)
    warn = mine8(f"⚠️ #{t8.id} — 10 daqiqadan keyin avtomatik qabul qilinadi.")
    assert len(warn) == 1 and len(mine8(f"🔔 #{t8.id}")) == 2 and (await r8()).accepted_at is None
    await asyncio.gather(jobs.tick(bot), jobs.tick(bot))
    assert len(mine8(f"⚠️ #{t8.id}")) == 1
    travel(minutes=9)
    await jobs.tick(bot)
    assert (await r8()).accepted_at is None and (await one(VazifaTask, t8.id)).status == "sent"
    travel(minutes=1)
    await jobs.tick(bot)
    row8 = await r8()
    assert row8.accepted_at is not None and (await one(VazifaTask, t8.id)).status == "accepted"
    edits = [c for c in fs.calls if type(c).__name__ == "EditMessageReplyMarkup" and c.chat_id == 104
             and c.message_id == row8.card_message_id]
    assert edits and edits[-1].reply_markup.inline_keyboard[0][0].callback_data == f"vz:done:{t8.id}"
    assert len(mine8(f"✅ #{t8.id} avtomatik qabul qilindi.")) == 1
    await cb(104, f"vz:ref:{t8.id}")
    assert (await one(VazifaTask, t8.id)).status == "accepted"
    travel(hours=1)
    await jobs.tick(bot)
    assert len(mine8(f"🔔 #{t8.id}")) == 2 and len(mine8(f"✅ #{t8.id} avtomatik")) == 1  # qabuldan keyin jim

    # ---- 11. /vazifalar ----------------------------------------------------------------------------
    await msg(101, text="/vazifalar")
    out = "\n".join(fs.texts(101)[-2:])
    assert "Men bergan ochiq vazifalar" in out and f"#{t7} Guruhli vazifa" in out, out

    # ---- 11b. O'ziga vazifa: muddat o'tganda BITTA xabar (TZ §3) ----------------------------------
    t9 = await create(100, "O'zimga eslatma", "rest", "vz:emp:1")
    await cb(100, f"vz:acc:{t9}")
    travel(hours=3)
    fs.clear()
    await jobs.tick(bot)
    mine9 = [t for t in fs.texts(100) if f"#{t9} muddati o'tdi" in t]
    assert len(mine9) == 1, mine9

    # ---- 12. Mini App API (TZ §10) -------------------------------------------------------------
    import webapp
    from aiohttp.test_utils import TestClient, TestServer
    client = TestClient(TestServer(webapp.create_app(bot, "testbot")))
    await client.start_server()

    async def api(tg, method, path, **kw):
        r = await client.request(method, "/api" + path, headers={"X-Telegram-Init-Data": init_data(tg)}, **kw)
        body = await (r.read() if path.startswith("/media") else r.json())
        return r.status, body

    st, body = await api(104, "GET", "/me")
    assert st == 200 and body["sees_all"] is False and body["role"] == "worker"
    r = await client.get("/api/me")
    assert r.status == 401
    r = await client.get("/api/me", headers={"X-Telegram-Init-Data": init_data(104).replace("hash=", "hash=0")})
    assert r.status == 401
    st, mine = await api(104, "GET", "/tasks?status=done")
    assert st == 200 and [t["id"] for t in mine] == [t1.id] and mine[0]["ball"] == -0.63
    st, mine = await api(104, "GET", "/tasks")
    assert {t["id"] for t in mine} == {t8.id}, mine  # ochiq: faqat o'zi ijrochi bo'lgan
    st, _ = await api(104, "GET", f"/tasks/{t3}")
    assert st == 403  # Xurshidning vazifasi — Ali ko'ra olmaydi
    st, brig = await api(103, "GET", "/tasks")
    assert {t3, t7, t8.id} <= {t["id"] for t in brig}, brig  # brigadir — o'z brigadasi a'zolari ham
    st, card = await api(104, "GET", f"/tasks/{t1.id}")
    assert st == 200 and card["status"] == "done" and card["can_control"] is False
    kinds = [e["text"] for e in card["events"]]
    assert kinds[0].startswith("Vazifa yaratildi → Ali Valiyev") and any("Qaytarildi. Sabab: Rang mos emas" in k
                                                                         for k in kinds), kinds
    assert card["penalties"][0]["score"] == -0.63 and card["penalties"][0]["can_cancel"] is False
    assert {m["purpose"] for m in card["media"]} == {"task", "proof"}
    st, raw = await api(104, "GET", f"/media/{card['media'][0]['id']}")
    assert st == 200 and raw == b"x"
    st, _ = await api(105, "GET", f"/media/{card['media'][0]['id']}")
    assert st == 403
    st, silent_card = await api(107, "GET", f"/tasks/{t6}")
    assert st == 200 and silent_card["ball_hidden"] is True and silent_card["penalties"] == []
    assert all(a["ball"] is None for a in silent_card["assignees"])
    st, _ = await api(104, "GET", "/dashboard")
    assert st == 403
    st, dash = await api(102, "GET", "/dashboard")
    assert st == 200 and dash["tiles"]["open"] >= 3, dash
    st, _ = await api(102, "POST", f"/tasks/{t7}/controls")
    assert st == 403  # kuzatuvchi faqat ko'radi
    fs.clear()
    st, _ = await api(101, "POST", f"/tasks/{t7}/controls")
    assert st == 200 and f"vz:re:{t7}" in fs.buttons(101) and "Vazifa #" in fs.last(101).text
    st, _ = await api(105, "POST", f"/tasks/{t7}/controls")
    assert st == 403  # ijrochi boshqaruv kartasini ololmaydi
    st, stats_ = await api(100, "GET", "/stats")
    ali = next(p for p in stats_["people"] if p["name"] == "Ali Valiyev")
    assert ali["late"] >= 1 and ali["refused"] == 1 and ali["ball"] <= -0.63, ali
    assert stats_["people"][0]["ball"] <= ali["ball"]  # eng ko'p jarima yuqorida
    st, _ = await api(100, "GET", "/stats?month=2026-13")
    assert st == 400
    pid = card["penalties"][0]["id"]
    st, _ = await api(101, "POST", f"/penalties/{pid}/cancel")
    assert st == 403  # faqat admin
    fs.clear()
    st, _ = await api(100, "POST", f"/penalties/{pid}/cancel")
    assert st == 200 and any("bo'yicha jarima (-0,63 ball) bekor qilindi (Admin Adminov)" in t for t in fs.texts(104))
    st, _ = await api(100, "POST", f"/penalties/{pid}/cancel")
    assert st == 409
    assert [r for r in await kpi(5) if f"#{t1.id} " in r[1]] == []
    st, s0 = await api(100, "GET", "/settings")
    assert st == 200 and s0["refuse_window_min"] == 180
    st, err = await api(100, "PUT", "/settings", json={"overdue_repeat_hours": 99})
    assert st == 400 and err["error"] == "bad_overdue_repeat_hours"
    st, s1 = await api(100, "PUT", "/settings", json={"stats_times": ["8:30"], "deadline_presets": ["+1h"]})
    assert st == 200 and s1["stats_times"] == ["08:30"] and s1["refuse_window_min"] == 180
    st, _ = await api(101, "PUT", "/settings", json={})
    assert st == 403
    st, grp = await api(100, "GET", "/groups")
    assert {g["department"] for g in grp} == {"Kroychi", "Umumiy (hamma bo'lim)"}
    st, _ = await api(100, "DELETE", f"/groups/{grp[0]['id']}")
    assert st == 200 and len((await api(100, "GET", "/groups"))[1]) == 1
    st, found = await api(101, "GET", f"/tasks?status=done&q=%23{t1.id}")
    assert [t["id"] for t in found] == [t1.id]
    st, found = await api(101, "GET", "/tasks?status=done&q=eshik")
    assert [t["id"] for t in found] == [t1.id]
    st, found = await api(101, "GET", "/tasks?q=100%25")
    assert st == 200 and found == []
    await client.close()


def init_data(tg_id: int) -> str:
    import hashlib
    import hmac
    import json
    import time
    from urllib.parse import urlencode
    pairs = {"auth_date": str(int(time.time())), "user": json.dumps({"id": tg_id})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", b"123456:TEST", hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def logic_rules():
    return [logic.Rule(0, 24, -1), logic.Rule(24, 48, -1), logic.Rule(48, 72, -3), logic.Rule(72, 96, -3),
            logic.Rule(96, None, -5)]


if __name__ == "__main__":
    asyncio.run(main())
    print("test_flow: OK")
