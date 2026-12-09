"""Bazasiz, sof funksiyalar — `tests/test_logic.py` shularni tekshiradi.

Bu fayldagi hamma narsa TAYYOR va TESTLANGAN (2026-11-28). Ball formulasi Trello
botdagi bilan BIR XIL bo'lishi shart — u yerda o'zgarsa, bu yerda ham o'zgartiring
(TZ.md §7):
- `hourly_penalty`, `round_ball` = Trello: bot/services/penalty_service.py
- kechikish soati = boshlangan har soat (`math.ceil`), Trello: penalty_service.py:365
- natija × `app_settings.default_penalty_multiplier`, Trello: penalty_service.py:226
- `payment_date` = Trello: penalty_service.update_payment_date_if_needed
- `fmt_ball`, `normalize_phone` = Trello: utils/formatters.py
"""

import html
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

TZ = timezone(timedelta(hours=5))  # Toshkent, DST yo'q
REASON_PREFIX = "Vazifa:"  # kpi_logs.reason shu bilan boshlanadi (Checklist — "Checklist:")
BASE_PAYMENT_DAY = 15  # Trello bot: penalty_service.BASE_PAYMENT_DAY
MESSAGE_LIMIT = 3800  # Telegram 4096, zaxira bilan
CAPTION_LIMIT = 1000  # Telegram caption 1024
TITLE_LIMIT = 80
ALBUM_WAIT_SEC = 1.5  # albom (media_group) qismlari shu vaqt ichida yig'iladi
# Vazifa ochadi (2026-11-30, user): admin, rahbar, hamma sotuvchi + Ustanovka brigadiri (service.is_creator).
CREATOR_ROLES = ("admin", "supervisor", "seller")
MANAGER_ROLES = ("admin", "supervisor")  # "📢 Barchaga" va guruhni /ulash
VIEWER_ROLES = ("admin", "supervisor", "observer")  # Mini App'da hamma vazifani ko'radi

MONTHS = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
          "Avgust", "Sentyabr", "Oktyabr", "Noyabr", "Dekabr"]

# --- Holatlar (TZ.md §5) -------------------------------------------------------
SENT = "sent"            # ijrochiga yuborildi (qabul ixtiyoriy; rad etish oynasi ochiq)
ACCEPTED = "accepted"    # qabul qilindi (yoki rad etish oynasi o'tdi)
REFUSED = "refused"      # rad etildi — topshirgan odam qaror qiladi
REVIEW = "review"        # tasdiq foto yuborildi — topshirgan odam tekshiryapti
DONE = "done"            # qabul qilindi, yopildi
CANCELLED = "cancelled"  # bekor qilindi

OPEN_STATUSES = (SENT, ACCEPTED, REFUSED, REVIEW)
RUNNING_STATUSES = (SENT, ACCEPTED)  # faqat shu holatlarda kechikish (ball) sanaladi
TRANSITIONS = {
    SENT: {ACCEPTED, REFUSED, REVIEW, CANCELLED},
    # ACCEPTED -> SENT: boshqaga berish / brigadir ishchiga berishi — yangi ijrochi hali
    # qabul qilmagan (TZ §6.5, §6.6, §6.7 "holat sent"). Ikkalasi ham "ishlayotgan" holat,
    # ball oraliqlari o'zgarmaydi. Rad etish (ACCEPTED -> REFUSED) baribir YO'Q.
    ACCEPTED: {SENT, REVIEW, CANCELLED},
    REFUSED: {SENT, CANCELLED},        # boshqaga (yoki o'shanga qayta) berish / bekor
    REVIEW: {DONE, ACCEPTED, CANCELLED},  # qabul / qaytarish (qayta ishlash) / bekor
    DONE: set(),
    CANCELLED: set(),
}


STATUS_LABELS = {SENT: "Yuborildi", ACCEPTED: "Bajarilmoqda", REFUSED: "Rad etildi", REVIEW: "Tekshiruvda",
                 DONE: "Yopildi", CANCELLED: "Bekor qilindi"}
# "Bu vazifa allaqachon …" — ruxsat etilmagan o'tishda (ikki marta bosilgan tugma) javob.
ALREADY = {SENT: "yuborilgan", ACCEPTED: "qabul qilingan", REFUSED: "rad etilgan", REVIEW: "tekshiruvda",
           DONE: "yopilgan", CANCELLED: "bekor qilingan"}


