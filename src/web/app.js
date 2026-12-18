"use strict";
/*
 * Nhắc tin Fanpage – giao diện web (một file, không thư viện, không bước build).
 *
 * An toàn:
 * - Mọi nội dung hiển thị đi qua document.createElement + textContent (dữ liệu không bao giờ thành HTML).
 * - Không gán style nội tuyến; trạng thái hiển thị bằng classList / thuộc tính hidden.
 * - Mọi yêu cầu đi qua MỘT hàm api(): luôn gửi "X-Requested-With: nhactin" (server từ chối lệnh sửa thiếu header này).
 * - 409 "stale" → thanh báo "Tải lại"; 401 → màn hình "mở lại từ icon lá cờ ở khay".
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const STALE_TEXT = "Đã có thay đổi ở tab khác. Bấm Tải lại.";
const GONE_TEXT = "Mở lại từ icon lá cờ ở khay (góc phải dưới màn hình), chọn “Mở giao diện”.";
const HELP_URL = "/huong-dan";
const ROUTES = {
  overview: "#/",
  addPage: "#/them-page",
  page: "#/page/",
  recipients: "#/noi-nhan",
  keywords: "#/tu-khoa",
  settings: "#/cai-dat",
  log: "#/nhat-ky",
};
const NAV_OF_ROUTE = {
  overview: "tong-quan", addPage: "tong-quan", page: "tong-quan",
  recipients: "noi-nhan", keywords: "tu-khoa", settings: "cai-dat", log: "nhat-ky",
};
const STATUS_LABEL = {
  off: "Đang tắt",
  idle: "Ngoài giờ làm",
  ok: "Đang theo dõi",
  unread: "Có tin chưa đọc",
  warn: "Có trục trặc",
  error: "Lỗi – cần xử lý",
  no_recipient: "Chưa có nơi nhận",
};
const SOURCE_LABEL = {
  api: "Nguồn: số của Facebook",
  self: "Nguồn: app tự đếm (gần đúng)",
  mixed: "Nguồn: số của Facebook + app tự đếm",
};
const SKIP_TOPIC = "_bỏ qua";
const EXISTS_PAGE = "Page này đã có trong danh sách";

const app = document.getElementById("app");
const bannerArea = document.getElementById("banner");
let renderSeq = 0;
let stopped = false;
let timers = [];
let pageTab = "settings";
let selectedRecipient = null;

// ------------------------------------------------------------------ gọi API

class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function api(method, path, body, rawBody) {
  const headers = { "X-Requested-With": "nhactin", "Content-Type": "application/json" };
  const opts = { method, headers, credentials: "same-origin", cache: "no-store" };
  if (rawBody !== undefined) {
    headers["Content-Type"] = "text/csv";
    opts.body = rawBody;
  } else if (body !== undefined) {
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    throw new ApiError(0, "network", "Không kết nối được app. App còn đang chạy không?");
  }
  const type = res.headers.get("Content-Type") || "";
  const data = type.startsWith("application/json") ? await res.json().catch(() => null) : null;
  if (res.ok) return data;
  const code = (data && data.code) || "";
  if (res.status === 401) showGone();
  if (res.status === 409 && code === "stale") {
    showStale();
    throw new ApiError(409, code, STALE_TEXT);
  }
  throw new ApiError(res.status, code, (data && data.error) || "Có lỗi, thử lại.");
}

// ------------------------------------------------------------------ dựng phần tử (chỉ textContent)

function append(node, children) {
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(typeof child === "string" || typeof child === "number" ? String(child) : child);
  }
  return node;
}

function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (/^on/i.test(key)) throw new Error("dùng events, không gán hàm on…");
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key === "events") for (const [ev, fn] of Object.entries(value)) node.addEventListener(ev, fn);
    else node[key] = value;
  }
  return append(node, children);
}

function svg(tag, attrs, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function button(text, click, cls) {
  return el("button", { type: "button", class: cls, text, events: { click } });
}

function msgBox() {
  return el("p", { class: "msg", role: "status" });
}

function say(box, text, kind) {
  box.textContent = text || "";
  box.classList.toggle("ok", kind === "ok");
  box.classList.toggle("error", kind === "error");
}

/** Chạy một thao tác: khoá nút trong lúc chờ, báo lỗi ngắn vào box. */
async function act(btn, box, fn) {
  if (btn) btn.disabled = true;
  if (box) say(box, "");
  try {
    return await fn();
  } catch (e) {
    if (box && e.status !== 401) say(box, e.message, "error");
    return undefined;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function field(label, control, hint) {
  return el("div", { class: "field" },
    el("span", { class: "label", text: label }),
    control,
    hint ? el("div", { class: "hint", text: hint }) : null);
}

function checkbox(label, checked) {
  const input = el("input", { type: "checkbox", checked: !!checked });
  return { input, node: el("label", {}, input, " " + label) };
}

function toggleSwitch(checked, change, title) {
  const input = el("input", { type: "checkbox", checked: !!checked, title });
  input.addEventListener("change", () => change(input.checked, input));
  return el("label", { class: "switch", title }, input, el("span", { class: "knob" }));
}

function intOrNull(input) {
  const n = parseInt(input.value, 10);
  return Number.isNaN(n) ? null : n;
}

function hhmm(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

function dateTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso || "");
  return d.toLocaleString("vi-VN", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
    second: "2-digit" });
}

function num(v) {
  const n = Number(v) || 0;
  return n.toLocaleString("vi-VN", { maximumFractionDigits: 1 });
}

function dayLabel(start) {
  const [y, m, d] = String(start).split("-");
  return d && m ? `${d}/${m}` : String(start);
}

function monthLabel(start) {
  const [y, m] = String(start).split("-");
  return m ? `T${Number(m)}/${String(y).slice(2)}` : String(start);
}

