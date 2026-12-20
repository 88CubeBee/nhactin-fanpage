"use strict";
/*
 * Nhắc tin Fanpage – giao diện web (một file, không thư viện, không bước build).
 *
 * An toàn:
 * - Mọi nội dung hiển thị đi qua document.createElement + textContent (dữ liệu không bao giờ thành HTML).
 * - Không gán style nội tuyến; trạng thái hiển thị bằng classList / thuộc tính hidden.
 * - Mọi yêu cầu đi qua MỘT hàm api(): luôn gửi "X-Requested-With: nhactin" (server từ chối lệnh sửa thiếu header này).
 * - 409 "stale" → thanh báo "Tải lại"; 401 → màn hình "mở lại từ icon lá cờ ở khay".
 *
 * Bố cục file: hằng số → gọi API → dựng phần tử → khối giao diện dùng chung → biểu đồ → bot/nơi nhận → mẫu tin
 * → từng màn hình (#/, #/them-page, #/page/{id}[/tab], #/noi-nhan, #/tu-khoa, #/cai-dat, #/nhat-ky) → định tuyến.
 */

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
/** Thẻ trong trang của một page: đuôi #hash → tên thẻ. Đuôi rỗng = "Tổng quan". */
const PAGE_TABS = { "": "overview", "chu-de": "topics", "cai-dat": "settings" };
const PAGE_TAB_LABEL = { overview: "Tổng quan", topics: "Khách hay hỏi gì", settings: "Cài đặt page" };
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
const SKIP_TOPIC = "_bỏ qua";
const EXISTS_PAGE = "Page này đã có trong danh sách";
const PREVIEW_HINT = "Tên page và tên hiển thị là thật; giờ và số khách là ví dụ.";
const ATTR_OK = /^(aria-[a-z]+|role|data-[a-z-]+)$/;

const app = document.getElementById("app");
const bannerArea = document.getElementById("banner");
let renderSeq = 0;
let stopped = false;
let timers = [];
/** Trang page đang mở: đổi thẻ trong cùng page thì chỉ đổi thẻ, không tải lại cả trang. */
let pageView = null;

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
  if (res.ok) {
    if (path === "/api/state" && data) {
      setTabIcon(data.tray_state);
      setUpdateDot(data.app && data.app.update);
    }
    return data;
  }
  const code = (data && data.code) || "";
  if (res.status === 401) showGone();
  if (res.status === 409 && code === "stale") {
    showStale();
    throw new ApiError(409, code, STALE_TEXT);
  }
  throw new ApiError(res.status, code, (data && data.error) || "Có lỗi, thử lại.");
}

// ------------------------------------------------------------------ icon lá cờ trên tab (cùng màu icon khay)

const TAB_ICONS = { off: "/favicon-off.svg", unread: "/favicon-unread.svg", error: "/favicon-unread.svg" };
const TAB_ICON_DEFAULT = "/favicon.svg";

/** tray_state của /api/state (off | ok | unread | error) → icon cờ xám / đỏ / cam, giống icon ở khay. */
function setTabIcon(trayState) {
  const icon = document.querySelector('link[rel="icon"]');
  const want = TAB_ICONS[trayState] || TAB_ICON_DEFAULT;
  if (icon && icon.getAttribute("href") !== want) icon.href = want;
}

// ------------------------------------------------------------------ dấu hiệu "có bản mới" (nhỏ, không chặn việc gì)

/** Chấm nhỏ cạnh mục "Cài đặt" trên menu. update = app.update của /api/state (null: đang dùng bản mới nhất hoặc
 *  đã tắt kiểm tra bản mới → không có chấm). */
function setUpdateDot(update) {
  const navItem = document.querySelector('#nav a[data-route="cai-dat"]');
  if (!navItem) return;
  const old = navItem.querySelector(".nav-dot");
  const label = update ? `Có bản mới ${update.version}` : "";
  if (old && old.title === label) return;
  if (old) old.remove();
  if (update) navItem.append(el("span", { class: "nav-dot", title: label, attrs: { role: "img", "aria-label": label } }));
}

/** Bấm "có bản X" / "Xem thay đổi": tới Cài đặt → khối Bản mới (đang ở Cài đặt thì chỉ cuộn tới). */
let scrollToUpdates = false;
function goToUpdates(ev) {
  const block = document.getElementById("ban-moi");
  if (location.hash === ROUTES.settings && block) {
    ev.preventDefault();
    block.scrollIntoView({ block: "start" });
    return;
  }
  scrollToUpdates = true; // viewSettings cuộn tới khối Bản mới khi dựng xong
}

/** Dòng phiên bản: "v2.1.0"; có bản mới thì "v2.1.0 · có bản 2.3.0", bấm vào là tới khối Bản mới. */
function versionLine(appInfo) {
  const current = `v${appInfo.version}`;
  if (!appInfo.update) return el("span", { text: current });
  return el("a", { href: ROUTES.settings, class: "version-link", text: `${current} · có bản ${appInfo.update.version}`,
    events: { click: goToUpdates } });
}

/** Thay đổi của từng bản mới hơn (mới nhất trên cùng): số bản, câu tóm tắt, các tiêu đề thay đổi, link GitHub. */
function releaseNotes(releases) {
  return (releases || []).map((r) => {
    const notes = r.notes || {};
    const items = notes.items || [];
    return el("article", { class: "release" },
      el("h3", { text: r.version }),
      notes.summary ? el("p", { text: notes.summary }) : null,
      items.length ? el("ul", {}, items.map((t) => el("li", { text: t }))) : null,
      el("a", { href: r.url, target: "_blank", rel: "noopener", text: "Xem đủ trên GitHub ↗" }));
  });
}

// ------------------------------------------------------------------ tải và cài bản mới (chỉ khi người dùng bấm)

const INSTALL_BUSY = ["downloading", "verifying", "installing", "restarting"];
/** Lỗi mà bấm cài lại không giúp được (bản mới đã nằm sẵn ở chỗ exe, hoặc cần người dùng tự xử lý). Bản mới không
 *  mở lên (launch / no_restart) thì app đã trả bản cũ về chỗ → vẫn bấm thử lại được. */
const INSTALL_DONE_CODES = ["kept_new", "swap_broken", "installed"];
/** Hỏi tiến độ lỗi liên tiếp chừng này lần (khi chưa tới bước mở bản mới) → thôi chờ, báo mất kết nối. */
const INSTALL_POLL_FAILS = 5;
/** Bản đang mở lên thay app này: tab này sắp mất kết nối/phiên cũ → báo "đang mở bản mới" thay vì "phiên hết". */
let restartingTo = null;

function restartedText(version) {
  return `Bản ${version} tự mở giao diện trong một tab mới. Có thể đóng tab này. ` +
    "Không thấy tab mới: bấm icon lá cờ ở khay, chọn “Mở giao diện”.";
}

function installText(st) {
  switch (st.state) {
    case "downloading": return `Đang tải bản ${st.version}… ${st.percent}%`;
    case "verifying": return "Đang kiểm tra file tải về…";
    case "installing": return `Đang cài bản ${st.version}…`;
    case "restarting": return `Đang mở bản ${st.version}: app tắt rồi tự mở lại, giao diện mới mở trong tab mới.`;
    default: return st.error || "Chưa cài được.";
  }
}

/**
 * Khối "Tải và cài bản X" trong Cài đặt → Bản mới. appInfo = app của /api/state (can_install, install).
 * Bản chạy từ mã nguồn: chỉ ghi chú. Bấm nút → hộp xác nhận của app → POST /api/update/install → hỏi tiến độ
 * mỗi giây qua /api/state. Lỗi: câu dễ hiểu + link tải tay. Trả { node, setReleases(releases) }.
 */
function installBlock(appInfo) {
  const node = el("div", { class: "install" });
  let releases = [];
  let last = appInfo.install || null;
  let poll = null;
  let fails = 0;

  function stopPoll() {
    if (poll) clearInterval(poll);
    poll = null;
  }

  function progressView(st) {
    const busy = INSTALL_BUSY.includes(st.state);
    return [
      el("p", { class: busy ? "msg" : "msg error", role: "status", attrs: { "aria-live": "polite" }, text: installText(st) }),
      busy ? el("progress", { max: 100, value: st.state === "downloading" ? st.percent : 100,
        attrs: { "aria-label": "Tiến độ tải và cài" } }) : null,
      !busy && st.manual_url ? el("p", {}, el("a", { href: st.manual_url, target: "_blank", rel: "noopener",
        text: "Tải tay ở GitHub ↗" })) : null,
    ];
  }

  function installButton(rel) {
    const btn = button(`Tải và cài bản ${rel.version}`, async () => {
      const ok = await askConfirm({ title: `Tải và cài bản ${rel.version}?`, ok: "Tải và cài",
        text: `App sẽ tải bản ${rel.version} từ GitHub và kiểm tra file. Đúng thì app tắt rồi tự mở lại bằng bản ` +
          `${rel.version}; page, nơi nhận và cài đặt giữ nguyên. App vẫn nhắc tin trong lúc tải, chỉ ngừng vài giây lúc mở lại.` });
      if (!ok) return;
      btn.disabled = true;
      try {
        const r = await api("POST", "/api/update/install", { version: rel.version });
        follow(r.install);
      } catch (e) {
        if (e.status === 401) return;
        if (e.code === "busy") {  // đã bấm ở tab khác: hiện tiến độ của lượt đang chạy
          const s = await api("GET", "/api/state").catch(() => null);
          if (s && s.app.install) {
            follow(s.app.install);
            return;
          }
        }
        draw({ state: "error", version: rel.version, code: e.code, error: e.message, manual_url: rel.url });
      }
    }, "primary");
    return btn;
  }

  function draw(st) {
    last = st;
    const latest = releases[0];
    if (!latest && !st) {
      node.replaceChildren();
      return;
    }
    if (!appInfo.can_install) {
      node.replaceChildren(el("p", { class: "small muted",
        text: "Nút “Tải và cài” chỉ có ở bản exe (app này đang chạy từ mã nguồn): dùng “Cách lên bản mới”." }));
      return;
    }
    const busy = st && INSTALL_BUSY.includes(st.state);
    const done = st && INSTALL_DONE_CODES.includes(st.code);
    let action = null;
    if (latest && !latest.asset) {
      action = el("p", { class: "small muted", text: `Bản ${latest.version} chưa có file cài tự động: dùng “Cách lên bản mới”.` });
    } else if (latest && !busy && !done) {
      action = el("div", { class: "row" }, installButton(latest));
    }
    node.replaceChildren(...[action, ...(st ? progressView(st) : [])].filter(Boolean));
  }

  async function tick() {
    try {
      const s = await api("GET", "/api/state");
      fails = 0;
      const st = s.app.install;
      if (st && st.state === "restarting") restartingTo = st.version;
      draw(st);
      if (!st || !INSTALL_BUSY.includes(st.state)) stopPoll();
    } catch (e) {
      // Bản cũ đã tắt (mất kết nối) → bản mới tự mở tab mới. 401 (phiên cũ hết) đã được api() → showGone() xử lý.
      fails += 1;
      if (restartingTo && fails >= 2) {
        stopPoll();
        showGone(`Đang mở bản ${restartingTo}`, restartedText(restartingTo));
      } else if (!restartingTo && fails >= INSTALL_POLL_FAILS) {
        // app tắt giữa lúc tải/cài: không để thanh tiến độ đứng mãi
        stopPoll();
        draw({ ...(last || {}), state: "error", code: "network", error: e.message });
      }
    }
  }

  function follow(st) {
    draw(st);
    if (st && INSTALL_BUSY.includes(st.state) && !poll) {
      poll = setInterval(tick, 1000);
      timers.push(poll);  // đổi màn hình thì dừng hỏi; quay lại Cài đặt thì hỏi tiếp từ trạng thái của /api/state
    }
  }

  follow(last);
  return {
    node,
    setReleases(list) {
      releases = list || [];
      draw(last);
    },
  };
}

// Mọi lần gọi /api/state đều cập nhật icon; màn hình không tự hỏi trạng thái thì hỏi nhẹ mỗi 15 giây.
setInterval(() => {
  if (!stopped && !document.hidden) api("GET", "/api/state").catch(() => {});
}, 15000);

// ------------------------------------------------------------------ dựng phần tử (chỉ textContent)

function append(node, children) {
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(typeof child === "string" || typeof child === "number" ? String(child) : child);
  }
  return node;
}