def can_transition(current: str, new: str) -> bool:
    return new in TRANSITIONS.get(current, set())


def already_text(status: str) -> str:
    return f"Bu vazifa allaqachon {ALREADY.get(status, status)}."


def is_overdue(status: str, deadline: datetime, now: datetime) -> bool:
    return status in RUNNING_STATUSES and now > deadline


# Qabul jarayoni (foydalanuvchi, 2026-11-30): oyna (refuse_window_min, standart 3 soat) ichida har soatda yangi
# xabar; oyna tugaganda "10 daqiqadan keyin avtomatik qabul qilinadi"; yana 10 daqiqada — avtomatik qabul.
ACCEPT_REMIND_MIN = 60
ACCEPT_GRACE_MIN = 10


def accept_total_min(window_min: int) -> int:
    """Yetib borgandan avtomatik qabulgacha (shu vaqtgacha rad etish mumkin). 0 — rad etib bo'lmaydi."""
    return window_min + ACCEPT_GRACE_MIN if window_min > 0 else 0


def accept_stage(delivered_at: datetime, window_min: int, now: datetime) -> tuple[int, int]:
    """(o'tgan bosqichlar soni, jami bosqich). Bosqichlar: oyna ichida har ACCEPT_REMIND_MIN da eslatma,
    oxirgisi — oyna tugashi (ogohlantirish). Masalan 180 daq: 60, 120 — eslatma; 180 — ogohlantirish."""
    if window_min <= 0:
        return 0, 0
    marks = list(range(ACCEPT_REMIND_MIN, window_min, ACCEPT_REMIND_MIN)) + [window_min]
    elapsed = now - delivered_at
    return sum(elapsed >= timedelta(minutes=m) for m in marks), len(marks)


def can_refuse(delivered_at: datetime | None, accepted_at: datetime | None, window_min: int,
               now: datetime) -> bool:
    """Rad etish faqat xabar YETIB BORGANDAN keyin, avtomatik qabulgacha (oyna + 10 daqiqa) va
    qabul qilinmagan bo'lsa."""
    if delivered_at is None or accepted_at is not None:
        return False
    return now < delivered_at + timedelta(minutes=accept_total_min(window_min))


# --- Kechikish va ball (TZ.md §7) ----------------------------------------------

def running_spans(history: list[tuple[datetime, str]]) -> list[tuple[datetime, datetime | None]]:
    """Holat tarixidan (vaqt bo'yicha tartiblangan (payt, yangi_holat)) vazifa
    "ishlayotgan" (RUNNING_STATUSES) oraliqlarini chiqaradi. Oxirgisi ochiq bo'lsa end=None.
    Rad etilgan va tekshiruvdagi vaqt ijrochiga yozilmaydi."""
    spans, start = [], None
    for at, status in history:
        if status in RUNNING_STATUSES:
            if start is None:
                start = at
        elif start is not None:
            spans.append((start, at))
            start = None
    if start is not None:
        spans.append((start, None))
    return spans


def late_seconds(deadline: datetime, spans, assigned_from: datetime, assigned_to: datetime | None,
                 now: datetime) -> float:
    """Shu ijrochiga yoziladigan kechikish: muddatdan keyingi, vazifa ishlayotgan VA
    u biriktirilgan vaqt kesishmasi (soniya)."""
    total = 0.0
    for s, e in spans:
        lo = max(s, deadline, assigned_from)
        hi = min(x for x in (e, assigned_to, now) if x is not None)
        if hi > lo:
            total += (hi - lo).total_seconds()
    return total


def late_hours(seconds: float) -> int:
    """Boshlangan har soat hisoblanadi (10 daqiqa ham — 1 soat). Trello bilan bir xil."""
    return math.ceil(seconds / 3600) if seconds > 0 else 0