function recipientName(r) {
  return r.label || `(chưa đặt tên) …${String(r.chat_id).slice(-6)}`;
}

function every(ms, fn) {
  timers.push(setInterval(fn, ms));
}

function stopTimers() {
  timers.forEach(clearInterval);
  timers = [];
}

// ------------------------------------------------------------------ thanh báo, màn hình hết phiên

function showStale() {
  if (bannerArea.querySelector(".stale")) return;
  bannerArea.append(el("div", { class: "banner error stale" },
    el("span", { text: STALE_TEXT }),
    button("Tải lại", () => location.reload(), "primary")));
}

function showGone(title, text) {
  stopped = true;
  stopTimers();
  document.getElementById("nav").hidden = true;
  bannerArea.replaceChildren();
  app.replaceChildren(el("div", { class: "card gone" },
    el("h1", { text: title || "Phiên làm việc đã hết" }),
    el("p", { text: text || GONE_TEXT })));
}

function showViewError(e) {
  if (stopped) return;
  app.replaceChildren(el("div", { class: "card" },
    el("p", { class: "msg error", text: e.message || "Có lỗi, thử lại." }),
    button("Thử lại", render)));
}

// ------------------------------------------------------------------ biểu đồ SVG

/** Biểu đồ cột đứng: items = [{label, value}]. */
function barChart(items) {
  const W = 640, H = 220, padX = 8, padTop = 20, padBottom = 26;
  const max = Math.max(1, ...items.map((i) => Number(i.value) || 0));
  const slot = (W - padX * 2) / Math.max(1, items.length);
  const bw = Math.min(42, slot * 0.6);
  const chart = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Biểu đồ khách mới" });
  chart.append(svg("line", { x1: padX, y1: H - padBottom, x2: W - padX, y2: H - padBottom, class: "axis" }));
  items.forEach((item, i) => {
    const v = Number(item.value) || 0;
    const h = v ? Math.max(2, Math.round((H - padTop - padBottom) * v / max)) : 2;
    const x = padX + i * slot + (slot - bw) / 2;
    const y = H - padBottom - h;
    chart.append(svg("rect", { x: x.toFixed(1), y, width: bw.toFixed(1), height: h, rx: 3, class: v ? "bar" : "bar empty" }));
    chart.append(svg("text", { x: (x + bw / 2).toFixed(1), y: y - 5, "text-anchor": "middle", class: "value" }, num(v)));
    chart.append(svg("text", { x: (x + bw / 2).toFixed(1), y: H - 8, "text-anchor": "middle" }, item.label));
  });
  return chart;
}

/** Biểu đồ thanh ngang cho chủ đề: items = [{label, value}]. */
function hbarChart(items) {
  const W = 640, row = 30, labelW = 190, valueW = 110;
  const H = Math.max(row, items.length * row);
  const max = Math.max(1, ...items.map((i) => Number(i.value) || 0));
  const chart = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Khách hay hỏi gì" });
  items.forEach((item, i) => {
    const v = Number(item.value) || 0;
    const w = Math.max(2, Math.round((W - labelW - valueW) * v / max));
    const y = i * row;
    chart.append(svg("text", { x: 0, y: y + 19 }, item.label));
    chart.append(svg("rect", { x: labelW, y: y + 6, width: w, height: row - 12, rx: 3, class: "hbar" }));
    chart.append(svg("text", { x: labelW + w + 8, y: y + 19, class: "value" }, `${num(v)} khách hỏi`));
  });
  return chart;
}

// ------------------------------------------------------------------ mẫu tin (dùng ở Cài đặt chung và mẫu riêng của page)

function templateEditor(label, key, value) {
  const area = el("textarea", { value: value || "", placeholder: "Để trống = dùng mẫu mặc định" });
  const preview = el("div", { class: "preview" });
  const warn = el("p", { class: "msg error" });
  let wait = null;
  async function refresh() {
    try {
      const r = await api("POST", "/api/templates/preview", { tpl: area.value, key });
      preview.textContent = r.text;
      warn.textContent = r.unknown_vars.length
        ? `Biến không có: ${r.unknown_vars.map((v) => `{${v}}`).join(", ")} (sẽ giữ nguyên chữ)` : "";
    } catch (e) {
      warn.textContent = e.message;
    }
  }
  area.addEventListener("input", () => {
    clearTimeout(wait);
    wait = setTimeout(refresh, 400);
  });
  refresh();
  return {
    node: el("div", { class: "field" },
      el("span", { class: "label", text: label }), area,
      el("div", { class: "small muted", text: "Xem trước (số liệu mẫu):" }), preview, warn),
    get: () => area.value,
  };
}

function varsList(vars) {
  return el("div", { class: "field" },
    el("span", { class: "label", text: "Biến dùng được trong mẫu" }),
    el("div", { class: "vars" }, Object.entries(vars || {}).map(([name, desc]) =>
      el("span", { class: "var", title: desc, text: `{${name}}` }))),
    el("div", { class: "hint", text: "Rê chuột lên biến để xem ý nghĩa." }));
}

// ------------------------------------------------------------------ #/ Tổng quan

