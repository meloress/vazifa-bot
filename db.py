"""Baza: Trello botning Postgres'i (TZ.md §4).

Ikki xil jadval:
- Trello botniki (`employees`, `departments`, `brigades`, `kpi_logs`, `penalty_rules`,
  `app_settings`) — bu yerda faqat KERAKLI ustunlar xaritalangan. Sxemasini Trello bot
  (Alembic) boshqaradi, bu bot ularni HECH QACHON yaratmaydi va ustun qo'shmaydi.
  Yozish ruxsati faqat: `kpi_logs` (ball), `employees.next_payment_date` (oylik kuni),
  `employees.telegram_id` (faqat NULL bo'lsa, telefon tasdiqlanganda — TZ.md §6.1).
- O'zimizniki (`vazifa_*`) — ishga tushganda `create_all` bilan yaratiladi. Trello botning
  `db/migrations/env.py` faylidagi `include_object` ularni yashirishi SHART (TZ.md §11.1),
  aks holda Trello'dagi keyingi autogenerate ularni DROP qilishni taklif qiladi.

Xodimlar Trello botniki (`employees`) — o'z xodim jadvali YO'Q (2026-11-28, user).
"""

from datetime import date, datetime

from sqlalchemy import (BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String,
                        Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from config import settings

# pool_pre_ping: Railway proksisi bo'sh ulanishlarni jimgina uzadi (Trello botda
# shu sabab so'rov abadiy osilib qolgan).
engine = create_async_engine(settings.async_database_url, pool_pre_ping=True)
async_session: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def _now_col():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ============================================================================
# Trello botning jadvallari — FAQAT O'QISH (izohda aytilgan 3 ta ustundan tashqari)
# ============================================================================

class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger)  # YOZISH: faqat NULL bo'lsa (TZ §6.1)
    full_name: Mapped[str] = mapped_column(String(150))
    phone_number: Mapped[str | None] = mapped_column(String(20))
    role: Mapped[str] = mapped_column(String)  # admin/supervisor/observer/worker/brigadier/seller
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    brigade_id: Mapped[int | None] = mapped_column(ForeignKey("brigades.id"))
    is_active: Mapped[bool] = mapped_column(Boolean)
    next_payment_date: Mapped[date | None] = mapped_column(Date)  # YOZISH: oylik kuni (TZ §7.5)


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    # "mebel" = ekranda "Fasad seh" (muzlatilgan), "fasad_sex" = ekranda "Nazorat Trello".
    # Ikkalasi MOS EMAS — Trello botning CLAUDE.md'sidagi jadvalga qarang.
    module: Mapped[str] = mapped_column(String(20))
    is_hidden: Mapped[bool] = mapped_column(Boolean)
    # True — ball yoziladi, lekin xodimning o'ziga AYTILMAYDI (raspil). TZ §7.6.
    silent_penalty: Mapped[bool] = mapped_column(Boolean)


class Brigade(Base):
    __tablename__ = "brigades"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    brigadier_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))


class KpiLog(Base):
    """YOZILADI: har (vazifa, ijrochi, oy) uchun bitta qator, kechikish oshgani sari
    `score` yangilanadi (TZ §7.3). `updated_at` ni qo'lda `func.now()` qiling —
    Trello modelida onupdate yo'q."""

    __tablename__ = "kpi_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    score: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = _now_col()


class PenaltyRule(Base):
    __tablename__ = "penalty_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    min_hours_late: Mapped[int] = mapped_column(Integer)
    max_hours_late: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[int] = mapped_column(Integer)