def round_ball(value) -> float:
    """2 xona, yarmi yuqoriga (-2.125 -> -2.13). Trello: penalty_service.round_ball."""
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def hourly_penalty(rules, hours: int) -> float | None:
    """Trello: penalty_service.hourly_penalty — AYNAN nusxa. `penalty_rules` har qatori
    "shu oraliqdagi HAR SUTKA uchun ball", soatlarga bo'linib jamlanadi. Soat stavkasi =
    qator bali / oraliq kengligi (ochiq yuqori qator — 24). Bo'limga xos qator globaldan
    ustun. Biror soatni hech qaysi qator qamramasa — None."""
    total = Fraction(0)
    for hour in range(hours):
        covering = [r for r in rules if r.min_hours_late <= hour and (r.max_hours_late is None or hour < r.max_hours_late)]
        if not covering:
            return None
        rule = min(covering, key=lambda r: r.department_id is None)
        width = (rule.max_hours_late - rule.min_hours_late) if rule.max_hours_late is not None else 24
        total += Fraction(rule.score, width)
    return round_ball(Decimal(total.numerator) / Decimal(total.denominator))


class RuleNotConfigured(Exception):
    pass


def penalty_score(rules, hours: int, multiplier: float) -> float:
    """Jami ball (manfiy yoki 0) = hourly_penalty × default_penalty_multiplier."""
    if hours <= 0:
        return 0.0
    raw = hourly_penalty(rules, hours)
    if raw is None:
        raise RuleNotConfigured(f"{hours} soat uchun penalty_rules qatori yo'q")
    return round_ball(Decimal(str(raw)) * Decimal(str(multiplier)))


def month_row_score(total: float, written: float, current: float) -> float | None:
    """Joriy oy `vazifa_penalties` qatorining YANGI bali (TZ §7.3) yoki None (o'zgarish yo'q).
    total — shu ijrochining vazifa bo'yicha jami bali (manfiy), written — bekor qilinmagan
    hamma oy qatorlari yig'indisi, current — joriy oy qatori (yo'q bo'lsa 0).
    Delta musbat bo'lsa (muddat uzaytirildi) faqat joriy oy qatori kamayadi va 0 dan
    oshmaydi — musbat ball hech qachon yozilmaydi, o'tgan oylar o'zgarmaydi."""
    delta = round_ball(total - written)
    if delta == 0:
        return None
    new = min(round_ball(current + delta), 0.0)
    return None if new == round_ball(current) else new


def kpi_month(now_utc: datetime) -> date:
    """kpi_logs yozuvi qaysi oyga tegishli: UTC oy (Trello `month_bounds` UTC'da)."""
    return date(now_utc.year, now_utc.month, 1)


def kpi_reason(task_id: int, title: str, hours: int) -> str:
    return f"{REASON_PREFIX} #{task_id} «{title}» — muddatdan {hours} soat kech"


# Yaratishda tanlanadigan jarima (soatlik formula o'rniga). Ball va summa — BIR SUTKALIK; har boshlangan kechikkan
# soatga 1/24 ulushi yoziladi (foydalanuvchi, 2026-12-02; 2026-11-30 dagi "bir marta" o'rniga).
PENALTY_BALLS = [0, 0.5, 1, 1.5, 2, 2.5, 3]
PENALTY_SUMS = [0, 50000, 75000, 100000, 200000]


def _per_hours(value, hours: int) -> Decimal:
    return Decimal(str(value)) * hours / 24