function overviewNode(state) {
  const msg = msgBox();
  const pages = state.pages || [];
  const head = el("div", { class: "page-head" },
    el("div", {}, el("h1", { text: "Tổng quan" }), el("p", { class: "muted", text: `🏠 Trạm: ${state.app.station}` })),
    pages.length ? button("+ Thêm page", () => { location.hash = ROUTES.addPage; }, "primary") : null);
  const banners = (state.app.banners || []).map((b) => el("div", { class: "banner", text: b }));
  let body;
  if (!pages.length) {
    body = el("div", { class: "card empty" },
      el("p", { text: "Dán token để thêm page đầu tiên" }),
      button("+ Thêm page", () => { location.hash = ROUTES.addPage; }, "primary"),
      el("p", { class: "small" }, el("a", { href: HELP_URL, target: "_blank", rel: "noopener", text: "Chưa biết lấy token? Xem Hướng dẫn" })));
  } else {
    body = el("div", { class: "card" }, el("table", {},
      el("thead", {}, el("tr", {},
        el("th", { text: "Page" }), el("th", { text: "Trạng thái" }), el("th", { class: "num", text: "Khách chờ" }),
        el("th", { class: "hide-sm", text: "Kiểm tra lần tới" }), el("th", { text: "Theo dõi" }))),
      el("tbody", {}, pages.map((p) => pageRow(p, msg)))));
  }
  const foot = el("div", { class: "row" },
    el("span", { class: "spacer" }),
    button("Thoát", quitApp, "danger"));
  return el("div", {}, head, banners, msg, body, foot);
}

function pageRow(p, msg) {
  const status = p.status || "off";
  return el("tr", {},
    el("td", {}, el("a", { href: `${ROUTES.page}${p.id}`, text: p.name })),
    el("td", {}, el("span", { class: `status status-${status}`, text: STATUS_LABEL[status] || status }),
      p.status_text ? el("span", { class: "status-text", text: p.status_text }) : null),
    el("td", { class: "num", text: p.khach === null || p.khach === undefined ? "–" : String(p.khach) }),
    el("td", { class: "hide-sm", text: p.enabled ? hhmm(p.next_run) : "" }),
    el("td", {}, toggleSwitch(p.enabled, async (on, input) => {
      input.disabled = true;
      try {
        const r = await api("POST", `/api/pages/${p.id}/enabled`, { enabled: on });
        if (on && r && r.running === false) {
          say(msg, `${p.name}: chưa chạy được. ${r.status_text || ""} App sẽ tự thử lại.`, "error");
        }
      } catch (e) {
        input.checked = !on;
        if (e.status !== 401) say(msg, e.message, "error");
      } finally {
        input.disabled = false;
      }
    }, "Bật/tắt theo dõi page này")));
}

async function quitApp() {
  if (!confirm("Thoát hẳn: KHÔNG còn nhắc tin chưa đọc cho mọi page. Chắc chắn thoát?")) return;
  try {
    await api("POST", "/api/app/quit");
  } catch (e) {
    if (e.status !== 401) alert(e.message);
    return;
  }
  showGone("Đã thoát app", "App không còn nhắc tin. Muốn chạy lại: bấm đúp file NhacTinFanpage.exe.");
}

async function viewOverview(route, seq) {
  const state = await api("GET", "/api/state");
  if (seq !== renderSeq) return;
  app.replaceChildren(overviewNode(state));
  every(3000, async () => {
    if (document.hidden || stopped || seq !== renderSeq) return;
    try {
      const fresh = await api("GET", "/api/state");
      if (seq === renderSeq && !app.contains(document.activeElement && document.activeElement.closest(".switch"))) {
        app.replaceChildren(overviewNode(fresh));
      }
    } catch (e) {
      /* lỗi tạm: lần hỏi sau sẽ thử lại; 401/409 đã được api() xử lý */
    }
  });
}

// ------------------------------------------------------------------ #/them-page

function recipientChecks(recipients, chosen) {
  const boxes = recipients.map((r) => ({ id: r.id, ...checkbox(recipientName(r), chosen.includes(r.id)) }));
  const node = boxes.length
    ? el("div", { class: "checks" }, boxes.map((b) => b.node))
    : el("p", { class: "muted", text: "Chưa có nơi nhận Zalo. Thêm ở mục Nơi nhận (thêm sau cũng được)." });
  return { node, ids: () => boxes.filter((b) => b.input.checked).map((b) => b.id) };
}

async function viewAddPage(route, seq) {
  const recipients = await api("GET", "/api/recipients");
  if (seq !== renderSeq) return;
  const token = el("textarea", { class: "token", placeholder: "Dán token của page vào đây", spellcheck: false,
    autocomplete: "off" });
  const msg = msgBox();
  const result = el("div");
  const checkBtn = button("Kiểm tra", () => act(checkBtn, msg, async () => {
    result.replaceChildren();
    const t = token.value.trim();
    if (!t) throw new Error("Chưa dán token.");
    showCheck(await api("POST", "/api/pages/check-token", { token: t }), t);
  }), "primary");

  function showCheck(r, t) {
    if (!r.fb_page_id) {
      result.append(el("div", { class: "card" }, r.problems.map((p) => el("p", { class: "msg error", text: p }))));
      return;
    }
    const lines = el("ul", {},
      el("li", { text: r.can_read_inbox ? "✔ Đọc được hộp thư" : "✖ Chưa đọc được hộp thư" }),
      el("li", { text: r.can_read_insights ? "✔ Xem được số khách mới của Facebook"
        : "ℹ Facebook chưa cho xem số khách mới – app sẽ tự đếm." }));
    const card = el("div", { class: "card" },
      el("h2", { text: r.name }), el("p", { class: "muted", text: `Page ID: ${r.fb_page_id}` }), lines,
      r.problems.map((p) => el("p", { class: "msg error", text: p })));
    result.append(card);
    if (r.problems.includes(EXISTS_PAGE)) return;
    const picks = recipientChecks(recipients, []);
    const addMsg = msgBox();
    const addBtn = button("Thêm", () => act(addBtn, addMsg, async () => {
      const page = await api("POST", "/api/pages", { token: t, recipient_ids: picks.ids() });
      location.hash = `${ROUTES.page}${page.id}`;
    }), "primary");
    card.append(field("Gửi nhắc tới", picks.node), addBtn, addMsg);
  }

  app.replaceChildren(el("div", {},
    el("p", {}, el("a", { href: ROUTES.overview, text: "← Tổng quan" })),
    el("h1", { text: "Thêm page" }),
    el("div", { class: "card" },
      field("Token của page", token, "Token chỉ lưu trên máy này. Không gửi cho ai."),
      el("div", { class: "row" }, checkBtn,
        el("a", { href: HELP_URL, target: "_blank", rel: "noopener", text: "Cách lấy token" })),
      msg),
    result));
  token.focus();
}

