# Melores Vazifa boti

Rahbar muammoni (rasm/video/matn) botga yuboradi → bot uni aniq xodimga (yoki bo'lim brigadiriga) vazifa qilib
beradi → muddat sanaladi → muddat o'tsa Melores kodeksi bo'yicha soatbay jarima ball avtomatik yoziladi → ball faqat
xodim tuzatilganini rasm bilan isbotlab, vazifa bergan odam qabul qilganda to'xtaydi.

To'liq texnik topshiriq: [TZ.md](TZ.md). Holat: qolip tayyor, ish F0 bosqichidan boshlanadi (TZ §12).

**Baza:** Trello botning Postgres'i. Xodimlar — Trello botning `employees` jadvali (alohida ro'yxat yo'q), ball —
umumiy `kpi_logs` (`Vazifa:` bilan). O'z jadvallari — `vazifa_*`, ishga tushishda o'zi yaratiladi.

## Ishga tushirish

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # BOT_TOKEN, DATABASE_URL, MINIAPP_BASE_URL
python main.py
python tests/test_logic.py  # bazasiz tekshiruv
```

## Railway

1. Trello bot bilan bir loyihada yangi servis oching va shu repo'ni ulang.
2. Variables: `BOT_TOKEN` (yangi bot), `DATABASE_URL` (Trello botniki bilan bir xil), `MINIAPP_BASE_URL` (shu servisning public domeni).
3. Settings → Networking: public domain yoqing.
