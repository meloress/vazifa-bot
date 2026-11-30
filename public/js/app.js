/* Melores Vazifa — Telegram Mini App. Dizayn va navigatsiya Trello bot va Checklist
   Mini App'lari bilan BIR XIL (css/app.css, splash, ikonka sprite'i, tab-bar,
   stack + BackButton, MainButton — Checklist'dagi yordamchilar nusxasi, 2026-11-28).
   Ekranlar — TZ.md §10. Yordamchi funksiyalarni o'zgartirmang; faqat ekran qo'shing. */

const API_BASE = "/api";
const root = document.getElementById("app");
const tabbarRoot = document.getElementById("tabbar");
const state = { me: null };
const nav = { stack: [], section: null, transition: null };
let mainButtonHandler = null;
const ACCENT = "#4f3ff0";

const ROLE_LABELS = {
  worker: "Ishchi", brigadier: "Brigadir", supervisor: "Rahbar",
  admin: "Admin", observer: "Kuzatuvchi", seller: "Sotuvchi",
};
const ROLE_ICONS = {
  worker: "user", brigadier: "users", supervisor: "chart",
  admin: "settings", observer: "user", seller: "briefcase",
};
const ERRORS = {
  not_registered: "Siz tizimda ro'yxatdan o'tmagansiz. Botda /start bosing.",
  unauthorized: "Ilovani Telegram ichidan oching.",
  forbidden: "Bu ma'lumotni ko'rishga ruxsat yo'q.",
  read_only: "Kuzatuvchi faqat ko'ra oladi.",
  admin_only: "Faqat admin uchun.",
  not_found: "Topilmadi.",
  too_big: "Fayl katta (20 MB dan ortiq) — uni bot chatida ko'ring.",
  closed: "Vazifa yopilgan — boshqaradigan narsa yo'q.",
  blocked: "Bot sizga yoza olmadi — botda /start bosing.",
  nothing_to_cancel: "Bu jarima allaqachon bekor qilingan.",
  month: "Oy noto'g'ri.",
  bad_json: "So'rov noto'g'ri.",
  bad_refuse_window_min: "Rad etish oynasi 0–1440 daqiqa bo'lsin.",
  bad_warn_before_min: "Ogohlantirish 0–1440 daqiqa bo'lsin.",
  bad_overdue_repeat_hours: "Takroriy eslatma 0–72 soat bo'lsin.",
  bad_review_remind_hours: "Tekshiruv eslatmasi 0–72 soat bo'lsin.",
  bad_deadline_presets: "Muddat tugmalari: 1–8 ta, masalan «+2h, +30m, today 18:00, tomorrow 12:00».",
  bad_stats_times: "Statistika vaqti: 0–4 ta, masalan «09:00 18:00».",
};

/* Pastki tab-bar — TZ §10.1. */
function tabDefs() {
  const tabs = [{ key: "tasks", icon: icon("list"), label: "Vazifalar", screen: screenTasks }];
  if (state.me.sees_all) {
    tabs.unshift({ key: "home", icon: icon("home"), label: "Bosh sahifa", screen: screenHome });
    tabs.push({ key: "stats", icon: icon("chart"), label: "Statistika", screen: screenStats });
  }
  tabs.push({ key: "profile", icon: icon("user"), label: "Profil", screen: screenProfile });
  return tabs;
}

function switchTab(tabKey, screenFn) {
  nav.section = tabKey;
  resetTo(screenFn);
}

function renderTabBar() {
  if (!tabbarRoot || !state.me) return;
  const defs = tabDefs();
  tabbarRoot.innerHTML = `
    <nav class="tab-bar">
      <div class="pill-bg" id="tab-pill"></div>
      ${defs.map((d) => `
        <button class="tab-item" data-key="${d.key}" aria-selected="${d.key === nav.section}">
          <span class="tab-ic">${d.icon}</span><span class="tab-lbl">${esc(d.label)}</span>
        </button>
      `).join("")}
    </nav>
  `;
  defs.forEach((d) => {
    tabbarRoot.querySelector(`[data-key="${d.key}"]`).onclick = () => switchTab(d.key, d.screen);
  });
  positionTabPill();
}

