"use strict";
const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const TYPES = { fight: "Ẩu đả", zone: "Xâm nhập vùng cấm", lost: "Camera mất tín hiệu", cover: "Camera bị che hoặc quá tối" };
const RINGS = { fight: 6, zone: 6, lost: 2, cover: 2 };
const MODES = { black: "Ẩn danh tuyệt đối", align: "Đang căn góc: làm mờ nền", face: "Đang căn góc: che khuôn mặt" };
const STATES = { normal: "BÌNH THƯỜNG", watch: "THEO DÕI", alarm: "BÁO ĐỘNG" };

let live = null;
let settings = null;
let zones = [];
let previous = 0;
let events = [];
let tab = "url";
let turn = { rotate: 0, mirror: false };
let turnBusy = false; // đang chờ máy chủ xoay hình
let turnAgain = false; // bấm thêm trong lúc chờ
let turnPicked = false; // đã bấm xoay trước khi kết nối
let online = false;

function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids);
  return n;
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

async function api(method, path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, {
      method,
      headers: method === "GET" ? {} : { "Content-Type": "application/json" },
      body: method === "GET" ? undefined : JSON.stringify(body ?? {}),
    });
  } catch {
    throw new Error("Không liên lạc được với phần mềm. Kiểm tra cửa sổ đen còn mở không.");
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Có lỗi, hãy thử lại.");
  return data;
}

/* ---------- còi ---------- */
let audio = null;
let siren = null;

const audioRunning = () => audio !== null && audio.state === "running";

async function unlockAudio() {
  audio ??= new AudioContext();
  audio.onstatechange = showAudioBar;
  await audio.resume().catch(() => {});
  showAudioBar();
}

function showAudioBar() {
  $("audio-bar").hidden = audioRunning() || $("welcome").open || !settings?.ui.siren;
}

function ring(seconds) {
  if (!audioRunning()) return;
  hush();
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  const t = audio.currentTime;
  osc.type = "sawtooth";
  for (let i = 0; i < seconds; i++) {
    osc.frequency.setValueAtTime(620, t + i);
    osc.frequency.linearRampToValueAtTime(1180, t + i + 0.5);
    osc.frequency.linearRampToValueAtTime(620, t + i + 1);
  }
  gain.gain.setValueAtTime(0.28, t);
  osc.connect(gain).connect(audio.destination);
  osc.start(t);
  osc.stop(t + seconds);
  osc.onended = () => { if (siren === osc) siren = null; };
  siren = osc;
}

function hush() {
  siren?.stop();
  siren = null;
}

/* ---------- hình trực tiếp ---------- */
let feedTimer = 0;

function loadFeed() {
  clearTimeout(feedTimer);
  $("feed").src = "/api/video_feed?n=" + Date.now();
}
$("feed").addEventListener("error", () => {
  clearTimeout(feedTimer);
  feedTimer = setTimeout(loadFeed, 2000);
});