class AppSetting(Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    default_penalty_multiplier: Mapped[float] = mapped_column(Float)
    balls_per_day_shift: Mapped[int] = mapped_column(Integer)


# ============================================================================
# Vazifa botining jadvallari (vazifa_*)
# ============================================================================

_TASK_FK = dict(ondelete="CASCADE")


class VazifaTask(Base):
    """Bitta vazifa. Holat — logic.SENT/ACCEPTED/REFUSED/REVIEW/DONE/CANCELLED (TZ §5).
    "Muddati o'tgan" alohida holat EMAS — hisoblanadi (logic.is_overdue)."""

    __tablename__ = "vazifa_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    # NULL — bo'limsiz (ofis) vazifa; ball global penalty_rules bo'yicha.
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = _now_col()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # DONE yoki CANCELLED payti
    # Asl xabar(lar) — ijrochiga `copy_message` bilan aynan shu ko'rinishda yuboriladi.
    source_chat_id: Mapped[int] = mapped_column(BigInteger)
    source_message_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    # Eslatmalar qayta ketmasligi uchun (TZ §8.2).
    warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_overdue_notice_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_review_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Yaratishda tanlanadi: SUTKALIK ball (kpi_logs) va summa (so'm); har kechikkan soatga 1/24 (2026-12-02).
    # NULL — eski vazifa: soatlik formula (logic.penalty_score).
    penalty_ball: Mapped[float | None] = mapped_column(Numeric(3, 1, asdecimal=False))
    penalty_sum: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class VazifaAssignee(Base):
    """Ijrochi. Almashtirilganda eski qator o'chirilmaydi — `removed_at` qo'yiladi
    (ball shu oraliq bo'yicha hisoblanadi, logic.late_seconds)."""

    __tablename__ = "vazifa_assignees"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("vazifa_tasks.id", **_TASK_FK), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    # "direct" — admin aniq odamga; "brigadier" — bo'lim brigadiriga; "delegated" — brigadir ishchiga.
    kind: Mapped[str] = mapped_column(String(20))
    assigned_by: Mapped[int] = mapped_column(ForeignKey("employees.id"))  # rad etilsa shunga qaytadi
    assigned_at: Mapped[datetime] = _now_col()
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # rad etish oynasi shundan
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refuse_reason: Mapped[str | None] = mapped_column(Text)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Ijrochi chatidagi vazifa kartasi (tugmalarini yangilash uchun).
    card_message_id: Mapped[int | None] = mapped_column(Integer)
    # Qabul eslatmalaridan nechtasi yuborildi (logic.accept_stage) — ikki marta yuborilmasin (TZ §8.7).
    nudges: Mapped[int] = mapped_column(Integer, server_default="0")


class VazifaEvent(Base):
    """Audit: kim, qachon, nima qildi (hujjat: "har bir ptichkani kim, qachon qo'ygani
    yoziladi" tamoyili). `status` — shu voqeadan keyingi holat (o'zgarmagan bo'lsa NULL);
    logic.running_spans shu qatorlardan quriladi."""

    __tablename__ = "vazifa_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("vazifa_tasks.id", **_TASK_FK), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))  # NULL — tizim (job)
    # created, delivered, accepted, auto_accepted, refused, reassigned, delegated, review,
    # returned, done, cancelled, deadline_changed, overdue, penalty_cancelled
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str | None] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    at: Mapped[datetime] = _now_col()


class VazifaMedia(Base):
    """Vazifa, tasdiq va qaytarish fayllari. `file_id` faqat SHU bot uchun amal qiladi.
    Bot API getFile 20 MB dan katta faylni bermaydi — Mini App'da "chatda ko'ring" (TZ §10.4)."""

    __tablename__ = "vazifa_media"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("vazifa_tasks.id", **_TASK_FK), index=True)
    purpose: Mapped[str] = mapped_column(String(10))  # task | proof | return
    file_type: Mapped[str] = mapped_column(String(20))  # photo/video/document/voice/video_note/audio/animation
    file_id: Mapped[str] = mapped_column(String(255))
    file_unique_id: Mapped[str] = mapped_column(String(64))
    file_size: Mapped[int | None] = mapped_column(Integer)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now_col()


class VazifaPenalty(Base):
    """Qaysi kpi_logs qatori qaysi vazifa/ijrochi/oyga tegishli. Kechikish oshganda
    o'sha oyning qatori yangilanadi; oy almashsa yangi qator ochiladi (TZ §7.3)."""

    __tablename__ = "vazifa_penalties"
    __table_args__ = (UniqueConstraint("task_id", "employee_id", "month", name="uq_vazifa_penalty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("vazifa_tasks.id", **_TASK_FK), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    month: Mapped[date] = mapped_column(Date)  # logic.kpi_month (UTC oy)
    kpi_log_id: Mapped[int | None] = mapped_column(Integer)  # bekor qilinsa NULL
    score: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False), default=0)
    hours: Mapped[int] = mapped_column(Integer, default=0)  # jami kechikish soati (shu ijrochi)
    amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # jarima summasi, so'm
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VazifaGroup(Base):
    """Bo'lim guruhi. Admin guruhda /ulash yozib bo'limni tanlaydi (TZ §8.4).
    department_id NULL — umumiy (rahbariyat) guruhi: hamma bo'lim statistikasi."""

    __tablename__ = "vazifa_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    title: Mapped[str] = mapped_column(String(255))
    linked_by: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    created_at: Mapped[datetime] = _now_col()