/** props: class, text, events, attrs (chỉ aria-*, role, data-*), còn lại gán thẳng thuộc tính DOM. */
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (/^on/i.test(key)) throw new Error("dùng events, không gán hàm on…");
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key === "events") for (const [ev, fn] of Object.entries(value)) node.addEventListener(ev, fn);
    else if (key === "attrs") {
      for (const [name, v] of Object.entries(value)) {
        if (!ATTR_OK.test(name)) throw new Error(`thuộc tính không cho phép: ${name}`);
        node.setAttribute(name, String(v));
      }
    } else node[key] = value;
  }
  return append(node, children);
}

function button(text, click, cls) {
  return el("button", { type: "button", class: cls, text, events: { click } });
}

function link(text, href) {
  return el("a", { href, text });
}

function msgBox() {
  return el("p", { class: "msg", role: "status", attrs: { "aria-live": "polite" } });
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
  return { input, node: el("label", { class: "check" }, input, " " + label) };
}

/**
 * Hộp xác nhận ngay trong trang (thay confirm() của trình duyệt). Trả về Promise<true|false>.
 * items: các dòng cần liệt kê (vd cụm từ sắp xoá). danger: nút đỏ, con trỏ đặt sẵn ở "Huỷ" cho an toàn.
 * Esc, nút Huỷ hoặc bấm ra ngoài hộp đều tính là Huỷ. cancel: false → hộp thông báo chỉ có một nút.
 */
function askConfirm({ title, text, items, ok = "Đồng ý", danger = false, cancel = true }) {
  return new Promise((resolve) => {
    const okBtn = el("button", { type: "button", class: danger ? "danger solid" : "primary", text: ok });
    const cancelBtn = cancel ? el("button", { type: "button", text: "Huỷ" }) : null;
    const dlg = el("dialog", { class: "modal", attrs: { "aria-label": title } },
      el("div", { class: "modal-body" },
        el("h2", { class: danger ? "modal-title warn" : "modal-title", text: title }),
        text ? el("p", { class: "modal-text", text }) : null,
        items && items.length ? el("ul", { class: "modal-list" }, items.map((x) => el("li", { text: x }))) : null,
        el("div", { class: "modal-actions" }, cancelBtn, okBtn)));
    const done = (answer) => { dlg.close(); dlg.remove(); resolve(answer); };
    okBtn.addEventListener("click", () => done(true));
    if (cancelBtn) cancelBtn.addEventListener("click", () => done(false));
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); done(false); });
    dlg.addEventListener("click", (e) => { if (e.target === dlg) done(false); });
    document.body.append(dlg);
    dlg.showModal();
    (danger && cancelBtn ? cancelBtn : okBtn).focus();
  });
}

/** Công tắc; `offConfirm` ({title, text}) hỏi lại trước khi TẮT – bấm Huỷ thì công tắc giữ nguyên. */
function toggleSwitch(checked, change, title, offConfirm) {
  const input = el("input", { type: "checkbox", checked: !!checked, title, attrs: { "aria-label": title } });
  input.addEventListener("change", async () => {
    if (!input.checked && offConfirm) {
      input.checked = true;  // giữ trạng thái bật trong lúc hỏi
      if (!(await askConfirm({ ok: "Tắt", danger: true, ...offConfirm }))) return;
      input.checked = false;
    }
    change(input.checked, input);
  });
  return el("label", { class: "switch", title }, input, el("span", { class: "knob" }));
}

/** Công tắc bật/tắt theo dõi một page (dùng ở Tổng quan và đầu trang page). */
function pageSwitch(p, msg, onDone) {
  return toggleSwitch(p.enabled, async (on, input) => {
    input.disabled = true;
    try {
      const r = await api("POST", `/api/pages/${p.id}/enabled`, { enabled: on });
      if (on && r && r.running === false) {
        say(msg, `${p.name}: chưa chạy được. ${r.status_text || ""} App sẽ tự thử lại.`, "error");
      } else {
        say(msg, "");
      }
      if (onDone) onDone(on);
    } catch (e) {
      input.checked = !on;
      if (e.status !== 401) say(msg, e.message, "error");
    } finally {
      input.disabled = false;
    }
  }, `Bật/tắt theo dõi ${p.name}`, { title: `Tắt theo dõi “${p.name}”?`,
    text: "App sẽ KHÔNG nhắc tin chưa đọc của page này cho tới khi bật lại." });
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
  const [, m, d] = String(start).split("-");
  return d && m ? `${d}/${m}` : String(start);
}

/** "2026-12-08" → "08/12–14/12" (tuần thứ Hai → Chủ nhật). */
function weekRange(start) {
  const [y, m, d] = String(start).split("-").map(Number);
  if (!y || !m || !d) return String(start);
  const end = new Date(Date.UTC(y, m - 1, d + 6));
  const two = (n) => String(n).padStart(2, "0");
  return `${two(d)}/${two(m)}–${two(end.getUTCDate())}/${two(end.getUTCMonth() + 1)}`;
}

function periodLabel(kind, start) {
  if (kind === "week") return `Tuần ${weekRange(start)}`;
  const [y, m] = String(start).split("-");
  return m ? `Tháng ${Number(m)}/${String(y).slice(2)}` : String(start);
}

/** Thứ Hai của tuần hiện tại theo giờ máy, dạng yyyy-mm-dd. */
function currentMonday() {
  const now = new Date();
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7));
  const two = (n) => String(n).padStart(2, "0");
  return `${monday.getFullYear()}-${two(monday.getMonth() + 1)}-${two(monday.getDate())}`;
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

// ------------------------------------------------------------------ khối giao diện dùng chung

/** Hàng điều khiển: bộ lọc bên trái, nút thao tác bên phải (dưới 560px thao tác xuống hàng riêng). */
function toolbar(filters, actions) {
  return el("div", { class: "toolbar" },
    el("div", { class: "toolbar-filters" }, filters || []),
    actions && actions.length ? el("div", { class: "toolbar-actions" }, actions) : null);
}

/** Nút lọc dạng phân đoạn: options = [[value, label]]; nút đang chọn có aria-pressed=true. */
function segmented(options, value, onChange, label) {
  const buttons = {};
  const node = el("div", { class: "seg", attrs: { role: "group", "aria-label": label || "Chọn" } });
  const set = (v) => {
    Object.entries(buttons).forEach(([k, b]) => b.setAttribute("aria-pressed", String(k === v)));
  };
  for (const [v, text] of options) {
    buttons[v] = button(text, () => {
      set(v);
      onChange(v);
    });
    node.append(buttons[v]);
  }
  set(value);
  return node;
}

/** Trạng thái trống: biểu tượng · tiêu đề · một dòng · một thao tác. */
function emptyState({ icon, title, text, action, warn }) {
  return el("div", { class: warn ? "empty-state warn" : "empty-state" },
    icon ? el("div", { class: "icon", text: icon, attrs: { "aria-hidden": "true" } }) : null,
    el("div", { class: "title", text: title }),
    text ? el("p", { class: "text", text }) : null,
    action || null);
}

function cardHead(title, ...right) {
  return el("div", { class: "card-head" }, el("h2", { text: title }),
    right.length ? el("div", { class: "card-actions" }, right) : null);
}

function note(text) {
  return el("p", { class: "note", text });
}

function statusPill(status, extraClass) {
  const st = status || "off";
  return el("span", { class: `status status-${st}${extraClass ? " " + extraClass : ""}`, text: STATUS_LABEL[st] || st });
}

/** Thanh lưu dính đáy form: báo "Có thay đổi chưa lưu" khi người dùng sửa. */
function saveBar(saveBtn, msg) {
  const dirtyText = el("span", { class: "dirty-text", text: "Có thay đổi chưa lưu", hidden: true });
  const node = el("div", { class: "save-bar" }, dirtyText, msg || null, el("span", { class: "spacer" }), saveBtn);
  let dirty = false;
  return {
    node,
    markDirty() {
      dirty = true;
      dirtyText.hidden = false;
      node.classList.add("dirty");
    },
    markClean() {
      dirty = false;
      dirtyText.hidden = true;
      node.classList.remove("dirty");
    },
    isDirty: () => dirty,
  };
}

/** Mọi input/change trong `container` (kể cả sự kiện tự phát có bubbles) → đánh dấu chưa lưu. */
function watchDirty(container, bar) {
  container.addEventListener("input", () => bar.markDirty());
  container.addEventListener("change", () => bar.markDirty());
}

/** Khung giống tin Zalo: tên bot + bong bóng tin. */
function zaloPreview(text, botName) {
  const bubble = el("div", { class: "bubble", text: text || "" });
  const node = el("div", { class: "zalo-preview", attrs: { "aria-label": "Tin Zalo sẽ gửi" } },
    el("div", { class: "bot-name", text: `🤖 ${botName || "Bot Zalo"}` }), bubble);
  return { node, set: (t) => { bubble.textContent = t || ""; } };
}

// ------------------------------------------------------------------ xếp hạng chủ đề

/** Danh sách xếp hạng chủ đề bằng HTML (chữ tự xuống dòng, đọc được trên điện thoại). */
function rankList(topics) {
  const top = Math.max(1, ...topics.map((t) => Number(t.count) || 0));
  return el("ol", { class: "rank-list" }, topics.map((t, i) => el("li", {},
    el("span", { class: "rank", text: String(i + 1) }),
    el("span", { class: "name", text: t.topic }),
    el("span", { class: "count", text: `${num(t.count)} khách` }),
    el("progress", { max: top, value: Number(t.count) || 0, attrs: { "aria-label": `${t.topic}: ${num(t.count)} khách` } }))));
}

// ------------------------------------------------------------------ bot Zalo và nơi nhận

/*
 * Nhiều bot Zalo (/api/bots: {id, name, id_hint, set, recipients}, không bao giờ có token).
 * Mỗi nơi nhận thuộc một bot (recipient.bot_id); tin tới nơi nhận nào thì bot của nơi đó gửi.
 */

/** Tên ngắn của bot (khung tin Zalo): tên, không có thì mã che, không có nữa thì "Bot số N"; không có bot: "Bot Zalo". */
function botLabel(bot) {
  if (!bot) return "Bot Zalo";
  return bot.name || (bot.id_hint ? `Bot ${bot.id_hint}` : `Bot số ${bot.id}`);
}

function botText(bot) {
  if (bot && bot.name) return `Bot “${bot.name}”${bot.id_hint ? ` (${bot.id_hint})` : ""}`;
  return botLabel(bot);
}

/** Một dòng nói bot nào gửi tin; chưa có bot hoặc bot chưa có token thì là cảnh báo. */
function botLine(bot, tail) {
  if (!bot || !bot.set) {
    return el("p", { class: "bot-line warn" },
      bot ? `⚠ ${botText(bot)} chưa có token – chưa gửi được tin. ` : "⚠ Chưa có bot Zalo – chưa gửi được tin. ",
      link("Mở Cài đặt →", ROUTES.settings));
  }
  return el("p", { class: "bot-line", text: `🤖 ${botText(bot)}${tail ? " " + tail : ""}` });
}

function botById(bots, id) {
  return bots.find((b) => b.id === id) || null;
}

/** Chia các mục theo bot (thứ tự bot), bỏ bot không có mục nào: [{bot, items}]. botIdOf(mục) → bot_id. */
function groupByBot(bots, items, botIdOf) {
  return bots.map((bot) => ({ bot, items: items.filter((it) => botIdOf(it) === bot.id) }))
    .filter((g) => g.items.length);
}

/** Bot hiện trên khung xem trước tin: bot của nơi nhận đầu tiên đã chọn, không có thì bot đầu tiên. */
function previewBot(bots, recipients, chosenIds) {
  const first = recipients.find((r) => chosenIds.includes(r.id));
  return (first && botById(bots, first.bot_id)) || bots[0] || null;
}

function recipientIcon(r) {
  return r.is_group ? "👥" : "👤";
}

function recipientType(r) {
  return r.is_group ? "Nhóm" : "Cá nhân";
}

/** Loại tin một nơi nhận được từ một page (theo cờ của page). */
function recipientKinds(pg) {
  return ["Nhắc tin chưa đọc", pg.notify_when_cleared ? "Đã đọc hết" : null,
    pg.topics_enabled ? "Báo cáo tuần" : null, "Báo lỗi"].filter(Boolean);
}

/**
 * Ô chọn nơi nhận (Thêm page, Cài đặt page), chia nhóm theo bot. currentPageId: không đếm page đang sửa vào
 * "đang nhận N page". Trả {node, ids()}.
 */