// ------------------------------------------------------------------ #/page/{id}

async function viewPage(route, seq) {
  const [page, recipients, settings] = await Promise.all([
    api("GET", `/api/pages/${route.id}`), api("GET", "/api/recipients"), api("GET", "/api/settings")]);
  if (seq !== renderSeq) return;
  const ctx = { page, recipients, settings, seq };
  const headMsg = msgBox();
  const tabBody = el("div");
  const tabs = { settings: "Cài đặt", stats: "Khách mới", topics: "Khách hay hỏi gì" };
  const tabButtons = {};
  const showTab = async (name) => {
    pageTab = name;
    Object.entries(tabButtons).forEach(([k, b]) => b.classList.toggle("active", k === name));
    tabBody.replaceChildren(el("p", { class: "muted", text: "Đang tải…" }));
    try {
      await TABS[name](ctx, tabBody);
    } catch (e) {
      if (e.status !== 401) tabBody.replaceChildren(el("p", { class: "msg error", text: e.message }));
    }
  };
  const tabBar = el("div", { class: "tabs" }, Object.entries(tabs).map(([k, label]) => {
    tabButtons[k] = button(label, () => showTab(k));
    return tabButtons[k];
  }));
  const checkBtn = button("Đếm tin ngay", () => act(checkBtn, headMsg, async () => {
    await api("POST", `/api/pages/${page.id}/check-now`);
    say(headMsg, "Đã yêu cầu đếm tin. Kết quả hiện ở Tổng quan sau ít giây.", "ok");
  }));
  app.replaceChildren(el("div", {},
    el("p", {}, el("a", { href: ROUTES.overview, text: "← Tổng quan" })),
    el("div", { class: "page-head" },
      el("div", {}, el("h1", { text: page.name }), el("p", { class: "muted", text: `Page ID: ${page.fb_page_id}` })),
      checkBtn),
    headMsg, tabBar, tabBody));
  await showTab(TABS[pageTab] ? pageTab : "settings");
}

async function tabSettings(ctx, box) {
  const p = ctx.page;
  const msg = msgBox();
  const picks = recipientChecks(ctx.recipients, p.recipient_ids || []);
  const interval = el("input", { type: "number", min: 1, max: 120, value: p.interval_min });
  const gop = el("input", { type: "number", min: 1, max: 240, value: p.gop_phut });
  const workOnly = checkbox("Chỉ nhắc trong giờ làm", p.work_hours_only);
  const start = el("input", { type: "time", value: p.work_start });
  const end = el("input", { type: "time", value: p.work_end });
  const cleared = checkbox("Báo khi đã đọc hết tin", p.notify_when_cleared);
  const shared = el("input", { type: "radio", name: "tpl_mode", value: "shared", checked: p.tpl_mode !== "custom" });
  const custom = el("input", { type: "radio", name: "tpl_mode", value: "custom", checked: p.tpl_mode === "custom" });
  const remind = templateEditor("Tin nhắc", "tpl_remind", p.tpl_remind);
  const clearedTpl = templateEditor("Tin đã đọc hết", "tpl_cleared", p.tpl_cleared);
  const customBox = el("div", {}, remind.node, clearedTpl.node, varsList(ctx.settings.vars));
  const syncMode = () => { customBox.hidden = !custom.checked; };
  shared.addEventListener("change", syncMode);
  custom.addEventListener("change", syncMode);
  syncMode();

  const saveBtn = button("Lưu", () => act(saveBtn, msg, async () => {
    ctx.page = await api("PUT", `/api/pages/${p.id}`, {
      version: ctx.page.version,
      recipient_ids: picks.ids(),
      interval_min: intOrNull(interval),
      gop_phut: intOrNull(gop),
      work_hours_only: workOnly.input.checked,
      work_start: start.value,
      work_end: end.value,
      notify_when_cleared: cleared.input.checked,
      tpl_mode: custom.checked ? "custom" : "shared",
      tpl_remind: remind.get(),
      tpl_cleared: clearedTpl.get(),
    });
    say(msg, "Đã lưu.", "ok");
  }), "primary");

  const tokenInput = el("textarea", { class: "token", placeholder: "Dán token mới của page này", spellcheck: false,
    autocomplete: "off" });
  const tokenMsg = msgBox();
  const tokenHint = el("p", { class: "muted", text: `Token hiện tại: ${p.token.set ? p.token.hint : "chưa có"}` });
  const tokenBtn = button("Đổi token", () => act(tokenBtn, tokenMsg, async () => {
    const t = tokenInput.value.trim();
    if (!t) throw new Error("Chưa dán token.");
    ctx.page = await api("PUT", `/api/pages/${p.id}`, { version: ctx.page.version, token: t });
    tokenInput.value = "";
    tokenHint.textContent = `Token hiện tại: ${ctx.page.token.hint}`;
    say(tokenMsg, "Đã đổi token.", "ok");
  }));
  const delMsg = msgBox();
  const delBtn = button("Xoá page này", () => {
    if (!confirm(`Xoá page “${p.name}”? Thống kê của page cũng bị xoá.`)) return;
    act(delBtn, delMsg, async () => {
      await api("DELETE", `/api/pages/${p.id}`);
      location.hash = ROUTES.overview;
    });
  }, "danger");

  box.replaceChildren(
    el("div", { class: "card" },
      field("Gửi nhắc tới", picks.node, "Chọn nơi nhận Zalo cho page này."),
      field("Nhắc lại mỗi", el("span", {}, interval, " phút"), "Còn tin chưa đọc thì nhắc lại sau mỗi khoảng này (1–120 phút)."),
      field("Gộp tin", el("span", {}, gop, " phút"), "Tin của 1 khách cách nhau dưới khoảng này tính là 1 lượt nhắn."),
      field("Giờ làm", el("div", {}, workOnly.node, el("div", { class: "row" }, "Từ", start, "đến", end))),
      field("Khi hết tin chưa đọc", cleared.node),
      field("Mẫu tin", el("div", { class: "checks" },
        el("label", {}, shared, " Dùng mẫu chung (sửa ở Cài đặt)"),
        el("label", {}, custom, " Mẫu riêng cho page này"))),
      customBox,
      el("div", { class: "row" }, saveBtn), msg),
    el("div", { class: "card" }, el("h3", { text: "Đổi token" }), tokenHint, tokenInput,
      el("div", { class: "row" }, tokenBtn), tokenMsg),
    el("div", { class: "card" }, el("h3", { text: "Xoá page" }),
      el("p", { class: "muted", text: "App ngừng theo dõi page này. Nơi nhận Zalo vẫn giữ lại." }), delBtn, delMsg));
}