class VazifaMember(Base):
    """Botni /start bilan ochgan xodim. Ochmagan xodimga bot yoza olmaydi (Telegram qoidasi)."""

    __tablename__ = "vazifa_members"

    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), primary_key=True)
    started_at: Mapped[datetime] = _now_col()
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VazifaSettings(Base):
    """Sozlamalar (faqat admin, Mini App). Qiymatlar foydalanuvchi aytguncha VAQTINCHA
    standart — TZ §9 va §13 (ochiq savollar)."""

    __tablename__ = "vazifa_settings"

    id: Mapped[int] = mapped_column(primary_key=True)  # doim 1
    refuse_window_min: Mapped[int] = mapped_column(Integer, server_default="180")  # 3 soat (2026-11-30)
    deadline_presets: Mapped[list[str]] = mapped_column(
        ARRAY(String(20)), server_default="{+2h,+4h,\"today 18:00\",\"tomorrow 12:00\",\"tomorrow 18:00\"}")
    warn_before_min: Mapped[int] = mapped_column(Integer, server_default="60")  # 0 = ogohlantirish yo'q
    overdue_repeat_hours: Mapped[int] = mapped_column(Integer, server_default="3")  # 0 = qaytarilmaydi
    review_remind_hours: Mapped[int] = mapped_column(Integer, server_default="2")  # 0 = eslatma yo'q
    stats_times: Mapped[list[str]] = mapped_column(ARRAY(String(5)), server_default="{09:00,18:00}")
    # Oxirgi yuborilgan statistika ("2026-11-29 18:00", Toshkent) — ikki jarayon ikki marta yubormasin (TZ §8.7).
    last_stats_key: Mapped[str | None] = mapped_column(String(16))


class VazifaClaim(Base):
    """Montajchi da'vosi (3-modul, 2026-12-02): obyektdagi kamchilik. Ko'rib chiquvchi (observer —
    Bahrom) aybdorni tanlaydi -> oddiy vazifa (`task_id`) yoki asossiz deb yopadi (`reason`).
    `late` — kodeksning 3 soat qoidasi (NULL — dostavka vaqti noma'lum)."""

    __tablename__ = "vazifa_claims"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    order_number: Mapped[str] = mapped_column(String(10), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # logic.CLAIM_KINDS
    text: Mapped[str | None] = mapped_column(Text)
    source_chat_id: Mapped[int] = mapped_column(BigInteger)
    source_message_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list, server_default="{}")
    media: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")  # handlers.media_of shakli
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    late: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(20), default="new", server_default="new")  # new|assigned|rejected
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    task_id: Mapped[int | None] = mapped_column(ForeignKey("vazifa_tasks.id", ondelete="SET NULL"))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_col()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))



class VazifaRating(Base):
    """Ustanovka brigadirining bahosi (3-modul, 2026-12-09): brigada ro'yxatidan chiqqan zakaz uchun brigadirga
    savol (`jobs.ask_ratings`). answer: NULL (javob yo'q) | ok | defect. Pul (+500 so'm/kv.m) — tariflar bilan keyin."""

    __tablename__ = "vazifa_ratings"
    __table_args__ = (UniqueConstraint("order_number", "brigadier_id", name="uq_vazifa_ratings_order_brigadier"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(10), index=True)
    card_name: Mapped[str | None] = mapped_column(String(200))
    list_name: Mapped[str | None] = mapped_column(String(200))
    brigadier_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # Trello'da ro'yxatdan chiqqan payt
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL — yuborilmadi (bot ochilmagan)
    answer: Mapped[str | None] = mapped_column(String(10))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now_col()

OWN_TABLES = [m.__table__ for m in (VazifaTask, VazifaAssignee, VazifaEvent, VazifaMedia, VazifaPenalty,
                                    VazifaGroup, VazifaMember, VazifaSettings, VazifaClaim, VazifaRating)]

# create_all mavjud jadvalga ustun qo'shmaydi — keyin qo'shilgan ustunlar shu yerga
# (idempotent: "ADD COLUMN IF NOT EXISTS ..."), Checklist botdagi kabi.
_ADDED_COLUMNS: list[str] = [
    "ALTER TABLE vazifa_assignees ADD COLUMN IF NOT EXISTS nudges integer NOT NULL DEFAULT 0",
    "ALTER TABLE vazifa_tasks ADD COLUMN IF NOT EXISTS penalty_ball numeric(3, 1)",
    "ALTER TABLE vazifa_tasks ADD COLUMN IF NOT EXISTS penalty_sum integer NOT NULL DEFAULT 0",
    "ALTER TABLE vazifa_penalties ADD COLUMN IF NOT EXISTS amount integer NOT NULL DEFAULT 0",
]


async def init_db() -> None:
    # ponytail: ustunlar qo'lda _ADDED_COLUMNS'da; o'zgarishlar ko'paysa yoki ustun
    # turi/nomi o'zgarishi kerak bo'lsa — Alembic (alohida version_table bilan).
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=OWN_TABLES)
        for ddl in _ADDED_COLUMNS:
            await conn.execute(text(ddl))
        await conn.execute(pg_insert(VazifaSettings.__table__).values(id=1).on_conflict_do_nothing())