/* ---------- kết nối số liệu ---------- */
let audioSent = 0;

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws/telemetry`);
  ws.onopen = async () => {
    online = true;
    try {
      await refresh();
      loadFeed();
    } catch { /* máy chủ vừa tắt, onclose sẽ thử lại */ }
  };
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.type === "telemetry") {
      live = d;
      followTurn();
      draw();
    } else if (d.type === "event") {
      onEvent(d.change, d.event);
    }
    // gửi theo nhịp tin đến, không dùng hẹn giờ: tab chạy nền bị trình duyệt giãn hẹn giờ tới một phút
    if (Date.now() - audioSent > 2000 && ws.readyState === 1) {
      audioSent = Date.now();
      ws.send(JSON.stringify({ audio_ready: audioRunning() }));
    }
  };
  ws.onclose = () => {
    online = false;
    drawCover();
    setTimeout(connect, 1500);
  };
}

async function refresh() {
  const [s, e] = await Promise.all([api("GET", "state"), api("GET", "events")]);
  settings = s.settings;
  live = s.live;
  setZones(s);
  events = e.events;
  if (!$("url").value) $("url").value = settings.ui.last_url;
  if (live.source.type) turn = { rotate: live.source.rotate, mirror: live.source.mirror };
  drawSettings();
  drawLog();
  draw();
}

/* ---------- vẽ trạng thái ---------- */
const history = [];

function draw() {
  if (!live) return;
  const s = live.source;
  const status = {
    stopped: ["Chưa có nguồn hình", ""], connecting: ["Đang kết nối", "warn"], live: [s.label, "ok"],
    reconnecting: ["Mất tín hiệu, đang nối lại", "bad"], ended: ["Video đã hết", "warn"], error: ["Nguồn hình bị lỗi", "bad"],
  }[s.status];
  setText($("src-text"), s.paused ? s.label + " (tạm dừng)" : status[0]);
  $("src-chip").className = "chip " + status[1];
  setText($("mode-text"), MODES[live.mode]);
  $("mode-chip").className = "chip " + (live.mode === "black" ? "ok" : "warn");
  setText($("device"), live.model_loaded ? live.device : live.model_error ? "Mô hình lỗi" : "Đang nạp mô hình");
  setText($("fps"), String(Math.round(live.fps)));
  setText($("people"), String(live.persons));

  const score = Math.round(live.score);
  setText($("score"), score + "%");
  setText($("state"), STATES[live.state]);
  $("state").className = "state " + live.state;
  $("meter").setAttribute("aria-valuenow", score);
  $("meter-fill").style.transform = `scaleX(${live.score / 100})`;
  $("meter-fill").className = live.state;
  drawWave();

  for (const b of $("modes").children) b.setAttribute("aria-pressed", b.dataset.mode === live.mode);
  $("mode-count").hidden = live.mode === "black";
  const left = live.mode_seconds_left;
  setText($("mode-count").firstElementChild, `Tự về nền đen sau ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`);

  $("learned").hidden = !live.learned;
  $("solo").setAttribute("aria-pressed", live.solo);
  setText($("solo"), live.solo ? `Tắt test 1 người (còn ${Math.ceil(live.solo_seconds_left / 60)} phút)` : "Test 1 người");
  $("solo-tag").hidden = !live.solo;

  const active = s.type !== null;
  $("stop").disabled = !active;
  setText($("connect"), active ? "Kết nối lại" : "Kết nối");
  $("mirror").setAttribute("aria-pressed", turn.mirror);
  setText($("rotate"), `Xoay 90° (đang ${turn.rotate}°)`);
  $("play-tools").hidden = s.type !== "file" || pen !== null || !["live", "ended"].includes(s.status);
  setText($("play-pause"), s.paused ? "Chạy tiếp" : "Tạm dừng");
  $("play-pause").disabled = s.status === "ended";
  $("play-loop").setAttribute("aria-pressed", Boolean(s.loop));

  $("zone-draw").disabled = !(active && live.size) || pen !== null || zones.length >= 8;
  for (const tag of document.querySelectorAll("[data-zone]")) {
    const z = live.zones.find((o) => o.id === tag.dataset.zone);
    tag.className = "s " + (z?.state ?? "empty");
    setText(tag, !z ? "chưa canh" : { empty: "trống", occupied: `${z.dwell.toFixed(1)} giây`, alarm: "BÁO ĐỘNG" }[z.state]);
  }
  const hints = $("hints");
  if (hints.dataset.key !== live.hints.join()) {
    hints.dataset.key = live.hints.join();
    hints.replaceChildren(...live.hints.map((h) => el("li", { textContent: h })));
  }
  drawCover();
}

function drawCover() {
  const s = live?.source;
  let title = "", text = "", action = null, steps = false;
  if (!online) {
    title = "Mất liên lạc với phần mềm";
    text = "Kiểm tra cửa sổ đen còn mở không. Nếu đã tắt, bấm đúp run.bat để chạy lại. Trang này tự nối lại.";
  } else if (live.model_error) {
    title = "Không nạp được mô hình AI";
    text = live.model_error;
  } else if (s.status === "stopped") {
    title = "Chưa có nguồn hình";
    steps = true;
  } else if (s.status === "error") {
    title = "Nguồn hình bị lỗi";
    text = s.message;
  } else if (s.status === "connecting") {
    title = "Đang kết nối";
    text = s.message;
  } else if (s.status === "reconnecting") {
    title = "Mất tín hiệu, đang nối lại";
    text = s.message;
  } else if (s.status === "ended") {
    title = "Video đã chạy hết";
    action = "Chạy lại từ đầu";
  } else if (!live.model_loaded) {
    title = "Đang nạp mô hình AI";
    text = "Lần đầu có thể mất khoảng nửa phút.";
  }
  $("cover").hidden = !title;
  setText($("cover-title"), title);
  setText($("cover-text"), text);
  $("cover-text").hidden = !text;
  $("cover-steps").hidden = !steps;
  $("cover-action").hidden = !action;
  if (action) setText($("cover-action"), action);
}

function drawWave() {
  const now = performance.now();
  history.push([now, live.score]);
  while (now - history[0][0] > 60000) history.shift();
  const c = $("wave");
  const w = c.clientWidth, h = 64, k = devicePixelRatio;
  if (c.width !== Math.round(w * k)) { c.width = Math.round(w * k); c.height = h * k; }
  const g = c.getContext("2d");
  g.setTransform(k, 0, 0, k, 0, 0);
  g.clearRect(0, 0, w, h);
  const y = (v) => h - 2 - (h - 4) * v / 100;
  const limit = settings?.violence.threshold_pct ?? 75;
  g.strokeStyle = "#ffffff70";
  g.setLineDash([4, 4]);
  g.beginPath(); g.moveTo(0, y(limit)); g.lineTo(w, y(limit)); g.stroke();
  g.setLineDash([]);
  g.beginPath();
  history.forEach(([t, v], i) => g[i ? "lineTo" : "moveTo"](w - (now - t) / 60000 * w, y(v)));
  g.strokeStyle = "#58cbb0";
  g.lineWidth = 1.5;
  g.stroke();
}

/* ---------- cài đặt ---------- */
const sliders = [...document.querySelectorAll("[data-set]")];

function showSlider(i) {
  i.previousElementSibling.textContent = i.dataset.set === "zone.dwell_s" ? `${Number(i.value).toFixed(1)} giây` : i.value + "%";
}

function drawSettings() {
  for (const i of sliders) {
    const [a, b] = i.dataset.set.split(".");
    if (document.activeElement !== i || !i.matches(":active")) i.value = settings[a][b];
    showSlider(i);
  }
  const v = settings.violence.threshold_pct;
  $("meter-mark").style.left = v + "%";
  setText($("mark-text"), `Vạch ngưỡng ${v}%`);
  $("siren").setAttribute("aria-pressed", settings.ui.siren);
  $("learned").setAttribute("aria-pressed", settings.violence.learned);
  setText($("learned"), settings.violence.learned ? "AI học từ video: bật" : "AI học từ video: tắt");
  setText($("siren"), settings.ui.siren ? "Còi: bật" : "Còi: tắt");
  $("sharpen").setAttribute("aria-pressed", settings.ui.sharpen);
  setText($("sharpen"), settings.ui.sharpen ? "Làm nét hình: bật" : "Làm nét hình: tắt");
  $("sharpen-pct").disabled = !settings.ui.sharpen;
  const c = settings.clip;
  setText($("keep-rule"), `Clip tự xoá sau ${c.keep_days} ngày hoặc khi tổng vượt ${c.max_gb} GB, cái cũ xoá trước. Clip đã ghim thì giữ lại.`);
  showAudioBar();
}

async function saveSettings(changes) {
  try {
    settings = await api("PUT", "settings", changes);
  } catch (e) {
    notify(e.message);
  }
  drawSettings();
  drawAdvice();
}

for (const i of sliders) {
  i.addEventListener("input", () => showSlider(i));
  i.addEventListener("change", () => {
    const [a, b] = i.dataset.set.split(".");
    saveSettings({ [a]: { [b]: Number(i.value) } });
  });
}

function notify(text) {
  $("src-error").textContent = text;
  $("src-error").scrollIntoView({ block: "nearest" });
}

/* ---------- nguồn hình ---------- */
for (const b of $("tabs").children) {
  b.addEventListener("click", () => {
    tab = b.dataset.tab;
    for (const x of $("tabs").children) x.setAttribute("aria-pressed", x === b);
    for (const p of document.querySelectorAll("[data-panel]")) p.hidden = p.dataset.panel !== tab;
    $("src-error").textContent = "";
  });
}

$("src-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const value = { url: $("url").value, usb: $("usb").value, file: $("path").value }[tab].trim();
  const ask = { url: "Nhập địa chỉ camera đang hiện trên app điện thoại.", usb: "Bấm Quét camera rồi chọn một camera.", file: "Bấm Chọn video trước." };
  if (!value) return notify(ask[tab]);
  notify("");
  $("connect").disabled = true;
  try {
    const s = await api("POST", "source", { type: tab, value, username: tab === "url" ? $("user").value : "", password: tab === "url" ? $("pass").value : "", ...(turnPicked ? turn : {}) });
    live = s.live;
    turn = { rotate: live.source.rotate, mirror: live.source.mirror };
    turnPicked = false;
    setZones(s);
  } catch (e) {
    notify(e.message);
  }
  $("connect").disabled = false;
});

$("stop").addEventListener("click", async () => {
  stopDrawing();
  try { setZones(await api("POST", "source/stop")); } catch (e) { notify(e.message); }
});

$("scan").addEventListener("click", async () => {
  const b = $("scan");
  b.disabled = true;
  b.textContent = "Đang quét, chờ vài giây";
  try {
    const { cameras } = await api("GET", "cameras/scan");
    const opts = cameras.map((c) => el("option", { value: c.index, textContent: `Camera ${c.index} ` + (c.in_use ? "(đang dùng)" : `(${c.width}×${c.height})`) }));
    $("usb").replaceChildren(...(opts.length ? opts : [el("option", { value: "", textContent: "Không thấy camera nào" })]));
    if (!opts.length) notify("Không thấy camera USB. Cắm lại dây, đóng Zoom hoặc app Camera rồi quét lại.");
  } catch (e) {
    notify(e.message);
  }
  b.disabled = false;
  b.textContent = "Quét camera";
});

$("find").addEventListener("click", async () => {
  const b = $("find");
  b.disabled = true;
  b.textContent = "Đang tìm, chờ vài giây";
  $("found").replaceChildren();
  notify("");
  try {
    const { found, networks } = await api("POST", "cameras/find", {});
    $("found").replaceChildren(...found.map((c) => {
      const pick = el("button", { type: "button", textContent: `${c.app}: ${new URL(c.url).hostname}` + (c.locked ? " (cần mật khẩu)" : "") });
      pick.addEventListener("click", () => {
        $("url").value = c.url;
        $("found").replaceChildren();
        (c.locked ? $("user") : $("connect")).focus();
      });
      return pick;
    }));
    if (!networks.length) notify("Máy tính chưa vào mạng nào. Cắm dây mạng hoặc bật Wi-Fi rồi tìm lại.");
    else if (!found.length) notify("Chưa thấy điện thoại nào. Mở app camera, bấm Start, để điện thoại chung mạng với máy tính rồi tìm lại. Vẫn không thấy thì gõ địa chỉ đang hiện trên app.");
  } catch (e) {
    notify(e.message);
  }
  b.disabled = false;
  b.textContent = "Tìm điện thoại";
});

$("pick").addEventListener("click", async () => {
  $("pick").disabled = true;
  try {
    const { path } = await api("POST", "source/pick-file");
    if (path) { $("path").value = path; notify(""); }
  } catch (e) {
    notify(e.message);
  }
  $("pick").disabled = false;
});

async function applyTurn() {
  draw();
  if (!live?.source.type) {
    turnPicked = true;
  } else if (turnBusy) {
    turnAgain = true;
  } else {
    turnBusy = true;
    do { // gửi lần lượt: gửi song song thì lệnh cũ có thể tới sau lệnh mới
      turnAgain = false;
      try { setZones(await api("PUT", "source/turn", turn)); } catch (e) { notify(e.message); }
    } while (turnAgain);
    turnBusy = false;
  }
}

/* Phần mềm có thể tự xoay hình nằm ngang: cập nhật nút bấm và vị trí các vùng cấm theo. */
async function followTurn() {
  const s = live.source;
  if (!s.type || turnBusy || (s.rotate === turn.rotate && s.mirror === turn.mirror)) return;
  turn = { rotate: s.rotate, mirror: s.mirror };
  stopDrawing();
  try { setZones(await api("GET", "zones")); } catch { /* mất liên lạc, lúc nối lại sẽ tải đủ */ }
}
$("rotate").addEventListener("click", () => { turn.rotate = (turn.rotate + 90) % 360; stopDrawing(); applyTurn(); });
$("mirror").addEventListener("click", () => { turn.mirror = !turn.mirror; stopDrawing(); applyTurn(); });

const playback = (action, value = true) => api("POST", "source/playback", { action, value }).catch((e) => notify(e.message));
$("play-pause").addEventListener("click", () => playback(live.source.paused ? "resume" : "pause"));
$("play-restart").addEventListener("click", () => playback("restart"));
$("cover-action").addEventListener("click", () => playback("restart"));
$("play-loop").addEventListener("click", () => playback("loop", !live.source.loop));

/* ---------- riêng tư ---------- */
const setMode = (mode) => api("PUT", "display-mode", { mode }).catch((e) => notify(e.message));
for (const b of $("modes").children) b.addEventListener("click", () => setMode(b.dataset.mode));
$("mode-more").addEventListener("click", () => setMode(live.mode));

/* ---------- vùng cấm ---------- */
let pen = null; // {points, back: chế độ trước khi vẽ, at: con trỏ}

function setZones(d) {
  zones = d.zones;
  previous = d.previous;
  $("zone-error").textContent = "";
  $("zone-reuse").hidden = !previous;
  setText($("zone-reuse"), `Dùng lại ${previous} vùng đã vẽ`);
  $("zones").replaceChildren(...zones.map((z) => {
    const name = el("input", { type: "text", value: z.name, maxLength: 40 });
    name.setAttribute("aria-label", "Tên vùng cấm");
    name.addEventListener("change", () => saveZones(zones.map((o) => o.id === z.id ? { ...o, name: name.value } : o)));
    const tag = el("span", { className: "s", textContent: "trống" });
    tag.dataset.zone = z.id;
    const del = el("button", { textContent: "Xoá" });
    del.setAttribute("aria-label", `Xoá vùng ${z.name}`);
    del.addEventListener("click", () => saveZones(zones.filter((o) => o.id !== z.id)));
    return el("li", {}, name, tag, del);
  }));
}

async function saveZones(list) {
  try {
    setZones(await api("PUT", "zones", { zones: list }));
    return true;
  } catch (e) {
    $("zone-error").textContent = e.message;
    return false;
  }
}

$("zone-reuse").addEventListener("click", async () => {
  try { setZones(await api("POST", "zones/reuse")); } catch (e) { $("zone-error").textContent = e.message; }
});

function placeSvg() {
  if (!pen || !live?.size) return;
  const box = $("stage"), [w, h] = live.size;
  const k = Math.min(box.clientWidth / w, box.clientHeight / h);
  const s = $("draw").style;
  s.width = w * k + "px";
  s.height = h * k + "px";
  s.left = (box.clientWidth - w * k) / 2 + "px";
  s.top = (box.clientHeight - h * k) / 2 + "px";
  paintPen();
}
new ResizeObserver(placeSvg).observe($("stage"));

function shape(tag, attrs) {
  const n = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
}

function paintPen() {
  const svg = $("draw"), w = svg.clientWidth, h = svg.clientHeight;
  const px = pen.points.map(([x, y]) => [x * w, y * h]);
  const path = pen.at ? [...px, [pen.at[0] * w, pen.at[1] * h]] : px;
  svg.replaceChildren(
    ...zones.map((z) => shape("polygon", { points: z.points.map(([x, y]) => `${x * w},${y * h}`).join(" ") })),
    shape("polyline", { points: path.map((p) => p.join()).join(" ") }),
    ...px.map(([x, y], i) => shape("circle", { cx: x, cy: y, r: i ? 5 : 8 })),
    ...(pen.keys ? [shape("circle", { class: "aim", cx: pen.at[0] * w, cy: pen.at[1] * h, r: 10 })] : []),
  );
  $("draw-done").disabled = pen.points.length < 3;
  $("draw-undo").disabled = !pen.points.length;
  setText($("draw-help"), pen.points.length < 3 ? "Bấm chuột vào các góc của vùng cần canh." : "Bấm lại đỉnh đầu hoặc bấm Xong để đóng vùng.");
}

function showPen(on) {
  $("draw").toggleAttribute("hidden", !on); // thẻ SVG không có thuộc tính .hidden như thẻ HTML
  $("draw-tools").hidden = !on;
}

function startDrawing() {
  pen = { points: [], at: null, keys: false, back: live.mode };
  if (live.mode === "black") setMode("align");
  showPen(true);
  $("zone-error").textContent = "";
  placeSvg();
  $("draw").focus();
  draw();
}

function stopDrawing() {
  if (!pen) return;
  const back = pen.back;
  pen = null;
  showPen(false);
  if (back === "black") setMode("black");
  draw();
}

function addPoint(p) {
  const svg = $("draw"), first = pen.points[0];
  if (pen.points.length > 2 && Math.hypot((p[0] - first[0]) * svg.clientWidth, (p[1] - first[1]) * svg.clientHeight) < 14) return finishDrawing();
  pen.points.push(p);
  if (live.mode_seconds_left < 60) setMode(live.mode === "black" ? "align" : live.mode);
  paintPen();
}

async function finishDrawing() {
  if (!pen || pen.points.length < 3) return;
  const used = new Set(zones.map((z) => z.name));
  let n = 1;
  while (used.has(`Vùng ${n}`)) n++;
  if (await saveZones([...zones, { id: "", name: `Vùng ${n}`, points: pen.points }])) stopDrawing();
}

function mousePoint(ev) {
  const r = $("draw").getBoundingClientRect();
  const clamp = (v) => Math.min(1, Math.max(0, v));
  return [clamp((ev.clientX - r.left) / r.width), clamp((ev.clientY - r.top) / r.height)];
}

function undoPoint() {
  pen.points.pop();
  paintPen();
}

$("zone-draw").addEventListener("click", startDrawing);
$("draw-done").addEventListener("click", finishDrawing);
$("draw-undo").addEventListener("click", undoPoint);
$("draw-cancel").addEventListener("click", stopDrawing);
$("draw").addEventListener("pointerdown", (ev) => { if (ev.button === 0) { pen.keys = false; addPoint(mousePoint(ev)); } });
$("draw").addEventListener("pointermove", (ev) => { pen.at = mousePoint(ev); pen.keys = false; paintPen(); });
$("draw").addEventListener("contextmenu", (ev) => { ev.preventDefault(); undoPoint(); });
document.addEventListener("keydown", (ev) => {
  if (!pen) return;
  if (ev.key === "Escape") return stopDrawing();
  if (document.activeElement !== $("draw")) return;
  const step = ev.shiftKey ? 0.05 : 0.01;
  const move = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[ev.key];
  if (move) {
    const [x, y] = pen.at ?? [0.5, 0.5];
    pen.at = [Math.min(1, Math.max(0, x + move[0])), Math.min(1, Math.max(0, y + move[1]))];
    pen.keys = true;
    paintPen();
  } else if (ev.key === " " && pen.at) {
    addPoint(pen.at);
  } else if (ev.key === "Backspace") {
    undoPoint();
  } else if (ev.key === "Enter") {
    finishDrawing();
  } else {
    return;
  }
  ev.preventDefault();
});

/* ---------- báo động ---------- */
$("solo").addEventListener("click", () => api("PUT", "solo", { on: !live.solo }).catch((e) => notify(e.message)));
$("sharpen").addEventListener("click", () => saveSettings({ ui: { sharpen: !settings.ui.sharpen } }));
$("siren").addEventListener("click", () => { hush(); saveSettings({ ui: { siren: !settings.ui.siren } }); });
$("learned").addEventListener("click", () => saveSettings({ violence: { learned: !settings.violence.learned } }));
$("siren-test").addEventListener("click", async () => { await unlockAudio(); ring(2); });
$("reset").addEventListener("click", async () => {
  try { settings = await api("POST", "settings/reset"); } catch (e) { notify(e.message); }
  drawSettings();
  drawAdvice();
});
$("audio-on").addEventListener("click", unlockAudio);

let alarmTimer = 0;
function onEvent(change, e) {
  if (change === "delete") {
    events = events.filter((o) => o.id !== e.id);
  } else {
    const i = events.findIndex((o) => o.id === e.id);
    if (i >= 0) events[i] = e; else events.unshift(e);
  }
  if (change === "new") {
    setText($("alarm-text"), `${TYPES[e.type].toUpperCase()}${e.zone_name ? ": " + e.zone_name : ""} lúc ${clock(e.started_at)}${e.is_test ? " (test)" : ""}`);
    $("alarm-bar").hidden = false;
    clearTimeout(alarmTimer);
    alarmTimer = setTimeout(() => { $("alarm-bar").hidden = true; }, 10000);
    if (settings?.ui.siren) ring(RINGS[e.type]);
  }
  drawLog();
}
$("alarm-mute").addEventListener("click", () => { hush(); $("alarm-bar").hidden = true; });

/* ---------- nhật ký ---------- */
const clock = (t) => new Date(t * 1000).toLocaleTimeString("vi-VN", { hour12: false });
const day = (t) => new Date(t * 1000).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });

const span = (s) => s < 120 ? `${Math.max(1, Math.round(s))} giây` : s < 7200 ? `${Math.round(s / 60)} phút` : `${Math.round(s / 3600)} giờ`;

function drawLog() {
  drawAdvice();
  $("log-empty").hidden = events.length > 0;
  $("log").replaceChildren(...events.map((e) => {
    const what = el("div", { className: "what" }, el("b", { textContent: TYPES[e.type] + (e.zone_name ? ": " + e.zone_name : "") }));
    if (e.is_test) what.append(el("i", { className: "test", textContent: "TEST" }));
    const facts = [];
    if (e.type === "fight") facts.push(`cao nhất ${Math.round(e.peak_score)}%`);
    if (e.ended_at) facts.push("kéo dài " + span(e.ended_at - e.started_at));
    if (e.pinned) facts.push("đã ghim");
    if (e.wrong) facts.push("báo nhầm");
    if (facts.length) what.append(el("span", { textContent: facts.join(", ") }));
    const play = el("button", { textContent: { recording: "Đang ghi", ready: "Xem", failed: "Không có clip" }[e.clip_status] ?? "", disabled: e.clip_status !== "ready", hidden: e.clip_status === "none" });
    play.addEventListener("click", () => openClip(e));
    const pin = el("button", { textContent: e.pinned ? "Bỏ ghim" : "Ghim" });
    pin.addEventListener("click", () => api("PATCH", "events/" + e.id, { pinned: !e.pinned }).catch((x) => notify(x.message)));
    const wrong = el("button", { textContent: e.wrong ? "Bỏ dấu nhầm" : "Báo nhầm" });
    wrong.hidden = e.type !== "fight" || e.is_test; // chỉ ẩu đả mới có điểm để so với ngưỡng
    wrong.addEventListener("click", () => api("PATCH", "events/" + e.id, { wrong: !e.wrong }).catch((x) => notify(x.message)));
    const del = el("button", { textContent: "Xoá", className: "quiet" });
    del.addEventListener("click", () => askDelete(e));
    return el("li", {}, el("time", { textContent: `${day(e.started_at)} ${clock(e.started_at)}` }), what, el("div", { className: "do" }, play, pin, wrong, del));
  }));
}

/* Từ những lần bạn đánh dấu báo nhầm, máy chủ tính ra ngưỡng nên dùng. */
let advised = null;
async function drawAdvice() {
  let a;
  try { a = await api("GET", "advice"); } catch { return; }
  advised = a.suggest;
  $("advice").hidden = !a.wrong;
  $("advice-set").hidden = !a.suggest;
  let text = "";
  if (a.wrong < a.need) text = `Có ${a.wrong} lần báo nhầm vượt ngưỡng đang đặt. Đủ ${a.need} lần thì phần mềm gợi ý ngưỡng hợp với chỗ này.`;
  else if (!a.suggest) text = `${a.wrong} lần báo nhầm có điểm quá cao, nâng ngưỡng không bỏ được. Hãy đổi góc đặt camera hoặc giảm Độ nhạy vung tay, đá.`;
  else {
    text = `Nâng ngưỡng lên ${a.suggest}% thì bỏ được ${a.fixes} trong ${a.wrong} lần báo nhầm`;
    text += a.loses ? `, nhưng cũng mất ${a.loses} trong ${a.kept} cảnh báo bạn không đánh dấu nhầm.` : ". Đánh nhau nhẹ có thể bị bỏ sót nhiều hơn.";
    setText($("advice-set"), `Đặt ngưỡng ${a.suggest}%`);
  }
  setText($("advice").firstElementChild, text);
}
$("advice-set").addEventListener("click", () => { if (advised) saveSettings({ violence: { threshold_pct: advised } }); });

function openClip(e) {
  setText($("player-title"), `${TYPES[e.type]} lúc ${clock(e.started_at)}, ${day(e.started_at)}`);
  $("video").src = `/api/events/${e.id}/clip`;
  $("player").showModal();
  $("video").play().catch(() => {});
}
$("player-close").addEventListener("click", () => $("player").close());
$("player").addEventListener("close", () => { $("video").removeAttribute("src"); $("video").load(); });

let doomed = null;
function askDelete(e) {
  doomed = e.id;
  setText($("ask-title"), "Xoá cảnh báo này?");
  setText($("ask-text"), `${TYPES[e.type]} lúc ${clock(e.started_at)}, ${day(e.started_at)}. ${e.clip_status === "none" ? "Dòng này" : "Clip"} sẽ mất hẳn, không lấy lại được.`);
  $("ask").showModal();
}
$("ask-no").addEventListener("click", () => $("ask").close());
$("ask-yes").addEventListener("click", async () => {
  $("ask").close();
  try { await api("DELETE", "events/" + doomed); } catch (e) { notify(e.message); }
});
$("open-folder").addEventListener("click", () => api("POST", "alerts/open-folder").catch((e) => notify(e.message)));

/* ---------- khởi động ---------- */
$("begin").addEventListener("click", async () => { $("welcome").close(); await unlockAudio(); });
$("welcome").addEventListener("close", showAudioBar);
$("welcome").showModal();
drawCover();
connect();