function positionTabPill() {
  const pill = tabbarRoot.querySelector("#tab-pill");
  const active = tabbarRoot.querySelector('.tab-item[aria-selected="true"]');
  if (!pill || !active) return;
  pill.style.left = `${active.offsetLeft}px`;
  pill.style.width = `${active.offsetWidth}px`;
}
window.addEventListener("resize", () => positionTabPill());

function icon(name) {
  return `<svg class="ic-svg"><use href="#ic-${name}"></use></svg>`;
}

function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function tg() {
  return window.Telegram && window.Telegram.WebApp;
}

function showError(message) {
  const app = tg();
  if (app && app.showAlert) app.showAlert(message);
  else window.alert(message);
}

function confirmAction(message) {
  const app = tg();
  return new Promise((resolve) => {
    if (app && app.showConfirm) app.showConfirm(message, resolve);
    else resolve(window.confirm(message));
  });
}

/* Ball rangi: Trello botdagi scoreClass/heroTone/scoreSigned bilan bir xil. */
function scoreClass(value) {
  return value > 0 ? "pos" : value < 0 ? "neg" : "zero";
}
function heroTone(value) {
  return value > 0 ? "positive" : value < 0 ? "critical" : "";
}
function scoreSigned(value) {
  return (value > 0 ? "+" : "") + String(Math.round(value * 100) / 100).replace(".", ",");
}

async function api(path, opts = {}) {
  const app = tg();
  const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
  if (app && app.initData) headers["X-Telegram-Init-Data"] = app.initData;
  const res = await fetch(API_BASE + path, Object.assign({}, opts, { headers }));
  let body = null;
  try {
    body = await res.json();
  } catch (e) {
    /* bo'sh javob */
  }
  if (!res.ok) {
    const code = body && body.error;
    const error = new Error(ERRORS[code] || code || `HTTP ${res.status}`);
    error.status = res.status;
    throw error;
  }
  return body;
}

function setScreen(html) {
  root.innerHTML = html;
}

function hideMainButton() {
  const app = tg();
  if (!app) return;
  if (mainButtonHandler) {
    app.MainButton.offClick(mainButtonHandler);
    mainButtonHandler = null;
  }
  app.MainButton.hide();
}

function setMainButton(text, onClick, color) {
  const app = tg();
  if (!app) return;
  if (mainButtonHandler) app.MainButton.offClick(mainButtonHandler);
  // Ikki marta bosish (yoki Telegram'ning ikki marta yuborgan click'i) ikki
  // xil yozuv yaratmasin — sinovda bir savol ikki marta saqlangan (2026-11-09).
  let busy = false;
  mainButtonHandler = async () => {
    if (busy) return;
    busy = true;
    app.MainButton.showProgress(false);
    try {
      await onClick();
    } finally {
      busy = false;
      app.MainButton.hideProgress();
    }
  };
  app.MainButton.setText(text);
  if (color) app.MainButton.setParams({ color });
  app.MainButton.onClick(mainButtonHandler);
  app.MainButton.show();
}

async function show(renderFn, ...args) {
  nav.stack.push([renderFn, args]);
  nav.transition = "fwd";
  await renderCurrent();
}

async function goBack() {
  if (nav.stack.length > 1) {
    nav.stack.pop();
    nav.transition = "back";
    await renderCurrent();
  }
}

async function resetTo(renderFn, ...args) {
  nav.stack = [[renderFn, args]];
  nav.transition = "fade";
  await renderCurrent();
}

async function replaceTop(renderFn, ...args) {
  nav.stack[nav.stack.length - 1] = [renderFn, args];
  await renderCurrent();
}

async function renderCurrent() {
  const app = tg();
  if (app) {
    if (nav.stack.length > 1) app.BackButton.show();
    else app.BackButton.hide();
  }
  hideMainButton();
  const [fn, args] = nav.stack[nav.stack.length - 1];
  try {
    await fn(...args);
  } catch (e) {
    setScreen(`<p class="error-banner">${esc(e.message || "Xatolik yuz berdi")}</p><button class="btn" id="btn-retry">Qayta urinish</button>`);
    root.querySelector("#btn-retry").onclick = renderCurrent;
  }
  applyStagger();
  animateNumbers();
  if (nav.transition) {
    root.classList.remove("enter-fwd", "enter-back", "enter-fade");
    void root.offsetWidth;
    root.classList.add("enter-" + nav.transition);
    nav.transition = null;
  }
  renderTabBar();
}

