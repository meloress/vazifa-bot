"""Bazasiz tekshiruv: `python tests/test_logic.py` (pytest shart emas, faqat stdlib).

Ball formulasi Trello bot bilan bir xil bo'lishi SHART (TZ.md §7). Quyidagi raqamlar
hujjat misollari va Trello botdagi `hourly_penalty` natijalari bilan solishtirilgan
(2026-11-28: 1 soat -0,04; 10 -0,42; 60 -3,5; 100 -8,83)."""

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from logic import (ACCEPTED, CANCELLED, DONE, REFUSED, REVIEW, SENT, Rule, RuleNotConfigured,  # noqa: E402
                   can_refuse, can_transition, check_settings, dept_stats_text, fmt_ball, fmt_left,
                   general_stats_text, hourly_penalty, is_overdue, kpi_month, kpi_reason, late_hours, late_seconds,
                   local_day_bounds, local_month_bounds, month_row_score, normalize_phone, parse_deadline,
                   parse_month, payment_date, penalty_score, preset_deadline, preset_label, round_ball,
                   running_spans, shift_month, split_text, stats_key, task_line, title_from)


def utc(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


H = timedelta(hours=1)

# --- Ball: jonli penalty_rules (2026-11-04 holati) -1/-1/-3/-3/-5, sutkasiga -------
RULES = [Rule(0, 24, -1), Rule(24, 48, -1), Rule(48, 72, -3), Rule(72, 96, -3), Rule(96, None, -5)]
assert hourly_penalty(RULES, 1) == -0.04
assert hourly_penalty(RULES, 10) == -0.42          # hujjat: 10 × 1/24 = 0,42
assert hourly_penalty(RULES, 48) == -2.0
assert hourly_penalty(RULES, 60) == -3.5           # hujjat: 2 + 12 × 3/24 = 3,5
assert hourly_penalty(RULES, 72) == -5.0
assert hourly_penalty(RULES, 100) == -8.83         # hujjat: 2 + 6 + 4 × 5/24 = 8,83
assert hourly_penalty(RULES, 120) == -13.0
assert hourly_penalty(RULES, 0) == 0
# Bo'limga xos qator globaldan ustun
assert hourly_penalty(RULES + [Rule(0, 24, -2, department_id=7)], 12) == -1.0
# Ochiq yuqori qator yo'q — None (jim "0" emas)
assert hourly_penalty([Rule(0, 24, -1)], 30) is None
# Ko'paytiruvchi (app_settings.default_penalty_multiplier)
assert penalty_score(RULES, 10, 1.0) == -0.42
assert penalty_score(RULES, 10, 2.0) == -0.84
assert penalty_score(RULES, 0, 1.0) == 0.0
try:
    penalty_score([Rule(0, 24, -1)], 30, 1.0)
    raise AssertionError("RuleNotConfigured kutilgan")
except RuleNotConfigured:
    pass
assert round_ball(-2.125) == -2.13 and round_ball(-0.495) == -0.5

# Boshlangan har soat
assert late_hours(0) == 0 and late_hours(-5) == 0
assert late_hours(1) == 1 and late_hours(600) == 1 and late_hours(3600) == 1 and late_hours(3601) == 2

# --- Kechikish oraliqlari ------------------------------------------------------
t0 = utc(2026, 12, 1, 5)  # yaratildi
deadline = t0 + 4 * H
# Oddiy: yuborildi -> qabul, hech pauza yo'q; 10 soatdan keyin hali ochiq
hist = [(t0, SENT), (t0 + H, ACCEPTED)]
spans = running_spans(hist)
assert spans == [(t0, None)]
assert late_seconds(deadline, spans, t0, None, t0 + 10 * H) == 6 * 3600
# Tekshiruvga yubordi (pauza), qaytarildi, keyin yana tekshiruv
hist = [(t0, SENT), (t0 + 5 * H, REVIEW), (t0 + 8 * H, ACCEPTED), (t0 + 9 * H, REVIEW)]
spans = running_spans(hist)
assert spans == [(t0, t0 + 5 * H), (t0 + 8 * H, t0 + 9 * H)]
# muddatdan keyin: 4..5 (1 soat) + 8..9 (1 soat) = 2 soat; tekshiruvdagi 3 soat yozilmaydi
assert late_seconds(deadline, spans, t0, None, t0 + 20 * H) == 2 * 3600
# Rad etilgan vaqt ham yozilmaydi; ijrochi almashsa — har biriga o'z oralig'i
hist = [(t0, SENT), (t0 + 6 * H, REFUSED), (t0 + 7 * H, SENT)]
spans = running_spans(hist)
old = late_seconds(deadline, spans, t0, t0 + 6 * H, t0 + 12 * H)       # 4..6 = 2 soat
new = late_seconds(deadline, spans, t0 + 7 * H, None, t0 + 12 * H)     # 7..12 = 5 soat
assert (old, new) == (2 * 3600, 5 * 3600)
# Muddatdan oldin yopildi — 0
assert late_seconds(deadline, running_spans([(t0, SENT), (t0 + 2 * H, REVIEW)]), t0, None, t0 + 30 * H) == 0

# --- Holatlar -------------------------------------------------------------------
assert can_transition(SENT, ACCEPTED) and can_transition(SENT, REFUSED) and can_transition(REVIEW, ACCEPTED)
assert not can_transition(DONE, ACCEPTED) and not can_transition(CANCELLED, SENT)
assert not can_transition(ACCEPTED, REFUSED)  # qabul qilgach rad etib bo'lmaydi
assert can_transition(ACCEPTED, SENT)          # boshqaga berish / ishchiga berish (yangi ijrochi qabul qilmagan)
assert not can_transition(REVIEW, SENT) and not can_transition(REVIEW, REFUSED)
assert not can_transition(SENT, SENT)          # bir xil holat — o'tish emas (event status=NULL)
assert is_overdue(SENT, deadline, deadline + H) and not is_overdue(REVIEW, deadline, deadline + H)

# Rad etish oynasi: yetib borgandan 60 daqiqa, qabul qilinmagan bo'lsa
d = t0
assert can_refuse(d, None, 60, d + timedelta(minutes=69))     # oyna + 10 daqiqa (avtomatik qabulgacha)
assert not can_refuse(d, None, 60, d + timedelta(minutes=70))
assert can_refuse(d, None, 180, d + timedelta(minutes=189)) and not can_refuse(d, None, 180, d + timedelta(minutes=190))
assert not can_refuse(d, None, 0, d)                          # 0 — rad etib bo'lmaydi
# qabul bosqichlari (2026-11-30): 180 daq — 60, 120 eslatma, 180 ogohlantirish; 190 da avtomatik qabul
from logic import accept_stage, accept_total_min  # noqa: E402
assert [accept_stage(d, 180, d + timedelta(minutes=m)) for m in (0, 59, 60, 119, 120, 179, 180, 500)] ==     [(0, 3), (0, 3), (1, 3), (1, 3), (2, 3), (2, 3), (3, 3), (3, 3)]
assert accept_stage(d, 60, d + timedelta(minutes=60)) == (1, 1) and accept_stage(d, 90, d + timedelta(minutes=90)) == (2, 2)
assert accept_stage(d, 0, d + H) == (0, 0)
assert accept_total_min(180) == 190 and accept_total_min(0) == 0
assert not can_refuse(None, None, 60, d)               # hali yetib bormagan
assert not can_refuse(d, d + H / 2, 60, d + H / 2)     # qabul qilingan

# --- Muddat tugmalari va qo'lda kiritish (Toshkent = UTC+5) -----------------------
now = utc(2026, 12, 1, 7)  # Toshkent 12:00
assert preset_deadline("+2h", now) == now + 2 * H
assert preset_deadline("+30m", now) == now + timedelta(minutes=30)
assert preset_deadline("today 18:00", now) == utc(2026, 12, 1, 13)
assert preset_deadline("today 09:00", now) is None     # o'tib ketgan — tugma chiqmaydi
assert preset_deadline("tomorrow 12:00", now) == utc(2026, 12, 2, 7)
assert preset_label("+2h") == "2 soat" and preset_label("tomorrow 9:00") == "Ertaga 09:00"
assert parse_deadline("18:00", now) == utc(2026, 12, 1, 13)
assert parse_deadline("2.12 9:30", now) == utc(2026, 12, 2, 4, 30)
assert parse_deadline("15.01.2027 18:00", now) == utc(2027, 1, 15, 13)
for bad, key in [("11:00", "past"), ("31.02 10:00", "format"), ("ertaga", "format"), ("25:00", "format")]:
    try:
        parse_deadline(bad, now)
        raise AssertionError(bad)
    except ValueError as exc:
        assert str(exc) == key, (bad, exc)

# --- Oylik kuni va oy (Trello bilan bir xil) ------------------------------------
assert payment_date(date(2026, 11, 1), 4.99, 5) == date(2026, 11, 15)
assert payment_date(date(2026, 11, 1), 5.0, 5) == date(2026, 11, 16)
assert payment_date(date(2026, 11, 1), 2.9999999, 1) == date(2026, 11, 18)
assert payment_date(date(2026, 11, 1), 12, 0) == date(2026, 11, 15)
assert kpi_month(utc(2026, 11, 30, 23)) == date(2026, 11, 1)  # UTC oy (Toshkentda allaqachon 1-dekabr)

# --- Matn -----------------------------------------------------------------------
assert fmt_ball(-0.42) == "-0,42" and fmt_ball(-2.0) == "-2" and fmt_ball(0.001) == "0" and fmt_ball(3) == "+3"
assert normalize_phone("+998 90 123-45-67") == "901234567"
assert title_from("  Eshik qiyshiq\nbatafsil...") == "Eshik qiyshiq"
assert title_from("") == "" and title_from(None) == ""
assert len(title_from("x" * 200)) == 80 and title_from("x" * 200).endswith("…")
assert kpi_reason(12, "Eshik", 5) == "Vazifa: #12 «Eshik» — muddatdan 5 soat kech"
assert fmt_left(now + timedelta(hours=3, minutes=20), now) == "3 soat 20 daq qoldi"
assert fmt_left(now - 5 * H, now) == "5 soat kechikdi"
assert fmt_left(now + timedelta(days=1, hours=2), now) == "1 kun 2 soat qoldi"

# --- Joriy oy qatori (TZ §7.3) -------------------------------------------------------
assert month_row_score(-0.42, 0, 0) == -0.42             # birinchi yozuv
assert month_row_score(-0.5, -0.42, -0.42) == -0.5       # o'sdi
assert month_row_score(-0.42, -0.42, -0.42) is None      # o'zgarmadi — hech narsa
assert month_row_score(-3.0, -2.0, 0) == -1.0            # yangi oy: faqat farq (o'tgan oy -2 o'zgarmaydi)
assert month_row_score(-1.0, -2.5, -1.5) == 0.0          # uzaytirildi: joriy qator kamayadi, 0 ga tushdi
assert month_row_score(-1.0, -2.5, -0.5) == 0.0          # 0 dan oshmaydi (musbat ball yo'q)
assert month_row_score(0.0, -2.0, 0) is None             # joriy oyda qator yo'q — o'tgan oy o'zgarmaydi
assert month_row_score(-1.0, -1.5, -1.5) == -1.0
assert month_row_score(-0.1 - 0.2, -0.3, -0.3) is None   # float shovqini delta emas

# --- Matn, oy, statistika -----------------------------------------------------------
assert split_text("a\nb\nc", 3) == ["a\nb", "c"] and split_text("x" * 7, 3) == ["xxx", "xxx", "x"]
assert all(len(p) <= 3800 for p in split_text("\n".join(["q" * 50] * 300)))
assert "".join(split_text("\n".join(["q" * 50] * 300))).count("q") == 50 * 300
assert task_line(12, "A<b>", SENT, now + 3 * H, now) == "#12 A&lt;b&gt; — 3 soat qoldi"
assert task_line(12, "A", ACCEPTED, now - 2 * H, now) == "🔴 #12 A — 2 soat kechikdi"
assert task_line(12, "A", REVIEW, now - 2 * H, now) == "#12 A — 📷 tekshiruvda"  # tekshiruvda — kechikish yo'q
assert parse_month("2026-11") == date(2026, 11, 1) and shift_month(date(2026, 12, 1), 1) == date(2027, 1, 1)
assert shift_month(date(2026, 1, 1), -1) == date(2025, 12, 1)
for bad in ("2026-13", "26-11", "", "2026-1"):
    try:
        parse_month(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
assert local_month_bounds(date(2026, 12, 1)) == (utc(2026, 11, 30, 19), utc(2026, 12, 31, 19))
assert local_day_bounds(utc(2026, 12, 1, 20)) == (utc(2026, 12, 1, 19), utc(2026, 12, 2, 19))  # 01:00 Toshkent
assert stats_key(date(2026, 11, 29), "18:00") == "2026-11-29 18:00"

at = utc(2026, 11, 29, 13)  # Toshkent 18:00
txt = dept_stats_text("Kroychi", at, 7, 2, 1, 3, -1.25, [("Ali Valiyev", 3, 1), ("Sardor", 2, 0)])
assert txt.splitlines()[0] == "📊 <b>Vazifalar — Kroychi</b> · 29.11 18:00", txt
assert "Ochiq: 7 (🔴 muddati o'tgan: 2 · 📷 tekshiruvda: 1)" in txt
assert "Bugun yopildi: 3 · noyabr jarimasi: -1,25 ball" in txt
assert "• Ali Valiyev — 3 (🔴 1)" in txt and "• Sardor — 2" in txt and "Sardor — 2 (" not in txt
silent = dept_stats_text("Raspil", at, 0, 0, 0, 0, None, [])
assert "Ochiq vazifa yo'q." in silent and "jarima" not in silent and "ball" not in silent
gen = general_stats_text(at, [("Kroychi", 7, 2, 1, 3, -1.25, 50000), ("Korpus", 0, 0, 0, 0, 0.0, 0)],
                         [(12, "Eshik", "Ali", "7 soat kechikdi")])
assert "Ochiq: 7 (🔴 2 · 📷 1) · bugun yopildi: 3" in gen and "Noyabr jarimasi: -1,25 ball" in gen
assert "• Korpus — 0" in gen and "1. #12 Eshik — Ali · 7 soat kechikdi" in gen  # bo'sh bo'lim ham (TZ §8.5)
assert "Ochiq vazifa yo'q." in general_stats_text(at, [], [])
assert "Noyabr jarimasi: -1,25 ball · 50 000 so'm" in gen and "• Kroychi — 7 (🔴 2 · 📷 1) · yopildi 3 · -1,25 · 50 000 so'm" in gen, gen
assert "· 75 000 so'm" in dept_stats_text("Kroychi", at, 0, 0, 0, 0, -1, [], 75000)
assert "so'm" not in dept_stats_text("Raspil", at, 0, 0, 0, 0, None, [], 0)

# --- Tanlangan jarima: SUTKALIK, har boshlangan kechikkan soatga 1/24 (2026-12-02) ----------
from logic import PENALTY_BALLS, PENALTY_SUMS, fixed_penalty, fmt_sum, penalty_label, penalty_text  # noqa: E402
assert PENALTY_BALLS == [0, 0.5, 1, 1.5, 2, 2.5, 3] and PENALTY_SUMS == [0, 50000, 75000, 100000, 200000]
assert fixed_penalty(1.5, 100000, 0) == (0.0, 0)          # o'z vaqtida — hech narsa
assert fixed_penalty(1.5, 100000, 4) == (-0.25, 16667)     # 4/24 sutka
assert fixed_penalty(1.5, 100000, 24) == (-1.5, 100000)    # to'liq sutka
assert fixed_penalty(1.5, 100000, 36) == (-2.25, 150000)   # 1,5 sutka
assert fixed_penalty(1, 50000, 1) == (-0.04, 2083) and fixed_penalty(1, 50000, 10) == (-0.42, 20833)
assert fixed_penalty(0, 75000, 5) == (0.0, 15625) and fixed_penalty(3, 0, 8) == (-1.0, 0)
assert fmt_sum(200000) == "200 000 so'm" and fmt_sum(0) == "0 so'm"
assert penalty_label(1.5, 100000) == "sutkasiga -1,5 ball · 100 000 so'm (soatiga -0,0625 ball · 4 167 so'm)"
assert penalty_label(0, 0) == "yo'q" and penalty_label(2.5, 0) == "sutkasiga -2,5 ball (soatiga -0,1042 ball)"
assert penalty_label(0, 75000) == "sutkasiga 75 000 so'm (soatiga 3 125 so'm)"
assert penalty_text(-0.5, 0) == "-0,5 ball" and penalty_text(0, 0) == ""

# --- Sozlamalar (TZ §9) ----------------------------------------------------------------
CUR = {"refuse_window_min": 60, "deadline_presets": ["+2h"], "warn_before_min": 60, "overdue_repeat_hours": 3,
       "review_remind_hours": 2, "stats_times": ["09:00", "18:00"]}
assert check_settings({}, CUR) == CUR
new = check_settings({"refuse_window_min": 0, "stats_times": ["18:00", "9:00", "18:00"],
                      "deadline_presets": [" +30m ", "today  18:00", "+30m"]}, CUR)
assert new["refuse_window_min"] == 0 and new["stats_times"] == ["09:00", "18:00"]
assert new["deadline_presets"] == ["+30m", "today 18:00"]
for bad in [{"refuse_window_min": 1441}, {"refuse_window_min": True}, {"overdue_repeat_hours": 73},
            {"review_remind_hours": -1}, {"warn_before_min": "60"}, {"deadline_presets": []},
            {"deadline_presets": ["+2h"] * 9}, {"deadline_presets": ["ertaga"]}, {"deadline_presets": ["+0h"]},
            {"deadline_presets": ["today 25:00"]}, {"deadline_presets": ["+721h"]},
            {"stats_times": ["24:00"]}, {"stats_times": ["1", "2", "3", "4", "5"]}, {"stats_times": "09:00"}]:
    try:
        check_settings(bad, CUR)
        raise AssertionError(bad)
    except ValueError as exc:
        assert str(exc) == next(iter(bad)), (bad, exc)
assert check_settings({"stats_times": []}, CUR)["stats_times"] == []

# --- Montajchi da'vosi (3-modul) ---------------------------------------------------------
from logic import claim_delivery_text, claim_late, delivered_from_actions, order_number  # noqa: E402
assert order_number("2239 kuxnya, eshik singan") == "2239" and order_number("AA02239_07.005") == "2239"
assert order_number("12 ta detal") is None and order_number("tel 998901234567") is None and order_number(None) is None
_t = lambda s: datetime.fromisoformat(s)  # noqa: E731
acts = [{"date": "2026-12-01T05:00:00.000Z", "data": {"listAfter": {"name": "Dastafka  qilingan"}}},
        {"date": "2026-12-01T03:00:00.000Z", "data": {"listAfter": {"name": "Dostavka qilinishi kerak 24"}}},
        {"date": "2026-12-03T05:00:00.000Z", "data": {"listAfter": {"name": "Dastafka qilingan"}}},
        {"date": "2026-11-20T05:00:00.000Z", "data": {"listAfter": {"name": "dastafka qilingan"}}}]
assert delivered_from_actions(acts, _t("2026-12-02T00:00:00+00:00")) == _t("2026-12-01T05:00:00+00:00")
assert delivered_from_actions(acts, _t("2026-12-05T00:00:00+00:00")) == _t("2026-12-03T05:00:00+00:00")
assert delivered_from_actions(acts[1:2], _t("2026-12-05T00:00:00+00:00")) is None
d = _t("2026-12-01T05:00:00+00:00")
assert claim_late(d, d + timedelta(hours=3)) is False and claim_late(d, d + timedelta(hours=3, minutes=1)) is True
assert claim_late(None, d) is None
assert "kech" in claim_delivery_text(d, True, d + timedelta(hours=4)) and "4 soat 0 daqiqa" in     claim_delivery_text(d, True, d + timedelta(hours=4))
assert "noma'lum" in claim_delivery_text(None, None, d) and "kech" not in claim_delivery_text(d, False, d)

# --- Ustanovka brigadirining bahosi (2026-12-09) ------------------------------------------------
from logic import brigadier_for_list, finished_installs, is_install_list  # noqa: E402

BR = [(21, "Mirodilla Karimov"), (22, "Olim Po'latov"), (23, "Abdulloh Qosimov"), (24, "Abdulloh Rahimov")]
assert is_install_list("Mirodilla ustanovka") and is_install_list("Olim brigada")
assert not is_install_list("ustanovka stop") and not is_install_list("Dastafka qilingan")
assert brigadier_for_list("Mirodilla ustanovka", BR) == 21
assert brigadier_for_list("OLIM BRIGADA 48 soat", BR) == 22
assert brigadier_for_list("Abdulloh brigada", BR) is None  # ikki Abdulloh — taxmin qilinmaydi
assert brigadier_for_list("ustanovka ishlanvotti", BR) is None


def mv(card, before, after, at):
    return {"date": at, "data": {"card": {"name": card}, "listBefore": {"name": before},
                                 "listAfter": {"name": after}}}


acts = [
    mv("2645 Anvar aka Chilonzor kuxnya", "Mirodilla ustanovka", "yopilgan zakazlar(punkti kop zakazlar)",
       "2026-12-09T10:00:00.000Z"),
    mv("FASAD 2645 Anvar aka", "Mirodilla ustanovka", "yopilgan zakazlar(punkti kop zakazlar)",
       "2026-12-09T09:00:00.000Z"),                                                     # bir zakaz — bitta yozuv
    mv("2646 Bobur aka", "Olim brigada", "ustanovka stop", "2026-12-09T09:00:00.000Z"),    # pauza — tugamagan
    mv("2647 Sardor aka", "Olim brigada", "Mirodilla ustanovka", "2026-12-09T09:00:00.000Z"),  # boshqa brigadaga
    mv("2648 Ali aka", "Dastafka qilingan", "Olim brigada", "2026-12-09T09:00:00.000Z"),   # endi boshlandi
    mv("2649 Vali aka", "Abdulloh brigada", "yopilgan zakazlar", "2026-12-09T09:00:00.000Z"),  # noaniq brigadir
    mv("Raqamsiz karta", "Olim brigada", "yopilgan zakazlar", "2026-12-09T09:00:00.000Z"),
    mv("2650 Hasan aka", "Olim brigada", "Jasurda pul olinishi", "2026-12-09T11:00:00.000Z"),
]
got = finished_installs(acts, BR)
assert [(r["order_number"], r["brigadier_id"]) for r in got] == [("2645", 21), ("2650", 22)], got
assert got[0]["at"] == datetime(2026, 12, 9, 9, tzinfo=timezone.utc) and got[0]["card_name"] == "FASAD 2645 Anvar aka"
assert finished_installs([], BR) == [] and finished_installs(acts, []) == []

print("OK")