function recipientPicker(recipients, chosen, bots, currentPageId) {
  const boxes = recipients.map((r) => {
    const input = el("input", { type: "checkbox", checked: chosen.includes(r.id) });
    const others = (r.pages || []).filter((pg) => pg.id !== currentPageId).length;
    const use = others ? `đang nhận ${others} page${currentPageId ? " khác" : ""}` : "chưa nhận page nào khác";
    const node = el("label", {}, input,
      el("span", { class: "pick-main" },
        el("span", { class: "pick-name", text: `${recipientIcon(r)} ${recipientName(r)}` }),
        el("span", { class: "small muted", text: `${recipientType(r)} · ${currentPageId || others ? use : "chưa nhận page nào"}` })));
    return { id: r.id, botId: r.bot_id, input, node };
  });
  const groups = groupByBot(bots, boxes, (b) => b.botId);
  const node = el("div", { class: "picker" },
    bots.length ? null : botLine(null),
    boxes.length
      ? groups.map((g) => el("div", { class: "pick-group" },
        botLine(g.bot, "gửi tới nơi bạn chọn:"),
        el("div", { class: "pick-list" }, g.items.map((b) => b.node))))
      : emptyState({ icon: "👥", title: "Chưa có nơi nhận Zalo", text: "Thêm người hoặc nhóm Zalo nhận tin nhắc (thêm sau cũng được).",
        action: link("+ Thêm nơi nhận mới", ROUTES.recipients) }),
    boxes.length ? el("p", { class: "small" }, link("+ Thêm nơi nhận mới", ROUTES.recipients)) : null);
  return { node, ids: () => boxes.filter((b) => b.input.checked).map((b) => b.id) };
}

// ------------------------------------------------------------------ mẫu tin (Cài đặt page và Cài đặt chung)

/** Giá trị ví dụ của từng biến (một lần gọi xem trước cho cả bảng biến), nhớ theo page. */
const varExampleCache = new Map();
function varExamples(vars, pageId) {
  const key = String(pageId || "");
  if (!varExampleCache.has(key)) {
    const names = Object.keys(vars || {});
    const body = { tpl: names.map((v) => `{${v}}`).join("\n"), key: "tpl_remind" };
    if (pageId) body.page_id = pageId;
    varExampleCache.set(key, api("POST", "/api/templates/preview", body)
      .then((r) => Object.fromEntries(names.map((n, i) => [n, String(r.text || "").split("\n")[i] || ""])))
      .catch(() => ({})));
  }
  return varExampleCache.get(key);
}

/**
 * Một khối mẫu tin, luôn có khung xem trước tin Zalo thật.
 * - mode "shared" (chỉ ở Cài đặt page): hiện mẫu chung đã điền tên page thật, không có ô sửa.
 * - mode "custom": ô sửa (không bao giờ trống), bảng biến bấm để chèn, nút "Dùng lại mẫu mặc định".
 * get(): "" khi nội dung trùng mẫu mặc định (để sau này đổi mặc định vẫn áp dụng); chưa sửa gì thì trả lại giá trị gốc.
 */
function templateBlock({ title, key, pageId, mode, customValue, sharedValue, defaults, vars, botName, allowShared, varsOpen }) {
  const def = (defaults && defaults[key]) || "";
  const sharedText = sharedValue || def;
  const original = customValue || "";
  let touched = false;
  let current = mode;
  const area = el("textarea", { value: original || sharedText, attrs: { "aria-label": title }, spellcheck: false });
  const preview = zaloPreview("", botName);
  const warn = el("p", { class: "msg error", role: "status" });
  let wait = null;

  async function refresh() {
    const tpl = current === "custom" ? area.value : sharedText;
    const body = { tpl, key };
    if (pageId) body.page_id = pageId;
    try {
      const r = await api("POST", "/api/templates/preview", body);
      preview.set(r.text);
      warn.textContent = current === "custom" && r.unknown_vars.length
        ? `⚠ Biến không có: ${r.unknown_vars.map((v) => `{${v}}`).join(", ")} (sẽ giữ nguyên chữ)` : "";
    } catch (e) {
      if (e.status !== 401) warn.textContent = e.message;
    }
  }
  const later = () => {
    clearTimeout(wait);
    wait = setTimeout(refresh, 400);
  };
  area.addEventListener("input", () => {
    touched = true;
    later();
  });

  function insert(text) {
    area.focus();
    area.setRangeText(text, area.selectionStart, area.selectionEnd, "end");
    area.dispatchEvent(new Event("input", { bubbles: true }));
  }
  const resetBtn = button("Dùng lại mẫu mặc định", () => {
    area.value = def;
    area.dispatchEvent(new Event("input", { bubbles: true }));
  }, "link");

  const varRows = Object.entries(vars || {}).map(([name, desc]) => {
    const example = el("td", { class: "hide-sm muted" });
    const row = el("tr", {},
      el("td", {}, el("code", { text: `{${name}}` })),
      el("td", { text: desc }),
      example,
      el("td", {}, button("Chèn", () => insert(`{${name}}`), "link")));
    return { name, example, row };
  });
  varExamples(vars, pageId).then((ex) => varRows.forEach((v) => { v.example.textContent = ex[v.name] || ""; }));
  const varTable = el("details", { class: "vars", open: varsOpen !== false },
    el("summary", { text: "Biến dùng được – bấm để chèn" }),
    el("table", { class: "var-table" },
      el("thead", {}, el("tr", {}, el("th", { text: "Biến" }), el("th", { text: "Ý nghĩa" }),
        el("th", { class: "hide-sm", text: "Ví dụ" }), el("th", { text: "" }))),
      el("tbody", {}, varRows.map((v) => v.row))));

  const sharedLine = el("p", { class: "muted" }, "Đang dùng mẫu chung. ", link("Sửa mẫu chung →", ROUTES.settings));
  const editor = el("div", { class: "tpl-editor" }, area,
    el("div", { class: "row" }, resetBtn), warn, varTable);
  const previewCol = el("div", { class: "tpl-preview" },
    el("div", { class: "small label", text: "Tin Zalo sẽ gửi (giờ và số là ví dụ)" }),
    preview.node, el("p", { class: "hint", text: PREVIEW_HINT }));
  const grid = el("div", { class: "tpl-grid" }, editor, previewCol);
  const node = el("div", { class: "tpl-block" }, el("h3", { text: title }), allowShared ? sharedLine : null, grid);

  function setMode(m) {
    current = m;
    sharedLine.hidden = m !== "shared";
    editor.hidden = m !== "custom";
    grid.classList.toggle("single", m !== "custom");
    refresh();
  }
  setMode(mode);
  return {
    node,
    setMode,
    get() {
      if (!touched) return original;
      return area.value.trim() === def.trim() ? "" : area.value;
    },
  };
}

// ------------------------------------------------------------------ #/ Tổng quan

function pageCard(p, msg) {
  const status = p.status || "off";
  const waiting = p.khach === null || p.khach === undefined ? "–" : String(p.khach);
  return el("li", { class: `page-card st-${status}` },
    el("a", { class: "page-card-main", href: `${ROUTES.page}${p.id}` },
      el("span", { class: "pc-name", text: p.name }),
      el("span", { class: "pc-status" }, statusPill(status),
        p.status_text ? el("span", { class: "status-text", text: p.status_text }) : null),
      el("span", { class: "pc-kpi" },
        el("span", { class: "value", text: waiting }), el("span", { class: "name", text: "khách chờ" })),
      el("span", { class: "pc-next small muted", text: p.enabled && p.next_run ? `lần tới ${hhmm(p.next_run)}` : "" })),
    el("div", { class: "pc-switch" }, pageSwitch(p, msg)));
}

function overviewSummary(pages) {
  const waiting = pages.reduce((n, p) => n + (Number(p.khach) || 0), 0);
  const unread = pages.filter((p) => (Number(p.khach) || 0) > 0).length;
  const on = pages.filter((p) => p.enabled).length;
  return `${waiting} khách đang chờ · ${unread} page có tin chưa đọc · ${on}/${pages.length} page đang theo dõi`;
}

function overviewList(state, msg) {
  const pages = state.pages || [];
  if (!pages.length) {
    return el("div", { class: "card" }, emptyState({ icon: "📄", title: "Dán token để thêm page đầu tiên",
      text: "Mỗi page cần một token. Token chỉ lưu trên máy này.",
      action: el("div", { class: "row center" }, button("+ Thêm page", () => { location.hash = ROUTES.addPage; }, "primary"),
        el("a", { href: HELP_URL, target: "_blank", rel: "noopener", text: "Chưa biết lấy token? Xem Hướng dẫn" })) }));
  }
  return el("div", {},
    el("p", { class: "summary", text: overviewSummary(pages) }),
    el("ul", { class: "page-list" }, pages.map((p) => pageCard(p, msg))));
}

/** Một dòng nhỏ "Có bản mới" ở Tổng quan (app tự hỏi GitHub mỗi ngày; null = đang dùng bản mới nhất hoặc đã tắt
 *  kiểm tra). Thay đổi chi tiết nằm ở Cài đặt → Bản mới. */
function updateNote(appInfo) {
  if (!appInfo.update) return null;
  return el("p", { class: "update-note" }, `🆕 Có bản mới ${appInfo.update.version}. `,
    el("a", { href: ROUTES.settings, text: "Xem thay đổi", events: { click: goToUpdates } }));
}

async function viewOverview(route, seq) {
  const state = await api("GET", "/api/state");
  if (seq !== renderSeq) return;
  const msg = msgBox();
  const banners = el("div", {}, updateNote(state.app), (state.app.banners || []).map((b) => el("div", { class: "banner", text: b })));
  const list = el("div", {}, overviewList(state, msg));
  const addBtn = button("+ Thêm page", () => { location.hash = ROUTES.addPage; }, "primary");
  addBtn.hidden = !(state.pages || []).length;
  app.replaceChildren(el("div", {},
    el("div", { class: "page-head" },
      el("div", {}, el("h1", { text: "Tổng quan" }),
        el("p", { class: "muted" }, state.app.station ? `Tên hiển thị: ${state.app.station} · ` : "", versionLine(state.app))),
      addBtn),
    banners, msg, list));
  // Hỏi lại mỗi 3 giây: chỉ thay danh sách, giữ nguyên thông báo (lỗi bật/tắt không bị xoá mất).
  every(3000, async () => {
    if (document.hidden || stopped || seq !== renderSeq) return;
    if (list.contains(document.activeElement) && document.activeElement.closest(".switch")) return;
    try {
      const fresh = await api("GET", "/api/state");
      if (seq !== renderSeq) return;
      list.replaceChildren(overviewList(fresh, msg));
      addBtn.hidden = !(fresh.pages || []).length;
    } catch (e) {
      /* lỗi tạm: lần hỏi sau sẽ thử lại; 401/409 đã được api() xử lý */
    }
  });
}

async function quitApp() {
  if (!(await askConfirm({ title: "Thoát hẳn app?", text: "App sẽ KHÔNG còn nhắc tin chưa đọc cho mọi page. Nơi nhận Zalo được báo app đã thoát.", ok: "Thoát hẳn", danger: true }))) return;
  try {
    await api("POST", "/api/app/quit");
  } catch (e) {
    if (e.status !== 401) await askConfirm({ title: "Chưa thoát được app", text: e.message, ok: "Đóng", cancel: false });
    return;
  }
  showGone("Đã thoát app", "App không còn nhắc tin. Muốn chạy lại: bấm đúp file NhacTinFanpage.exe.");
}

// ------------------------------------------------------------------ #/them-page

