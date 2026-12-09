# Melores Vazifa boti — to'liq texnik topshiriq (TZ)

Holat: 2026-11-28. Bu hujjat — yagona manba. Kod yozishdan oldin uni **boshidan oxirigacha** o'qing.
Biznes qoidasi hujjatda yo'q yoki §13 da "ochiq" deb turgan bo'lsa, **o'zingiz to'qimang,
foydalanuvchidan so'rang**. Har bir qaror foydalanuvchi bilan kelishilgan; sanasi qavsda.

---

## 0. Bu hujjat bilan qanday ishlanadi (Claude uchun)

1. Ish **bosqichma-bosqich** (§12) bajariladi: F0 → F1 → … → F8. Bosqichni tugatmay keyingisiga o'tmang.
2. Har bosqich boshida §13 dan shu bosqichga tegishli ochiq savollarni foydalanuvchiga **bitta xabarda** bering.
   Javob kelguncha o'sha qism kodini yozmang (standart qiymat bilan yozish — faqat foydalanuvchi "standart bo'laversin" desa).
3. Har bosqich oxirida: `python tests/test_logic.py` (hammasi o'tishi kerak) + yangi mantiq uchun yangi `assert`lar +
   sabotaj tekshiruvi (§14) + `python -c "import main"` + `node --check public/js/app.js`.
4. Bosqich tugagach §12 dagi jadvalda holatni yangilang va shu faylning tegishli joyiga "nima qilindi / qaror" yozing.
5. Kodni Checklist bot uslubida yozing (`C:\Users\Acer\Desktop\checklist bot` — namunani o'sha yerdan oling):
   tekis fayllar (`handlers.py`, `service.py`, `jobs.py`, `webapp.py`, `logic.py`, `db.py`), sof funksiyalar `logic.py` da,
   test — oddiy `assert` skriptlari, pytest YO'Q.
6. Foydalanuvchi bilan o'zbek tilida, oddiy so'zlar bilan gaplashing. Kod izohlari ham o'zbekcha.

---

## 1. Nima uchun (biznes maqsad)

Melores Mebel ishlab chiqarishida muammo: **chala ishlar yo'qolib ketadi** — kamchilik Telegram guruhida qoladi,
kim javobgar, qachongacha tuzatishi kerak, tuzatdimi — hech kim kuzatmaydi. Nazoratchi ball va muddatni qo'lda
hisoblaydi va e'lonni kechiktiradi.

Yechim: **Vazifa boti**. Rahbar muammoni (rasm/video/matn) botga yuboradi → bot uni aniq odamga vazifa qilib beradi →
muddat sanaladi → muddat o'tsa **Melores kodeksi bo'yicha soatbay jarima ball** avtomatik yoziladi → ball faqat ijrochi
**tuzatilganini rasm bilan isbotlab**, vazifa bergan odam **qabul qilganda** to'xtaydi.

Manbalar (Trello bot reposida, `C:\Users\Acer\Desktop\PROJEKTS\Trello bot`):
- `new/Melores_nazorat_tizimi_yagona_hujjat.docx` — rahbarning umumiy TZ'si (4-modul: "Vazifa, chala ishlar va jarima").
- `new/transkript/*.txt` — rahbarning ovozli xabarlari (sifati past; 4-audio 03:50–10:10 — vazifa haqida).
- `docs/plans/2026-11-28-nazorat-tizimi-tahlil.md` — tahlil va foydalanuvchi qarorlari (§0).

Muvaffaqiyat mezoni: rahbar har bir ochiq vazifani, kim kechikayotganini va kimda qancha ball borligini bitta joyda
ko'radi; vazifa "unutilib" qolmaydi; ball qo'lda hisoblanmaydi.

---

## 2. Kelishilgan qarorlar (o'zgartirmang)

| # | Qaror | Sana |
|---|---|---|
| Q1 | Vazifa boti — **alohida bot, alohida repo**, baza Trello bot bilan **umumiy** | 2026-11-28 |
| Q2 | Xodimlar — Trello botning `employees` jadvali. **O'z xodim jadvali YO'Q** (Checklist botdan farqli) | 2026-11-28 |
| Q3 | Ball — umumiy `kpi_logs` ga (`reason` "Vazifa:" bilan boshlanadi). Trello Mini App'dagi Ball, oylik reyting va kunlik hisobotda avtomatik ko'rinadi | 2026-11-28 |
| Q4 | **Pul jarimasi hozircha YO'Q** — faqat ball. Pul keyin qo'shiladi (§16) | 2026-11-28 |
| Q5 | Vazifani **faqat admin va rahbar** (`role` = `admin`, `supervisor`) ochadi. Keyin kerak bo'lsa boshqalar qo'shiladi | 2026-11-28 |
| Q6 | Ijrochi — **aniq odam YOKI bo'lim brigadiri** (ikkalasi ham mumkin; brigadir o'z ishchisiga taqsimlaydi) | 2026-11-28 |
| Q7 | Interfeys: **chat + Mini App**. Ochish/qabul/rad/yopish — chatda; ro'yxat va statistika — Mini App'da | 2026-11-28 |
| Q8 | Yopish: ijrochi **foto/video** yuboradi → ball shu paytda to'xtaydi → **vazifa bergan odam tasdiqlaydi** yoki qaytaradi | 2026-11-28 |
| Q9 | Rad etish: **1 soat ichida, sabab bilan** → vazifa **bergan odamga qaytadi** | 2026-11-28 |
| Q10 | Har bo'limning Telegram guruhi **bor**, bot qo'shiladi; kuniga 2 marta statistika (vaqtini foydalanuvchi keyin aytadi) | 2026-11-28 |
| Q11 | Muddat va bonus qoidasini foydalanuvchi **keyin aytadi**; hozircha muddat kiritish **qulay** bo'lsin, qoidasi sozlamada | 2026-11-28 |
| Q12 | Trello bot Mini App'idagi eski **"Yangi vazifa" yashiriladi** (varian A) — hamma vazifa yangi botdan; eski ochiqlari o'z holicha yopiladi | 2026-11-28 |
| Q13 | Xodimlar **o'z telefonidan** ishlaydi (telefon xarid qilinmaydi), hammasi bot ko'rinishida | 2026-11-28 |

Ball formulasi (rahbar hujjati §4 = Trello botdagi bilan bir xil, tekshirilgan 2026-11-28): sutkalik me'yor 24 ga
bo'linadi, boshlangan har soat hisoblanadi: 0–48 soat −1/24, 48–96 soat −3/24, 96+ soat −5/24 (har soatga).
10 soat → −0,42; 60 → −3,5; 100 → −8,83. Qiymatlar `penalty_rules` jadvalidan o'qiladi (kodga yozilmaydi).

---

## 3. Doira

**Qilinadi:** vazifa yaratish (forward/rasm/video/matn), yetkazish, qabul/rad etish, brigadir taqsimlashi,
muddat va eslatmalar, soatbay ball, tasdiq foto → tekshiruv → qabul/qaytarish, bekor qilish, muddatni o'zgartirish,
boshqaga berish, bo'lim guruhlariga xabar, kuniga 2 marta statistika, Mini App (ro'yxat, karta, bosh sahifa, statistika,
sozlamalar), admin uchun jarimani bekor qilish.

**Hozir qilinmaydi (keyin, §16):** pul jarimasi, oldin bitirgani uchun bonus, muhimlik darajasi, montajchi/upakovkachi
o'zi muammo yuborishi (da'vo), kodeksning "chala zakaz 3 soat" va "ustanovka 3 soat" qoidalari, umumiy web panel,
QR/upakovka/furnitura modullari.

**Hech qachon (anti-maqsad):**
- Trello botni buzish. Bu bot Trello jadvallariga faqat §4.2 da ruxsat berilgan 3 joyga yozadi.
- Trello botning muzlatilgan "Fasad seh" (`module="mebel"`) kodiga tegish.
- Xabar bo'roni: bir hodisaga bir odamga bitta xabar; takroriy eslatmalar faqat sozlamadagi oraliqda.
- Ikki marta ball yozish (deploy paytida ikki jarayon) — §8.7.
- Xodimga u ko'rmagan narsa uchun jim jarima: har ball xabari sababini aytadi (silent_penalty bo'limidan tashqari, §7.6).

---

## 4. Arxitektura

### 4.1 Repo va fayllar

Papka: `C:\Users\Acer\Desktop\vazifa bot` (git repo F0 da ochiladi; GitHub: `meloress/Melores-vazifa` — taklif, F0 da tasdiqlang).
Bitta jarayon: aiogram polling + aiohttp Mini App serveri + APScheduler (Checklist bot bilan bir xil tuzilma).

| Fayl | Holat | Vazifasi |
|---|---|---|
| `config.py` | TAYYOR | env: BOT_TOKEN, DATABASE_URL, MINIAPP_BASE_URL, PORT |
| `db.py` | TAYYOR (sxema) | Trello jadvallari xaritasi + `vazifa_*` jadvallari + `init_db` |
| `logic.py` | TAYYOR, TESTLANGAN | holatlar, ball formulasi, kechikish oraliqlari, muddat kiritish, format |
| `tests/test_logic.py` | TAYYOR | `python tests/test_logic.py` → `OK` |
| `service.py` | QISMAN | xodim/a'zo/sozlama/qoidalar tayyor; qolgani §6–§8 bo'yicha |
| `handlers.py` | QISMAN | /start + telefon tayyor; qolgani §6 |
| `jobs.py` | QISMAN | `send`, menyu, jadval tayyor; `tick`, `send_stats` ichi — §8 |
| `webapp.py` | QISMAN | initData, auth, /api/me tayyor; endpointlar — §10 |
| `main.py` | TAYYOR | ishga tushirish, boshqa bot tokenidan himoya |
| `public/` | QISMAN | dizayn (css/splash/logo) Checklist'dan; `app.js` yordamchilari tayyor, ekranlar — §10 |