const STAGGER_SELECTOR = ".nav-card, .task-card, .hero-tile, .member-card, .stat-row, " +
  ".emp-row, .lead-card, .alert-card, .fin-card, .kpi-list-item, .settings-row, .toggle-row, .radio-row";
function applyStagger() {
  root.querySelectorAll(STAGGER_SELECTOR).forEach((el, i) => {
    el.classList.add("stagger");
    el.style.setProperty("--i", i);
  });
}

function animateNumbers() {
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  root.querySelectorAll(".hero-tile .num, .chart-head .big").forEach((el) => {
    const m = el.textContent.match(/^([+-]?)(\d+)(.*)$/);
    if (!m) return;
    const [, sign, digits, suffix] = m;
    const target = Number(digits);
    if (!target) return;
    const start = performance.now();
    const dur = 650;
    const step = (now) => {
      const p = Math.min(1, (now - start) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = `${sign}${Math.round(target * eased)}${suffix}`;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

const loading = () => setScreen(`<p class="loading">Yuklanmoqda...</p>`);

/* ---------- Ekranlar (TZ §10) ---------- */

/* Media: <img src> initData sarlavhasini yubormaydi — fetch + createObjectURL (TZ §10.4). */
async function apiBlob(path) {
  const app = tg();
  const headers = {};
  if (app && app.initData) headers["X-Telegram-Init-Data"] = app.initData;
  const res = await fetch(API_BASE + path, { headers });
  if (!res.ok) {
    let code = null;
    try {
      code = (await res.json()).error;
    } catch (e) {
      /* bo'sh javob */
    }
    const error = new Error(ERRORS[code] || code || `HTTP ${res.status}`);
    error.status = res.status;
    throw error;
  }
  return res.blob();
}

const STATUS_CHIPS = [
  ["open", "Ochiq"], ["overdue", "🔴 Kechikkan"], ["review", "📷 Tekshiruvda"],
  ["refused", "❌ Rad etilgan"], ["done", "✅ Yopilgan"], ["cancelled", "✖️ Bekor"],
];
const PURPOSE_LABELS = { task: "Vazifa", proof: "Tasdiq (bajarildi)", return: "Qaytarish" };
const filters = { status: "open", department_id: "", mine: false };

function taskTone(t) {
  if (t.overdue || t.status === "refused") return "st-critical";
  if (t.status === "review") return "st-warn";
  if (t.status === "done") return "st-active";
  if (t.status === "cancelled") return "st-stopped";
  return "";
}

function taskStatusText(t) {
  if (t.status === "sent" || t.status === "accepted") return t.overdue ? `🔴 ${t.left_text}` : t.left_text;
  return t.status_label;
}

/* Ball: silent bo'limda (ball === null) ko'rsatilmaydi (TZ §7.6). */
function fmtSum(n) {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " so'm";
}

function ballBadge(ball) {
  if (ball === null || ball === undefined || !ball) return "";
  return `<span class="badge warn">${scoreSigned(ball)}</span>`;
}

function taskCardHtml(t, i, reason) {
  const who = t.assignees.map((a) => a.name).join(", ") || "—";
  return `
    <button class="task-card ${taskTone(t)}" data-task="${t.id}" data-i="${i}" data-name="${esc(`#${t.id} ${t.title}`.toLowerCase())}">
      <p class="t-title">#${t.id} ${esc(t.title)}</p>
      <p class="t-sub">${esc(who)} · ${esc(t.department)}${state.me.sees_all ? ` · berdi: ${esc(t.creator)}` : ""}</p>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
        <span class="t-status">${esc(reason || taskStatusText(t))}</span>${ballBadge(t.ball)}
      </div>
    </button>`;
}

function bindTaskCards() {
  root.querySelectorAll("[data-task]").forEach((el) => {
    el.onclick = () => show(screenTaskDetail, Number(el.dataset.task));
  });
}

function bindSearch() {
  const input = root.querySelector("#f-search");
  if (!input) return;
  input.oninput = () => {
    const term = input.value.trim().toLowerCase();
    root.querySelectorAll("[data-name]").forEach((el) => {
      el.style.display = el.dataset.name.includes(term) ? "" : "none";
    });
  };
}

/* ---------- Bosh sahifa (TZ §10.3) ---------- */

async function screenHome() {
  loading();
  const d = await api("/dashboard");
  const tl = d.tiles;
  const first = state.me.full_name.split(" ")[0];
  const tile = (key, num, lbl, tone) =>
    `<button class="hero-tile ${tone}" data-filter="${key}" style="font:inherit;text-align:left;cursor:pointer;color:inherit">
      <span class="num">${num}</span><span class="lbl">${lbl}</span></button>`;
  setScreen(`
    <p class="greet">Salom, ${esc(first)}</p>
    <p class="greet-wave">${state.me.is_creator ? "Vazifa berish — botga rasm, video yoki matn yuboring" : "Hamma vazifalar — faqat ko'rish"}</p>
    <div class="hero-row">
      ${tile("open", tl.open, "Ochiq", "")}
      ${tile("overdue", tl.overdue, "🔴 Muddati o'tgan", tl.overdue ? "critical" : "positive")}
    </div>
    <div class="hero-row">
      ${tile("review", tl.review, "📷 Tekshiruvda", tl.review ? "warn" : "")}
      ${tile("refused", tl.refused, "❌ Rad etilgan", tl.refused ? "critical" : "")}
    </div>
    <div class="hero-row">
      ${tile("done", tl.closed_today, "✅ Bugun yopildi", tl.closed_today ? "positive" : "")}
    </div>
    <p class="section-lbl">Diqqat</p>
    ${d.attention.length ? d.attention.map((t, i) => taskCardHtml(t, i, t.reason)).join("")
      : `<p class="empty-state">Hammasi joyida — kechikkan, rad etilgan yoki uzoq tekshiruvdagi vazifa yo'q ✅</p>`}
  `);
  bindTaskCards();
  root.querySelectorAll("[data-filter]").forEach((el) => {
    el.onclick = () => {
      filters.status = el.dataset.filter;
      switchTab("tasks", screenTasks);
    };
  });
}

/* ---------- Vazifalar ro'yxati (TZ §10.2) ---------- */

async function screenTasks() {
  loading();
  const params = new URLSearchParams({ status: filters.status });
  if (filters.department_id !== "") params.set("department_id", filters.department_id);
  if (filters.mine) params.set("mine", "given");
  const [list, deps] = await Promise.all([
    api(`/tasks?${params}`),
    state.me.sees_all ? (state.deps ? Promise.resolve(state.deps) : api("/departments")) : Promise.resolve([]),
  ]);
  state.deps = deps;
  setScreen(`
    <p class="page-title">Vazifalar</p>
    <div class="lead-brand-row" style="flex-wrap:wrap">
      ${STATUS_CHIPS.map(([k, l]) => `<button class="brand-pill" data-status="${k}" aria-selected="${filters.status === k}">${l}</button>`).join("")}
    </div>
    ${state.me.sees_all ? `
      <div class="field"><select id="f-dep">
        <option value="">Hamma bo'limlar</option>
        <option value="0" ${filters.department_id === "0" ? "selected" : ""}>Bo'limsiz (ofis)</option>
        ${deps.map((d) => `<option value="${d.id}" ${String(d.id) === filters.department_id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}
      </select></div>
      ${state.me.is_creator ? `<button class="toggle-row" id="f-mine"><span>Faqat men bergan</span><span class="toggle-pill ${filters.mine ? "on" : ""}">${filters.mine ? "Ha" : "Yo'q"}</span></button>` : ""}
    ` : ""}
    ${list.length > 6 ? `<div class="field"><input id="f-search" placeholder="Nomi yoki raqami bo'yicha qidirish..." /></div>` : ""}
    ${list.length ? list.map((t, i) => taskCardHtml(t, i)).join("") : `<p class="empty-state">Bu bo'limda vazifa yo'q</p>`}
    ${list.length >= 300 ? `<p class="hint">Oxirgi 300 tasi ko'rsatildi — filtr bilan toraytiring.</p>` : ""}
  `);
  bindTaskCards();
  bindSearch();
  root.querySelectorAll("[data-status]").forEach((el) => {
    el.onclick = () => {
      filters.status = el.dataset.status;
      replaceTop(screenTasks);
    };
  });
  const dep = root.querySelector("#f-dep");
  if (dep) dep.onchange = () => { filters.department_id = dep.value; replaceTop(screenTasks); };
  const mine = root.querySelector("#f-mine");
  if (mine) mine.onclick = () => { filters.mine = !filters.mine; replaceTop(screenTasks); };
}

/* ---------- Vazifa kartasi (TZ §10.2) ---------- */

function statusPill(t) {
  const tone = t.overdue || t.status === "refused" ? "critical" : t.status === "review" ? "warn"
    : t.status === "done" ? "positive" : "neutral";
  return `<span class="status-pill ${tone}">${esc(t.overdue ? `${t.status_label} · kechikmoqda` : t.status_label)}</span>`;
}

function assigneeHtml(a) {
  const lines = [
    a.delivered_text ? `yetib bordi ${a.delivered_text}` : a.active ? "⚠️ hali yetib bormagan (botni ochmagan)" : "",
    a.accepted_text ? `qabul ${a.accepted_text}` : "",
    a.refused_text ? `❌ rad etdi ${a.refused_text}${a.refuse_reason ? ` — ${a.refuse_reason}` : ""}` : "",
    !a.active && !a.refused_text && a.removed_text ? `olib tashlandi ${a.removed_text}` : "",
    a.hours ? `${a.hours} soat kechikish` : "",
  ].filter(Boolean);
  const ball = a.ball === null ? "" : `<span class="score ${scoreClass(a.ball)}">${scoreSigned(a.ball)}</span>`;
  return `
    <div class="member-card ${a.active ? "" : "low"}" style="${a.active ? "" : "opacity:.75"}">
      <div class="member-top"><span class="nm">${esc(a.name)} <span class="hint">· ${esc(a.kind)}${a.active ? "" : " · faol emas"}</span></span>${ball}</div>
      ${lines.length ? `<p class="hint" style="font-size:12.5px">${lines.map(esc).join("<br>")}</p>` : ""}
    </div>`;
}

async function loadMedia() {
  for (const el of root.querySelectorAll("[data-media]")) {
    const type = el.dataset.type;
    try {
      const url = URL.createObjectURL(await apiBlob(`/media/${el.dataset.media}`));
      if (type === "photo") el.innerHTML = `<img src="${url}" alt="" style="width:100%;border-radius:10px;display:block" />`;
      else if (["video", "video_note", "animation"].includes(type)) el.innerHTML = `<video src="${url}" controls playsinline style="width:100%;border-radius:10px"></video>`;
      else if (["voice", "audio"].includes(type)) el.innerHTML = `<audio src="${url}" controls style="width:100%"></audio>`;
      else el.innerHTML = `<a class="btn" href="${url}" download>📎 Faylni ochish</a>`;
    } catch (e) {
      el.innerHTML = `<p class="hint">${esc(e.status === 413 ? ERRORS.too_big : e.message)}</p>`;
    }
  }
}

async function screenTaskDetail(taskId) {
  loading();
  const t = await api(`/tasks/${taskId}`);
  const desc = t.description && t.description.trim() !== t.title.trim() ? t.description : "";
  const groups = ["task", "proof", "return"].map((p) => [p, t.media.filter((m) => m.purpose === p)]).filter(([, m]) => m.length);
  setScreen(`
    <p class="page-title">#${t.id} ${esc(t.title)}</p>
    ${statusPill(t)}
    <div class="panel">
      <div class="kv-row"><span class="k">Berdi</span><span class="v">${esc(t.creator)}</span></div>
      <div class="kv-row"><span class="k">Bo'lim</span><span class="v">${esc(t.department)}</span></div>
      <div class="kv-row"><span class="k">Muddat</span><span class="v">${esc(t.deadline_text)}${t.left_text ? `<br><span class="hint" style="${t.overdue ? "color:var(--critical)" : ""}">${esc(t.left_text)}</span>` : ""}</span></div>
      <div class="kv-row"><span class="k">Yaratildi</span><span class="v">${esc(t.created_text)}</span></div>
      ${t.closed_text ? `<div class="kv-row"><span class="k">Yopildi</span><span class="v">${esc(t.closed_text)}</span></div>` : ""}
      ${t.penalty_choice ? `<div class="kv-row"><span class="k">Kechiksa jarima</span><span class="v">${esc(t.penalty_choice)}</span></div>` : ""}
    </div>
    ${desc ? `<div class="panel"><span style="white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px">${esc(desc)}</span></div>` : ""}
    ${groups.map(([p, items]) => `
      <p class="section-lbl">${PURPOSE_LABELS[p]}</p>
      ${items.map((m) => `<div class="panel" data-media="${m.id}" data-type="${esc(m.file_type)}"><p class="hint">Yuklanmoqda...</p></div>`).join("")}
    `).join("")}
    <p class="section-lbl">Ijrochilar</p>
    ${t.assignees.map(assigneeHtml).join("") || `<p class="empty-state">—</p>`}
    ${t.penalties.length ? `
      <p class="section-lbl">Jarima</p>
      <div class="panel">
        ${t.penalties.map((p) => `
          <div class="kpi-list-item ${p.cancelled ? "zero" : scoreClass(p.score)}">
            <span class="why">${esc(p.employee)} · ${esc(p.month)} · ${p.hours} soat${p.cancelled ? ` · bekor qilingan${p.cancelled_by ? ` (${esc(p.cancelled_by)})` : ""}` : ""}</span>
            <span class="amt" style="${p.cancelled ? "text-decoration:line-through" : ""}">${scoreSigned(p.score)}${p.amount ? `<br>${fmtSum(p.amount)}` : ""}</span>
          </div>
          ${p.can_cancel ? `<div class="member-actions"><button data-cancel="${p.id}">Jarimani bekor qilish</button></div>` : ""}
        `).join("")}
      </div>` : ""}
    <p class="section-lbl">Tarix</p>
    <div class="panel">
      ${t.events.map((e) => `<div class="kpi-list-item"><span class="d" style="width:78px">${esc(e.at_text)}</span><span class="why">${esc(e.text)}<br><span class="hint">${esc(e.actor)}</span></span></div>`).join("")}
    </div>
  `);
  root.querySelectorAll("[data-cancel]").forEach((btn) => {
    btn.onclick = async () => {
      if (!(await confirmAction("Jarima bekor qilinsinmi? KPI'dan o'chiriladi, oylik kuni qayta hisoblanadi, xodimga xabar boradi. Bu vazifa uchun keyin ham yozilmaydi."))) return;
      try {
        await api(`/penalties/${btn.dataset.cancel}/cancel`, { method: "POST" });
        await replaceTop(screenTaskDetail, taskId);
      } catch (err) {
        showError(err.message);
      }
    };
  });
  if (t.can_control) {
    setMainButton("💬 Chatda boshqarish", async () => {
      try {
        await api(`/tasks/${taskId}/controls`, { method: "POST" });
        showError("Boshqaruv kartasi bot chatiga yuborildi.");
      } catch (err) {
        showError(err.message);
      }
    }, ACCENT);
  }
  loadMedia();
}

/* ---------- Statistika (TZ §10.3) ---------- */

const monthShift = (ym, n) => {
  const [y, m] = ym.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + n, 1));
  return d.toISOString().slice(0, 7);
};

function countsLine(r) {
  return [`berildi ${r.given}`, `o'z vaqtida ${r.on_time}`, r.late ? `kechikib ${r.late}` : "",
    r.open ? `ochiq ${r.open}` : "", r.refused ? `rad ${r.refused}` : "", r.cancelled ? `bekor ${r.cancelled}` : ""]
    .filter(Boolean).join(" · ");
}

async function screenStats(month) {
  loading();
  const data = await api(`/stats${month ? `?month=${month}` : ""}`);
  const total = data.people.reduce((s, p) => s + p.ball, 0);
  const late = data.people.reduce((s, p) => s + p.late, 0);
  const amount = data.people.reduce((s, p) => s + (p.amount || 0), 0);
  setScreen(`
    <p class="page-title">Statistika</p>
    <div class="segmented">
      <button id="m-prev">‹</button>
      <button aria-selected="true">${esc(data.label)}</button>
      <button id="m-next" ${data.month >= data.current ? "disabled" : ""}>›</button>
    </div>
    <div class="hero-row">
      <div class="hero-tile ${heroTone(total)}"><span class="num">${scoreSigned(total)}</span><span class="lbl">Jami vazifa jarimasi</span></div>
      <div class="hero-tile ${late ? "warn" : ""}"><span class="num">${late}</span><span class="lbl">Kechikib yopilgan</span></div>
    </div>
    ${amount ? `<div class="hero-row"><div class="hero-tile warn"><span class="num">${fmtSum(amount)}</span><span class="lbl">Jarima summasi</span></div></div>` : ""}
    <p class="hint">Shu oyda yaratilgan vazifalar (rad etganlari hisobga kirmaydi). Eng ko'p jarima tepada.</p>
    <p class="section-lbl">Xodimlar</p>
    ${data.people.length ? data.people.map((p, i) => `
      <div class="stat-row">
        <span class="rank">${i + 1}</span>
        <span><div class="nm">${esc(p.name)}</div><div class="completed">${esc(countsLine(p))}${p.department ? ` · ${esc(p.department)}` : ""}${p.amount ? ` · ${fmtSum(p.amount)}` : ""}</div></span>
        <span class="score ${scoreClass(p.ball)}">${scoreSigned(p.ball)}</span>
      </div>`).join("") : `<p class="empty-state">Bu oyda vazifa yo'q</p>`}
    ${data.departments.length ? `<p class="section-lbl">Bo'limlar</p>
      ${data.departments.map((d, i) => `
        <div class="stat-row">
          <span class="rank">${i + 1}</span>
          <span><div class="nm">${esc(d.name)}</div><div class="completed">${esc(countsLine(d))}${d.amount ? ` · ${fmtSum(d.amount)}` : ""}</div></span>
          <span class="score ${scoreClass(d.ball)}">${scoreSigned(d.ball)}</span>
        </div>`).join("")}` : ""}
  `);
  root.querySelector("#m-prev").onclick = () => replaceTop(screenStats, monthShift(data.month, -1));
  if (data.month < data.current) root.querySelector("#m-next").onclick = () => replaceTop(screenStats, monthShift(data.month, 1));
}

/* ---------- Profil va sozlamalar (TZ §9, §10.5) ---------- */

async function screenProfile() {
  const m = state.me;
  const initials = m.full_name.split(" ").map((w) => w[0]).slice(0, 2).join("");
  setScreen(`
    <p class="page-title">Profil</p>
    <div class="profile-head">
      <div class="avatar-circle">${esc(initials)}</div>
      <p class="greet" style="margin:2px 0 0">${esc(m.full_name)}</p>
      <p class="greet-wave" style="margin:0">${esc(ROLE_LABELS[m.role] || m.role)}</p>
    </div>
    <div class="panel">
      <p class="hint" style="font-size:13px">${m.is_creator
        ? "Vazifa berish: botga rasm, video, ovoz yoki matn yuboring (forward ham bo'ladi) — bot bo'lim, ijrochi va muddatni so'raydi."
        : "Sizga berilgan vazifa bot chatiga keladi: qabul qiling yoki 1 soat ichida sabab bilan rad eting. Tuzatgach «📷 Bajarildi» bosib rasm yuboring."}</p>
    </div>
    ${m.is_admin ? `
      <p class="section-lbl">Boshqaruv</p>
      <button class="nav-card" id="nav-settings"><span class="ic">${icon("settings")}</span><span class="grow">Sozlamalar</span><span class="chev">›</span></button>
    ` : ""}
  `);
  const btn = root.querySelector("#nav-settings");
  if (btn) btn.onclick = () => show(screenSettings);
}

async function screenSettings() {
  loading();
  const [s, groups] = await Promise.all([api("/settings"), api("/groups")]);
  const num = (id, label, value, max, hint) => `
    <div class="field"><label>${label}</label>
      <input id="${id}" type="number" inputmode="numeric" min="0" max="${max}" step="1" value="${esc(value)}" /></div>
    ${hint ? `<p class="hint">${hint}</p>` : ""}`;
  setScreen(`
    <p class="page-title">Sozlamalar</p>
    <p class="section-lbl">Vazifa</p>
    ${num("f-refuse", "Rad etish oynasi (daqiqa)", s.refuse_window_min, 1440, "Standart: 3 soat (180). Shu vaqt ichida har soatda eslatma, oxirida «10 daqiqadan keyin avtomatik qabul qilinadi», keyin avtomatik qabul. 0 — rad etib bo'lmaydi, darhol qabul.")}
    <div class="field"><label>Muddat tugmalari</label>
      <input id="f-presets" value="${esc(s.deadline_presets.join(", "))}" /></div>
    <p class="hint">Vergul bilan, 1–8 ta: «+2h» (2 soat), «+30m» (30 daqiqa), «today 18:00» (bugun), «tomorrow 12:00» (ertaga).</p>
    <p class="section-lbl">Eslatmalar</p>
    ${num("f-warn", "Muddatdan oldin ogohlantirish (daqiqa)", s.warn_before_min, 1440, "0 — ogohlantirish yo'q.")}
    ${num("f-repeat", "Kechikkanda takroriy eslatma (har necha soat)", s.overdue_repeat_hours, 72, "0 — faqat bir marta.")}
    ${num("f-review", "Tekshiruv eslatmasi vazifa bergan odamga (soat)", s.review_remind_hours, 72, "0 — eslatma yo'q.")}
    <p class="section-lbl">Statistika</p>
    <div class="field"><label>Guruhlarga yuborish vaqti (Toshkent)</label>
      <input id="f-stats" value="${esc(s.stats_times.join(" "))}" placeholder="09:00 18:00" /></div>
    <p class="hint">Bo'sh joy bilan, 0–4 ta. Bo'lim guruhiga — o'sha bo'lim, umumiy guruhga va rahbarlarga — hammasi.</p>
    <p class="section-lbl">Ulangan guruhlar</p>
    ${groups.length ? groups.map((g) => `
      <div class="settings-row"><span class="lbl">${esc(g.title)}<br><span class="hint">${esc(g.department)}</span></span>
        <span class="member-actions"><button data-unlink="${g.id}">Uzish</button></span></div>`).join("")
      : `<p class="hint">Hali guruh yo'q. Botni bo'lim guruhiga qo'shing va guruhda /ulash yozing.</p>`}
  `);
  root.querySelectorAll("[data-unlink]").forEach((btn) => {
    btn.onclick = async () => {
      if (!(await confirmAction("Guruh uzilsinmi? Unga vazifa xabarlari va statistika bormaydi."))) return;
      try {
        await api(`/groups/${btn.dataset.unlink}`, { method: "DELETE" });
        await replaceTop(screenSettings);
      } catch (err) {
        showError(err.message);
      }
    };
  });
  const intOf = (id) => Number(root.querySelector(id).value);
  setMainButton("💾 Saqlash", async () => {
    const body = {
      refuse_window_min: intOf("#f-refuse"),
      deadline_presets: root.querySelector("#f-presets").value.split(",").map((x) => x.trim()).filter(Boolean),
      warn_before_min: intOf("#f-warn"),
      overdue_repeat_hours: intOf("#f-repeat"),
      review_remind_hours: intOf("#f-review"),
      stats_times: root.querySelector("#f-stats").value.trim().split(/[\s,;]+/).filter(Boolean),
    };
    if (Object.values(body).some((v) => typeof v === "number" && !Number.isInteger(v))) return showError("Butun son kiriting.");
    try {
      await api("/settings", { method: "PUT", body: JSON.stringify(body) });
      showError("Saqlandi.");
      await goBack();
    } catch (err) {
      showError(err.message);
    }
  }, ACCENT);
}

/* ---------- Bootstrap ---------- */

function applyTheme(scheme) {
  document.documentElement.setAttribute("data-theme", scheme === "dark" ? "dark" : "light");
}

async function bootstrap() {
  const splash = window.MeloresSplash;
  await Promise.all([_bootstrap(), splash ? splash.ready : Promise.resolve()]);
  if (splash) splash.hide();
}

async function _bootstrap() {
  const app = tg();
  if (app) {
    app.ready();
    app.expand();
    applyTheme(app.colorScheme);
    app.onEvent("themeChanged", () => applyTheme(app.colorScheme));
    app.BackButton.onClick(goBack);
  } else {
    applyTheme("light");
  }

  try {
    state.me = await api("/me");
  } catch (e) {
    setScreen(`<p class="error-banner">${esc(e.message)}</p>${e.status === 403 ? "" : `<button class="btn" id="btn-retry">Qayta urinish</button>`}`);
    const retry = root.querySelector("#btn-retry");
    if (retry) retry.onclick = bootstrap;
    return;
  }
  const defs = tabDefs();
  nav.section = defs[0].key;
  await resetTo(defs[0].screen);
  // Xabardagi tugma: ?task=<id> — o'sha vazifa kartasini ochadi (TZ §10.2)
  const params = new URLSearchParams(location.search);
  if (params.get("task")) await show(screenTaskDetail, params.get("task"));
}

bootstrap();