async function viewAddPage(route, seq) {
  const [recipients, bots] = await Promise.all([api("GET", "/api/recipients"), api("GET", "/api/bots")]);
  if (seq !== renderSeq) return;
  const token = el("textarea", { class: "token", placeholder: "Dán token của page vào đây", spellcheck: false,
    autocomplete: "off", attrs: { "aria-label": "Token của page" } });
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
    const lines = el("ul", { class: "check-lines" },
      el("li", { text: r.can_read_inbox ? "✔ Đọc được hộp thư" : "✖ Chưa đọc được hộp thư" }));
    const card = el("div", { class: "card" },
      el("h2", { text: `✔ ${r.name}` }), lines,
      el("p", { class: "small muted", text: `Page ID: ${r.fb_page_id}` }),
      r.problems.map((p) => el("p", { class: "msg error", text: p })));
    result.append(card);
    if (r.problems.includes(EXISTS_PAGE)) return;
    const picks = recipientPicker(recipients, [], bots, null);
    const addMsg = msgBox();
    const addBtn = button("Thêm page này", () => act(addBtn, addMsg, async () => {
      const page = await api("POST", "/api/pages", { token: t, recipient_ids: picks.ids() });
      location.hash = `${ROUTES.page}${page.id}`;
    }), "primary");
    checkBtn.classList.remove("primary");
    result.append(el("div", { class: "card" }, el("h2", { text: "3. Chọn nơi nhận" }), picks.node,
      el("div", { class: "row" }, addBtn), addMsg));
    addBtn.scrollIntoView({ block: "nearest" });
  }

  app.replaceChildren(el("div", {},
    el("p", {}, link("← Tổng quan", ROUTES.overview)),
    el("h1", { text: "Thêm page" }),
    el("p", { class: "muted", text: "1. Dán token → 2. Kiểm tra → 3. Chọn nơi nhận → Thêm page này" }),
    el("div", { class: "card" },
      el("h2", { text: "1. Dán token của page" }),
      token,
      el("p", { class: "hint", text: "Token chỉ lưu trên máy này. Không gửi cho ai." }),
      el("div", { class: "row" }, checkBtn,
        el("a", { href: HELP_URL, target: "_blank", rel: "noopener", text: "Cách lấy token" })),
      msg),
    result));
  token.focus();
}

// ------------------------------------------------------------------ #/page/{id}[/chu-de|/cai-dat]

async function viewPage(route, seq) {
  const [page, recipients, settings, state, bots] = await Promise.all([
    api("GET", `/api/pages/${route.id}`), api("GET", "/api/recipients"), api("GET", "/api/settings"),
    api("GET", "/api/state"), api("GET", "/api/bots")]);
  if (seq !== renderSeq) return;
  const ctx = { page, recipients, settings, bots, seq, live: findLive(state, page.id), liveHook: null, dirty: null };
  const headMsg = msgBox();
  const tabBody = el("div", { attrs: { role: "tabpanel" } });
  const tabButtons = {};
  const tabBar = el("div", { class: "tabs", attrs: { role: "tablist", "aria-label": "Mục của page" } },
    Object.entries(PAGE_TAB_LABEL).map(([k, label]) => {
      tabButtons[k] = el("button", { type: "button", text: label, attrs: { role: "tab", "aria-selected": "false" },
        events: { click: () => { location.hash = pageHash(page.id, k); } } });
      return tabButtons[k];
    }));

  // --- đầu trang: tên, trạng thái sống, công tắc theo dõi, Kiểm tra ngay
  const pill = el("span");
  const statusText = el("span", { class: "status-text inline" });
  const sw = el("span", { class: "head-switch" });
  const paintHead = () => {
    const live = ctx.live || { status: page.enabled ? "ok" : "off", enabled: page.enabled };
    pill.replaceChildren(statusPill(live.status, "status-pill"));
    statusText.textContent = live.status_text || "";
    const input = sw.querySelector("input");
    if (!input) sw.append(el("span", { class: "small", text: "Theo dõi" }),
      // Bật/tắt làm tăng version của page → lấy lại page để lần Lưu ở Cài đặt page không bị báo "đã thay đổi".
      pageSwitch({ id: page.id, name: page.name, enabled: live.enabled }, headMsg, async () => {
        try {
          ctx.page = await api("GET", `/api/pages/${page.id}`);
        } catch (e) {
          /* lần Lưu sau sẽ báo nếu thật sự lệch */
        }
      }));
    else if (document.activeElement !== input && !input.disabled) input.checked = !!live.enabled;
  };
  const checkBtn = button("Kiểm tra ngay", () => act(checkBtn, headMsg, async () => {
    await api("POST", `/api/pages/${page.id}/check-now`);
    say(headMsg, "Đã yêu cầu kiểm tra. Số mới hiện sau ít giây.", "ok");
  }));
  paintHead();

  async function showTab(name) {
    if (ctx.dirty && ctx.dirty() && !(await askConfirm({ title: "Bỏ thay đổi chưa lưu?", text: "Cài đặt page có thay đổi chưa bấm Lưu. Rời đi thì mất các thay đổi đó.", ok: "Bỏ thay đổi", danger: true }))) {
      history.replaceState(null, "", pageHash(page.id, pageView.tab));
      return;
    }
    pageView.tab = name;
    ctx.liveHook = null;
    ctx.dirty = null;
    Object.entries(tabButtons).forEach(([k, b]) => {
      b.classList.toggle("active", k === name);
      b.setAttribute("aria-selected", String(k === name));
    });
    // Màn hình hẹp: thanh thẻ cuộn ngang → kéo thẻ đang chọn vào tầm nhìn.
    tabBar.scrollLeft = Math.max(0, tabButtons[name].offsetLeft - tabBar.offsetLeft - 16);
    tabBody.replaceChildren(el("p", { class: "muted", text: "Đang tải…" }));
    try {
      await TABS[name](ctx, tabBody);
    } catch (e) {
      if (e.status !== 401) tabBody.replaceChildren(el("p", { class: "msg error", text: e.message }));
    }
  }
  pageView = { id: page.id, seq, tab: route.tab, showTab };

  app.replaceChildren(el("div", {},
    el("p", {}, link("← Tổng quan", ROUTES.overview)),
    el("div", { class: "card page-header" },
      el("div", { class: "card-head" }, el("h1", { text: page.name }), sw),
      el("div", { class: "row" }, pill, statusText, el("span", { class: "spacer" }), checkBtn),
      headMsg),
    tabBar, tabBody));

  // Hỏi trạng thái mỗi 3 giây: chỉ sửa đầu trang và thẻ "Khách đang chờ" tại chỗ, không dựng lại cả trang.
  every(3000, async () => {
    if (document.hidden || stopped || seq !== renderSeq) return;
    try {
      const fresh = findLive(await api("GET", "/api/state"), page.id);
      if (seq !== renderSeq || !fresh) return;
      ctx.live = fresh;
      paintHead();
      if (ctx.liveHook) ctx.liveHook(fresh);
    } catch (e) {
      /* thử lại lần sau */
    }
  });
  await showTab(route.tab);
}

function findLive(state, id) {
  return ((state && state.pages) || []).find((p) => p.id === id) || null;
}

function pageHash(id, tab) {
  const suffix = Object.keys(PAGE_TABS).find((k) => PAGE_TABS[k] === tab) || "";
  return `${ROUTES.page}${id}${suffix ? "/" + suffix : ""}`;
}

// --- thẻ "Tổng quan" của page

async function tabOverview(ctx, box) {
  const p = ctx.page;
  const grid = el("div", { class: "ov-grid" });
  box.replaceChildren(grid);

  // Khách đang chờ (cập nhật tại chỗ theo vòng hỏi 3 giây)
  const khach = el("span", { class: "value" });
  const luot = el("span", { class: "value" });
  const when = el("p", { class: "small muted" });
  const offNote = note("Đang tắt – bật “Theo dõi” ở trên để app kiểm tra tin.");
  const paintWaiting = (live) => {
    const v = (x) => (x === null || x === undefined ? "–" : String(x));
    khach.textContent = v(live && live.khach);
    luot.textContent = v(live && live.luot);
    const parts = [];
    if (live && live.checked_at) parts.push(`Kiểm tra lúc ${hhmm(live.checked_at)}`);
    if (live && live.enabled && live.next_run) parts.push(`lần tới ${hhmm(live.next_run)}`);
    when.textContent = parts.join(" · ");
    offNote.hidden = !!(live && live.enabled);
  };
  paintWaiting(ctx.live);
  ctx.liveHook = paintWaiting;
  grid.append(el("section", { class: "card" }, cardHead("Khách đang chờ"),
    el("div", { class: "kpis" },
      el("div", { class: "kpi" }, khach, el("span", { class: "name", text: "khách chờ trả lời" })),
      el("div", { class: "kpi" }, luot, el("span", { class: "name", text: "lượt nhắn chưa đọc" }))),
    when, offNote));

  const topicsCard = el("section", { class: "card" }, cardHead("Khách hay hỏi gì"), el("p", { class: "muted", text: "Đang tải…" }));
  grid.append(topicsCard, sendToCard(ctx));

  const topics = p.topics_enabled ? await api("GET", `/api/pages/${p.id}/topics?kind=week`).catch((e) => e) : null;
  if (ctx.seq !== renderSeq) return;
  fillTopicsCard(topicsCard, topics, ctx, box);
}

/** Kỳ nên hiện ở thẻ tóm tắt: tuần mới nhất, hoặc tuần trước nếu tuần này chưa có tin nào. */
function latestPeriod(periods) {
  const list = periods || [];
  const last = list[list.length - 1];
  const prev = list[list.length - 2];
  if (last && !last.total && prev && prev.total) return prev;
  return last || null;
}

function fillTopicsCard(card, data, ctx, box) {
  const p = ctx.page;
  const more = el("p", { class: "small" }, link("Xem chi tiết →", pageHash(p.id, "topics")));
  if (!p.topics_enabled) {
    const msg = msgBox();
    const onBtn = button("Bật đếm chủ đề", () => act(onBtn, msg, async () => {
      ctx.page = await api("PUT", `/api/pages/${p.id}`, { version: ctx.page.version, topics_enabled: true });
      await tabOverview(ctx, box);
    }), "primary");
    card.replaceChildren(cardHead("Khách hay hỏi gì"),
      emptyState({ icon: "💬", title: "Chưa bật đếm chủ đề",
        text: "Bật lên, mỗi ngày app đếm khách hỏi theo nhóm (đặt bàn, giá…).", action: onBtn }), msg);
    return;
  }
  if (data instanceof Error) {
    card.replaceChildren(cardHead("Khách hay hỏi gì"), el("p", { class: "msg error", text: data.message }));
    return;
  }
  const period = latestPeriod(data && data.periods);
  if (!period || !period.total) {
    card.replaceChildren(cardHead("Khách hay hỏi gì"),
      emptyState({ icon: "🕓", title: "Chưa có số liệu tuần này", text: "App đọc tin các ngày đã qua, mỗi ngày 1 lần." }), more);
    return;
  }
  const label = period.start === currentMonday() ? "Tuần này (đến hôm qua)" : periodLabel("week", period.start);
  const topics = (period.topics || []).slice().sort((a, b) => b.count - a.count).slice(0, 5);
  card.replaceChildren(cardHead(`Khách hay hỏi gì · ${label}`),
    topics.length ? rankList(topics) : el("p", { class: "muted", text: "Chưa câu nào khớp nhóm." }),
    el("p", { class: "small muted", text: `${num(period.total)} khách nhắn · ${num(period.khac)} chưa rõ nhóm` }), more);
}

function sendToCard(ctx) {
  const p = ctx.page;
  const mine = ctx.recipients.filter((r) => (p.recipient_ids || []).includes(r.id));
  const how = `Nhắc mỗi ${p.interval_min} phút · ${p.work_hours_only ? `Giờ làm ${p.work_start}–${p.work_end}` : "Nhắc cả ngày"}`
    + (p.carry_over_until ? ` · Nhắc cả tin từ hôm qua tới ${p.carry_over_until}` : "");
  const edit = el("p", { class: "small" }, link("Sửa cài đặt →", pageHash(p.id, "settings")));
  if (!mine.length) {
    return el("section", { class: "card" }, cardHead("Gửi nhắc tới"),
      emptyState({ icon: "⚠", warn: true, title: "Chưa có nơi nhận", text: "Page sẽ không nhắc được.",
        action: el("a", { class: "button primary", href: pageHash(p.id, "settings"), text: "Chọn nơi nhận" }) }));
  }
  return el("section", { class: "card" }, cardHead("Gửi nhắc tới"),
    groupByBot(ctx.bots, mine, (r) => r.bot_id).map((g) => el("div", { class: "pick-group" },
      botLine(g.bot, "gửi tới:"),
      el("ul", { class: "chips" }, g.items.map((r) => el("li", { class: "chip", text: `${recipientIcon(r)} ${recipientName(r)}` }))))),
    el("p", { class: "small muted", text: how }), edit);
}

// --- thẻ "Khách hay hỏi gì"