### 4.2 Baza: Trello jadvallari (sxemasini Trello bot boshqaradi)

`db.py` da faqat kerakli ustunlar xaritalangan. **Yozish faqat shu 3 joyga ruxsat:**
1. `kpi_logs` — ball qatori yaratish/yangilash/o'chirish (§7.3, §7.7). `updated_at` ni qo'lda `func.now()` qiling.
2. `employees.next_payment_date` — oylik kunini qayta hisoblash (§7.5).
3. `employees.telegram_id` — **faqat NULL bo'lsa**, xodim o'z telefonini Telegram kontakt tugmasi bilan ulasha (§6.1).
   Bu ustun UNIQUE — `IntegrityError` ushlanadi (tayyor).

Hech qachon: ustun qo'shmang, jadval yaratmang, xodim qo'shmang/o'chirmang (xodim Trello bot Mini App'ida qo'shiladi).

Muhim faktlar (Trello reposidan, 2026-11-28):
- `employees.role`: `admin`, `supervisor` (ekranda "Rahbar"), `observer` ("Kuzatuvchi"), `brigadier`, `worker`, `seller`.
- Brigadir → brigada: `brigades.brigadier_id`; ishchi → brigada: `employees.brigade_id`. Bir brigadir bir nechta
  brigadani boshqarishi mumkin (Kraska+Shkurka holati) — har doim **ro'yxat** bilan ishlang.
- `departments.module`: `"mebel"` ekranda **"Fasad seh"** (muzlatilgan), `"fasad_sex"` ekranda **"Nazorat Trello"**.
  Nomlar mos EMAS — foydalanuvchiga hech qachon xom qiymatni yozmang. `is_hidden=true` bo'limlarni ko'rsatmang.