async function tabStats(ctx, box) {
  const s = await api("GET", `/api/pages/${ctx.page.id}/stats`);
  const chartBox = el("div");
  const weeksBtn = button("12 tuần", () => showChart("weeks"));
  const monthsBtn = button("6 tháng", () => showChart("months"));
  function showChart(kind) {
    weeksBtn.classList.toggle("primary", kind === "weeks");
    monthsBtn.classList.toggle("primary", kind === "months");
    const items = (s[kind] || []).map((x) => ({
      label: kind === "weeks" ? dayLabel(x.start) : monthLabel(x.start), value: x.value }));
    chartBox.replaceChildren(items.length ? barChart(items) : el("p", { class: "muted", text: "Chưa có số liệu." }));
  }
  const card = (name, value) => el("div", { class: "number" },
    el("div", { class: "value", text: num(value) }), el("div", { class: "name", text: name }));
  box.replaceChildren(el("div", { class: "card" },
    el("div", { class: "numbers" },
      card("Tuần này", s.this_week), card("Tháng này", s.this_month),
      card("TB 4 tuần gần nhất", s.avg_4w), card("TB 3 tháng gần nhất", s.avg_3m)),
    el("p", { class: "small muted", text: SOURCE_LABEL[s.source] || "" }),
    el("div", { class: "row" }, weeksBtn, monthsBtn), chartBox));
  showChart("weeks");
}

async function tabTopics(ctx, box) {
  const p = ctx.page;
  const msg = msgBox();
  const sw = toggleSwitch(p.topics_enabled, async (on, input) => {
    input.disabled = true;
    try {
      ctx.page = await api("PUT", `/api/pages/${p.id}`, { version: ctx.page.version, topics_enabled: on });
      await tabTopics(ctx, box);
    } catch (e) {
      input.checked = !on;
      input.disabled = false;
      if (e.status !== 401) say(msg, e.message, "error");
    }
  }, "Bật/tắt Khách hay hỏi gì");
  const head = el("div", { class: "row" }, sw, el("strong", { text: "Khách hay hỏi gì" }));
  if (!p.topics_enabled) {
    box.replaceChildren(el("div", { class: "card" }, head, msg,
      el("p", { class: "muted", text: "Đang tắt. Bật để app đọc tin khách mỗi ngày một lần và đếm số khách hỏi theo nhóm (đặt bàn, giá, giao hàng…). App không lưu câu nào của khách, chỉ lưu con số." })));
    return;
  }
  let kind = "week";
  const runBtn = button("Đọc tin ngay", () => act(runBtn, msg, async () => {
    await api("POST", `/api/pages/${p.id}/topics/run`);
    say(msg, "Đã xếp lịch đọc tin. Xem lại sau ít phút.", "ok");
  }));
  const weekBtn = button("Theo tuần", () => load("week"));
  const monthBtn = button("Theo tháng", () => load("month"));
  const content = el("div");
  async function load(k) {
    kind = k;
    weekBtn.classList.toggle("primary", kind === "week");
    monthBtn.classList.toggle("primary", kind === "month");
    content.replaceChildren(el("p", { class: "muted", text: "Đang tải…" }));
    try {
      showTopics(await api("GET", `/api/pages/${p.id}/topics?kind=${kind}`));
    } catch (e) {
      if (e.status !== 401) content.replaceChildren(el("p", { class: "msg error", text: e.message }));
    }
  }
  function showTopics(data) {
    const note = data.note ? el("div", { class: "banner", text: data.note }) : null;
    const periods = (data.periods || []).slice().sort((a, b) => String(b.start).localeCompare(String(a.start)));
    if (!periods.length) {
      content.replaceChildren(note || "", el("p", { class: "muted",
        text: "Chưa có số liệu. App đọc tin khách của các ngày đã qua mỗi ngày một lần. Bấm “Đọc tin ngay” để thử." }));
      return;
    }
    const select = el("select", {}, periods.map((x, i) => el("option", { value: String(i),
      text: kind === "week" ? `Tuần từ ${dayLabel(x.start)}` : `Tháng ${monthLabel(x.start)}` })));
    const periodBox = el("div");
    const showPeriod = () => {
      const x = periods[Number(select.value)] || periods[0];
      const topics = (x.topics || []).slice().sort((a, b) => b.count - a.count);
      periodBox.replaceChildren(
        el("p", { text: `Tổng: ${num(x.total)} khách nhắn · Không rõ nhóm: ${num(x.khac)} khách` }),
        topics.length ? hbarChart(topics.map((t) => ({ label: t.topic, value: t.count })))
          : el("p", { class: "muted", text: "Chưa có câu hỏi nào khớp nhóm." }));
    };
    select.addEventListener("change", showPeriod);
    content.replaceChildren(note || "", el("div", { class: "row" }, select), periodBox);
    showPeriod();
  }
  box.replaceChildren(el("div", { class: "card" }, head,
    el("div", { class: "row" }, weekBtn, monthBtn, el("span", { class: "spacer" }), runBtn), msg, content,
    el("p", { class: "small muted" }, "Sửa nhóm từ khoá ở mục ", el("a", { href: ROUTES.keywords, text: "Từ khoá" }), ".")));
  await load(kind);
}