async function tabTopics(ctx, box) {
  const p = ctx.page;
  const msg = msgBox();
  const setEnabled = async (on, btn) => act(btn, msg, async () => {
    ctx.page = await api("PUT", `/api/pages/${p.id}`, { version: ctx.page.version, topics_enabled: on });
    await tabTopics(ctx, box);
  });
  const sw = toggleSwitch(p.topics_enabled, async (on, input) => {
    input.disabled = true;
    const ok = await setEnabled(on, null);
    if (ok === undefined && ctx.page.topics_enabled !== on) {
      input.checked = !on;
      input.disabled = false;
    }
  }, "Bật/tắt đếm chủ đề", { title: `Tắt “Khách hay hỏi gì” cho “${p.name}”?`,
    text: "App thôi đọc và đếm tin khách của page này." });
  const head = cardHead("Khách hay hỏi gì",
    el("span", { class: "small muted", text: p.topics_enabled ? "Đang bật" : "Đang tắt" }), sw);
  if (!p.topics_enabled) {
    const onBtn = button("Bật đếm chủ đề", () => setEnabled(true, onBtn), "primary");
    box.replaceChildren(el("section", { class: "card" }, head, msg,
      emptyState({ icon: "💬", title: "Chưa bật đếm chủ đề",
        text: "Bật lên, mỗi ngày app đọc tin khách của hôm trước và đếm theo nhóm (đặt bàn, giá…). Không lưu câu chữ của khách.",
        action: onBtn })));
    return;
  }
  let kind = "week";
  const runBtn = button("Đọc tin ngay", () => act(runBtn, msg, async () => {
    await api("POST", `/api/pages/${p.id}/topics/run`);
    say(msg, "Đang đọc tin đến hết hôm qua, số liệu tự cập nhật sau vài giây. Tin nhắn hôm nay được đếm sau 0 giờ đêm nay.", "ok");
    setTimeout(() => load(kind), 5000);
  }));
  const select = el("select", { attrs: { "aria-label": "Chọn kỳ" } });
  const noteBox = el("div");
  const content = el("div");
  let periods = [];

  function showPeriod() {
    const x = periods[Number(select.value)] || periods[0];
    const topics = (x.topics || []).slice().sort((a, b) => b.count - a.count);
    const what = kind === "week" ? "Tuần này" : "Tháng này";
    if (!x.total) {
      content.replaceChildren(emptyState({ icon: "🕓", title: `${x === periods[0] ? what : "Kỳ này"} chưa có tin khách` }));
      return;
    }
    const summary = el("p", { class: "summary",
      text: `${num(x.total)} khách nhắn · ${num(x.total - x.khac)} hỏi theo nhóm · ${num(x.khac)} chưa rõ nhóm` });
    if (!topics.length) {
      content.replaceChildren(summary, emptyState({ icon: "🔎", title: "Chưa câu nào khớp nhóm",
        text: `Có ${num(x.total)} khách nhắn nhưng chưa khớp từ khoá.`,
        action: el("a", { class: "button", href: ROUTES.keywords, text: "Thêm từ khoá" }) }));
      return;
    }
    content.replaceChildren(summary, rankList(topics),
      el("p", { class: "small muted" }, "Thiếu nhóm? Sửa từ khoá ở mục ", link("Từ khoá →", ROUTES.keywords)));
  }
  select.addEventListener("change", showPeriod);

  async function load(k) {
    kind = k;
    content.replaceChildren(el("p", { class: "muted", text: "Đang tải…" }));
    let data;
    try {
      data = await api("GET", `/api/pages/${p.id}/topics?kind=${kind}`);
    } catch (e) {
      if (e.status !== 401) content.replaceChildren(el("p", { class: "msg error", text: e.message }));
      return;
    }
    noteBox.replaceChildren(data.note ? note(`ℹ ${data.note}`) : "");
    periods = (data.periods || []).slice().sort((a, b) => String(b.start).localeCompare(String(a.start)));
    select.replaceChildren(...periods.map((x, i) => el("option", { value: String(i), text: periodLabel(kind, x.start) })));
    select.hidden = !periods.length;
    if (!periods.length || periods.every((x) => !x.total)) {
      content.replaceChildren(emptyState({ icon: "🕓", title: "Chưa có số liệu",
        text: "App đếm tin của các ngày đã qua (đến hết hôm qua), mỗi ngày 1 lần. Tin nhắn hôm nay được đếm sau 0 giờ đêm nay.", action: button("Đọc tin ngay", () => runBtn.click()) }));
      return;
    }
    showPeriod();
  }

  box.replaceChildren(el("section", { class: "card" }, head,
    toolbar([segmented([["week", "Theo tuần"], ["month", "Theo tháng"]], kind, load, "Theo tuần hoặc tháng"), select], [runBtn]),
    el("p", { class: "small muted", text: "Số liệu tính đến hết hôm qua. Tin nhắn hôm nay được đếm sau 0 giờ đêm nay." }),
    msg, noteBox, content));
  await load(kind);
}

// --- thẻ "Cài đặt page"

async function tabSettings(ctx, box) {
  const p = ctx.page;
  const s = ctx.settings;
  const msg = msgBox();
  const picks = recipientPicker(ctx.recipients, p.recipient_ids || [], ctx.bots, p.id);
  const interval = el("input", { type: "number", min: 1, max: 120, value: p.interval_min, attrs: { "aria-label": "Nhắc lại mỗi (phút)" } });
  const gop = el("input", { type: "number", min: 1, max: 240, value: p.gop_phut, attrs: { "aria-label": "Gộp tin nhắn liền nhau (phút)" } });
  const workOnly = checkbox("Chỉ nhắc trong giờ làm", p.work_hours_only);
  const start = el("input", { type: "time", value: p.work_start, attrs: { "aria-label": "Giờ bắt đầu" } });
  const end = el("input", { type: "time", value: p.work_end, attrs: { "aria-label": "Giờ kết thúc" } });
  const hours = el("div", { class: "row indent" }, "Từ", start, "đến", end);
  const syncHours = () => { hours.hidden = !workOnly.input.checked; };
  workOnly.input.addEventListener("change", syncHours);
  syncHours();
  // Nhắc tin tồn qua đêm: "" = tắt; bật thì trước giờ này vẫn nhắc tin chưa đọc từ hôm qua.
  const carryOn = checkbox("Nhắc cả tin chưa đọc từ hôm qua, tới", !!p.carry_over_until);
  const carryAt = el("input", { type: "time", value: p.carry_over_until || "10:00",
    attrs: { "aria-label": "Nhắc tin tồn từ hôm qua tới giờ" } });
  // Giờ làm bắt đầu từ giờ tồn trở đi thì tin tối qua không bao giờ được nhắc: cảnh báo ngay trên form.
  const carryWarn = el("p", { class: "msg error", attrs: { role: "status" } });
  const syncCarry = () => {
    carryAt.disabled = !carryOn.input.checked;
    const clash = carryOn.input.checked && workOnly.input.checked && start.value && carryAt.value
      && start.value >= carryAt.value;
    carryWarn.hidden = !clash;
    carryWarn.textContent = clash ? `Giờ làm bắt đầu lúc ${start.value}, không trước ${carryAt.value}: tin tối qua sẽ không được nhắc. `
      + "Đặt giờ này muộn hơn giờ bắt đầu làm." : "";
  };
  for (const n of [carryOn.input, carryAt, workOnly.input, start]) {
    n.addEventListener("change", syncCarry);
    n.addEventListener("input", syncCarry);
  }
  syncCarry();
  const cleared = checkbox("Báo khi đã đọc hết tin", p.notify_when_cleared);

  // Mẫu tin: chọn mẫu chung / mẫu riêng, luôn thấy tin thật
  const shared = el("input", { type: "radio", name: "tpl_mode", value: "shared", checked: p.tpl_mode !== "custom" });
  const custom = el("input", { type: "radio", name: "tpl_mode", value: "custom", checked: p.tpl_mode === "custom" });
  const botName = botLabel(previewBot(ctx.bots, ctx.recipients, p.recipient_ids || []));
  const common = { pageId: p.id, defaults: s.defaults, vars: s.vars, botName, allowShared: true,
    mode: p.tpl_mode === "custom" ? "custom" : "shared" };
  const remind = templateBlock({ ...common, title: "Tin nhắc (khi còn tin chưa đọc)", key: "tpl_remind",
    customValue: p.tpl_remind, sharedValue: s.tpl_remind });
  const clearedTpl = templateBlock({ ...common, title: "Tin đã đọc hết", key: "tpl_cleared", varsOpen: false,
    customValue: p.tpl_cleared, sharedValue: s.tpl_cleared });
  const clearedNote = note("Tin này chỉ gửi khi bật “Báo khi đã đọc hết tin”.");
  const syncCleared = () => { clearedNote.hidden = cleared.input.checked; };
  cleared.input.addEventListener("change", syncCleared);
  syncCleared();
  const syncMode = () => {
    const m = custom.checked ? "custom" : "shared";
    remind.setMode(m);
    clearedTpl.setMode(m);
  };
  shared.addEventListener("change", syncMode);
  custom.addEventListener("change", syncMode);

  const saveBtn = button("Lưu", () => act(saveBtn, msg, async () => {
    if (carryOn.input.checked && !carryAt.value) {
      say(msg, "Chọn giờ cho mục “Tin chưa đọc từ tối qua”, hoặc bỏ tick.", "error");
      return;
    }
    ctx.page = await api("PUT", `/api/pages/${p.id}`, {
      version: ctx.page.version,
      recipient_ids: picks.ids(),
      interval_min: intOrNull(interval),
      gop_phut: intOrNull(gop),
      work_hours_only: workOnly.input.checked,
      work_start: start.value,
      work_end: end.value,
      carry_over_until: carryOn.input.checked ? carryAt.value : "",
      notify_when_cleared: cleared.input.checked,
      tpl_mode: custom.checked ? "custom" : "shared",
      tpl_remind: remind.get(),
      tpl_cleared: clearedTpl.get(),
    });
    bar.markClean();
    say(msg, "Đã lưu.", "ok");
  }), "primary");
  const bar = saveBar(saveBtn, msg);
  ctx.dirty = bar.isDirty;

  const form = el("div", { class: "form" },
    el("section", { class: "card" }, cardHead("Gửi nhắc tới"), picks.node),
    el("section", { class: "card" }, cardHead("Nhắc thế nào"),
      field("Nhắc lại mỗi", el("span", {}, interval, " phút"), "Còn tin chưa đọc thì nhắc lại sau mỗi khoảng này (1–120 phút)."),
      field("Gộp tin nhắn liền nhau", el("span", {}, gop, " phút"),
        "Tin của 1 khách cách nhau dưới khoảng này tính là 1 lượt nhắn."),
      field("Giờ làm", el("div", {}, workOnly.node, hours)),
      field("Tin chưa đọc từ tối qua", el("div", {}, el("div", { class: "row" }, carryOn.node, carryAt), carryWarn),
        "Khách nhắn tối qua mà chưa ai đọc vẫn được nhắc tới giờ này sáng nay. Tắt thì qua 0 giờ là thôi nhắc tin hôm trước."),
      field("Khi hết tin chưa đọc", cleared.node)),
    el("section", { class: "card" }, cardHead("Mẫu tin"),
      el("div", { class: "checks", attrs: { role: "radiogroup", "aria-label": "Mẫu tin" } },
        el("label", { class: "check" }, shared, " Dùng mẫu chung"),
        el("label", { class: "check" }, custom, " Mẫu riêng cho page này")),
      remind.node, clearedNote, clearedTpl.node),
    bar.node);
  watchDirty(form, bar);

  const tokenInput = el("textarea", { class: "token", placeholder: "Dán token mới của page này", spellcheck: false,
    autocomplete: "off", attrs: { "aria-label": "Token mới" } });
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
  const delBtn = button("Xoá page này", async () => {
    if (!(await askConfirm({ title: `Xoá page “${p.name}”?`, text: "Thống kê của page cũng bị xoá. Không hoàn tác được.", ok: "Xoá page", danger: true }))) return;
    act(delBtn, delMsg, async () => {
      await api("DELETE", `/api/pages/${p.id}`);
      location.hash = ROUTES.overview;
    });
  }, "danger");

  box.replaceChildren(form,
    el("section", { class: "card" }, cardHead("Token"), tokenHint, tokenInput,
      el("p", { class: "small muted", text: `Page ID: ${p.fb_page_id}` }),
      el("div", { class: "row" }, tokenBtn), tokenMsg),
    el("section", { class: "card danger-zone" }, cardHead("Xoá page"),
      el("p", { class: "muted", text: "App ngừng theo dõi page này. Nơi nhận Zalo vẫn giữ lại." }), delBtn, delMsg));
}

const TABS = { overview: tabOverview, topics: tabTopics, settings: tabSettings };

// ------------------------------------------------------------------ #/noi-nhan

