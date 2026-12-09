# CLAUDE.md — Melores Vazifa boti

**Ishni boshlashdan oldin `TZ.md` ni boshidan oxirigacha o'qing.** U yagona manba: biznes maqsad, kelishilgan
qarorlar (§2), har bir oqimning aniq matnlari (§6), ball formulasi (§7), bosqichlar (§12) va ochiq savollar (§13).

## Qat'iy qoidalar

1. **Biznes qoidasini to'qimang.** TZ'da yo'q yoki §13 da ochiq bo'lsa — foydalanuvchidan so'rang (bosqich boshida,
   bitta xabarda). Bu biznes tizimi: xodimlarning bali va oylik kuni shunga bog'liq.
2. **Bosqichma-bosqich** (§12): F0 → F8. Har bosqich oxirida TZ §12 jadvalidagi holatni yangilang.
3. **Ball:** vazifa berishda **tanlanadi** (0–3 ball + 0–200 000 so'm) — SUTKALIK; har boshlangan kechikkan soatga
   1/24 ulush yoziladi (TZ §7.0, foydalanuvchi qarori 2026-12-02). Soatlik formula (Trello bot bilan bir xil, `logic.py`) faqat eski
   vazifalarga (`penalty_ball IS NULL`) — o'zgartirmang; Trello botda o'zgarsa — bu yerda ham, testi bilan.
4. **Trello jadvallariga faqat 3 joyga yoziladi** (TZ §4.2): `kpi_logs`, `employees.next_payment_date`,
   `employees.telegram_id` (faqat NULL bo'lsa). Ustun/jadval qo'shilmaydi.
5. **`vazifa_*` jadvallari yaratilishidan oldin** Trello reposida `env.py` filtri qo'shilgan bo'lishi shart (TZ §11.1).
6. **Hech qachon** Trello bot (@melorestrellobot) yoki Checklist bot tokeni bilan ishga tushirmang (`main.py` himoya qiladi).
   Lokal sinov — alohida test bot tokeni bilan.
7. Trello bot reposi (`C:\Users\Acer\Desktop\PROJEKTS\Trello bot`) production'da: u yerdagi o'zgarish faqat TZ §11
   bo'yicha, push'dan oldin foydalanuvchidan ruxsat so'rang. Uning "Fasad seh" (`module="mebel"`) qismiga tegilmaydi.

## Buyruqlar

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # BOT_TOKEN (test bot!), DATABASE_URL, MINIAPP_BASE_URL
python main.py
python tests/test_logic.py      # bazasiz tekshiruv -> OK
python tests/test_internal.py   # web panel -> /api/internal/* kalit (DATABASE_URL HMAC) -> test_internal: OK
set TEST_DATABASE_URL=postgresql://postgres:@127.0.0.1:PORT/vz_test
python tests/test_flow.py       # uchidan-uchigacha (lokal Postgres) -> test_flow: OK
python tests/test_scenarios.py  # chekka holatlar, ruxsatlar, sozlamalar, guruh -> test_scenarios: OK
python tests/test_claims.py     # montajchi da'vosi (3-modul) -> test_claims: OK
python tests/test_ratings.py    # ustanovka brigadirining bahosi (TZ §12b) -> test_ratings: OK
python tests/test_panel.py      # web paneldan vazifa berish/boshqarish (panel.py) -> test_panel: OK
node --check public/js/app.js
```

`test_flow.py` bazani NOLDAN quradi — faqat localhost'dagi `vz_test*` nomli bazani qabul qiladi. Lokal Postgres:
`pip install pgserver` (faqat sinov uchun, requirements'ga kirmaydi), `pgserver.get_server(<papka>)`.

Pytest yo'q — testlar oddiy `assert` skriptlari. Har yangi qoida uchun `assert` + sabotaj (TZ §14).

## Tuzilma

Checklist bot (`C:\Users\Acer\Desktop\checklist bot`) bilan bir xil: bitta jarayon (aiogram polling + aiohttp Mini App +
APScheduler), tekis fayllar. Namuna kerak bo'lsa — o'sha repodan oling (u production'da ishlab turibdi).

| Fayl | Nima |
|---|---|
| `logic.py` | sof funksiyalar (holat, ball, muddat, format) — TAYYOR |
| `db.py` | Trello jadvallari xaritasi + `vazifa_*` jadvallari — TAYYOR |
| `service.py` | baza so'rovlari (commit — chaqiruvchida) |
| `handlers.py` | chat; catch-all `other` har doim ENG OXIRIDA |
| `jobs.py` | `tick` (5 daq), statistika cron'lari |
| `trello.py` | da'vo uchun dostavka vaqti, brigadir bahosi uchun ro'yxat ko'chishlari — Trello'dan FAQAT o'qish (TZ §12a/§12b) |
| `actions.py` | vazifa yaratish, qabul/qaytarish, bekor, boshqaga, muddat — chat VA web panel shu yerdan o'tadi |
| `panel.py` | web panel -> `/api/internal/*`: vazifa berish/boshqarish (actions.py orqali) |
| `webapp.py` | Mini App API; har endpoint huquqni o'zi tekshiradi |
| `public/` | Mini App (dizayn Trello/Checklist bilan bir xil) |

## Railway (2026-11-29)

- Loyiha **truthful-prosperity**, environment `production`, servis **Vazifa-bot** (repo `meloress/vazifa-bot`,
  `main`), domen https://vazifa-bot-production.up.railway.app. Push → avtomatik deploy; deploy hash'ini tekshiring:
  `railway deployment list --service Vazifa-bot --json`.
- Variables: `BOT_TOKEN` (foydalanuvchi qo'yadi — hozir TEST bot @tramplin5_bot), `DATABASE_URL` =
  `${{Postgres-uhIt.DATABASE_URL}}` (Trello bazasi — **Postgres-uhIt**), `MINIAPP_BASE_URL` = domen.
  Da'vo (TZ §12a) uchun yana `TRELLO_API_KEY`, `TRELLO_TOKEN` (Trello botnikidek; bo'lmasa dostavka vaqti "noma'lum").
- `railway.json` YO'Q (Config as Code 2026-12-01 dan eskirgan): Railpack o'zi `python main.py` ni topadi,
  Python — `.python-version` (3.11). Railway CLI 4.x loyihani ko'rmaydi — 5.x kerak.
- Bitta token bir vaqtda faqat bitta joyda: Railway'da ishlab tursa, lokal `python main.py` YOQILMAYDI
  (TelegramConflictError). Lokal sinov — Railway servisini to'xtatib yoki boshqa test token bilan.
- Git: bu repoda `credential.https://github.com.username=meloress` (kompyuterda 6 ta GitHub akkaunti bor).

## Bilish kerak (boshqa botlarda kuyib o'rganilgan)

- `pool_pre_ping=True` — olib tashlamang (Railway proksisi ulanishni jim uzadi, so'rov abadiy osiladi).
- aiohttp sub-app'da `request.app["bot"]` emas, `request.config_dict["bot"]`.
- `add_static` "/" ga index.html bermaydi — alohida `_index` route bor.
- Telegram WebView statikni keshlaydi — `no_cache` middleware bor; statik o'zgarsa `index.html` dagi `?v=` ni yangilang.
- `<img src>` initData sarlavhasini yubormaydi — media `fetch` + `createObjectURL` bilan (TZ §10.4).
- Railway auto-deploy ba'zan ishlamay qoladi — push'dan keyin deploy hash'ini tekshiring.

## Web panel -> bot (2026-12-07)

Trello bot repo'sidagi web panel (`web/src/routes/manage.js`) jarimani bekor qilishni shu botning
O'Z handleri orqali qiladi: `POST /api/internal/penalties/{id}/cancel` = Mini App'ning
`/api/penalties/{id}/cancel` handleri, "Web panel" nomli soxta admin bilan (event `data.by`).
Kalit: `X-Internal-Key` = HMAC-SHA256(DATABASE_URL, "melores-internal-api") — DATABASE_URL hamma
servisda bir xil, uni bilgan odam baribir bazaga yoza oladi, yangi Railway o'zgaruvchisi kerak emas.
`/api/internal/` ostiga faqat ruxsat etilgan yo'llar qo'shiladi (`tests/test_internal.py` ro'yxatni
qotiradi). Faqat summali (ball 0) jarima ham bekor qilinadi (oldin 409 edi).

**2026-12-09 — vazifa paneldan (foydalanuvchi: "botdan emas butun web paneldan bajarish kerak, mini applarda ham
turaversin").** Chatdagi yaratish va boshqaruv tugmalarining ichi `actions.py`ga ko'chirildi (chat handlerlarida faqat
chatning o'z javobi qoldi) — panel ham AYNAN shu funksiyalarni chaqiradi, shuning uchun ijrochiga xabar, ball
(`sync_penalties`), guruh va topic bir xil. `panel.py`: `GET /api/internal/options` (chatdagi "Kimga?" — `service.picker`),
`POST /api/internal/tasks` (bitta yoki `dep="all"`), `POST /api/internal/tasks/{id}/approve|back|cancel|deadline|reassign`;
sozlama va guruh — Mini App'ning o'sha handlerlari (`/api/internal/settings`, `/groups`). Vazifa panel loginiga
bog'langan xodim (`actor_id`) nomidan beriladi — u creator, tekshiruv xabari unga keladi; huquqni panel tekshiradi
(`panel=True` — `can_manage` so'ralmaydi). Fayl (10 MB gacha): avval vazifa beruvchining o'z chatiga yuboriladi, keyin
o'sha xabar ijrochiga nusxalanadi (chatdagidek); u botni ochmagan bo'lsa — rad. `client_max_size` 15 MB.