const TABS = { settings: tabSettings, stats: tabStats, topics: tabTopics };

// ------------------------------------------------------------------ #/noi-nhan

async function viewRecipients(route, seq) {
  const [list, listen] = await Promise.all([api("GET", "/api/recipients"), api("GET", "/api/zalo/listen")]);
  if (seq !== renderSeq) return;
  if (!list.some((r) => r.id === selectedRecipient)) selectedRecipient = list.length ? list[0].id : null;
  const panel = el("div", { class: "card" });
  const items = list.map((r) => {
    const item = el("div", { class: "list-item", tabIndex: 0 },
      el("span", { text: recipientName(r) }),
      el("span", { class: "tag", text: r.is_group ? "nhóm" : "cá nhân" }));
    const pick = () => {
      selectedRecipient = r.id;
      listBox.querySelectorAll(".list-item").forEach((n) => n.classList.remove("selected"));
      item.classList.add("selected");
      showPanel(r);
    };
    item.addEventListener("click", pick);
    item.addEventListener("keydown", (e) => { if (e.key === "Enter") pick(); });
    if (r.id === selectedRecipient) item.classList.add("selected");
    return item;
  });
  const listBox = el("div", { class: "card" }, el("h3", { text: "Danh sách" }),
    items.length ? items : el("p", { class: "muted", text: "Chưa có nơi nhận. Bấm “Lấy ID” bên dưới." }));

  function showPanel(r) {
    const msg = msgBox();
    const label = el("input", { type: "text", class: "wide", value: r.label, maxLength: 60, placeholder: "Tên gợi nhớ" });
    const renameBtn = button("Đổi tên", () => act(renameBtn, msg, async () => {
      await api("PUT", `/api/recipients/${r.id}`, { version: r.version, label: label.value });
      render();
    }));
    const testBtn = button("Gửi thử", () => act(testBtn, msg, async () => {
      const res = await api("POST", `/api/recipients/${r.id}/test`);
      if (res.ok) say(msg, "Đã gửi tin thử. Xem trên Zalo.", "ok");
      else say(msg, res.error, "error");
    }));
    const delBtn = button("Xoá", () => {
      if (!confirm(`Xoá nơi nhận “${recipientName(r)}”? Các page sẽ không gửi tới đây nữa.`)) return;
      act(delBtn, msg, async () => {
        await api("DELETE", `/api/recipients/${r.id}`);
        selectedRecipient = null;
        render();
      });
    }, "danger");
    panel.replaceChildren(
      el("h3", { text: recipientName(r) }),
      el("p", { class: "muted small", text: `${r.is_group ? "Nhóm" : "Cá nhân"} · Chat ID …${String(r.chat_id).slice(-6)}` }),
      el("p", { class: "label", text: "Nhận tin của:" }),
      r.pages.length
        ? el("ul", {}, r.pages.map((pg) => el("li", {}, el("a", { href: `${ROUTES.page}${pg.id}`, text: pg.name }))))
        : el("p", { class: "muted", text: "Chưa nhận tin của page nào. Chọn ở trang của page (Cài đặt → Gửi nhắc tới)." }),
      field("Tên gợi nhớ", el("div", { class: "row" }, label, renameBtn)),
      el("div", { class: "row" }, testBtn, el("span", { class: "spacer" }), delBtn),
      msg);
  }
  if (selectedRecipient !== null) showPanel(list.find((r) => r.id === selectedRecipient));
  else panel.append(el("p", { class: "muted", text: "Chọn một nơi nhận để xem chi tiết." }));

  // --- Lấy ID: nghe bot Zalo 2 phút
  const listenMsg = msgBox();
  const found = el("div");
  const listenState = el("p", { class: "muted" });
  const listenBtn = button("Lấy ID", () => act(listenBtn, listenMsg, async () => {
    showListen(await api("POST", "/api/zalo/listen"));
    poll();
  }), "primary");
  function showListen(st) {
    listenBtn.disabled = st.listening;
    listenState.textContent = st.listening ? `Đang nghe… còn ${st.seconds_left} giây.` : "";
    if (st.error) say(listenMsg, st.error, "error");
    found.replaceChildren(...st.found.map((f) => {
      const rowMsg = msgBox();
      const addBtn = button("Thêm", () => act(addBtn, rowMsg, async () => {
        await api("POST", "/api/recipients", { chat_id: f.chat_id, label: f.sender, is_group: f.group });
        render();
      }), "primary");
      return el("div", { class: "list-item" },
        el("span", {}, el("strong", { text: f.sender }), ` (${f.group ? "nhóm" : "cá nhân"}) `,
          el("span", { class: "muted", text: f.text ? `“${f.text}”` : "" })),
        f.known ? el("span", { class: "tag ok", text: "Đã có" }) : addBtn, rowMsg);
    }));
  }
  function poll() {
    stopTimers();
    every(2000, async () => {
      if (seq !== renderSeq) return;
      try {
        const st = await api("GET", "/api/zalo/listen");
        showListen(st);
        if (!st.listening) stopTimers();
      } catch (e) {
        stopTimers();
      }
    });
  }
  showListen(listen);
  if (listen.listening) poll();

  app.replaceChildren(el("div", {},
    el("h1", { text: "Nơi nhận Zalo" }),
    el("p", { class: "muted", text: "Mỗi nơi nhận là 1 người hoặc 1 nhóm Zalo đã nhắn cho bot. Bấm vào để xem nơi đó nhận tin của page nào." }),
    el("div", { class: "split" }, listBox, panel),
    el("div", { class: "card" }, el("h3", { text: "Lấy ID nơi nhận mới" }),
      el("p", { text: "Bấm “Lấy ID”, rồi trong 2 phút nhắn 1 tin bất kỳ cho bot Zalo (từ điện thoại, hoặc trong nhóm có bot)." }),
      el("div", { class: "row" }, listenBtn, listenState), listenMsg, found)));
}