function recipientCard(r, notifyAppState) {
  const msg = msgBox();
  const testBtn = button("Gửi thử", () => act(testBtn, msg, async () => {
    const res = await api("POST", `/api/recipients/${r.id}/test`);
    if (res.ok) say(msg, "Đã gửi tin thử. Xem trên Zalo.", "ok");
    else say(msg, res.error, "error");
  }));
  const label = el("input", { type: "text", class: "wide", value: r.label, maxLength: 60, placeholder: "Tên gợi nhớ",
    attrs: { "aria-label": "Tên gợi nhớ" } });
  const renameRow = el("div", { class: "row", hidden: true });
  const actions = el("div", { class: "row" });
  const saveName = button("Lưu tên", () => act(saveName, msg, async () => {
    await api("PUT", `/api/recipients/${r.id}`, { version: r.version, label: label.value });
    render();
  }), "primary");
  const cancel = button("Huỷ", () => {
    label.value = r.label;
    renameRow.hidden = true;
    actions.hidden = false;
  });
  renameRow.append(label, saveName, cancel);
  const renameBtn = button("Đổi tên", () => {
    renameRow.hidden = false;
    actions.hidden = true;
    label.focus();
  });
  const delBtn = button("Xoá", async () => {
    if (!(await askConfirm({ title: `Xoá nơi nhận “${recipientName(r)}”?`, text: "Các page sẽ không gửi tới đây nữa.", ok: "Xoá", danger: true }))) return;
    act(delBtn, msg, async () => {
      await api("DELETE", `/api/recipients/${r.id}`);
      render();
    });
  }, "danger");
  actions.append(testBtn, renameBtn, el("span", { class: "spacer" }), delBtn);
  const pages = r.pages || [];
  return el("li", { class: "card recipient-card" },
    el("div", { class: "card-head" },
      el("h2", { text: `${recipientIcon(r)} ${recipientName(r)}` }),
      el("span", { class: "tag", text: recipientType(r) })),
    pages.length
      ? el("div", {},
        el("p", { class: "label", text: `Nhận tin của ${pages.length} page` }),
        el("ul", { class: "kind-list" }, pages.map((pg) => el("li", {},
          link(pg.name, `${ROUTES.page}${pg.id}`),
          pg.enabled === false ? el("span", { class: "muted", text: " (đang tắt)" }) : null,
          el("span", { class: "kinds", text: ` – ${recipientKinds(pg).join(" · ")}` })))))
      : note("Chưa nhận tin của page nào. Chọn ở trang của page → Cài đặt page → Gửi nhắc tới."),
    notifyAppState && pages.length ? el("p", { class: "small", text: "Tin chung: Bật/tắt/thoát app · Cập nhật" }) : null,
    el("p", { class: "small muted", text: `Mã chat …${String(r.chat_id).slice(-6)}` }),
    msg, actions, renameRow);
}

/**
 * Khối "Thêm nơi nhận" của MỘT bot: nút Bắt đầu tìm (nghe đúng bot này) + các nơi vừa nhắn cho bot này.
 * Mỗi lúc chỉ một bot được nghe: bot khác đang nghe thì nút bị khoá. Trả {node, show(status)}.
 */
function listenPanel(bot, onStart) {
  const msg = msgBox();
  const found = el("ul", { class: "found-list" });
  const state = el("span", { class: "muted" });
  const btn = button("Bắt đầu tìm", () => act(btn, msg, () => onStart(bot)), "primary");
  btn.disabled = !bot.set;
  function show(st) {
    const mine = st.bot_id === bot.id;
    btn.disabled = st.listening || !bot.set;
    state.textContent = st.listening
      ? (mine ? `Đang nghe… còn ${st.seconds_left} giây.` : "Đang tìm bằng bot khác, chờ xong.") : "";
    if (mine && st.error) say(msg, st.error, "error");
    found.replaceChildren(...(mine ? st.found : []).map((f) => {
      const rowMsg = msgBox();
      const addBtn = button("Thêm", () => act(addBtn, rowMsg, async () => {
        await api("POST", "/api/recipients", { chat_id: f.chat_id, label: f.sender, is_group: f.group, bot_id: bot.id });
        render();
      }), "primary");
      return el("li", { class: "found-row" },
        el("span", {}, el("strong", { text: `${f.group ? "👥" : "👤"} ${f.sender}` }),
          el("span", { class: "muted", text: ` · ${f.group ? "Nhóm" : "Cá nhân"}${f.text ? ` · “${f.text}”` : ""}` })),
        f.known ? el("span", { class: "tag ok", text: "Đã có" }) : addBtn, rowMsg);
    }));
  }
  const node = el("div", { class: "listen-panel" },
    el("div", { class: "row" }, btn, state),
    bot.set ? null : el("p", { class: "hint", text: "Bot này chưa có token (nhập ở Cài đặt) nên chưa tìm được." }),
    msg, found);
  return { node, show };
}