def fixed_penalty(ball: float, amount: int, hours: int) -> tuple[float, int]:
    """(jami ball (manfiy yoki 0), summa so'm) — sutkalik qiymat × kechikkan soat / 24 (har boshlangan soat).
    Ball 2 xonagacha, summa butun so'mgacha (yarmi yuqoriga). Masalan 1,5 ball · 100 000, 4 soat -> -0,25 · 16 667."""
    if hours <= 0:
        return 0.0, 0
    score = -round_ball(_per_hours(ball or 0, hours)) if ball else 0.0
    return score, int(_per_hours(amount or 0, hours).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def fmt_sum(amount: int) -> str:
    """50000 -> "50 000 so'm"."""
    return f"{int(amount):,}".replace(",", " ") + " so'm"


def penalty_text(score: float, amount: int) -> str:
    """Yozilgan jarima: "-1 ball · 50 000 so'm"; ikkalasi 0 — ""."""
    return " · ".join(([f"{fmt_ball(score)} ball"] if score else []) + ([fmt_sum(amount)] if amount else []))


def penalty_label(ball: float | None, amount: int) -> str:
    """Tanlangan jarima: "sutkasiga -1,5 ball · 100 000 so'm (soatiga -0,0625 ball · 4 167 so'm)" / "yo'q"."""
    day = penalty_text(-ball if ball else 0, amount)
    if not day:
        return "yo'q"
    hour = []
    if ball:
        h = f"{-_per_hours(ball, 1):+.4f}".rstrip("0").rstrip(".").replace(".", ",")
        hour.append(f"{h} ball")
    if amount:
        hour.append(fmt_sum(_per_hours(amount, 1).quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
    return f"sutkasiga {day} (soatiga {' · '.join(hour)})"


def payment_date(month_start: date, total_minus: float, balls_per_day_shift: int) -> date:
    """Trello bot: penalty_service.update_payment_date_if_needed bilan bir xil —
    har `balls_per_day_shift` minus ball uchun oylik kuni 1 kun suriladi."""
    shift = int(round(total_minus, 2) // balls_per_day_shift) if balls_per_day_shift > 0 else 0
    return date(month_start.year, month_start.month, BASE_PAYMENT_DAY) + timedelta(days=shift)


def month_bounds(reference: date) -> tuple[datetime, datetime]:
    """Trello bot: penalty_service.month_bounds bilan bir xil (UTC)."""
    start = datetime(reference.year, reference.month, 1, tzinfo=timezone.utc)
    if reference.month == 12:
        return start, datetime(reference.year + 1, 1, 1, tzinfo=timezone.utc)
    return start, datetime(reference.year, reference.month + 1, 1, tzinfo=timezone.utc)


# --- Muddat kiritish (TZ.md §6.3) ----------------------------------------------

def local_now(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(TZ)


_PRESET = re.compile(r"^(?:\+(\d+)([hm])|(today|tomorrow) (\d{1,2}):(\d{2}))$")


def preset_deadline(preset: str, now: datetime) -> datetime | None:
    """Tugma qiymatidan muddat (UTC). "+2h", "+30m", "today 18:00", "tomorrow 12:00".
    Bugungi vaqt o'tib ketgan bo'lsa — None (tugma ko'rsatilmaydi)."""
    m = _PRESET.match(preset.strip())
    if not m:
        raise ValueError("preset")
    if m.group(1):
        n = int(m.group(1))
        return now + (timedelta(hours=n) if m.group(2) == "h" else timedelta(minutes=n))
    local = local_now(now)
    day = local.date() + timedelta(days=1 if m.group(3) == "tomorrow" else 0)
    at = datetime.combine(day, time(int(m.group(4)), int(m.group(5))), TZ)
    return at.astimezone(timezone.utc) if at > local else None


def preset_label(preset: str) -> str:
    m = _PRESET.match(preset.strip())
    if not m:
        raise ValueError("preset")
    if m.group(1):
        return f"{m.group(1)} {'soat' if m.group(2) == 'h' else 'daqiqa'}"
    return f"{'Bugun' if m.group(3) == 'today' else 'Ertaga'} {int(m.group(4)):02d}:{m.group(5)}"


_MANUAL = re.compile(r"^(?:(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\s+)?(\d{1,2}):(\d{2})$")


def parse_deadline(text: str, now: datetime) -> datetime:
    """Qo'lda yozilgan muddat (Toshkent) -> UTC. "18:00" (bugun), "29.11 18:00",
    "29.11.2026 18:00". Xato — ValueError("format" | "past")."""
    m = _MANUAL.match(text.strip())
    if not m:
        raise ValueError("format")
    local = local_now(now)
    d, mo, y, hh, mm = m.groups()
    try:
        day = date(int(y) if y else local.year, int(mo), int(d)) if d else local.date()
        at = datetime.combine(day, time(int(hh), int(mm)), TZ)
    except ValueError:
        raise ValueError("format")
    if at <= local:
        raise ValueError("past")
    return at.astimezone(timezone.utc)


# --- Matn ----------------------------------------------------------------------

def escape(value) -> str:
    """Telegram HTML uchun: faqat & < > (apostrof o'zbekchada ko'p — `&#x27;` bo'lib qolmasin)."""
    return html.escape(str(value), quote=False)


def title_from(text: str | None) -> str:
    """Vazifa nomi: matnning birinchi qatori, ko'pi bilan 80 belgi."""
    first = (text or "").strip().splitlines()[0].strip() if (text or "").strip() else ""
    return first if len(first) <= TITLE_LIMIT else first[:TITLE_LIMIT - 1].rstrip() + "…"


def normalize_phone(raw: str | None) -> str:
    """Faqat raqamlar, oxirgi 9 tasi (Trello bot: utils.formatters.normalize_phone)."""
    digits = "".join(c for c in raw or "" if c.isdigit())
    return digits[-9:]


def fmt_ball(score: float) -> str:
    """"+3", "-1,5", "-0,04", "0" — Trello bot: utils.formatters.fmt_ball."""
    if round(score, 2) == 0:
        return "0"
    return f"{score:+.2f}".rstrip("0").rstrip(".").replace(".", ",")


def fmt_day(day: date) -> str:
    return day.strftime("%d.%m.%Y")


def fmt_dt(dt: datetime) -> str:
    """Toshkent vaqtida "29.11 18:00"."""
    return local_now(dt).strftime("%d.%m %H:%M")


def fmt_left(deadline: datetime, now: datetime) -> str:
    """"3 soat 20 daq qoldi" / "5 soat kechikdi"."""
    secs = (deadline - now).total_seconds()
    mins = int(abs(secs) // 60)
    h, m = divmod(mins, 60)
    d, h = divmod(h, 24)
    parts = ([f"{d} kun"] if d else []) + ([f"{h} soat"] if h else []) + ([f"{m} daq"] if m and not d else [])
    body = " ".join(parts) or "1 daq"
    return f"{body} qoldi" if secs >= 0 else f"{body} kechikdi"


def split_text(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Uzun xabarni qator chegarasida bo'ladi (TZ §8.5: 3800 belgidan oshsa)."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:  # bitta juda uzun qator — majburan kesiladi
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if cur and len(cur) + 1 + len(line) > limit:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts


def task_line(task_id: int, title: str, status: str, deadline: datetime, now: datetime) -> str:
    """/vazifalar qatori (TZ §6.8). title — xom matn (shu yerda escape qilinadi)."""
    head = f"#{task_id} {escape(title)}"
    if status == REVIEW:
        return f"{head} — 📷 tekshiruvda"
    if status == REFUSED:
        return f"{head} — ❌ rad etilgan"
    if is_overdue(status, deadline, now):
        return f"🔴 {head} — {fmt_left(deadline, now)}"
    return f"{head} — {fmt_left(deadline, now)}"


# --- Oy va kun chegaralari -------------------------------------------------------

def parse_month(value: str) -> date:
    """"2026-11" -> date(2026, 11, 1). Xato — ValueError."""
    m = re.fullmatch(r"(\d{4})-(\d{2})", value or "")
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("month")
    return date(int(m.group(1)), int(m.group(2)), 1)


def shift_month(month: date, n: int) -> date:
    idx = month.year * 12 + month.month - 1 + n
    return date(idx // 12, idx % 12 + 1, 1)


def local_month_bounds(month: date) -> tuple[datetime, datetime]:
    """Toshkent oyining UTC chegaralari (vazifa "yaratilgan oyi" — TZ §10.3)."""
    nxt = shift_month(month, 1)
    return (datetime.combine(month, time(0), TZ).astimezone(timezone.utc),
            datetime.combine(nxt, time(0), TZ).astimezone(timezone.utc))


def local_day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Bugungi (Toshkent) kunning UTC chegaralari ("bugun yopildi")."""
    day = local_now(now).date()
    start = datetime.combine(day, time(0), TZ)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def month_label(month: date) -> str:
    return f"{MONTHS[month.month]} {month.year}"


def stats_key(day: date, hhmm: str) -> str:
    """vazifa_settings.last_stats_key — shu slot yuborilganmi (TZ §8.7)."""
    return f"{day.isoformat()} {hhmm}"


# --- Statistika matni (TZ §8.5) ---------------------------------------------------

def _counts(open_n: int, overdue_n: int, review_n: int) -> str:
    extra = [x for x in ((f"🔴 {overdue_n}" if overdue_n else ""), (f"📷 {review_n}" if review_n else "")) if x]
    return f"{open_n} ({' · '.join(extra)})" if extra else str(open_n)


def dept_stats_text(dept_name: str, at: datetime, open_n: int, overdue_n: int, review_n: int, closed_today: int,
                    penalty: float | None, people: list[tuple[str, int, int]], amount: int = 0) -> str:
    """Bo'lim guruhiga. penalty=None — silent_penalty bo'lim (ball ko'rsatilmaydi, §7.6).
    people — (ism, ochiq vazifa soni, ulardan muddati o'tgani), xom matn."""
    lines = [f"📊 <b>Vazifalar — {escape(dept_name)}</b> · {fmt_dt(at)}"]
    if open_n:
        lines.append(f"Ochiq: {open_n} (🔴 muddati o'tgan: {overdue_n} · 📷 tekshiruvda: {review_n})")
    else:
        lines.append("Ochiq vazifa yo'q.")
    tail = f"Bugun yopildi: {closed_today}"
    if penalty is not None:
        tail += f" · {MONTHS[at.astimezone(timezone.utc).month].lower()} jarimasi: {fmt_ball(penalty)} ball"
        tail += f" · {fmt_sum(amount)}" if amount else ""
    lines.append(tail)
    if people:
        lines += ["", "Kimda nechta:"]
        lines += [f"• {escape(n)} — {c}" + (f" (🔴 {o})" if o else "") for n, c, o in people]
    return "\n".join(lines)


def general_stats_text(at: datetime, depts: list[tuple[str, int, int, int, int, float, int]],
                       top: list[tuple[int, str, str, str]]) -> str:
    """Umumiy guruhga va admin/rahbar/kuzatuvchiga. depts — (nom, ochiq, 🔴, 📷, bugun yopildi,
    oy jarimasi, oy jarima summasi); top — eng ko'p kechikkan (id, nom, ijrochilar, "7 soat kechikdi")."""
    o, od, rv, cl = (sum(d[i] for d in depts) for i in (1, 2, 3, 4))
    pen = round_ball(sum(d[5] for d in depts))
    amount = sum(d[6] for d in depts)
    month = MONTHS[at.astimezone(timezone.utc).month].lower()
    lines = [f"📊 <b>Vazifalar — hamma bo'limlar</b> · {fmt_dt(at)}",
             (f"Ochiq: {_counts(o, od, rv)}" if o else "Ochiq vazifa yo'q.") + f" · bugun yopildi: {cl}",
             f"{month.capitalize()} jarimasi: {fmt_ball(pen)} ball" + (f" · {fmt_sum(amount)}" if amount else "")]
    if depts:  # TZ §8.5: hamma bo'limlar bo'yicha bir qatordan (bo'shi ham — "0")
        lines.append("")
        lines += [f"• {escape(n)} — {_counts(a, b, c)}" + (f" · yopildi {d}" if d else "")
                  + (f" · {fmt_ball(p)}" if p else "") + (f" · {fmt_sum(m)}" if m else "")
                  for n, a, b, c, d, p, m in depts]
    if top:
        lines += ["", "🔴 <b>Eng ko'p kechikkan:</b>"]
        lines += [f"{i}. #{tid} {escape(t)} — {escape(who)} · {late}" for i, (tid, t, who, late) in enumerate(top, 1)]
    return "\n".join(lines)


# --- Sozlamalar (TZ §9) ------------------------------------------------------------

SETTINGS_LIMITS = {"refuse_window_min": (0, 1440), "warn_before_min": (0, 1440),
                   "overdue_repeat_hours": (0, 72), "review_remind_hours": (0, 72)}


def check_settings(data: dict, current: dict) -> dict:
    """Mini App formasi -> tekshirilgan qiymatlar. Yuborilmagan maydon o'zgarmaydi.
    Xato — ValueError(maydon nomi)."""
    out = dict(current)
    for key, (lo, hi) in SETTINGS_LIMITS.items():
        if key in data:
            v = data[key]
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                raise ValueError(key)
            out[key] = v
    if "deadline_presets" in data:
        presets = data["deadline_presets"]
        if not isinstance(presets, list) or not 1 <= len(presets) <= 8:
            raise ValueError("deadline_presets")
        clean = []
        for p in presets:
            if not isinstance(p, str):
                raise ValueError("deadline_presets")
            p = " ".join(p.strip().split())
            try:
                preset_label(p)
            except ValueError:
                raise ValueError("deadline_presets")
            m = _PRESET.match(p)
            # +0h ham, 25:00 ham, 30 kundan uzun "+Nh" ham — xato (tugma ma'nosiz bo'ladi)
            if (m.group(1) and not 0 < int(m.group(1)) * (60 if m.group(2) == "h" else 1) <= 30 * 24 * 60) \
                    or (m.group(4) and (int(m.group(4)) > 23 or int(m.group(5)) > 59)):
                raise ValueError("deadline_presets")
            if p not in clean:
                clean.append(p)
        out["deadline_presets"] = clean
    if "stats_times" in data:
        times = data["stats_times"]
        if not isinstance(times, list) or len(times) > 4:
            raise ValueError("stats_times")
        clean = set()
        for t in times:
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", t.strip()) if isinstance(t, str) else None
            if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                raise ValueError("stats_times")
            clean.add(f"{int(m.group(1)):02d}:{m.group(2)}")
        out["stats_times"] = sorted(clean)
    return out


# --- Tarix (Mini App, TZ §10.2) ------------------------------------------------------

EVENT_LABELS = {
    "created": "Vazifa yaratildi", "delivered": "Yetib bordi", "accepted": "Qabul qildi",
    "auto_accepted": "Avtomatik qabul (rad etish vaqti o'tdi)", "refused": "Rad etdi", "reassigned": "Boshqaga berildi",
    "delegated": "Ishchiga berildi", "review": "Bajarildi deb yubordi", "returned": "Qaytarildi",
    "done": "Qabul qilindi, yopildi", "cancelled": "Bekor qilindi", "deadline_changed": "Muddat o'zgardi",
    "overdue": "Muddati o'tdi", "penalty_cancelled": "Jarima bekor qilindi",
}


@dataclass(frozen=True)
class Rule:
    """Test va hisob uchun penalty_rules qatorining minimal shakli."""
    min_hours_late: int
    max_hours_late: int | None
    score: int
    department_id: int | None = None


# --- Montajchi da'vosi (3-modul, 2026-12-02) ---------------------------------------------------
# Ustanovka bo'limi xodimi obyektdagi kamchilikni yuboradi -> ko'rib chiquvchi (Bahrom, observer)
# aybdorni tanlaydi -> oddiy vazifa. Kodeks: dostavkadan 3 soat o'tib kelgan da'vo QABUL qilinadi,
# lekin "kech" deb belgilanadi (foydalanuvchi, 2026-12-02).

CLAIM_KINDS = [("miss", "Detal yo'q"), ("broken", "Singan / shikastlangan"),
               ("wrong", "Noto'g'ri (o'lcham, rang)"), ("other", "Boshqa")]
CLAIM_KIND_LABEL = dict(CLAIM_KINDS)
CLAIM_LATE_HOURS = 3
# Trello'dagi "Dastafka qilingan" ro'yxati = zakaz obyektga yetkazildi (haqiqiy doska, 2026-12-02).
DELIVERED_LIST = "dastafka qilingan"
_ORDER = re.compile(r"(?<!\d)(\d{3,6})(?!\d)")


def order_number(text: str | None) -> str | None:
    """Matndagi birinchi 3–6 xonali son — zakaz raqami ("2239", "AA2239_07.005" -> "2239")."""
    m = _ORDER.search(text or "")
    return str(int(m.group(1))) if m else None


def delivered_from_actions(actions: list[dict], before: datetime) -> datetime | None:
    """Trello `updateCard:idList` amallaridan: `before` gacha bo'lgan OXIRGI "Dastafka qilingan"ga ko'chish.
    Qayta dostavka (ostatka) bo'lsa — eng yangisi."""
    best = None
    for a in actions:
        after = ((a.get("data") or {}).get("listAfter") or {}).get("name", "")
        if DELIVERED_LIST not in " ".join(after.lower().split()):
            continue
        at = datetime.fromisoformat(a["date"].replace("Z", "+00:00"))
        if at <= before and (best is None or at > best):
            best = at
    return best


def claim_late(delivered_at: datetime | None, at: datetime) -> bool | None:
    """None — dostavka vaqti noma'lum; True — 3 soatdan kech (kodeks: javobgar montajchi)."""
    if delivered_at is None:
        return None
    return at - delivered_at > timedelta(hours=CLAIM_LATE_HOURS)


def claim_delivery_text(delivered_at: datetime | None, late: bool | None, at: datetime) -> str:
    if delivered_at is None:
        return "Dostavka vaqti: noma'lum (Trello'da topilmadi)"
    gone = int((at - delivered_at).total_seconds() // 60)
    span = f"{gone // 60} soat {gone % 60} daqiqa" if gone >= 60 else f"{max(gone, 0)} daqiqa"
    head = f"Dostavka: {fmt_dt(delivered_at)} ({span} oldin)"
    return head + (f"\n⏰ <b>{CLAIM_LATE_HOURS} soatdan kech</b> — kodeks bo'yicha javobgar montajchi" if late else "")


# --- Ustanovka brigadirining bahosi (3-modul, foydalanuvchi 2026-12-09) -------------------------
# Ovozli xabar: oxirida brigadirdan otziv — "100% zo'r, e'tirozsiz" yoki kamchilik. Pul (+500 so'm/kv.m)
# tariflar bilan keyin; hozir faqat baho yig'iladi. Qaysi brigada o'rnatgani — Trello'dagi brigada ro'yxati
# nomidagi ism ("Mirodilla ustanovka", "Olim brigada"; Trello botning order_template "Kim" qoidasi bilan bir
# xil). Karta brigada ro'yxatidan boshqa (stop emas, boshqa brigada emas) ro'yxatga o'tsa — ish tugadi.

RATING_ANSWERS = {"ok": "✅ 100% zo'r, e'tirozsiz", "defect": "⚠️ Kamchilik bor"}
_INSTALL_WORDS = ("ustanovka", "brigada")
_WORD = re.compile(r"[a-zа-яё'ʻ’]+", re.I)


def _norm(name: str | None) -> str:
    return " ".join((name or "").lower().replace("ʻ", "'").replace("’", "'").split())


def is_install_list(name: str | None) -> bool:
    """Brigada ishlayotgan ro'yxat (stop emas): "Mirodilla ustanovka", "Olim brigada", "ustanovka ishlanvotti"."""
    n = _norm(name)
    return any(w in n for w in _INSTALL_WORDS) and "stop" not in n


def brigadier_for_list(list_name: str | None, brigadiers: list[tuple[int, str]]) -> int | None:
    """Ro'yxat nomidagi ism (4+ harf) faqat BITTA brigadirning ismiga mos kelsa — uning id'si. Ikkitasiga mos
    ("Abdulloh") yoki hech kimga — None (savol yuborilmaydi, taxmin qilinmaydi)."""
    words = {w for w in _WORD.findall(_norm(list_name)) if len(w) >= 4} - set(_INSTALL_WORDS)
    hits = [bid for bid, full in brigadiers if words & {w for w in _WORD.findall(_norm(full)) if len(w) >= 4}]
    return hits[0] if len(hits) == 1 else None


def finished_installs(actions: list[dict], brigadiers: list[tuple[int, str]]) -> list[dict]:
    """Trello `updateCard:idList` amallaridan tugagan ustanovkalar: karta brigadir ro'yxatidan chiqib, boshqa
    brigada / stop ro'yxatiga EMAS, keyingi ro'yxatga o'tgan. Zakaz raqami — karta nomidagi birinchi son.
    Bir zakaz + bir brigadir — bitta yozuv (korpus + FASAD kartasi ikkalasi ham chiqadi), eng oldingi vaqt."""
    out: dict[tuple[str, int], dict] = {}
    for a in actions:
        data = a.get("data") or {}
        before = (data.get("listBefore") or {}).get("name")
        after = _norm((data.get("listAfter") or {}).get("name"))
        if not is_install_list(before) or is_install_list(after) or "stop" in after:
            continue
        number = order_number((data.get("card") or {}).get("name"))
        bid = brigadier_for_list(before, brigadiers)
        if number is None or bid is None:
            continue
        at = datetime.fromisoformat(a["date"].replace("Z", "+00:00"))
        key = (number, bid)
        if key not in out or at < out[key]["at"]:
            out[key] = {"order_number": number, "card_name": " ".join(data["card"]["name"].split())[:200],
                        "brigadier_id": bid, "list_name": before, "at": at}
    return sorted(out.values(), key=lambda r: r["at"])


def rating_question(order: str, card_name: str) -> str:
    return (f"🏠 <b>{escape(order)}-zakaz</b> ustanovkasi tugadi.\n{escape(card_name)}\n\n"
            "Hammasi joyidami? Bitta tugmani bosing.")