- `departments.silent_penalty=true` (raspil): ball yoziladi, lekin xodimning o'ziga aytilmaydi (§7.6).
- `penalty_rules`: `[min, max)` soat → **sutkalik** ball; `max=NULL` — ochiq yuqori qator; bo'limga xos qator globaldan ustun.
- `app_settings.default_penalty_multiplier` (ko'paytiruvchi), `balls_per_day_shift` (oylik kuni surilishi).

### 4.3 Baza: o'z jadvallari (`vazifa_*`, `db.py` da to'liq)

| Jadval | Nima |
|---|---|
| `vazifa_tasks` | vazifa: kim berdi, bo'lim (NULL — ofis), nom, matn, muddat, holat, asl xabar id'lari, eslatma belgilari |
| `vazifa_assignees` | ijrochilar (almashtirilsa eski qator `removed_at` bilan qoladi), `assigned_by` (rad etilsa shunga qaytadi), yetkazildi/qabul/rad vaqtlari, chatdagi karta xabari |
| `vazifa_events` | audit: kim, qachon, nima (+ keyingi holat). Ball oraliqlari shundan hisoblanadi |
| `vazifa_media` | vazifa / tasdiq / qaytarish fayllari (`file_id` faqat shu bot uchun amal qiladi) |
| `vazifa_penalties` | (vazifa, ijrochi, UTC oy) → `kpi_logs.id`, ball, soat; bekor qilingani |
| `vazifa_groups` | Telegram guruhi → bo'lim (NULL — umumiy rahbariyat guruhi) |
| `vazifa_members` | botni /start bilan ochgan xodimlar, bloklagani |
| `vazifa_settings` | sozlamalar (§9), bitta qator id=1 |

Jadvallar `init_db()` da `create_all` bilan yaratiladi. Keyin ustun qo'shilsa — `_ADDED_COLUMNS` ga idempotent
`ALTER TABLE ... ADD COLUMN IF NOT EXISTS` (Checklist botdagi kabi). **F1 dan oldin §11.1 bajarilgan bo'lishi shart.**

---

## 5. Holatlar

| Holat | Ma'nosi | Kechikish sanaladimi |
|---|---|---|
| `sent` | ijrochiga yuborildi, rad etish oynasi ochiq | ha |
| `accepted` | qabul qilindi (yoki oyna o'tdi — avtomatik) | ha |
| `refused` | hamma ijrochi rad etdi — topshirgan odam qaror qiladi | **yo'q** |
| `review` | tasdiq foto yuborildi — vazifa bergan odam tekshiryapti | **yo'q** |
| `done` | qabul qilindi, yopildi | — |
| `cancelled` | bekor qilindi | — |

"Muddati o'tgan" — holat EMAS, hisoblanadi: `logic.is_overdue` (`sent`/`accepted` va `now > deadline`).

Ruxsat etilgan o'tishlar — `logic.TRANSITIONS` (testlangan). Har o'tish:
`SELECT ... FOR UPDATE` bilan vazifani qulflab → `logic.can_transition` → holatni yozish → `vazifa_events` qatori →
commit. Ruxsat etilmagan o'tish (masalan, ikki marta bosilgan tugma) — jim e'tiborsiz qoldiriladi va callback'ga
"Bu vazifa allaqachon …" deb javob beriladi. Hech qachon 500/xato xabari emas.

Kim nima qila oladi:
| Amal | Kim |
|---|---|
| Yaratish | `admin`, `supervisor`, hamma `seller`, Ustanovka bo'limi brigadiri (2026-11-30, `service.is_creator`) |
| "📢 Barchaga", guruhni `/ulash` | `admin`, `supervisor` (`logic.MANAGER_ROLES`) |
| Qabul / rad etish / "Bajarildi" | faol ijrochi (o'zi) |
| Ishchiga taqsimlash | ijrochi bo'lgan brigadir (faqat o'z brigada(lar)i ishchilariga) |
| Tekshiruvda qabul / qaytarish | vazifani **yaratgan** odam yoki istalgan `admin` |
| Bekor qilish, muddatni o'zgartirish, boshqaga berish | vazifani yaratgan odam yoki istalgan `admin` |
| Rad etilganda qaror (boshqaga berish / bekor) | rad etilgan qatorning `assigned_by` i (yaratgan yoki brigadir) yoki `admin` |
| Jarimani bekor qilish | faqat `admin` (Mini App) |

---

## 6. Chat oqimlari

Umumiy qoidalar:
- Barcha matnlar o'zbekcha, HTML (`parse_mode="HTML"`), foydalanuvchi matni har doim `html.escape`.
- Vaqtlar Toshkent (UTC+5) da ko'rsatiladi: `logic.fmt_dt`, qolgan vaqt `logic.fmt_left`.
- Callback data ≤ 64 bayt, prefikslar `handlers.py` boshidagi ro'yxatda.
- Har callback'da: kim bosgan — huquqi bormi (§5 jadvali) — yo'q bo'lsa `callback.answer("Ruxsat yo'q", show_alert=True)`.
- Amal bajarilgach eski kartadagi tugmalar olib tashlanadi yoki yangilanadi (`edit_reply_markup`), toki qayta bosilmasin.

### 6.1 Ro'yxatdan o'tish (TAYYOR — `handlers.start`, `handlers.on_contact`)

- /start: `employees.telegram_id` bo'yicha topiladi (Trello botda ro'yxatdan o'tganlar darhol taniladi).
  Topilsa → `vazifa_members` ga yoziladi, "Vazifalar" menyu tugmasi o'rnatiladi.
- Topilmasa → "📱 Raqamni ulashish" tugmasi. Faqat **o'z** kontakti qabul qilinadi (`contact.user_id == from_user.id`).
  Telefon oxirgi 9 raqami bo'yicha qidiriladi. `telegram_id` faqat NULL bo'lsa yoziladi.
- **TODO (F2):** /start bosilganda, xodimga hali yetkazilmagan (`delivered_at IS NULL`, `removed_at IS NULL`) ochiq
  vazifalari bo'lsa — darhol yetkaziladi (§6.4) va yaratgan odamga "✅ {Ism} botni ochdi, #12 yetib bordi" yoziladi.
- Deep link: `t.me/<bot>?start=v<task_id>` — oddiy /start kabi ishlaydi (parametr faqat qulaylik uchun).

### 6.2 Vazifa yaratish (admin, rahbar, sotuvchi, Ustanovka brigadiri — shaxsiy chatda)

**Boshlanishi.** Creator holatsiz (FSM bo'sh) istalgan xabar yuboradi: matn, rasm, video, hujjat, ovoz, video-doira,
forward, albom. Albom (`media_group_id`) — `logic.ALBUM_WAIT_SEC` (1,5 s) ichida kelgan qismlar bitta vazifaga
yig'iladi (bitta "Ha/Yo'q" savoli). Buyruq (`/…`) vazifa emas.

```
Bundan vazifa yaratamizmi?          [✅ Ha] [✖️ Yo'q]
```

**1-qadam — nom.** Xabar(lar)da matn yoki caption bo'lsa: nom = `logic.title_from(matn)`, to'liq matn = `description`.
Matn bo'lmasa (faqat rasm/video): "Vazifani qisqa yozing — nima qilish kerak?" — 3–200 belgi, aks holda qayta so'raladi.

**"📢 Barchaga"** (foydalanuvchi, 2026-11-30; faqat admin/rahbar, ro'yxat boshida): ijrochi qadami yo'q (muddat →
jarima → tasdiq "Ijrochi: 📢 Barchaga — 25 kishi"). "Yuborish" → har faol xodimga (o'zidan tashqari) ALOHIDA oddiy
vazifa (`service.everyone`; bo'lim — xodimniki; qabul/rad, isbot, jarima — har biriga alohida). Creator'ga bitta
yig'ma xabar ("✅ 📢 Barchaga yuborildi: 25 ta vazifa (#30–#54) …" + yetib bormaganlar ro'yxati), umumiy guruhga
bitta e'lon; har vazifa uchun alohida boshqaruv kartasi/guruh xabari YO'Q (shovqin).

**2-qadam — bo'lim** (foydalanuvchi ro'yxati, 2026-11-30 — `service.PICKER`, shu tartibda, 2 ustun):
```
Qaysi bo'lim?
[Snabjenes] [Dastavka]
[Fasad Seh] [Stalyarka]
[Raspil] [Ustanovka]
[Kroychi] [Kontrolniy zamer]
[Kraska] [Sotuvchi]
[Dizayner] [Bo'limsiz]
[⬅️ Orqaga] [✖️ Bekor]
```
Kim chiqadi (`service.picker`; bo'lim Trello'dagi nomi bo'yicha, yashirinlari emas):
| Tugma | Odamlar | Vazifa bo'limi |
|---|---|---|
| Snabjenes, Dastavka, Raspil (= "Raspil Muborak"), Ustanovka, Kroychi, Kontrolniy zamer, Kraska, Dizayner | shu bo'lim brigadir(lar)i + faol xodimlari | shu bo'lim |
| Fasad Seh | faqat umumiy boshliq Yusupkhojayev Jamshid (`FASAD_BOSS_IDS`) + `module="mebel"` bo'limlari brigadirlari (Elyor, Ilhom) | "Fasad seh" |
| Stalyarka | faqat "Shpon" bo'limi brigadiri (Abrayev Ilhom) | "Shpon" |
| Sotuvchi | `role="seller"` | xodimniki (NULL) |
| Bo'limsiz | yuqoridagi tugmalarda chiqmagan har bir faol xodim | xodimniki |

Trello'da bo'lim hali yo'q bo'lsa (Snabjenes, Dizayner) tugma baribir turadi — "Bu bo'limda faol xodim yo'q";
admin shu NOMDA bo'lim qo'shsa, xodimlari o'zi chiqadi. Ro'yxatda yo'q bo'limlar (Korpus, Laminoks, Sklat, Shkurka,
Shpon ishchilari …) — "Bo'limsiz" da.

**3-qadam — ijrochi.**
```
Kimga? (Kroychi)
[👷 Brigadir: Abdulloh]          ← brigadir(lar) — har biri alohida qator
[Ali Valiyev] [Sardor ⚠️]        ← qolganlar; ⚠️ — botni hali ochmagan
[◀️] [1/3] [▶️]                  ← 8 tadan sahifa
[⬅️ Bo'limga qaytish] [✖️ Bekor]
```
Bitta odam tanlanadi (brigadir tanlasa `kind="brigadier"`, aks holda `kind="direct"`).

**4-qadam — muddat** (§6.3).

**4a/4b-qadam — jarima** (SUTKALIK, soatga bo'lib — §7.0): "Muddat o'tsa — jarima bali?"
`[0] [-0,5] [-1] [-1,5]` `[-2] [-2,5] [-3]`, keyin "Muddat o'tsa — jarima summasi?" `[0] [50 000 so'm]`
`[75 000 so'm] [100 000 so'm]` `[200 000 so'm]` (`logic.PENALTY_BALLS`, `logic.PENALTY_SUMS`); har birida
`[⬅️ Orqaga] [✖️ Bekor]`. Tasdiqda: "Jarima (kechiksa): sutkasiga -1 ball · 50 000 so'm (soatiga -0,0417 ball ·
2 083 so'm)" (yoki "yo'q").

**5-qadam — tasdiq.**
```
📋 Yangi vazifa
Nomi: Eshik qiyshiq — tuzatish
Bo'lim: Kroychi
Ijrochi: Ali Valiyev
Muddat: 29.11 18:00 (5 soat qoldi)
⚠️ Ali botni hali ochmagan — vazifa u ochganda yetib boradi, muddat esa hozirdan sanaladi.   ← faqat shunday bo'lsa
[✅ Yuborish] [✖️ Bekor]
```
"Yuborish" → bitta tranzaksiyada: `vazifa_tasks` (status `sent`), `vazifa_assignees`, `vazifa_media` (purpose `task`),
`vazifa_events` (`created`, status `sent`). Keyin yetkazish (§6.4). Creator'ga:
```
✅ Vazifa #12 yuborildi — Ali Valiyev. Muddat: 29.11 18:00.
[⏱ Muddat] [🔁 Boshqaga] [✖️ Bekor qilish]
```
Bu "boshqaruv kartasi" — creator keyingi amallarni shu yerdan qiladi (holatga qarab tugmalar o'zgaradi).

Har qadamda "⬅️ Orqaga" (foydalanuvchi talabi, 2026-11-30 — xato tanlov tuzatilsin; tanlanganlar saqlanadi):
nom / bo'lim → "Bundan vazifa yaratamizmi?"; ijrochi → bo'lim ("⬅️ Bo'limga qaytish"); muddat → ijrochi;
"O'zim yozaman" va tasdiq → muddat tugmalari. "Boshqaga berish" va "Muddat" oqimlarining birinchi qadamida
orqaga yo'q (faqat "Bekor").
Istalgan qadamda "✖️ Bekor" → FSM tozalanadi, "Bekor qilindi". Bot qayta ishga tushsa yarim qolgan qadamlar
yo'qoladi (MemoryStorage) — bu qabul qilingan cheklov.

### 6.3 Muddat kiritish (qoida keyin aniqlanadi — Q11; hozir qulaylik)

```
Muddat?
[2 soat] [4 soat]
[Bugun 18:00] [Ertaga 12:00]
[Ertaga 18:00]
[✍️ O'zim yozaman]
```
Tugmalar `vazifa_settings.deadline_presets` dan (`logic.preset_label` / `logic.preset_deadline`); bugungi vaqti o'tib
ketgan tugma ko'rsatilmaydi. "O'zim yozaman" → "Muddatni yozing: 18:00 yoki 29.11 18:00 yoki 29.11.2026 18:00" →
`logic.parse_deadline`; xato bo'lsa: `format` → "Tushunmadim. Masalan: 18:00 yoki 29.11 18:00"; `past` → "Bu vaqt o'tib
ketgan." va qayta so'raladi. Saqlash — UTC.

### 6.4 Ijrochiga yetkazish

Ketma-ketlik (har ijrochiga):
1. Asl xabar(lar): `bot.copy_messages(chat_id=ijrochi, from_chat_id=task.source_chat_id, message_ids=[…])` —
   rasm/video/ovoz aynan qanday yuborilgan bo'lsa shunday boradi. Vazifa faqat matndan iborat bo'lsa bu qadam
   **o'tkazib yuboriladi** (matn kartada bor). Nusxa olinmasa (creator asl xabarni o'chirgan, himoyalangan forward) —
   `vazifa_media` dagi `file_id` lar bilan `send_photo/send_video/send_document/...`; u ham bo'lmasa kartaga
   "(ilova yuborilmadi — Mini App'da ko'ring)" qo'shiladi, vazifa baribir yetkaziladi.
2. Karta:
```
🆕 Vazifa #12 · Kroychi
Berdi: Habibulla Yusupxodjayev
Muddat: 29.11 18:00 (5 soat qoldi)

Eshik qiyshiq — tuzatish
{description, agar nomdan uzun bo'lsa}

Rad etish mumkin: 15:15 gacha (3 soat 10 daqiqa).
[✅ Qabul qildim] [❌ Rad etaman]
[👥 Ishchiga berish]                ← faqat kind="brigadier"
```
3. Muvaffaqiyatli bo'lsa: `delivered_at = now`, `card_message_id`, event `delivered`.
   `send` False qaytarsa (bloklagan / ochmagan): `delivered_at` NULL qoladi, `service.mark_blocked`, creator'ga:
   "⚠️ {Ism} botni ochmagan yoki bloklagan — #12 yetib bormadi. Unga havola yuboring: t.me/<bot>?start=v12" (§8.6).
4. Bo'lim guruhi bo'lsa (§8.4): "🆕 #12 {nom} → {Ism} · muddat 29.11 18:00".

### 6.5 Qabul va rad etish

- **Qabul** (`vz:acc:<task>`): `accepted_at=now`; vazifa `sent` bo'lsa → `accepted`; karta tugmalari:
  `[📷 Bajarildi]` (+ brigadirga `[👥 Ishchiga berish]`). Creator'ga xabar YO'Q (shovqin) — Mini App'da ko'rinadi.
- **Qabul jarayoni va avtomatik qabul** (foydalanuvchi, 2026-11-30; `logic.accept_stage`, `jobs._phase_nudge`):
  qabul ham, rad ham bosilmasa — `refuse_window_min` (standart 180) ichida har soatda YANGI xabar
  "🔔 #12 — vazifani hali qabul qilmadingiz … Avtomatik qabul: 15:10" `[Qabul] [Rad]` bilan (eski xabar tugmalari
  olinadi, `card_message_id` yangisiga o'tadi); oyna tugaganda "⚠️ #12 — 10 daqiqadan keyin avtomatik qabul
  qilinadi … Rad etmoqchi bo'lsangiz — hozir bosing."; yana 10 daqiqada (`ACCEPT_GRACE_MIN`) `tick` `accepted_at`
  qo'yadi, event `auto_accepted`, karta tugmalari `[📷 Bajarildi]` ga, xodimga "✅ #12 avtomatik qabul qilindi.".
  180 daqiqada: 0:00 vazifa, 1:00 va 2:00 eslatma, 3:00 ogohlantirish, 3:10 qabul. Yuborilgan bosqich —
  `vazifa_assignees.nudges` (ikki marta yuborilmaydi; kechikkan tick faqat oxirgi bosqichni yuboradi).
  Rad etish avtomatik qabulgacha (oyna + 10 daqiqa) mumkin. `refuse_window_min = 0` — rad yo'q, darhol qabul.
- **Rad etish** (`vz:ref:<task>`): faqat `logic.can_refuse(...)` True bo'lsa (aks holda: "Rad etish vaqti o'tgan (3 soat 10 daqiqa).",
  show_alert). → "Sababini yozing:" (FSM `Reason.refuse`, 3–500 belgi) → ijrochi qatori: `refused_at`, `refuse_reason`,
  `removed_at=now`; event `refused`. Vazifada boshqa faol ijrochi qolmasa → holat `refused`.
  `assigned_by` ga xabar:
```
❌ Ali Valiyev vazifa #12 ni rad etdi.
Sabab: Bu bizning bo'lim ishi emas
[🔁 Boshqaga berish] [✖️ Bekor qilish]          ← assigned_by = creator/admin
[🔁 Boshqaga berish] [🙋 O'zim bajaraman]        ← assigned_by = brigadir (§6.6)
```
  "Boshqaga berish" → §6.2 ning 2–3-qadamlari (brigadir uchun — faqat o'z ishchilari), yangi ijrochi qatori,
  holat → `sent`, event `reassigned`, muddat **o'zgarmaydi** (kerak bo'lsa creator "⏱ Muddat" bilan uzaytiradi).
  Rad etilgan vaqt ball hisobiga kirmaydi (`refused` — to'xtagan holat).

### 6.6 Brigadir ishchiga taqsimlaydi

`[👥 Ishchiga berish]` (faqat faol ijrochi bo'lgan brigadir):
```
Kimga berasiz? (bir nechtasini tanlash mumkin)
[☐ Ali] [☑️ Vali]
[☐ Sardor]
[✅ Tayyor] [✖️ Bekor]
```
Ro'yxat: `role="worker"`, faol, `brigade_id` brigadirning brigadalaridan biri (`service.led_brigade_ids`).
"Tayyor" → brigadir qatori `removed_at=now`, har ishchiga `kind="delegated"`, `assigned_by=brigadir` qatori, event
`delegated`, ishchilarga §6.4 bo'yicha yetkaziladi (ularning ham 1 soatlik rad etish oynasi bor; rad etsa — brigadirga
qaytadi). Brigadirga: "✅ #12 Vali va Sardorga berildi." Taqsimlanmaguncha javobgar — brigadirning o'zi.
"🙋 O'zim bajaraman" — brigadirni qayta faol ijrochi qiladi (`kind="brigadier"`, yangi qator).

### 6.7 Bajarildi → tekshiruv → qabul/qaytarish; boshqa amallar

**Bajarildi** (`vz:done:<task>`, faol ijrochi, holat `sent`/`accepted`):
"Tuzatilgan ishning rasmini yoki videosini yuboring. Bekor qilish: /bekor" (FSM `Proof.waiting`). Faqat foto/video
(albom ham) qabul qilinadi; matn → "Rasm yoki video kerak." Kelgach: `vazifa_media` (purpose `proof`), holat → `review`,
event `review` (**ball shu paytda to'xtaydi**), `last_review_reminder_at=NULL`, `service.sync_penalties` darhol
chaqiriladi (yakuniy hisob).
Ijrochiga: "✅ Yuborildi. {Creator} tekshiradi." Creator'ga (asl fotolar `copy_message` + karta):
```
📷 #12 bajarildi deb yuborildi — Ali Valiyev
Muddat: 29.11 18:00 · 2 soat kechikdi · −0,08 ball
[✅ Qabul] [↩️ Qaytarish]
```
- **Qabul** (`vz:ap`) → `done`, `closed_at`, event `done`. Ijrochiga: "✅ #12 qabul qilindi." (+ jami ball, agar bo'lsa
  va bo'lim silent emas). Guruhga: "✅ #12 yopildi — Ali (2 soat kech)".
- **Qaytarish** (`vz:back`) → sabab (`Reason.send_back`, 3–500 belgi, ixtiyoriy rasm ham mumkin — purpose `return`) →
  holat `accepted`, event `returned` (**ball shu paytdan davom etadi**). Ijrochiga: "↩️ #12 qaytarildi. Sabab: … Muddat: …"
  va karta `[📷 Bajarildi]` bilan qayta yuboriladi.

**Boshqaruv kartasidagi amallar** (creator yoki admin; holat ochiq bo'lsa):
- `⏱ Muddat` → §6.3 → yangi muddat, `warned_at` va `last_overdue_notice_at` = NULL, event `deadline_changed`
  (`data`: eski/yangi), `sync_penalties` (§13 S8), ijrochilarga: "⏱ #12 muddati o'zgardi: 30.11 12:00".
- `🔁 Boshqaga` → §6.2 2–3-qadam → hozirgi faol ijrochilar `removed_at=now` ("#12 boshqa xodimga berildi" xabari),
  yangi qator, holat `sent`, event `reassigned`.
- `✖️ Bekor qilish` → sabab (`Reason.cancel`, majburiy) → `cancelled`, `closed_at`, event `cancelled`;
  ijrochilarga: "✖️ #12 bekor qilindi. Sabab: …". Yozilgan ball — §13 S9.

### 6.8 Buyruqlar

- `/vazifalar` — ochiq vazifalarim (ijrochi sifatida), creator bo'lsa "Men bergan ochiq vazifalar" ham:
  har qator `#12 Nomi — 3 soat qoldi` / `🔴 2 soat kechikdi` / `📷 tekshiruvda`; oxirida Mini App tugmasi.
- `/ball` — joriy oy vazifa jarimalari (`kpi_logs`, `reason LIKE 'Vazifa:%'`, `month_bounds`): jami va oxirgi 10 ta.
  `silent_penalty` bo'lim xodimiga: "Bu bo'limda ball ko'rsatilmaydi."
- `/bekor` — joriy FSM qadamini bekor qiladi.
- `/ulash` — §8.4 (faqat guruhda).

---

## 7. Ball

### 7.0 Tanlangan jarima — SUTKALIK, soatga bo'lib (foydalanuvchi: 2026-11-30, qayta 2026-12-02)
- Vazifa berishda tanlanadi: ball (0; 0,5; 1; 1,5; 2; 2,5; 3) va summa (0; 50 000; 75 000; 100 000; 200 000 so'm) —
  `vazifa_tasks.penalty_ball`, `penalty_sum`. Ikkalasi ham **bir sutkalik** jarima.
- Ijrochi kechiksa (kechikish §7.2 bo'yicha: `refused`/`review` vaqti kirmaydi) — har **boshlangan** soatga 1/24
  ulush (`logic.fixed_penalty`): ball = sutkalik × soat / 24 (2 xona), summa = sutkalik × soat / 24 (butun so'm,
  yarmi yuqoriga). Masalan sutkasiga −1,5 ball · 100 000 so'm: 4 soat → −0,25 · 16 667; 24 soat → −1,5 · 100 000;
  36 soat → −2,25 · 150 000. Soat sayin o'sib boradi (tick), `kpi_logs` / `vazifa_penalties.amount` yangilanadi.
- Matnlarda: "sutkasiga -1,5 ball · 100 000 so'm (soatiga -0,0625 ball · 4 167 so'm)" (`logic.penalty_label`) —
  tasdiqda "Jarima (kechiksa): …", kartada "Kechiksa jarima: …", "muddati o'tdi"da "Har boshlangan soat uchun jarima
  yoziladi — …"; takrorda "Hozircha jarima: …"; tekshiruv/yopildi/bekorda yozilgan jami.
- Muddat uzaytirilsa — kechikish qayta hisoblanadi (S8). Bekor qilinganda yozilgani qoladi (S9). Admin bekor qilsa —
  ball ham, summa ham (§7.7). `silent_penalty` bo'limda xodimga aytilmaydi (yoziladi).
- Summa faqat vazifa botida: xabarlar, `/ball` ("💰 Jarima summasi"), guruh statistikasi, Mini App. Oylikdan
  ushlash — buxgalteriya shu ro'yxat bo'yicha.
- `penalty_ball IS NULL` — 2026-11-30 gacha yaratilgan vazifa: §7.1 soatlik formula (o'zgarmagan).

### 7.1 Formula (TAYYOR — `logic.py`, testlangan) — faqat eski vazifalar (`penalty_ball IS NULL`)
`ball = round_ball(hourly_penalty(qoidalar, late_hours(soniya)) × default_penalty_multiplier)`;
qoidalar = `service.penalty_rules(session, task.department_id)` (bo'limga xos + global).
`late_hours` — boshlangan har soat (`ceil`). Natija manfiy yoki 0.

### 7.2 Qaysi vaqt sanaladi (TAYYOR — `logic.running_spans`, `logic.late_seconds`)
- Vazifa holat tarixi (`vazifa_events` dagi `status` NOT NULL qatorlar, vaqt bo'yicha) → ishlayotgan oraliqlar
  (`sent`/`accepted`). `refused` va `review` vaqti **sanalmaydi**.
- Har ijrochi uchun: o'sha oraliqlarning **muddatdan keyingi** va **u biriktirilgan** (`assigned_at`…`removed_at`)
  qismi. Almashgan ijrochi faqat o'z vaqti uchun javob beradi.
- Bir nechta faol ijrochi (brigadir bir nechta ishchiga bergan) — har biriga **to'liq** ball (§13 S4; Trello bilan bir xil).
- Ball faqat `role in (worker, brigadier, …)` bilan cheklanmaydi — vazifa kimga berilsa o'sha oladi (§13 S7).

### 7.3 `kpi_logs` ga yozish — `service.sync_penalties(session, task)`
Har ijrochi (shu vazifada biror marta qatnashgan) uchun:
1. `jami = penalty_score(...)` (yuqoridagi formula, `now` = hozir yoki to'xtagan payt).
2. `yozilgan = SUM(vazifa_penalties.score)` shu (vazifa, ijrochi), bekor qilinmaganlari.
3. `delta = round_ball(jami − yozilgan)`; `delta == 0` → hech narsa.
4. Joriy oy (`logic.kpi_month(now_utc)`) qatori: yo'q bo'lsa — `kpi_logs` yangi qator (`score=delta`) + `vazifa_penalties`;
   bor bo'lsa — ikkalasining `score += delta`, `kpi_logs.reason = logic.kpi_reason(id, nom, soat)`, `updated_at = now()`.
5. Delta musbat bo'lsa (muddat uzaytirildi, §13 S8): faqat joriy oy qatori jarimasi kamayadi va qator 0 dan
   oshmaydi (musbat ball hech qachon yozilmaydi); o'tgan oylar o'zgarmaydi — `logger.warning`. Qator 0 ga tushsa —
   `kpi_logs` qatori o'chiriladi (`kpi_log_id=NULL`), `vazifa_penalties` qatori `score=0` bilan qoladi.
6. Har o'zgargan xodim uchun §7.5.
Shu tarzda ball real vaqtda o'sadi (Trello Mini App, reyting, kunlik hisobot darhol ko'radi), oy almashsa
yangi qator ochiladi — har oy o'z ballini oladi.

`RuleNotConfigured` (penalty_rules ochiq yuqori qatorsiz) — yiqilmaydi: `logger.error` + adminlarga bir marta xabar
"⚠️ penalty_rules'da N soat uchun qator yo'q — Trello bot Sozlamalar → Jarima qoidalari". Ball yozilmaydi.

### 7.4 Qachon chaqiriladi
`tick` da (har 5 daqiqa) — kechikayotgan barcha ochiq vazifalar uchun; holat o'zgarganda (review, returned, refused,
reassigned, deadline_changed, cancelled) — darhol.

### 7.5 Oylik kuni
Ball o'zgargan har xodim uchun: joriy oy (`month_bounds`) bo'yicha `kpi_logs` dagi **barcha** manfiy ballar yig'indisi →
`logic.payment_date(...)` → `employees.next_payment_date`. Checklist botning `service.recompute_payment_date` aynan
namunasi (nusxalang).

### 7.6 Xabar berish
- Muddat o'tganda ijrochiga (birinchi marta): "🔴 #12 muddati o'tdi. Har boshlangan soat uchun jarima ball yoziladi."
- Takroriy eslatmalarda (§8.2) joriy ball: "Hozircha: −0,25 ball".
- Yopilganda (done/cancelled) jami.
- `departments.silent_penalty = true` bo'lsa — ijrochiga **ball raqami hech qayerda aytilmaydi** (chat, /ball, Mini App,
  guruh statistikasi); muddat ogohlantirishlari boradi. Rahbar/admin/kuzatuvchi ko'radi.

### 7.7 Jarimani bekor qilish (faqat admin, Mini App)
`POST /api/penalties/{id}/cancel`: `kpi_logs` qatori o'chiriladi, `vazifa_penalties.kpi_log_id=NULL`, `cancelled_by/at`,
event `penalty_cancelled`, §7.5, xodimga: "✅ #12 bo'yicha −X ball bekor qilindi ({admin})". Bekor qilingan qator
`sync_penalties` da hisobga **olinmaydi**, lekin shu oy uchun qayta yozilmasligi kerak: bekor qilingan (vazifa, ijrochi)
juftligi uchun keyingi delta ham yozilmaydi (admin "bu vazifa uchun jarima yo'q" degan).

---

## 8. Fon ishlari (`jobs.py`)

### 8.1 Jadval
`vz-tick` — har daqiqa ("10 daqiqadan keyin" aniq bo'lsin) (`max_instances=1, coalesce=True`); `vz-stats-HHMM` — `stats_times` bo'yicha cron
(`misfire_grace_time=3600`). Sozlama o'zgarsa `reschedule_stats`.

### 8.2 `tick` fazalari (har biri alohida try/except + `logger.exception`)
1. **Avtomatik qabul** va **qabul eslatmalari** (§6.5).
2. **Ogohlantirish**: `warn_before_min > 0`, holat `sent/accepted`, `warned_at IS NULL`,
   `now >= deadline − warn_before_min` → ijrochilarga "⏰ #12 muddatiga 1 soat qoldi (18:00)." → `warned_at=now`.
3. **Muddat o'tdi**: `last_overdue_notice_at IS NULL` va `now > deadline` → ijrochilarga §7.6 matni, creator'ga
   "🔴 #12 muddati o'tdi — Ali Valiyev", guruhga "🔴 #12 kechikmoqda — Ali"; `last_overdue_notice_at=now`,
   event `overdue` (status NULL — tarixda ko'rinsin).
   **Takror**: `overdue_repeat_hours > 0` va `now − last_overdue_notice_at ≥ overdue_repeat_hours` → faqat
   ijrochilarga "🔴 #12 hali yopilmagan — 7 soat kechikdi. Hozircha: −0,29 ball" (creator va guruhga takror YO'Q).
4. **Ball**: kechikayotgan vazifalar → `sync_penalties`.
5. **Tekshiruv eslatmasi**: holat `review`, `review_remind_hours > 0`, oxirgi eslatma (yoki review payti) dan shuncha
   o'tgan → creator'ga "📷 #12 tekshiruvingizni kutyapti (Ali, 3 soatdan beri)" → `last_review_reminder_at=now`.

### 8.3 Bloklash
`send` False → `service.mark_blocked`; o'sha vazifa creator'iga BIR marta (jarayon davomida, xotiradagi to'plam bilan —
Trello botdagi `_blocked_reported` kabi) "⚠️ {Ism} botni bloklagan — xabarlar yetmayapti".

### 8.4 Guruhlar
- Bot guruhga qo'shiladi (admin qo'shadi). Guruhda creator (`admin`/`supervisor`; boshqalar yozsa — javob yo'q) `/ulash` yozadi → bo'limlar tugmalari + "Umumiy (hamma bo'lim)"
  → `vazifa_groups` (`chat_id` unique — qayta ulash yangilaydi). Javob: "✅ Bu guruh «Kroychi» bo'limiga ulandi."
- Supergroup'ga aylanganda `chat_id` o'zgaradi (`migrate_to_chat_id`) — handler bilan yangilang.
- Guruhga xabarlar: yaratildi, muddati o'tdi (bir marta), yopildi, bekor qilindi — qisqa, bir qator. Bo'limsiz vazifalar
  faqat "Umumiy" guruhga.
- Guruhga yuborish orasida `GROUP_GAP` (3,5 s) — Telegram guruh limiti.

### 8.4a Sotuvchi topic'i (foydalanuvchi, 2026-12-02)
Sotuvchi bergan vazifaning butun yo'li uning guruh topic'iga (`service.CREATOR_TOPICS`: Jasur → guruh
`-1002543807233` topic 22909, Abdurahim → 22930, Husniddin → 22927; bot guruhda bo'lishi shart): berildi (to'liq
tafsilot + asl rasm/video/ovoz), qabul qildi / avtomatik qabul, rad etdi (sabab), ishchiga berdi, o'zi bajaradi,
boshqaga berildi, muddat o'zgardi, muddati o'tdi, bajarildi (isbot rasmi), qaytarildi (sabab, rasm), yopildi
(jarima bilan), bekor qilindi (sabab). `jobs.notify_topic` — guruh navbatida (`GROUP_GAP`), tartib saqlanadi.

### 8.5 Statistika (`send_stats`, kuniga `stats_times` marta)
Bo'lim guruhiga (shu bo'lim):
```
📊 Vazifalar — Kroychi · 29.11 18:00
Ochiq: 7 (🔴 muddati o'tgan: 2 · 📷 tekshiruvda: 1)
Bugun yopildi: 3 · noyabr jarimasi: −1,25 ball

Kimda nechta:
• Ali Valiyev — 3 (🔴 1)
• Sardor — 2
```
Ta'riflar: "Ochiq" — holat `sent/accepted/refused/review`; "Bugun yopildi" — `done`, `closed_at` bugun (Toshkent);
"… jarimasi" — joriy UTC oydagi `vazifa_penalties.score` yig'indisi (bekor qilinganlarsiz), shu bo'lim vazifalari;
"Kimda nechta" — faol ijrochi bo'lgan ochiq vazifalar soni, 🔴 — ulardan muddati o'tgani.
"Umumiy" guruhga va har `admin`/`supervisor`/`observer` ga shaxsan (botni ochgan bo'lsa): hamma bo'limlar bo'yicha
bir qatordan + eng ko'p kechikkan 10 ta vazifa. Bo'sh bo'lsa ("ochiq vazifa yo'q") ham yuboriladi — tizim ishlayotgani
ko'rinsin. `silent_penalty` bo'lim guruhida ball qatori ko'rsatilmaydi. Xabar 3800 belgidan oshsa — bo'linadi.

### 8.6 Yetkazilmagan vazifa
Ochmagan ijrochi /start bosganda §6.1 TODO bo'yicha yetkaziladi. Muddat baribir yaratilgan paytdan sanaladi (§13 S10).

### 8.7 Ikki marta ishlamaslik
`tick` boshida `pg_advisory_xact_lock(hashtext('vazifa-tick'))`, `send_stats` boshida
`pg_advisory_xact_lock(hashtext('vazifa-stats'))` — ikkinchi nusxa birinchisi commit qilguncha kutadi, keyin
bajarilganini belgidan ko'radi va hech narsa qilmaydi. Belgilar: `warned_at`, `last_overdue_notice_at`,
`last_review_reminder_at` (vazifada), statistika uchun `vazifa_settings.last_stats_key` = "YYYY-MM-DD HH:MM" (Toshkent):
teng bo'lsa — yuborilgan, chiqib ketiladi; aks holda yuborib, belgini yozib commit.
Xabarlar commit'dan **keyin** yuboriladi (Checklist `close_day` kabi), yoki belgi commit'dan oldin qo'yiladi —
muhimi: bitta hodisa ikki marta yuborilmasin; xabar yo'qolishi ikki marta yuborilishidan afzal.

---

## 9. Sozlamalar (`vazifa_settings`, faqat admin, Mini App)

| Maydon | Standart | Tekshiruv |
|---|---|---|
| `refuse_window_min` | 180 (3 soat, 2026-11-30; + 10 daqiqa ogohlantirish) | 0–1440 |
| `deadline_presets` | `+2h, +4h, today 18:00, tomorrow 12:00, tomorrow 18:00` | 1–8 ta, har biri `logic.preset_label` dan o'tadi |
| `warn_before_min` | 60 | 0–1440 (0 = yo'q) |
| `overdue_repeat_hours` | 3 | 0–72 (0 = takror yo'q) |
| `review_remind_hours` | 2 | 0–72 |
| `stats_times` | 09:00, 18:00 (foydalanuvchi keyin aytadi) | 0–4 ta "HH:MM" |

Standart qiymatlar — **vaqtinchalik**, foydalanuvchi aytganini (§13 S1, S2) yozing. Saqlanganda `stats_times`
o'zgarsa `jobs.reschedule_stats`.

---

## 10. Mini App

### 10.1 Kim nimani ko'radi (har endpoint O'ZI tekshiradi)
- `admin`, `supervisor`, `observer` (`sees_all`): hamma vazifa. Tablar: Bosh sahifa · Vazifalar · Statistika · Profil.
  `observer` — faqat o'qish (middleware non-GET → 403, tayyor).
- Brigadir: o'zi + o'z brigada(lar)i a'zolari ijrochi bo'lgan vazifalar. Tablar: Vazifalar · Profil.
- Qolganlar: faqat o'zi ijrochi bo'lgan (yoki bo'lgan) vazifalar. Tablar: Vazifalar · Profil.
- Vazifa id bo'yicha so'rovda (`/api/tasks/{id}`, `/api/media/{id}`) shu qoidaga mos kelmasa — 403.

### 10.2 Vazifalar
- `GET /api/tasks?status=open|overdue|review|refused|done|cancelled&department_id=&employee_id=&mine=given&q=&month=`
  → `[{id, title, status, overdue, deadline, left_text, department, assignees:[{id,name}], creator, ball}]`.
  Ro'yxat: filtr chiplari (Ochiq — standart), `sees_all` uchun bo'lim tanlash va "Men bergan". Qator:
  `#12 Nomi` · holat chipi · ijrochi · `3 soat qoldi` / qizil `2 soat kechikdi` · ball (silent bo'lsa yo'q).
- `GET /api/tasks/{id}` → karta: nom, matn, holat, berdi, bo'lim, muddat, ijrochilar (yetkazildi/qabul/rad vaqtlari,
  sabab, ball), media (vazifa / tasdiq / qaytarish), tarix (events: vaqt, kim, nima — o'zbekcha).
  Ball rangi — `scoreClass()`/`scoreSigned()` (qo'lda ternary yozmang). Admin: har ball qatori yonida "Bekor qilish"
  (`confirmAction` bilan).
- Xabardagi Mini App tugmasi `?task=<id>` bilan ochadi (tayyor, `bootstrap`).
- Vazifani yaratgan odam yoki admin uchun kartada **"Chatda boshqarish"** tugmasi: `POST /api/tasks/{id}/controls` —
  bot so'ragan odamning chatiga shu vazifaning boshqaruv kartasini (holatga mos tugmalar: muddat / boshqaga / bekor,
  tekshiruvda bo'lsa qabul / qaytarish) yuboradi. Shu yo'l bilan creator yo'q bo'lsa admin uning o'rniga hal qiladi.
  Mini App'ning o'zida holatni o'zgartiruvchi tugma yo'q (Q7) — faqat jarimani bekor qilish (admin).

### 10.3 Bosh sahifa va statistika (`sees_all`)
- `GET /api/dashboard` → plitkalar: Ochiq · 🔴 Muddati o'tgan · 📷 Tekshiruvda · ❌ Rad etilgan · Bugun yopildi;
  "Diqqat" ro'yxati: muddati o'tganlar (eng ko'p kechikkani yuqorida), qaror kutayotgan rad etilganlar,
  `review_remind_hours` dan ko'p tekshiruvda yotganlar.
- `GET /api/stats?month=YYYY-MM` → xodimlar: berilgan, o'z vaqtida yopilgan, kechikib yopilgan, ochiq, rad etgan,
  jami ball. Ta'riflar: xodimning vazifalari — unga ijrochi qatori bo'lgan va u rad **etmagan** vazifalar, yaratilgan
  oyi (Toshkent) bo'yicha; "o'z vaqtida" — `done` va shu xodimga yozilgan kechikish 0 soat; "kechikib" — `done` va > 0;
  "rad etgan" — `refused_at` shu oyda bo'lgan qatorlar; ball — `vazifa_penalties.month` shu oy, bekor qilinmagan.
  Standart tartib — **eng ko'p jarima yuqorida** (rahbar hujjati: "eng ko'p xato qilayotgan va chala
  qoldirayotgan xodimlar"). Bo'limlar bo'yicha jami. Oy tanlash (◀️ ▶️).

### 10.4 Media
`<img src>` va `<video src>` sarlavha (`X-Telegram-Init-Data`) yubora olmaydi — shuning uchun fayl `api()` orqali
`fetch` qilinib `URL.createObjectURL(blob)` bilan ko'rsatiladi (`api()` JSON kutadi — media uchun alohida kichik
`apiBlob()` yozing). Server: `bot.get_file(file_id)` → `bot.download_file` → oqim, to'g'ri `Content-Type`.
Bot API 20 MB dan katta faylni bermaydi → `413 {"error":"too_big"}` → ekranda "Fayl katta — bot chatida ko'ring".

### 10.5 Sozlamalar (admin)
Profil → "Sozlamalar" nav-card → §9 maydonlari bitta formada (MainButton "Saqlash") + ulangan guruhlar ro'yxati
(`GET /api/groups`, o'chirish `DELETE /api/groups/{id}`).

### 10.6 Dizayn
`css/app.css` tokenlari, splash, ikonkalar (`icon()`), tab-bar, `show/goBack/resetTo/replaceTop`, `setMainButton` —
tayyor, Checklist'dagi kabi ishlating. Yangi ekran = yangi `async function screenX()`. Yangi statik fayl o'zgarsa
`index.html` dagi `?v=` ni yangilang (Telegram keshi).

---

## 11. Trello bot reposidagi o'zgarishlar (`C:\Users\Acer\Desktop\PROJEKTS\Trello bot`)

Bu repo **production**'da ishlayapti. Har o'zgarish: kichik, testlar o'tadi, CLAUDE.md yangilanadi, push → Railway
deploy hash'ini tekshirish (CLAUDE.md "Deploy" bo'limi). Push qilishdan oldin foydalanuvchidan ruxsat so'rang.

### 11.1 Migratsiya filtri — F0 da, `vazifa_*` jadvallari yaratilishidan OLDIN
`bot/db/migrations/env.py`, `include_object`:
```python
return not (table is not None and table.name.startswith(("checklist_", "vazifa_")))
```
docstring'ga "va `vazifa_*` — Vazifa bot repo'siniki" qo'shing. CLAUDE.md "Gotchas" dagi `checklist_*` bandiga
`vazifa_*` ni qo'shing. Aks holda Trello'dagi keyingi `alembic revision --autogenerate` jadvallarni DROP qiladi.

### 11.2 Boshqa bot tokenlaridan himoya
Vazifa `main.py` → `FORBIDDEN_BOTS` ga Checklist botning username'ini qo'shing (Checklist `.env` dagi token bilan
`get_me`, yoki foydalanuvchidan so'rang). Lokal `.env` da PROD tokenlar turgan holatlar bo'lgan (2026-11-09).

### 11.3 Eski "Yangi vazifa"ni yashirish — F8 da (pilotdan keyin, foydalanuvchi "o'tamiz" deganda)
- `bot/miniapp/public/js/app.js` ~644 va ~651 qatorlar: `#nav-newtask` (`newTaskCta`) tugmasi — ikkala modulda
  ko'rsatilmaydi (o'rniga matn: "Vazifa endi «Melores Vazifa» botida beriladi").
- `bot/miniapp/api/admin.py` `POST /misctasks` (~755) → `409 {"error":"vazifa_bot"}` (orqa eshik yopiladi).
- Ishchining eski "Vazifalar" ro'yxati (`GET /misctasks`) va admin `#nav-misctasks` — **qoladi**, eskilari yopilguncha.
- i18n: yangi kalit bo'lsa `uz` va `ru` ga, `tests/test_i18n_parity.py` o'tsin.
- CLAUDE.md: "New task creation is misc-only…" bandini yangilang.

### 11.4 Kunlik hisobot (ixtiyoriy, §13 S11)
`stats_service.get_daily_report` faqat "Checklist:" ni ajratadi — "Vazifa:" Trello ustuniga qo'shilib ketadi.
Alohida ustun kerak bo'lsa — `test_daily_report.py` (40 belgi kenglik) bilan birga.

---

## 12. Bosqichlar

| # | Bosqich | Qabul mezoni | Holat |
|---|---|---|---|
| F0 | Tayyorgarlik | quyidagi ro'yxat bajarilgan | ◐ p.1 ✔, p.3 §11.1 ✔ (Trello `ee2949e`, deploy SUCCESS), p.4 ✔, p.5 — mavjud "Test raspil 2" (id 178) ishlatildi, p.6 ✔ (servis Vazifa-bot, test token bilan); qoldi: asosiy bot (p.2) va §11.2 Checklist username |
| F1 | Ishga tushish | haqiqiy admin /start → taniladi; Mini App ochiladi (Profil); `vazifa_*` jadvallari bor | ✔ 2026-11-29: Railway'da test bot, admin /start'da tanildi (foydalanuvchi), 8 ta `vazifa_*` jadval |
| F2 | Yaratish, yetkazish, qabul/rad | §6.1 TODO, §6.2–§6.5 to'liq; albom; ochmagan ijrochi ogohlantirishi | ◐ kod ✔, `test_flow` ✔ (2026-11-29); telefonda sinov kutilmoqda |
| F3 | Muddat, eslatma, ball | §7, §8.2 (1–4); real bazada sinov xodimiga ball yozilib, keyin tozalangan | ✔ kod, `test_flow`; real baza smoke `_smoke_ball.py` (Test raspil 2: −0,42, oylik kuni, uzaytirishda o'chdi; ROLLBACK — iz yo'q) 2026-11-29 |
| F4 | Tekshiruv va boshqaruv | §6.7 to'liq; §8.2 (5) | ◐ kod ✔, `test_flow` ✔ |
| F5 | Brigadir | §6.6; rad etish brigadirga qaytadi | ◐ kod ✔, `test_flow` ✔ |
| F6 | Guruhlar va statistika | §8.4, §8.5; ikki nusxada ikki marta yuborilmaydi | ◐ kod ✔, `test_flow` ✔ (parallel tick va statistika) |
| F7 | Mini App | §10 to'liq; telefonda (Telegram ichida) tekshirilgan | ◐ kod ✔, API `test_flow` ✔, ekranlar jsdom'da xatosiz; telefonda — kutilmoqda |
| F8 | Pilot va o'tish | 2–3 haqiqiy xodim bilan 3–5 kun; topilgan xatolar tuzatilgan; §11.3 | ☐ |

**Nima qilindi / qarorlar (2026-11-29):**
- Hamma oqim (§6–§10) yozildi. Tekshiruv: `tests/test_logic.py` (bazasiz) va `tests/test_flow.py` — localhost'dagi
  `vz_test*` bazada Trello jadvallari nusxasi + haqiqiy aiogram dispetcheri + soxta Telegram sessiyasi; Mini App API
  `aiohttp` test klienti bilan. Sabotaj 9/9 ushlandi (ceil→floor, REVIEW ishlayotgan, musbat ball, bekor qilingan
  jarima qayta yozilishi, takroriy "muddat o'tdi", silent ball, Mini App huquqi, qabuldan keyin rad, ikki marta "Yuborish").
- `logic.TRANSITIONS`: `ACCEPTED -> SENT` qo'shildi — §6.5/§6.6/§6.7 "boshqaga berish / ishchiga berish → holat sent"
  shuni talab qiladi (ikkalasi ishlayotgan holat, ball o'zgarmaydi). `ACCEPTED -> REFUSED` baribir yo'q.
- Brigadir rad etilgan qatorni "🔁 Boshqaga berish" bilan o'z ishchilariga qayta taqsimlaydi (§6.6 tanlovi);
  "🙋 O'zim bajaraman" — brigadir darhol qabul qilgan holda qaytadi.
- REVIEW holatida "Boshqaga" yo'q (avval qabul/qaytarish); muddat va bekor qilish — bor.
- `kpi_logs` qatori `created_at/updated_at = now` bilan yoziladi (oyi `vazifa_penalties.month` bilan doim bir xil).
- Silent bo'lim: ijrochiga "muddat o'tdi" xabari ball jumlasisiz boradi; /ball va Mini App'da ball yo'q.
- Eslatmalar faqat vazifa YETIB BORGAN ijrochilarga (ochmaganiga /start bosganda yetadi).
- HTML: `logic.escape` (`quote=False`) — o'zbekcha apostrof `&#x27;` bo'lib qolmasin.

**F0 ro'yxati:**
1. `git init`, `.venv`, `pip install -r requirements.txt`, `python tests/test_logic.py` → OK.
2. BotFather: yangi bot (nomi — foydalanuvchi bilan; taklif "Melores Vazifa"). Lokal sinov uchun **ikkinchi** test bot
   (bitta token ikki joyda polling qilsa `TelegramConflictError`). Bot guruhlarda xabarlarni o'qishi kerak emas
   (faqat /ulash buyrug'i) — privacy mode yoqiq qolaversin.
3. §11.1 (Trello repo), push, deploy tasdig'i. §11.2.
4. Bazadagi faktlarni tekshiring (faqat o'qish) va natijani shu faylga yozing:
   ```sql
   select role, count(*) from employees where is_active group by role;
   select count(*) filter (where telegram_id is not null), count(*) from employees where is_active;
   select id, name, module, is_hidden, silent_penalty from departments order by module, id;
   select department_id, min_hours_late, max_hours_late, score from penalty_rules order by 1 nulls first, 2;
   select default_penalty_multiplier, balls_per_day_shift from app_settings;
   select b.id, b.name, d.name, e.full_name from brigades b join departments d on d.id=b.department_id left join employees e on e.id=b.brigadier_id;
   select status, count(*) from tasks where task_type='misc' group by status;
   ```
   **Natija (2026-11-29, faqat o'qish):** faol xodimlar 28 (worker 17, brigadier 3, seller 3, admin 2, supervisor 2,
   observer 1), Telegram ulangan 25/28. Bo'limlar 26 ta: ko'rinadiganlari — `fasad_sex` modulida Zakas tushdi,
   Kontrolniy zamer, Kroychi, Korpus, Fasad seh (id 81 — bo'lim nomi, modul emas), Korpus upakovka, Sklat, Dastavka,
   Ustanovka, Laminoks, Raspil Muborak (`silent_penalty`); `mebel` modulida Shpon, Shkurka, Kraska (fasad_sex'dagi
   bir xil nomlilari yashirin — ro'yxatda takror yo'q). `penalty_rules` — faqat global: [0,24) −1, [24,48) −1,
   [48,72) −3, [72,96) −3, [96,∞) −5 (testdagi bilan bir xil). `app_settings`: ko'paytiruvchi 1.0,
   `balls_per_day_shift` 5. Brigadalar 4: Kraska va Shkurka — Yoldoshov Elyor (bir brigadir, 2 brigada),
   Shpon — Abrayev Ilhom, Raspil Muborak — Mohira Sulaymonova. Eski misc vazifalar: 0 (§11.3 da yopiladigan narsa
   yo'q). `vazifa_*` jadvallari: hali yo'q.
5. Sinov xodimi: foydalanuvchi Trello bot Mini App'ida "TEST Vazifa" xodimini (soxta telefon) qo'shadi — smoke
   testlarda haqiqiy xodimga ball yozilmasin.
6. Railway: shu loyihada (truthful-prosperity) yangi servis, repo ulash, Variables: `BOT_TOKEN`, `DATABASE_URL`
   (Trello bilan bir xil), `MINIAPP_BASE_URL` (servis public domeni), Networking → public domain.
   **Railway Alembic ishlatmaydi** — bizda `init_db` o'zi yaratadi.

---

## 12a. Montajchi da'vosi (3-modul, 2026-12-02 — foydalanuvchi qarori)

- **Kim yuboradi:** Ustanovka bo'limi xodimi yoki shu bo'lim brigadiri (`service.is_installer`). Foto/video/matn
  yuboradi -> "⚠️ Da'vo (kamchilik)" (brigadirda "📋 Vazifa" tugmasi ham bor) -> zakaz raqami (matnda bo'lmasa
  so'raladi) -> turi: Detal yo'q / Singan / Noto'g'ri / Boshqa. Jadval `vazifa_claims`.
- **Kimga boradi:** faol kuzatuvchilar (bugun — Bahrom, Ustanovka boshlig'i); yo'q bo'lsa — adminlar
  (`service.claim_reviewers`). Kartada: dostavka vaqti, upakovkada kim nechta detal belgilagan
  (Trello botning `packing_*` jadvallari, faqat o'qish; jadval yo'q bo'lsa "ma'lumot yo'q").
- **Aybdorni Bahrom tanlaydi:** "🧑‍🔧 Aybdorga vazifa" -> oddiy yaratish qadamlari (bo'lim, ijrochi, muddat,
  jarima), nomi "Da'vo #N: zakaz X — tur", da'vo fotosi bilan. "📢 Barchaga" yo'q. Yoki "✖️ Asossiz" + sabab ->
  montajchiga. Ikkalasi ham da'voni qulflab (`FOR UPDATE`) tekshiradi — ikki marta hal qilinmaydi.
- **Kodeks, 3 soat qoidasi:** dostavka vaqti — Trello'da zakaz kartasining (korpus + FASAD) "Dastafka qilingan"ga
  oxirgi ko'chishi (`trello.py`, faqat o'qish; `TRELLO_API_KEY`/`TRELLO_TOKEN` kerak). 3 soatdan kech bo'lsa da'vo
  **qabul qilinadi**, lekin "kech — javobgar montajchi" deb belgilanadi (`late`). Kalit yo'q yoki topilmasa —
  "noma'lum", da'vo baribir boradi.
- Test: `tests/test_claims.py` (sabotaj bilan), `tests/test_logic.py` (raqam, dostavka, 3 soat).

## 12b. Ustanovka brigadirining bahosi (3-modul, 2026-12-09 — foydalanuvchi qarori)

- Ovozli xabar: oxirida brigadirdan otziv — "100% zo'r, e'tirozsiz" (+500 so'm/kv.m) yoki defekt (jarima).
  Foydalanuvchi tanlovi: **baho yig'iladi, pul keyin** (tariflar qismi).
- **Qachon:** `jobs.ask_ratings` (10 daqiqa) doskaning oxirgi 24 soatdagi `updateCard:idList` amallarini o'qiydi
  (`trello.list_moves`). Karta brigada ro'yxatidan ("Mirodilla ustanovka", "Olim brigada" — nomida "ustanovka"
  yoki "brigada", "stop" emas) chiqib, boshqa brigada yoki stop ro'yxatiga EMAS, keyingi ro'yxatga o'tsa — ustanovka
  tugadi (`logic.finished_installs`).
- **Kimga:** Ustanovka bo'limining faol brigadiri (`service.install_brigadiers`), ismidagi 4+ harfli so'z ro'yxat
  nomida bo'lsa va bu FAQAT BITTA brigadirga mos kelsa (Trello botning "Kim" qoidasi). Ikki "Abdulloh" — so'ralmaydi.
  Telegrami yo'q brigadir — so'ralmaydi.
- **Bir marta:** `vazifa_ratings` unique (zakaz, brigadir) + `ON CONFLICT DO NOTHING ... RETURNING` — faqat yangi
  yozilganiga xabar (ikki jarayon bo'lsa ham). Korpus + FASAD kartasi — bitta savol.
- **Javob** (`vz:rt:ok|defect:<id>`): faqat o'sha brigadir, bir marta (`UPDATE ... answer IS NULL`). "Kamchilik bor"
  — rasm/video bilan da'vo yuborishni so'raydi (§12a oqimi).
- Web panel: Montaj da'volari → "Brigadir bahosi" (Trello reposi `summarizeRatings`).
- Test: `tests/test_logic.py` (ro'yxat, brigadir, tugash), `tests/test_ratings.py` (lokal Postgres; sabotaj bilan).

## 13. Ochiq savollar (javobsiz kod yozilmaydi; standart — faqat foydalanuvchi rozi bo'lsa)

| # | Savol | Standart taklif | Bosqich |
|---|---|---|---|
| S1 | Statistika soat nechada (kuniga 2 marta)? | 09:00 va 18:00 | F6 |
| S2 | Muddat tugmalari va eslatmalar: qaysi tugmalar, necha daqiqa oldin ogohlantirish, necha soatda takror? | §9 standartlari | F3 |
| S3 | Ball tunda va yakshanba ham yoziladimi? | Ha, 24/7 (Trello bot bilan bir xil) | F3 |
| S4 | Bir nechta ishchiga berilsa, har biriga to'liq ballmi? | Ha (Trello bilan bir xil) | F5 |
| S5 | Ishchi kechiksa brigadirga ham ulush yoziladimi (Trello'da `brigade_share_ratio`)? | Yo'q | F5 |
| S6 | Bo'lim ro'yxatida muzlatilgan "Fasad seh" (mebel) bo'limlari ham chiqsinmi? | Hamma `is_hidden=false` bo'lim | F2 |
| S7 | Ofis xodimlari (sotuvchi, admin va h.k.) ham ball oladimi? | Ha — kimga berilsa | F3 |
| S8 | Muddat uzaytirilsa, yozilgan ball kamayadimi? | Ha, faqat joriy oyda (§7.3 p.5) | F4 |
| S9 | Vazifa bekor qilinsa, yozilgan ball qoladimi? | Qoladi; admin Mini App'da bekor qila oladi | F4 |
| S10 | Botni ochmagan ijrochi: muddat baribir yaratilgan paytdan sanaladimi? | Ha + creator'ga ogohlantirish | F2 |
| S11 | Trello kunlik hisobotida "Vazifa" alohida ustun bo'lsinmi? | Yo'q (Trello ustuniga qo'shiladi) | F8 |
| S12 | Tekshiruv uchun vazifa bergan odamga muddat bormi? | Yo'q, faqat eslatma | F4 |
| S13 | Rahbar (supervisor) faqat o'z bo'limiga vazifa beradimi yoki hammaga? | Hammaga | F2 |
| S14 | GitHub repo nomi va bot nomi | `meloress/Melores-vazifa`, "Melores Vazifa" | F0 |

Javoblar kelgach — jadvalga "Javob: …, sana" yozing va tegishli bo'limni yangilang.

**Javob (2026-11-29, foydalanuvchi): S1–S13 — hammasi jadvaldagi standart taklif bo'yicha.** S14: GitHub repo —
`meloress/vazifa-bot` (https://github.com/meloress/vazifa-bot.git); asosiy bot nomi va tokeni — keyin. S1/S2 qiymatlari Mini App → Sozlamalar'da o'zgartiriladi.

---

## 14. Tekshirish qoidalari

- **Sof mantiq** (`logic.py`) — har yangi funksiya uchun `tests/test_logic.py` ga `assert`. Hujjat misollari (10 soat
  −0,42 va h.k.) o'chirilmaydi.
- **Sabotaj**: muhim qoidani ataylab buzing (masalan `ceil` → `floor`, `REVIEW` ni ishlayotgan holatga qo'shing) →
  test YIQILISHI kerak → qaytaring. Yiqilmasa test kuchsiz — kuchaytiring. (2026-11-28 da 5/5 sabotaj ushlangan.)
- **Real baza smoke**: `_smoke_<nom>.py` (gitignore'da) — sinov xodimi (F0 p.5) bilan vazifa yaratib, `sync_penalties`
  chaqirib, `kpi_logs` va `next_payment_date` ni tekshiring, keyin **o'zingiz yaratgan qatorlarni id bo'yicha** o'chiring
  va sinov xodimining `next_payment_date` ini qaytaring. Haqiqiy xodimlarga tegmang.
- **Har bosqich oxirida**: `python tests/test_logic.py`, `python -c "import main"` (env bilan),
  `node --check public/js/app.js`.
- **Telefonda**: Mini App o'zgarishi Telegram ichida (Android) ochib ko'rilmaguncha "tayyor" deyilmaydi.
- **Hech qachon** Trello bot (@melorestrellobot) yoki Checklist bot tokeni bilan lokal ishga tushirmang.

---

## 15. Deploy

1. Push → Railway avtomatik deploy. Deploy haqiqatan yangi commit bilan ketganini tekshiring (Trello botda trigger
   bir necha bor ishlamay qolgan; kerak bo'lsa dashboard → "Deploy Latest Commit").
2. Loglarda: `Vazifa bot: @...`, `Mini App :8080 da ishlayapti`.
3. Telefonda: /start, Mini App ochilishi, sinov vazifasi (sinov xodimiga) — yaratish → qabul → bajarildi → qabul.
4. Sxema o'zgarsa (`_ADDED_COLUMNS`) — `init_db` o'zi qo'shadi; ustun o'chirish/nomini o'zgartirish — foydalanuvchi
   bilan kelishib, alohida.

---

## 16. Keyingi bosqichlar (hozir QILINMAYDI, faqat dizaynda joy qoldirilgan)

- **Pul jarimasi** (rahbar: "vaqtida bitirmasa 50 000 so'm", hozircha 0): `vazifa_tasks.fine_amount` ustuni + hisobot.
- **Oldin bitirgani uchun bonus**: Trello'dagi `plus_ball_per_day` / `plus_ball_max_days` mantig'i.
- **Muhimlik darajasi** (shoshilinch/oddiy) va undan muddat.
- **Da'vo**: montajchi/upakovkachi muammoni o'zi yuboradi → admin ijrochi tanlaydi (CREATOR_ROLES kengayadi yoki
  "taklif" holati qo'shiladi). Kodeks: "chala zakaz 3 ish soati ichida vazifaga aylantiriladi", "ustanovkachi
  kamchilikni dostavkadan keyin 3 soat ichida e'lon qiladi".
- **Umumiy web panel** — barcha botlar statistikasi bitta joyda.
- Umumiy yo'l xaritasi (QR/upakovka → furnitura → fasad → tariflar): Trello repo
  `docs/plans/2026-11-28-nazorat-tizimi-tahlil.md`.

---

## 17. Lug'at

| So'z | Ma'nosi |
|---|---|
| Rahbar | `role="supervisor"` (Trello Mini App'da shunday ko'rsatiladi) |
| Kuzatuvchi | `role="observer"` — faqat ko'radi |
| Creator / vazifa bergan odam | `vazifa_tasks.creator_id` |
| Topshirgan odam | `vazifa_assignees.assigned_by` — rad etilsa vazifa shunga qaytadi (creator yoki brigadir) |
| Faol ijrochi | `vazifa_assignees.removed_at IS NULL` |
| Kechikish | muddatdan keyingi, vazifa ishlayotgan (`sent`/`accepted`) vaqt |
| "Fasad seh" | Trello botda `module="mebel"` (muzlatilgan). "Nazorat Trello" = `module="fasad_sex"` |