// ------------------------------------------------------------------ #/tu-khoa

function topicLabel(topic) {
  return topic === SKIP_TOPIC ? "Bỏ qua (không đếm)" : topic;
}

async function viewKeywords(route, seq) {
  const [dict, terms] = await Promise.all([api("GET", "/api/topics/keywords"), api("GET", "/api/topics/unclassified?limit=100")]);
  if (seq !== renderSeq) return;
  const topics = dict.topics || [];
  const countable = topics.filter((t) => t.topic !== SKIP_TOPIC).map((t) => t.topic);

  const termMsg = msgBox();
  const termRows = terms.map((t) => {
    const select = el("select", {}, el("option", { value: "", text: "Chọn nhóm…" }),
      countable.map((name) => el("option", { value: name, text: name })));
    const assignBtn = button("Đưa vào nhóm", () => act(assignBtn, termMsg, async () => {
      if (!select.value) throw new Error("Chọn nhóm trước.");
      await api("POST", "/api/topics/assign", { term: t.term, topic: select.value });
      render();
    }));
    const ignoreBtn = button("Bỏ qua", () => act(ignoreBtn, termMsg, async () => {
      await api("POST", "/api/topics/ignore", { phrase: t.term });
      render();
    }), "link");
    return el("tr", {},
      el("td", { text: t.term }), el("td", { class: "num", text: String(t.count) }),
      el("td", { class: "hide-sm", text: dayLabel(t.last_day) }),
      el("td", {}, el("div", { class: "row" }, select, assignBtn, ignoreBtn)));
  });

  const dictMsg = msgBox();
  const topicCards = topics.map((t) => {
    const input = el("input", { type: "text", placeholder: "Thêm cụm từ", maxLength: 100 });
    const addBtn = button("Thêm", () => act(addBtn, dictMsg, async () => {
      await api("POST", "/api/topics/keywords", { topic: t.topic, phrase: input.value });
      render();
    }));
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") addBtn.click(); });
    return el("div", {},
      el("h3", { text: topicLabel(t.topic) }),
      el("div", { class: "chips" }, t.phrases.map((ph) => el("span", { class: "chip" }, ph,
        button("×", () => act(null, dictMsg, async () => {
          await api("DELETE", "/api/topics/keywords", { topic: t.topic, phrase: ph });
          render();
        }))))),
      el("div", { class: "row" }, input, addBtn));
  });
  const newTopic = el("input", { type: "text", placeholder: "Tên nhóm mới", maxLength: 60 });
  const newPhrase = el("input", { type: "text", placeholder: "Cụm từ đầu tiên", maxLength: 100 });
  const newBtn = button("Tạo nhóm", () => act(newBtn, dictMsg, async () => {
    await api("POST", "/api/topics/keywords", { topic: newTopic.value, phrase: newPhrase.value });
    render();
  }));

  const fileInput = el("input", { type: "file", accept: ".csv,text/csv" });
  const importMsg = msgBox();
  const importBtn = button("Nhập", () => act(importBtn, importMsg, async () => {
    const file = fileInput.files[0];
    if (!file) throw new Error("Chọn file CSV trước.");
    const r = await api("POST", "/api/topics/import", undefined, await file.arrayBuffer());
    const errs = (r.errors || []).length ? ` Dòng lỗi: ${r.errors.join(", ")}.` : "";
    say(importMsg, `Đã thêm ${r.added} cụm từ, bỏ qua ${r.skipped}.${errs}`, "ok");
    setTimeout(render, 1500);
  }));

  app.replaceChildren(el("div", {},
    el("h1", { text: "Từ khoá – khách hay hỏi gì" }),
    el("p", { class: "muted", text: "App xếp câu hỏi của khách vào nhóm theo các cụm từ dưới đây. Sửa xong chỉ áp dụng cho tin về sau." }),
    el("div", { class: "card" }, el("h2", { text: "Từ chưa phân loại" }),
      terms.length
        ? el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Từ" }), el("th", { class: "num", text: "Số lần" }),
          el("th", { class: "hide-sm", text: "Gần nhất" }), el("th", { text: "" }))), el("tbody", {}, termRows))
        : el("p", { class: "muted", text: "Chưa có từ nào." }),
      termMsg),
    el("div", { class: "card" }, el("h2", { text: "Nhóm từ khoá" }), dictMsg,
      topicCards.length ? topicCards : el("p", { class: "muted", text: "Chưa có nhóm nào." }),
      el("h3", { text: "Thêm nhóm mới" }), el("div", { class: "row" }, newTopic, newPhrase, newBtn)),
    el("div", { class: "card" }, el("h2", { text: "Excel" }),
      el("div", { class: "row" },
        el("a", { class: "button", href: "/api/topics/export.csv?what=keywords", download: "tu-khoa.csv", text: "Xuất từ khoá" }),
        el("a", { class: "button", href: "/api/topics/export.csv?what=unclassified", download: "tu-chua-phan-loai.csv",
          text: "Xuất từ chưa phân loại" })),
      field("Nhập từ file Excel (CSV: cột nhóm, cột cụm từ)", el("div", { class: "row" }, fileInput, importBtn)),
      importMsg)));
}