async function viewRecipients(route, seq) {
  const [list, listen, settings, bots] = await Promise.all([api("GET", "/api/recipients"), api("GET", "/api/zalo/listen"),
    api("GET", "/api/settings"), api("GET", "/api/bots")]);
  if (seq !== renderSeq) return;

  // --- Thêm nơi nhận: nghe một bot Zalo 2 phút; nơi tìm được thuộc bot đó
  const panels = bots.map((bot) => listenPanel(bot, async (b) => {
    showListen(await api("POST", "/api/zalo/listen", { bot_id: b.id }));
    poll();
  }));
  function showListen(st) {
    panels.forEach((p) => p.show(st));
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

  // --- mỗi bot một nhóm: tiêu đề là bot gửi tin, các nơi nhận của bot, rồi khối Thêm nơi nhận của bot đó
  const groups = bots.map((bot, i) => {
    const mine = list.filter((r) => r.bot_id === bot.id);
    return el("section", { class: "bot-group" },
      el("div", { class: "card-head" }, el("h2", { text: `🤖 Bot gửi tin: ${botText(bot)}` }),
        el("div", { class: "card-actions" }, link("Sửa bot ở Cài đặt →", ROUTES.settings))),
      bot.set ? null : botLine(bot),
      mine.length
        ? el("ul", { class: "cards" }, mine.map((r) => recipientCard(r, settings.notify_app_state)))
        : note("Bot này chưa có nơi nhận. Bấm “Bắt đầu tìm” bên dưới để thêm."),
      el("section", { class: "card" }, cardHead(`Thêm nơi nhận cho ${botLabel(bot)}`), panels[i].node));
  });

  app.replaceChildren(el("div", {},
    el("h1", { text: "Nơi nhận Zalo" }),
    el("p", { class: "muted", text: "Mỗi nơi nhận thuộc một bot Zalo. Tin tới nơi nhận nào thì bot của nơi đó gửi." }),
    bots.length
      ? el("section", { class: "card" }, cardHead("Cách thêm nơi nhận"),
        el("ol", { class: "steps" },
          el("li", { text: "Ở nhóm của bot muốn dùng, bấm “Bắt đầu tìm”." }),
          el("li", { text: "Trong 2 phút, nhắn 1 tin bất kỳ cho ĐÚNG bot đó (hoặc trong nhóm có bot: gõ @, chọn bot, gõ thêm chữ)." }),
          el("li", { text: "Bấm “Thêm” ở dòng hiện ra." })))
      : el("section", { class: "card" }, emptyState({ icon: "🤖", warn: true, title: "Chưa có bot Zalo",
        text: "Thêm bot ở Cài đặt trước, rồi quay lại đây để thêm nơi nhận.",
        action: el("a", { class: "button primary", href: ROUTES.settings, text: "Mở Cài đặt" }) })),
    groups));
}

// ------------------------------------------------------------------ #/tu-khoa

function topicLabel(topic) {
  return topic === SKIP_TOPIC ? "Bỏ qua (không đếm)" : topic;
}

const KW_NEW = "__nhom_moi__";  // khoá của mục "＋ Nhóm mới" trong danh sách nhóm
const kwState = { sel: "", q: "", note: "", pending: [] };

/** Chữ thường, bỏ dấu (đ → d) để "dat ban" tìm ra cả "đặt bàn". */
function kwFold(s) {
  return String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
}

async function viewKeywords(route, seq) {
  const [dict, terms] = await Promise.all([api("GET", "/api/topics/keywords"), api("GET", "/api/topics/unclassified?limit=100")]);
  if (seq !== renderSeq) return;
  const topics = dict.topics || [];
  const countable = topics.filter((t) => t.topic !== SKIP_TOPIC).map((t) => t.topic);

  const termMsg = msgBox();
  const termRows = terms.map((t) => {
    const select = el("select", { attrs: { "aria-label": `Nhóm cho “${t.term}”` } }, el("option", { value: "", text: "Chọn nhóm…" }),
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
    return el("li", { class: "term-row" },
      el("div", { class: "term-main" }, el("strong", { text: t.term }),
        el("span", { class: "small muted", text: ` · ${t.count} lần · gần nhất ${dayLabel(t.last_day)}` })),
      el("div", { class: "term-actions" }, select, assignBtn, ignoreBtn));
  });

  const dictMsg = msgBox();
  if (kwState.note) { say(dictMsg, kwState.note, "error"); kwState.note = ""; }
  // Nhóm và cụm từ xếp A–Z theo tiếng Việt; nhóm "Bỏ qua" luôn ở cuối.
  const byVi = (a, b) => a.localeCompare(b, "vi", { sensitivity: "base" });
  topics.sort((a, b) => (a.topic === SKIP_TOPIC) - (b.topic === SKIP_TOPIC) || byVi(a.topic, b.topic));
  for (const t of topics) t.phrases = t.phrases.slice().sort(byVi);
  // Nhóm đang chọn và chữ đang tìm giữ qua mỗi lần vẽ lại (thêm/xoá cụm từ gọi render()).
  if (kwState.sel !== KW_NEW && !topics.some((t) => t.topic === kwState.sel)) kwState.sel = topics.length ? topics[0].topic : KW_NEW;

  /** Danh sách cụm từ chia cột, đọc từ trên xuống như danh bạ; có chữ cái đầu mỗi khi đổi vần. */
  const phraseList = (topic, phrases) => {
    let letter = "";
    return el("ul", { class: "kw-list" }, phrases.flatMap((ph) => {
      const first = kwFold(ph).charAt(0).toUpperCase();
      const head = first !== letter ? el("li", { class: "kw-letter", text: (letter = first), attrs: { "aria-hidden": "true" } }) : null;
      const item = el("li", { class: "kw-item" }, el("span", { class: "kw-text", text: ph }),
        el("button", { type: "button", class: "chip-x", text: "×", title: "Đưa vào Chờ xoá", attrs: { "aria-label": `Đưa “${ph}” vào Chờ xoá` },
          events: { click: () => { kwState.pending.push({ topic, phrase: ph }); paint(); } } }));
      return head ? [head, item] : [item];
    }));
  };
  // Bấm × chỉ đưa cụm từ vào "Chờ xoá" (chưa xoá thật); bấm "Xác nhận xoá" mới hỏi một lần rồi xoá hết.
  const isPending = (topic, ph) => kwState.pending.some((x) => x.topic === topic && x.phrase === ph);
  const visible = (t) => t.phrases.filter((ph) => !isPending(t.topic, ph));
  kwState.pending = kwState.pending.filter((x) => topics.some((t) => t.topic === x.topic && t.phrases.includes(x.phrase)));
  const trash = el("div", { class: "kw-trash", attrs: { role: "region", "aria-label": "Cụm từ chờ xoá" } });
  function paintTrash() {
    const list = kwState.pending;
    trash.hidden = !list.length;
    if (!list.length) return trash.replaceChildren();
    const confirmBtn = button(`Xác nhận xoá ${list.length} cụm từ`, () => act(confirmBtn, dictMsg, async () => {
      const items = list.map((x) => `${x.phrase}  ·  nhóm ${topicLabel(x.topic)}`);
      if (!(await askConfirm({ title: `Xoá hẳn ${list.length} cụm từ?`, text: "Không hoàn tác được.", items,
        ok: `Xoá ${list.length} cụm từ`, danger: true }))) return;
      for (const x of list.slice()) await api("DELETE", "/api/topics/keywords", { topic: x.topic, phrase: x.phrase });
      kwState.pending = [];
      render();
    }), "danger");
    const clearBtn = button("Trả lại tất cả", () => { kwState.pending = []; paint(); }, "link");
    trash.replaceChildren(
      el("div", { class: "kw-trash-head" }, el("strong", { text: `🗑 Chờ xoá (${list.length})` }),
        el("span", { class: "small muted", text: "Chưa xoá thật. Bấm × ở đây để trả cụm từ về bảng." })),
      // Gom theo nhóm: "Nhóm Combo:" rồi các cụm từ của nhóm đó, để không nhầm tên nhóm là một phần cụm từ.
      ...[...new Set(list.map((x) => x.topic))].map((topic) => el("div", { class: "kw-trash-group" },
        el("span", { class: "kw-trash-topic", text: `Nhóm ${topicLabel(topic)}:` }),
        el("div", { class: "chips" }, list.filter((x) => x.topic === topic).map((x) => el("span", { class: "chip trash-chip" },
          el("span", { class: "gone-text", text: x.phrase }),
          el("button", { type: "button", class: "chip-x", text: "×", title: "Trả về bảng", attrs: { "aria-label": `Trả “${x.phrase}” về bảng` },
            events: { click: () => { kwState.pending = kwState.pending.filter((y) => y !== x); paint(); } } })))))),
      el("div", { class: "row" }, confirmBtn, clearBtn));
  }


  const detail = el("div", { class: "kw-detail" });
  const search = el("input", { type: "search", placeholder: "🔍 Tìm cụm từ…", value: kwState.q, maxLength: 100, title: "Có dấu hay không dấu đều tìm ra",
    attrs: { "aria-label": "Tìm cụm từ trong mọi nhóm" } });
  const groupBtns = [...topics.map((t) => [t.topic, topicLabel(t.topic), t.phrases.length]), [KW_NEW, "＋ Nhóm mới", null]]
    .map(([key, label, n]) => el("button", { type: "button", class: key === SKIP_TOPIC ? "kw-group skip" : "kw-group",
      attrs: { "data-key": key }, events: { click: () => { kwState.sel = key; kwState.q = ""; search.value = ""; paint(); } } },
    el("span", { class: "kw-name", text: label }), n === null ? null : el("span", { class: "kw-count", text: String(n) })));
  // Màn hình hẹp: chọn nhóm bằng ô thả xuống thay cho cột danh sách (CSS ẩn/hiện theo bề rộng).
  const groupSelect = el("select", { class: "kw-select", attrs: { "aria-label": "Chọn nhóm từ khoá" },
    events: { change: () => { kwState.sel = groupSelect.value; kwState.q = ""; search.value = ""; paint(); } } },
  [...topics.map((t) => el("option", { value: t.topic, text: `${topicLabel(t.topic)} (${t.phrases.length})` })),
    el("option", { value: KW_NEW, text: "＋ Nhóm mới" })]);

  function groupDetail(t) {
    const input = el("input", { type: "text", placeholder: "Thêm cụm từ…", maxLength: 300,
      attrs: { "aria-label": `Thêm cụm từ vào ${topicLabel(t.topic)}` } });
    const addBtn = button("Thêm", () => act(addBtn, dictMsg, async () => {
      const list = input.value.split(",").map((s) => s.trim()).filter(Boolean);
      if (!list.length) throw new Error("Gõ cụm từ trước.");
      // Thêm từng cụm; cụm bị từ chối (vd bản không dấu của cụm đã có) không chặn các cụm còn lại.
      const notes = [];
      for (const phrase of list) {
        try { await api("POST", "/api/topics/keywords", { topic: t.topic, phrase }); } catch (e) { notes.push(e.message); }
      }
      if (notes.length === list.length) throw new Error(notes.join(" "));
      kwState.note = notes.join(" ");
      render();
    }), "primary");
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") addBtn.click(); });
    return [
      el("div", { class: "kw-detail-head" }, el("h3", { text: topicLabel(t.topic) }),
        el("span", { class: "small muted", text: `${visible(t).length} cụm từ · A–Z` })),
      t.topic === SKIP_TOPIC ? el("p", { class: "small muted", text: "Câu chỉ có các cụm này (chào, cảm ơn…) không được đếm vào nhóm nào." }) : null,
      el("div", { class: "row kw-add" }, input, addBtn),
      el("p", { class: "small muted kw-tip", text: "Hãy ưu tiên viết cụm từ có dấu – khách gõ không dấu app tự hiểu. Nhiều cụm một lần: cách nhau dấu phẩy." }),
      visible(t).length ? el("div", { class: "kw-scroll" }, phraseList(t.topic, visible(t))) : el("p", { class: "muted", text: "Nhóm chưa có cụm từ nào." })];
  }

  function newGroupForm() {
    const newTopic = el("input", { type: "text", placeholder: "vd: Đặt cọc", maxLength: 60, attrs: { "aria-label": "Tên nhóm mới" } });
    const newPhrase = el("input", { type: "text", placeholder: "vd: cọc bao nhiêu", maxLength: 100, attrs: { "aria-label": "Cụm từ đầu tiên" } });
    const newBtn = button("Tạo nhóm", () => act(newBtn, dictMsg, async () => {
      await api("POST", "/api/topics/keywords", { topic: newTopic.value, phrase: newPhrase.value });
      kwState.sel = newTopic.value.trim();
      render();
    }), "primary");
    return [el("div", { class: "kw-detail-head" }, el("h3", { text: "Tạo nhóm mới" })),
      el("div", { class: "form" }, field("Tên nhóm", newTopic), field("Cụm từ đầu tiên", newPhrase, "Thêm cụm khác sau khi tạo.")),
      el("div", { class: "row" }, newBtn)];
  }

  function searchResults(q) {
    const key = kwFold(q).replace(/\s+/g, " ");
    const hits = topics.map((t) => [t, visible(t).filter((ph) => kwFold(ph).includes(key))]).filter(([, list]) => list.length);
    if (!hits.length) return [el("p", { class: "muted", text: `Không nhóm nào có “${q}”. Chọn một nhóm bên cạnh để thêm vào.` })];
    const total = hits.reduce((n, [, list]) => n + list.length, 0);
    return [el("p", { class: "small muted", text: `${total} cụm từ ở ${hits.length} nhóm:` }),
      el("div", { class: "kw-scroll" }, hits.map(([t, list]) => el("div", { class: "kw-hit" },
        el("button", { type: "button", class: "link", text: `${topicLabel(t.topic)} (${list.length}) →`,
          events: { click: () => { kwState.sel = t.topic; kwState.q = ""; search.value = ""; paint(); } } }),
        phraseList(t.topic, list))))];
  }

  function paint() {
    const q = kwState.q.trim();
    for (const b of groupBtns) b.setAttribute("aria-pressed", String(!q && b.dataset.key === kwState.sel));
    groupSelect.value = kwState.sel;
    const t = topics.find((x) => x.topic === kwState.sel);
    detail.replaceChildren(...(q ? searchResults(q) : t ? groupDetail(t) : newGroupForm()).filter(Boolean));
    paintTrash();
  }
  search.addEventListener("input", () => { kwState.q = search.value; paint(); });
  paint();
  const fileInput = el("input", { type: "file", accept: ".csv,text/csv", attrs: { "aria-label": "Chọn file CSV" } });
  const importMsg = msgBox();
  const importBtn = button("Nhập", () => act(importBtn, importMsg, async () => {
    const file = fileInput.files[0];
    if (!file) throw new Error("Chọn file CSV trước.");
    const r = await api("POST", "/api/topics/import", undefined, await file.arrayBuffer());
    const errs = (r.errors || []).length ? ` Dòng lỗi: ${r.errors.join(", ")}.` : "";
    say(importMsg, `Đã thêm ${r.added} cụm từ, bỏ qua ${r.skipped}.${errs}`, "ok");
    setTimeout(render, 1500);
  }));

  const FIRST_TERMS = 8;
  const termsCard = terms.length
    ? el("section", { class: "card" }, cardHead(`Từ mới cần phân loại (${terms.length})`),
      el("p", { class: "small muted", text: "Từ khách hay dùng mà chưa thuộc nhóm nào. Đưa vào nhóm, hoặc bỏ qua nếu không cần đếm." }),
      el("ul", { class: "term-list" }, termRows.slice(0, FIRST_TERMS)),
      termRows.length > FIRST_TERMS ? el("details", { class: "others" },
        el("summary", { text: `Xem thêm ${termRows.length - FIRST_TERMS} từ` }),
        el("ul", { class: "term-list" }, termRows.slice(FIRST_TERMS))) : null,
      termMsg)
    : el("p", { class: "kw-clean small", text: "✔ Không có từ mới cần phân loại." });

  app.replaceChildren(el("div", {},
    el("h1", { text: "Từ khoá" }),
    el("p", { class: "muted", text: "App xếp câu khách hỏi vào nhóm theo các cụm từ. Sửa xong áp dụng cho tin về sau." }),
    termsCard,
    el("section", { class: "card" }, cardHead(`Nhóm từ khoá (${topics.length})`, search), dictMsg, trash,
      el("div", { class: "kw-layout" }, groupSelect, el("nav", { class: "kw-groups", attrs: { "aria-label": "Chọn nhóm từ khoá" } }, groupBtns), detail)),
    el("details", { class: "card kw-excel" },
      el("summary", { text: "Sửa hàng loạt bằng Excel (file CSV)" }),
      el("ol", { class: "steps" },
        el("li", {}, "Bấm ", el("b", { text: "Xuất từ khoá" }), " để tải file về."),
        el("li", { text: "Mở bằng Excel, sửa (cột 1: nhóm, cột 2: cụm từ), lưu lại dạng CSV." }),
        el("li", {}, "Chọn file, bấm ", el("b", { text: "Nhập" }), ". Cụm từ trùng được bỏ qua.")),
      el("div", { class: "row" },
        el("a", { class: "button", href: "/api/topics/export.csv?what=keywords", download: "tu-khoa.csv", text: "Xuất từ khoá" }),
        el("a", { class: "button", href: "/api/topics/export.csv?what=unclassified", download: "tu-chua-phan-loai.csv",
          text: "Xuất từ chưa phân loại" })),
      el("div", { class: "row kw-import" }, fileInput, importBtn),
      importMsg)));
}

// ------------------------------------------------------------------ #/cai-dat

/** Thẻ "Tin báo trạng thái app": ví dụ tin bật/tắt/thoát/cập nhật dựng từ page thật. */
function statusSamplesCard(notify, samples, botName) {
  const kinds = [["on", "Bật"], ["off", "Tắt"], ["exit", "Thoát"], ["update", "Cập nhật"], ["newver", "Có bản mới"]];
  const preview = zaloPreview(samples ? samples.on : "", botName);
  const others = samples
    ? el("details", { class: "others" },
      el("summary", { text: "Tin khác app có thể gửi" }),
      el("p", { class: "label", text: "Báo lỗi token Facebook" }), zaloPreview(samples.error, botName).node,
      el("p", { class: "label", text: "Facebook tạm giới hạn" }), zaloPreview(samples.rate_limited, botName).node,
      el("p", { class: "small", text: "Báo cáo tuần: gửi sáng thứ Hai cho page bật “Khách hay hỏi gì” – 5 nhóm khách hỏi nhiều nhất tuần trước." }),
      el("p", { class: "small", text: "Tin thử: gửi khi bấm “Gửi thử” ở Nơi nhận Zalo." }))
    : null;
  return el("section", { class: "card" }, cardHead("Tin báo trạng thái app"),
    notify.node,
    el("p", { class: "muted", text: "Mỗi nơi nhận nhận 1 tin gộp các page của mình. Ví dụ với các page hiện có:" }),
    samples
      ? el("div", {}, toolbar([segmented(kinds, "on", (k) => preview.set(samples[k]), "Loại tin")], []), preview.node)
      : el("p", { class: "muted", text: "Chưa xem được tin mẫu." }),
    others);
}

function tokenBox(placeholder, label) {
  return el("textarea", { class: "token", placeholder, spellcheck: false, autocomplete: "off", attrs: { "aria-label": label } });
}

/** Một bot trong Cài đặt: tên + mã che + số nơi nhận; Kiểm tra, Đổi token, Đổi tên, Xoá (chỉ khi hết nơi nhận). */
function botRow(bot) {
  const msg = msgBox();
  const info = el("div", {}, botLine(bot, `· ${bot.recipients} nơi nhận`));
  const checkBtn = button("Kiểm tra", () => act(checkBtn, msg, async () => {
    const r = await api("POST", `/api/bots/${bot.id}/check`);
    if (!r.ok) {
      say(msg, r.error || "Không kiểm tra được bot.", "error");
      return;
    }
    if (r.name) info.replaceChildren(botLine({ ...bot, name: r.name }, `· ${bot.recipients} nơi nhận`));
    say(msg, r.name ? `Bot hoạt động: ${r.name}.` : "Bot hoạt động.", "ok");
  }));
  checkBtn.hidden = !bot.set;

  const tokenInput = tokenBox("Dán token mới của bot này", `Token mới cho ${botLabel(bot)}`);
  const tokenSave = button("Lưu token", () => act(tokenSave, msg, async () => {
    const t = tokenInput.value.trim();
    if (!t) throw new Error("Chưa dán token.");
    const r = await api("PUT", `/api/bots/${bot.id}`, { token: t });
    if (r.warning) {
      tokenInput.value = "";
      say(msg, `Đã lưu token. ${r.warning}`, "error");
      return;
    }
    render();
  }), "primary");
  const tokenEdit = el("div", { hidden: true }, tokenInput, el("div", { class: "row" }, tokenSave));

  const nameInput = el("input", { type: "text", class: "wide", value: bot.name, maxLength: 60, placeholder: "Tên bot",
    attrs: { "aria-label": `Tên cho ${botLabel(bot)}` } });
  const nameSave = button("Lưu tên", () => act(nameSave, msg, async () => {
    await api("PUT", `/api/bots/${bot.id}`, { name: nameInput.value });
    render();
  }), "primary");
  const nameEdit = el("div", { class: "row", hidden: true }, nameInput, nameSave);

  const tokenOpen = button(bot.set ? "Đổi token" : "Nhập token", () => {
    tokenEdit.hidden = false;
    tokenInput.focus();
  });
  const nameOpen = button("Đổi tên", () => {
    nameEdit.hidden = false;
    nameInput.focus();
  });
  const delBtn = button("Xoá", async () => {
    if (!(await askConfirm({ title: `Xoá ${botText(bot)}?`, ok: "Xoá bot", danger: true }))) return;
    act(delBtn, msg, async () => {
      await api("DELETE", `/api/bots/${bot.id}`);
      render();
    });
  }, "danger");
  delBtn.disabled = bot.recipients > 0;
  delBtn.title = bot.recipients > 0 ? "Xoá các nơi nhận của bot này trước" : "";
  return el("li", { class: "bot-row" }, info,
    el("p", { class: "small muted", text: bot.set ? "Token: đã có" : "Chưa có token." }),
    el("div", { class: "row" }, checkBtn, tokenOpen, nameOpen, el("span", { class: "spacer" }), delBtn),
    tokenEdit, nameEdit, msg);
}

async function viewSettings(route, seq) {
  const [s, state, samples, bots] = await Promise.all([api("GET", "/api/settings"), api("GET", "/api/state"),
    api("GET", "/api/messages/samples").catch(() => null), api("GET", "/api/bots")]);
  if (seq !== renderSeq) return;
  const bot = bots[0] || null;
  const firstPage = (state.pages || [])[0];
  const msg = msgBox();

  // --- Bot Zalo (mỗi bot lưu riêng; thêm bot mới ở cuối danh sách)
  const addMsg = msgBox();
  const addToken = tokenBox("Dán token bot Zalo mới", "Token bot Zalo mới");
  const addName = el("input", { type: "text", class: "wide", maxLength: 60, placeholder: "Tên dễ nhớ, ví dụ: Chi nhánh 2 (không bắt buộc)",
    attrs: { "aria-label": "Tên bot mới" } });
  const addSave = button("Lưu bot", () => act(addSave, addMsg, async () => {
    const t = addToken.value.trim();
    if (!t) throw new Error("Chưa dán token.");
    const r = await api("POST", "/api/bots", { token: t, name: addName.value });
    if (r.warning) {
      addToken.value = "";
      say(addMsg, `Đã lưu bot. ${r.warning}`, "error");
      return;
    }
    render();
  }), "primary");
  const addForm = el("div", { hidden: bots.length > 0 }, addToken, el("div", { class: "row" }, addName, addSave));
  const addOpen = button("+ Thêm bot", () => {
    addForm.hidden = false;
    addOpen.hidden = true;
    addToken.focus();
  });
  addOpen.hidden = !bots.length;

  // --- Form cài đặt chung (một thanh Lưu)
  const station = el("input", { type: "text", class: "wide", value: s.station_name, maxLength: 40, attrs: { "aria-label": "Tên hiển thị" } });
  const common = { pageId: firstPage ? firstPage.id : null, defaults: s.defaults, vars: s.vars, botName: botLabel(bot), mode: "custom" };
  const remind = templateBlock({ ...common, title: "Tin nhắc (khi còn tin chưa đọc)", key: "tpl_remind", customValue: s.tpl_remind });
  const cleared = templateBlock({ ...common, title: "Tin đã đọc hết", key: "tpl_cleared", customValue: s.tpl_cleared, varsOpen: false });
  const notify = checkbox("Báo Zalo khi bật, tắt, thoát app hoặc cập nhật", s.notify_app_state);
  const autostart = checkbox("Tự mở app cùng Windows", s.autostart_windows);
  const checkUpdates = checkbox("Mỗi ngày tự kiểm tra có bản mới không", s.check_updates);
  const saveBtn = button("Lưu", () => act(saveBtn, msg, async () => {
    await api("PUT", "/api/settings", {
      version: s.version, station_name: station.value, tpl_remind: remind.get(), tpl_cleared: cleared.get(),
      notify_app_state: notify.input.checked, autostart_windows: autostart.input.checked,
      check_updates: checkUpdates.input.checked,
    });
    render();
  }), "primary");
  const bar = saveBar(saveBtn, msg);

  // --- Bản mới: nút kiểm tra ngay + khung thay đổi cuộn tại chỗ (không thuộc thanh Lưu)
  const updMsg = msgBox();
  const versionText = el("span", {}, versionLine(state.app));
  const notesBox = el("div", { class: "release-notes", tabIndex: 0,
    attrs: { role: "region", "aria-label": "Thay đổi của các bản mới" } });
  const install = installBlock(state.app);
  const showReleases = (releases) => {
    notesBox.replaceChildren(...releaseNotes(releases));
    notesBox.hidden = !(releases && releases.length);
    install.setReleases(releases);
  };
  showReleases(state.app.update ? state.app.update.releases : []);
  const checkBtn = button("Kiểm tra bản mới", () => act(checkBtn, updMsg, async () => {
    say(updMsg, "Đang hỏi GitHub…");
    const r = await api("POST", "/api/update/check");
    showReleases(r.releases);
    setUpdateDot(r.update);
    versionText.replaceChildren(versionLine({ version: r.current, update: r.releases.length ? { version: r.latest } : null }));
    say(updMsg, r.releases.length ? `Có ${r.releases.length} bản mới hơn, mới nhất là ${r.latest}.`
      : `Đang dùng bản mới nhất (${r.current}).`, "ok");
  }));

  const form = el("div", { class: "form" },
    el("section", { class: "card" }, cardHead("Tên hiển thị"),
      field("Tên hiển thị cuối tin", station, "Dòng cuối tin bật/tắt/thoát, vd “— Giám thị”. Để biết tin từ máy/người nào (tối đa 40 ký tự).")),
    el("section", { class: "card" }, cardHead("Mẫu tin chung"),
      el("p", { class: "muted", text: firstPage
        ? `Dùng cho mọi page chọn “mẫu chung”. Xem trước với page “${firstPage.name}”.`
        : "Dùng cho mọi page chọn “mẫu chung”." }),
      remind.node, cleared.node),
    statusSamplesCard(notify, samples, botLabel(bot)),
    el("section", { class: "card" }, cardHead("Khởi động cùng Windows"), autostart.node),
    el("section", { class: "card", id: "ban-moi" }, cardHead("Bản mới"),
      el("p", { class: "muted" }, "Phiên bản đang dùng: ", versionText),
      checkUpdates.node,
      el("div", { class: "row" }, checkBtn,
        el("a", { href: `${HELP_URL}#len-2`, target: "_blank", rel: "noopener", text: "Cách lên bản mới" })), updMsg,
      notesBox, install.node,
      el("p", { class: "small", text: "Có bản mới: hiện chấm nhỏ cạnh mục Cài đặt, dòng phiên bản và gửi 1 tin Zalo (nếu bật báo Zalo ở trên). App không tự tải hay cài gì: chỉ tải và cài khi bạn bấm nút “Tải và cài”." })),
    bar.node);
  watchDirty(form, bar);

  app.replaceChildren(el("div", {},
    el("h1", { text: "Cài đặt chung" }),
    el("section", { class: "card" }, cardHead("Bot Zalo"),
      el("p", { class: "muted", text: "Mỗi chi nhánh có thể dùng một bot riêng. Nơi nhận thuộc bot đã tìm ra nó." }),
      bots.length ? el("ul", { class: "bot-list" }, bots.map(botRow))
        : el("p", { class: "bot-line warn", text: "⚠ Chưa có bot Zalo – chưa gửi được tin. Dán token bot bên dưới." }),
      el("div", { class: "row" }, addOpen), addForm, addMsg),
    form,
    el("section", { class: "card danger-zone" }, cardHead("Thoát app"),
      el("p", { class: "muted", text: "Thoát hẳn thì app ngừng nhắc tin cho mọi page cho tới khi mở lại." }),
      button("Thoát app", quitApp, "danger"))));
  if (scrollToUpdates) {
    scrollToUpdates = false;
    document.getElementById("ban-moi").scrollIntoView({ block: "start" });
  }
}

// ------------------------------------------------------------------ #/nhat-ky

async function viewLog(route, seq) {
  const state = await api("GET", "/api/state");
  if (seq !== renderSeq) return;
  const filter = el("select", { attrs: { "aria-label": "Lọc theo page" } }, el("option", { value: "", text: "Tất cả page" }),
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
        : [emptyState({ icon: "📝", title: "Chưa có dòng nào" })]));
    } catch (e) {
      if (e.status !== 401) say(msg, e.message, "error");
    }
  }
  filter.addEventListener("change", load);
  app.replaceChildren(el("div", {},
    el("h1", { text: "Nhật ký" }),
    toolbar([filter], [button("Tải lại", load)]),
    msg, el("section", { class: "card" }, rows)));
  await load();
}