// ------------------------------------------------------------------ #/cai-dat

async function viewSettings(route, seq) {
  const s = await api("GET", "/api/settings");
  if (seq !== renderSeq) return;
  const msg = msgBox();
  const station = el("input", { type: "text", class: "wide", value: s.station_name, maxLength: 40 });
  const remind = templateEditor("Tin nhắc", "tpl_remind", s.tpl_remind);
  const cleared = templateEditor("Tin đã đọc hết", "tpl_cleared", s.tpl_cleared);
  const notify = checkbox("Báo Zalo khi bật, tắt hoặc thoát app", s.notify_app_state);
  const autostart = checkbox("Tự mở app cùng Windows", s.autostart_windows);
  const saveBtn = button("Lưu", () => act(saveBtn, msg, async () => {
    await api("PUT", "/api/settings", {
      version: s.version, station_name: station.value, tpl_remind: remind.get(), tpl_cleared: cleared.get(),
      notify_app_state: notify.input.checked, autostart_windows: autostart.input.checked,
    });
    render();
  }), "primary");

  const tokenMsg = msgBox();
  const tokenInput = el("textarea", { class: "token", placeholder: "Dán token bot Zalo", spellcheck: false, autocomplete: "off" });
  const tokenSave = button("Lưu token", () => act(tokenSave, tokenMsg, async () => {
    const t = tokenInput.value.trim();
    if (!t) throw new Error("Chưa dán token.");
    await api("PUT", "/api/settings", { version: s.version, zalo_token: t });
    render();
  }), "primary");
  const tokenEdit = el("div", { hidden: true }, tokenInput, el("div", { class: "row" }, tokenSave), tokenMsg);
  const tokenOpen = button("Đổi", () => {
    tokenEdit.hidden = false;
    tokenOpen.hidden = true;
    tokenInput.focus();
  });

  app.replaceChildren(el("div", {},
    el("h1", { text: "Cài đặt chung" }),
    el("div", { class: "card" },
      field("Tên trạm", station, "Hiện ở dòng cuối tin bật/tắt/thoát: 🏠 Trạm: …  (tối đa 40 ký tự)"),
      field("Token bot Zalo", el("div", {},
        el("div", { class: "row" }, el("span", { text: s.zalo_token.set ? `Đã có (${s.zalo_token.hint})` : "Chưa có" }), tokenOpen),
        tokenEdit))),
    el("div", { class: "card" }, el("h2", { text: "Mẫu tin chung" }),
      el("p", { class: "muted", text: "Dùng cho mọi page chọn “mẫu chung”." }),
      remind.node, cleared.node, varsList(s.vars)),
    el("div", { class: "card" }, notify.node, el("br"), autostart.node),
    el("div", { class: "row" }, saveBtn), msg));
}

// ------------------------------------------------------------------ #/nhat-ky

async function viewLog(route, seq) {
  const state = await api("GET", "/api/state");
  if (seq !== renderSeq) return;
  const filter = el("select", {}, el("option", { value: "", text: "Tất cả page" }),
    (state.pages || []).map((p) => el("option", { value: String(p.id), text: p.name })));
  const rows = el("div");
  const msg = msgBox();
  async function load() {
    try {
      const q = filter.value ? `?page_id=${encodeURIComponent(filter.value)}` : "";
      const lines = await api("GET", `/api/log${q}`);
      rows.replaceChildren(...(lines.length ? lines.slice().reverse().map((r) =>
        el("div", { class: `log-row ${r.level}` },
          el("span", { class: "at", text: dateTime(r.at) }), el("span", { class: "text", text: r.text })))
        : [el("p", { class: "muted", text: "Chưa có dòng nào." })]));
    } catch (e) {
      if (e.status !== 401) say(msg, e.message, "error");
    }
  }
  filter.addEventListener("change", load);
  app.replaceChildren(el("div", {},
    el("h1", { text: "Nhật ký" }),
    el("div", { class: "row" }, filter, button("Tải lại", load)),
    msg, el("div", { class: "card" }, rows)));
  await load();
}

// ------------------------------------------------------------------ định tuyến theo #hash

const VIEWS = {
  overview: viewOverview, addPage: viewAddPage, page: viewPage, recipients: viewRecipients,
  keywords: viewKeywords, settings: viewSettings, log: viewLog,
};

function parseRoute() {
  const hash = location.hash || ROUTES.overview;
  const pageMatch = hash.match(/^#\/page\/(\d+)$/);
  if (pageMatch) return { name: "page", id: Number(pageMatch[1]) };
  for (const [name, value] of Object.entries(ROUTES)) {
    if (name !== "page" && hash === value) return { name };
  }
  return { name: "overview" };
}

async function render() {
  if (stopped) return;
  stopTimers();
  const route = parseRoute();
  const seq = ++renderSeq;
  document.querySelectorAll("#nav a[data-route]").forEach((a) =>
    a.classList.toggle("active", a.dataset.route === NAV_OF_ROUTE[route.name]));
  try {
    await VIEWS[route.name](route, seq);
  } catch (e) {
    if (seq === renderSeq && e.status !== 401) showViewError(e);
  }
}

window.addEventListener("hashchange", render);
render();