// ------------------------------------------------------------------ định tuyến theo #hash

const VIEWS = {
  overview: viewOverview, addPage: viewAddPage, page: viewPage, recipients: viewRecipients,
  keywords: viewKeywords, settings: viewSettings, log: viewLog,
};

function parseRoute() {
  const hash = location.hash || ROUTES.overview;
  // #/page/{id}, #/page/{id}/chu-de, #/page/{id}/cai-dat
  // Thẻ Khách mới đã bỏ: link cũ #/page/{id}/khach-moi mở Tổng quan của page (đổi luôn địa chỉ trên thanh).
  const pageMatch = hash.match(/^#\/page\/(\d+)(?:\/(khach-moi|chu-de|cai-dat))?\/?$/);
  if (pageMatch) {
    const id = Number(pageMatch[1]);
    if (pageMatch[2] === "khach-moi") history.replaceState(null, "", pageHash(id, "overview"));
    return { name: "page", id, tab: PAGE_TABS[pageMatch[2]] || "overview" };
  }
  for (const [name, value] of Object.entries(ROUTES)) {
    if (name !== "page" && hash === value) return { name };
  }
  return { name: "overview" };
}

async function render() {
  if (stopped) return;
  const route = parseRoute();
  // Đổi thẻ trong cùng một page: chỉ đổi thẻ (giữ vòng hỏi trạng thái của đầu trang).
  if (route.name === "page" && pageView && pageView.id === route.id && pageView.seq === renderSeq) {
    if (pageView.tab !== route.tab) await pageView.showTab(route.tab);
    return;
  }
  stopTimers();
  pageView = null;
  const seq = ++renderSeq;
  document.querySelectorAll("#nav a[data-route]").forEach((a) =>
    a.classList.toggle("active", a.dataset.route === NAV_OF_ROUTE[route.name]));
  try {
    await VIEWS[route.name](route, seq);
  } catch (e) {
    if (seq === renderSeq && e.status !== 401) showViewError(e);
  }
}

// ------------------------------------------------------------------ thanh báo, màn hình hết phiên

function showStale() {
  if (bannerArea.querySelector(".stale")) return;
  bannerArea.append(el("div", { class: "banner error stale" },
    el("span", { text: STALE_TEXT }),
    button("Tải lại", () => location.reload(), "primary")));
}

function showGone(title, text) {
  if (restartingTo && !title) {  // phiên cũ hết vì bản mới đã lên thay app này
    title = `Đang mở bản ${restartingTo}`;
    text = restartedText(restartingTo);
  }
  stopped = true;
  stopTimers();
  setTabIcon("off");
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
    button("Thử lại", () => { pageView = null; render(); })));
}

window.addEventListener("hashchange", render);
render();
