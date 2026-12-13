/* Poker GTO Trainer - browser client.
 *
 * The server runs the table; this file only draws it and sends your actions.
 * Messages (see docs/WEB.md): "update" {view, events}, "turn" {legal, hint},
 * "odds" {known, cam, players}, "error" {message}.
 */
"use strict";

const $ = (id) => document.getElementById(id);
const PRESETS = [["1/3", 1 / 3], ["1/2", 1 / 2], ["2/3", 2 / 3], ["3/4", 3 / 4], ["Pot", 1], ["1.2x", 1.2]];
const SUITS = { s: "♠", h: "♥", d: "♦", c: "♣" };
const STREETS = ["preflop", "flop", "turn", "river", "showdown"];

const S = {
  ws: null, view: null, turn: null, odds: null, retry: 0,
  hints: localStorage.getItem("hints") !== null ? localStorage.getItem("hints") === "1" : window.innerWidth >= 1000,
  seatEls: {}, geo: null, lastHint: null, overShownFor: null, amount: 0, dealing: false,
};

/* ------------------------------------------------------------------ socket */

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws${location.search}`);
  S.ws = ws;
  ws.onopen = () => { S.retry = 0; $("conn").classList.add("ok"); };
  ws.onclose = () => {
    $("conn").classList.remove("ok");
    if (S.ws !== ws) return;
    setStatus("Reconnecting…");
    setTimeout(connect, Math.min(8000, 500 * 2 ** S.retry++));
  };
  ws.onmessage = (m) => handle(JSON.parse(m.data));
}

function send(msg) {
  if (S.ws && S.ws.readyState === 1) S.ws.send(JSON.stringify(msg));
}

document.addEventListener("visibilitychange", () => {
  // Phones drop sockets while asleep: reconnect straight away when shown again
  if (document.visibilityState === "visible" && (!S.ws || S.ws.readyState > 1)) { S.retry = 0; connect(); }
});
setInterval(() => send({ t: "ping" }), 25000);

function handle(msg) {
  if (msg.t === "update") {
    const prev = S.view;
    S.view = msg.view;
    if (!S.view.started || S.view.to_act == null || S.view.to_act !== S.view.you.seat) S.turn = null;
    for (const e of msg.events) animate(e, prev, S.view);
    render();
  } else if (msg.t === "turn") {
    S.turn = msg;
    if (msg.hint) S.lastHint = msg.hint;
    S.amount = msg.legal.raise ? msg.legal.raise.min : 0;
    render();
  } else if (msg.t === "odds") {
    S.odds = msg;
    renderOdds();
  } else if (msg.t === "error") {
    toast(msg.message);
  }
}

/* ------------------------------------------------------------------ layout */

function layout() {
  const wrap = $("tablewrap");
  const W = wrap.clientWidth, H = wrap.clientHeight;
  if (!W || !H) return;
  const landscape = W / H > 1.15;
  // base size sets the table; on big screens everything on it is drawn 50% larger
  const base = Math.max(28, Math.min(62, Math.min(W, H) * (landscape ? 0.085 : 0.092)));
  const big = landscape && W >= 900 ? 1.25 : 1;
  const cardW = base * big;
  const padX = base * (landscape ? 1.6 : 1.25), padY = base * 1.75;
  const aspect = landscape ? 2.0 : 0.68;
  let fw = Math.min(W - 2 * padX, (H - 2 * padY) * aspect);
  let fh = fw / aspect;
  const t = $("table");
  t.style.left = "0px"; t.style.top = "0px"; t.style.width = W + "px"; t.style.height = H + "px";
  const felt = $("felt");
  const fx = (W - fw) / 2, fy = (H - fh) / 2;
  Object.assign(felt.style, { left: fx + "px", top: fy + "px", width: fw + "px", height: fh + "px" });
  document.documentElement.style.setProperty("--card-w", cardW.toFixed(1) + "px");
  document.documentElement.style.setProperty("--seat-font", (Math.max(11, Math.min(14, base * 0.27)) * big).toFixed(1) + "px");
  document.documentElement.style.setProperty("--s", String(big));
  // Portrait: side seats pushed out and toward the top/bottom so the middle has room
  document.documentElement.style.setProperty("--board-card-w", cardW.toFixed(1) + "px");
  const seatOut = landscape ? 1.0 : 1.07;
  S.geo = { W, H, cx: W / 2, cy: H / 2, rx: fw / 2, ry: fh / 2, cardW, landscape, seatOut, big };
  render();
}

function seatPoint(seat) {
  const v = S.view, n = v.players.length;
  const me = v.you.seat ?? 0;
  const k = (seat - me + n) % n;                     // 0 = you, at the bottom
  const a = Math.PI / 2 + (k * 2 * Math.PI) / n;     // clockwise from the bottom
  const g = S.geo;
  const o = g.seatOut || 1;
  const x = g.cx + g.rx * o * Math.cos(a), y = g.cy + g.ry * Math.sin(a);
  // keep the seat on screen
  const m = g.cardW * 1.15;
  return { x: Math.max(m, Math.min(g.W - m, x)), y };
}

function boxOf(el, pad = 0) {
  // An element's layout box in table coordinates (ignores animations/transforms).
  // Seats and the middle block are centred on their left/top point.
  if (!el || !el.offsetWidth) return null;
  let x, y;
  if (el.id === "center") { x = S.geo.cx; y = S.midY ?? S.geo.cy; }
  else { x = parseFloat(el.style.left); y = parseFloat(el.style.top); }
  const w = el.offsetWidth / 2, h = el.offsetHeight / 2;
  return { l: x - w - pad, r: x + w + pad, t: y - h - pad, b: y + h + pad };
}

function betPoint(el, pt, chip, placed = []) {
  // Put the chip next to its seat, toward the middle, where it overlaps nothing:
  // not its own seat or cards, not another seat, and not the middle block.
  const g = S.geo;
  const cw = (chip && chip.offsetWidth) || g.cardW * 1.3, ch = (chip && chip.offsetHeight) || 18;
  const own = boxOf(el, 4);
  const others = Object.values(S.seatEls).filter((e) => e !== el).map((e) => boxOf(e, 3)).filter(Boolean);
  const mid = boxOf($("center"), 9);
  const blocked = [mid, ...others, ...placed].filter(Boolean);
  const overlap = (x, y) => {
    const c = { l: x - cw / 2, r: x + cw / 2, t: y - ch / 2, b: y + ch / 2 };
    const area = (o) => Math.max(0, Math.min(c.r, o.r) - Math.max(c.l, o.l)) * Math.max(0, Math.min(c.b, o.b) - Math.max(c.t, o.t));
    let a = (own ? area(own) * 4 : 0) + blocked.reduce((sum, o) => sum + area(o), 0);
    if (c.l < 0 || c.t < 0 || c.r > g.W || c.b > g.H) a += 1e6;
    return a;
  };
  const clear = (x, y) => overlap(x, y) === 0;
  let best = null, bestA = Infinity;
  const consider = (x, y) => { const a = overlap(x, y); if (a < bestA) { bestA = a; best = { x, y }; } };
  const dx = g.cx - pt.x, dy = g.cy - pt.y, d = Math.hypot(dx, dy) || 1;
  const ux0 = dx / d, uy0 = dy / d;
  const dirs = [[ux0, uy0], [Math.sign(dx) || 1, 0], [0, Math.sign(dy) || 1],
    [-uy0, ux0], [uy0, -ux0],                                  // sideways along the rail
    [(ux0 - uy0) / Math.SQRT2, (uy0 + ux0) / Math.SQRT2], [(ux0 + uy0) / Math.SQRT2, (uy0 - ux0) / Math.SQRT2]];
  let fallback = null;
  for (const [ux, uy] of dirs) {
    // the nearest distance along this direction that clears the seat itself
    let t0 = 0;
    while (t0 < d && own && (() => { const x = pt.x + ux * t0, y = pt.y + uy * t0;
      return x - cw / 2 < own.r && x + cw / 2 > own.l && y - ch / 2 < own.b && y + ch / 2 > own.t; })()) t0 += 2;
    if (!fallback) fallback = { x: pt.x + ux * t0, y: pt.y + uy * t0 };
    for (let t = t0 + 8; t >= t0; t -= 2) {           // a little past the seat, else right at its edge
      if (clear(pt.x + ux * t, pt.y + uy * t)) return { x: pt.x + ux * t, y: pt.y + uy * t };
      consider(pt.x + ux * t, pt.y + uy * t);
    }
  }
  return best || fallback || { x: pt.x, y: pt.y };     // nowhere fully clear: least overlap
}

function toward(p, f) {
  const g = S.geo;
  return { x: g.cx + (p.x - g.cx) * f, y: g.cy + (p.y - g.cy) * f };
}

/* ------------------------------------------------------------------ cards */

function cardEl(code, faceUp, cls = "") {
  const el = document.createElement("div");
  el.className = "card " + cls;
  el.innerHTML = '<div class="inner"><div class="face"></div><div class="back"></div></div>';
  setCard(el, code, faceUp);
  return el;
}

function setCard(el, code, faceUp) {
  const face = el.querySelector(".face");
  if (code && el.dataset.code !== code) {
    const r = code[0] === "T" ? "10" : code[0], s = code[1];
    face.className = "face" + (s === "h" || s === "d" ? " red" : "");
    face.innerHTML = `<div class="rank">${r}${SUITS[s]}</div><div class="suit-big">${SUITS[s]}</div><div></div>`;
    el.dataset.code = code;
  }
  el.classList.toggle("down", !faceUp);
}

function flipUp(el, delay = 30) {
  el.classList.add("down");
  setTimeout(() => el.classList.remove("down"), delay);
}

/* ------------------------------------------------------------------ animations from events */

function animate(e, prev, view) {
  if (e.type === "deal") {
    S.dealing = true;
    S.dealOrder = e.order;
    S.dealHand = e.hand;
    for (const el of Object.values(S.seatEls)) { el.querySelector(".cards").innerHTML = ""; el._cards = null; }
    $("board").innerHTML = "";
    clearBets();
    setTimeout(() => { S.dealing = false; render(); }, e.order.length * 2 * 120 + 400);
  } else if (e.type === "street" && prev && prev.started) {
    betsToPot();
  } else if (e.type === "hand_end") {
    betsToPot();
  } else if (e.type === "allin_reveal") {
    betsToPot();
  }
}

function clearBets() {
  document.querySelectorAll(".bet").forEach((b) => b.remove());
}

function betsToPot() {
  if (!S.geo) return;
  document.querySelectorAll(".bet").forEach((b) => {
    b.style.left = S.geo.cx + "px";
    b.style.top = (S.midY ?? S.geo.cy) + "px";
    b.classList.add("to-pot");
    b.dataset.flying = "1";
    setTimeout(() => b.remove(), 400);
  });
}

/* ------------------------------------------------------------------ render */

function render() {
  const v = S.view;
  if (!v) return;
  renderStatus();
  renderControls();
  renderHint();
  if (!v.started) {
    if ($("ov-new").classList.contains("hidden")) openNewGame(true);
    return;
  }
  if (!S.geo) return;
  renderCenter();
  renderSeats();
  renderOdds();
  renderGameOver();
  $("b-cam").classList.toggle("on", !!v.you.hole_cam);
  $("b-cam").style.display = v.hole_cam_allowed ? "" : "none";
}

function setStatus(text, you = false) {
  const el = $("status");
  el.textContent = text;
  el.classList.toggle("you", you);
}

function renderStatus() {
  const v = S.view;
  if (!v.started) return setStatus("No game yet");
  if (S.turn) return setStatus("Your turn", true);
  if (v.phase === "runout") return setStatus("All-in — running it out");
  if (v.result) {
    const r = v.result;
    const w = Object.entries(r.winnings || {});
    return setStatus(resultText(r));
  }
  if (v.to_act != null) return setStatus(`${name(v.to_act)} to act`);
  return setStatus(`Hand #${v.hand}`);
}

function resultText(r) {
  const w = Object.entries(r.winnings || {});
  if (w.length > 1) return "Split pot: " + w.map(([s, a]) => `${name(s)} $${a}`).join(", ") + (r.hand_name ? ` — ${r.hand_name}` : "");
  const who = w.length ? name(w[0][0]) : r.winners.join(" & ");
  return `${who} ${who === "You" ? "win" : "wins"} $${r.pot}${r.hand_name ? ` — ${r.hand_name}` : ""}`;
}

function name(seat) {
  const p = S.view.players[+seat];
  return p ? (p.is_you ? "You" : p.name) : "?";
}

function fmtAction(a) {
  // engine labels: "fold", "check", "call 20", "bet 30", "raise to 60", "all-in 450 (call)"
  if (!a) return "";
  let m;
  if ((m = a.match(/^raise to (\d+)/))) return `Raise to $${m[1]}`;
  if ((m = a.match(/^raise (\d+)/))) return `Raise to $${m[1]}`;
  if ((m = a.match(/^all[-_]in (\d+)/))) return `All-in $${m[1]}`;
  if ((m = a.match(/^(call|bet) (\d+)/))) return `${m[1][0].toUpperCase() + m[1].slice(1)} $${m[2]}`;
  if (a === "all_in" || a === "all-in") return "All-in";
  return a[0].toUpperCase() + a.slice(1);
}

function renderSeats() {
  const v = S.view, g = S.geo, table = $("table");
  const n = v.players.length;
  for (const k of Object.keys(S.seatEls)) if (+k >= n) { S.seatEls[k].remove(); delete S.seatEls[k]; }
  const bets = new Set();
  const pending = [];
  for (const p of v.players) {
    let el = S.seatEls[p.seat];
    if (!el) {
      el = document.createElement("div");
      el.className = "seat";
      el.innerHTML = '<div class="oddsrow"></div><div class="cards"></div><div class="plate"><span class="pos"></span><span class="dbtn">D</span>' +
        '<div class="name"></div><div class="stack"></div></div><div class="act"></div>';
      table.appendChild(el);
      S.seatEls[p.seat] = el;
    }
    const pt = seatPoint(p.seat);
    el.style.left = pt.x + "px";
    el.style.top = pt.y + "px";
    el.classList.toggle("you", p.is_you);
    el.classList.toggle("turn", v.to_act === p.seat);
    el.classList.toggle("folded", p.folded);
    el.classList.toggle("out", p.out);
    el.querySelector(".pos").textContent = p.position || "";
    el.querySelector(".pos").style.display = p.position && !p.out ? "" : "none";
    el.querySelector(".name").textContent = p.is_you ? "You" : p.name;
    el.querySelector(".dbtn").style.display = v.dealer === p.seat && !p.out ? "" : "none";
    const stack = el.querySelector(".stack");
    if (p.out) stack.innerHTML = '<span class="tag out">OUT</span>';
    else if (p.all_in) stack.innerHTML = '<span class="tag allin">ALL-IN</span>';
    else stack.textContent = "$" + p.stack.toLocaleString();
    const act = el.querySelector(".act");
    const won = v.result && v.result.winnings ? v.result.winnings[p.seat] : null;
    act.classList.toggle("won", !!won);
    act.innerHTML = won ? `🏆 +$${won.toLocaleString()}`
      : v.to_act === p.seat && p.is_bot ? '<span class="thinking">thinking…</span>'
      : (p.in_hand || p.folded ? esc(fmtAction(p.last_action)) : "");
    renderSeatCards(el, p);
    if (p.bet > 0 && v.phase !== "runout") pending.push({ p, el, pt });
  }
  // nudge seats so none overlap each other or the middle, and all stay on screen
  const moved = relaxSeats(v.players.map((p) => S.seatEls[p.seat]));
  for (const item of pending) item.pt = moved.get(item.el) || item.pt;
  // chips go down once every seat is in place, so they can avoid all of them
  const placed = [];                         // chips already put down (they avoid each other)
  for (const { p, el, pt } of pending) {
    bets.add(p.seat);
    let b = table.querySelector(`.bet[data-seat="${p.seat}"]:not([data-flying])`);
    const fresh = !b;
    if (fresh) {
      b = document.createElement("div");
      b.className = "bet";
      b.dataset.seat = p.seat;
      b.style.left = pt.x + "px"; b.style.top = pt.y + "px";
      table.appendChild(b);
    }
    b.textContent = "$" + p.bet;
    const bp = betPoint(el, pt, b, placed);   // measured after the amount is set
    placed.push({ l: bp.x - b.offsetWidth / 2 - 4, r: bp.x + b.offsetWidth / 2 + 4,
                  t: bp.y - b.offsetHeight / 2 - 3, b: bp.y + b.offsetHeight / 2 + 3 });
    if (fresh) requestAnimationFrame(() => { b.style.left = bp.x + "px"; b.style.top = bp.y + "px"; });
    else { b.style.left = bp.x + "px"; b.style.top = bp.y + "px"; }
  }
  table.querySelectorAll(".bet:not([data-flying])").forEach((b) => { if (!bets.has(+b.dataset.seat)) b.remove(); });
}

function relaxSeats(els) {
  // Start from the ideal oval spots, then push apart anything that overlaps:
  // seats vs seats, seats vs the middle block, and keep every seat on screen.
  // The middle block may slide up/down a little when a seat can't move.
  const g = S.geo, gap = 6;
  const mid = $("center");
  const C = { x: g.cx, y: g.cy, w: mid.offsetWidth / 2 + gap, h: mid.offsetHeight / 2 + gap, mid: true };
  mid.style.top = g.cy + "px"; mid.style.left = g.cx + "px";
  const yLim = Math.max(0, g.ry * 0.45);
  const boxes = els.filter(Boolean).map((el) => ({ el, x: parseFloat(el.style.left), y: parseFloat(el.style.top),
    w: el.offsetWidth / 2 + gap / 2, h: el.offsetHeight / 2 + gap / 2 }));
  const clamp = (b) => {
    if (b.mid) { b.y = Math.max(g.cy - yLim, Math.min(g.cy + yLim, b.y)); return; }
    b.x = Math.max(b.w, Math.min(g.W - b.w, b.x));
    b.y = Math.max(b.h, Math.min(g.H - b.h, b.y));
  };
  const fitsX = (b, x) => x >= b.w - 0.5 && x <= g.W - b.w + 0.5;
  const fitsY = (b, y) => y >= b.h - 0.5 && y <= g.H - b.h + 0.5;
  const pushSeats = (a, b) => {
    // two seats: split the overlap along the shorter axis (or the one with room)
    const px = a.w + b.w - Math.abs(a.x - b.x), py = a.h + b.h - Math.abs(a.y - b.y);
    if (px <= 0 || py <= 0) return false;
    const sx = a.x <= b.x ? -1 : 1, sy = a.y <= b.y ? -1 : 1;
    const xRoom = fitsX(a, a.x + sx * px / 2) && fitsX(b, b.x - sx * px / 2);
    const yRoom = fitsY(a, a.y + sy * py / 2) && fitsY(b, b.y - sy * py / 2);
    if ((px <= py && xRoom) || !yRoom) { a.x += sx * px / 2; b.x -= sx * px / 2; }
    else { a.y += sy * py / 2; b.y -= sy * py / 2; }
    return true;
  };
  const pushFromMiddle = (b) => {
    // a seat and the middle block: the seat moves sideways if it can,
    // otherwise up/down, with the middle giving way a quarter of the distance
    const px = C.w + b.w - Math.abs(b.x - C.x), py = C.h + b.h - Math.abs(b.y - C.y);
    if (px <= 0 || py <= 0) return false;
    const sx = b.x >= C.x ? 1 : -1, sy = b.y >= C.y ? 1 : -1;
    if (px <= py && fitsX(b, b.x + sx * px)) b.x += sx * px;
    else { b.y += sy * py * 0.75; C.y -= sy * py * 0.25; }
    return true;
  };
  for (let it = 0; it < 120; it++) {
    let moved = false;
    for (const b of boxes) moved = pushFromMiddle(b) || moved;
    for (let i = 0; i < boxes.length; i++)
      for (let j = i + 1; j < boxes.length; j++) moved = pushSeats(boxes[i], boxes[j]) || moved;
    boxes.forEach(clamp); clamp(C);
    if (!moved) break;
  }
  mid.style.top = C.y + "px";
  mid.style.left = C.x + "px";
  S.midY = C.y;
  const out = new Map();
  for (const b of boxes) {
    b.el.style.left = b.x + "px"; b.el.style.top = b.y + "px";
    out.set(b.el, { x: b.x, y: b.y });
  }
  return out;
}

function renderSeatCards(el, p) {
  const box = el.querySelector(".cards");
  const v = S.view;
  let want;                                   // what to show: [codes or null], faceUp flags
  if (p.out && !p.cards) want = null;
  else if (p.cards) want = { codes: p.cards, up: true };
  else if (p.has_cards && p.in_hand) want = { codes: [null, null], up: false };
  else want = null;
  if (S.dealing && S.dealHand === v.hand && !box.childElementCount && want) {
    // first draw of a new hand: deal the cards in from the middle, one by one
    const i = S.dealOrder ? S.dealOrder.indexOf(p.seat) : 0;
    const n = S.dealOrder ? S.dealOrder.length : 1;
    const pt = seatPoint(p.seat);
    for (let c = 0; c < 2; c++) {
      const card = cardEl(want.codes[c], false, "deal-in");
      card.style.setProperty("--from-x", (S.geo.cx - pt.x) + "px");
      card.style.setProperty("--from-y", (S.geo.cy - pt.y) + "px");
      card.style.animationDelay = ((c * n + Math.max(0, i)) * 120) + "ms";
      box.appendChild(card);
      if (want.up) setTimeout(() => card.classList.remove("down"), n * 2 * 120 + 250);
    }
    box.dataset.state = want.up ? "up" : "down";
    if (p.is_you) sizeYou(box);
    return;
  }
  const state = want ? (want.up ? "up:" + want.codes.join("") : "down") : "none";
  if (box.dataset.state === state && box.childElementCount) {
    box.querySelectorAll(".card").forEach((c) => c.classList.toggle("faded", p.folded));
    return;
  }
  const wasDown = box.dataset.state === "down";
  box.innerHTML = "";
  box.dataset.state = state;
  if (!want) return;
  for (let c = 0; c < 2; c++) {
    const card = cardEl(want.codes[c], want.up && !wasDown, p.folded ? "faded" : "");
    box.appendChild(card);
    if (want.up && wasDown) flipUp(card, 40 + c * 120);      // cards turned over (all-in, showdown)
  }
  if (p.is_you) sizeYou(box);
}

function sizeYou(box) {
  const k = S.geo.big > 1 ? 1.15 : 1.25;
  box.style.setProperty("--card-w", (S.geo.cardW * k).toFixed(1) + "px");
  box.style.setProperty("--card-h", (S.geo.cardW * k * 1.4).toFixed(1) + "px");
}

function renderCenter() {
  const v = S.view;
  // at the end of a hand the pot pill shows the result instead (saves a row)
  const done = v.result && v.phase !== "runout";
  $("pot").textContent = done ? resultText(v.result) : "Pot: $" + v.pot.toLocaleString();
  $("pot").classList.toggle("result", !!done);
  const idx = STREETS.indexOf(v.round);
  [...$("streets").children].forEach((s, i) => s.classList.toggle("done", i <= idx));
  // board: keep existing cards, flip in new ones
  const board = $("board");
  const cards = (v.result && v.result.run_out) ? v.result.run_out : v.board;
  const have = [...board.children].filter((c) => c.dataset.code);
  if (have.length > cards.length || have.some((c, i) => c.dataset.code !== cards[i])) { board.innerHTML = ""; }
  const now = [...board.children].filter((c) => c.dataset.code).length;
  [...board.children].forEach((c) => { if (!c.dataset.code) c.remove(); });
  cards.slice(now).forEach((code, i) => {
    const el = cardEl(code, false, now >= v.board.length && v.result && v.result.run_out ? "faded" : "");
    board.appendChild(el);
    flipUp(el, 60 + i * 140);
  });
  for (let i = cards.length; i < 5; i++) board.appendChild(Object.assign(document.createElement("div"), { className: "card empty" }));
  // result line
  const res = $("result");
  res.textContent = "";
}

/* ------------------------------------------------------------------ odds */

function oddsColor(win, players) {
  const fair = 100 / Math.max(players, 2), pct = Math.round(win * 100);
  if (pct > Math.round(fair * 1.2)) return "var(--green)";
  if (pct < Math.round(fair * 0.8)) return "var(--red)";
  return "var(--gold)";
}

function renderOdds() {
  const v = S.view, o = S.odds;
  document.querySelectorAll(".seat .odds").forEach((x) => x.remove());
  document.querySelectorAll(".seat .oddsrow").forEach((r) => r.classList.toggle("on", !!(S.view && S.view.started)));
  if (!v || !v.started || !o || o.hand !== v.hand || S.dealing || v.result) return;
  const n = o.players || 2, fair = Math.round(100 / Math.max(n, 2));
  for (const p of v.players) {
    const k = o.known ? o.known[p.seat] : null, c = o.cam ? o.cam[p.seat] : null;
    if (!k && !c) continue;
    const seatEl = S.seatEls[p.seat];
    const cards = seatEl && seatEl.querySelector(".cards");
    if (!cards || !cards.childElementCount) continue;
    const box = p.is_you ? seatEl.querySelector(".oddsrow") : cards;
    const parts = [];
    if (k) {
      let t = `Win <b style="color:${oddsColor(k[0], n)}">${Math.round(k[0] * 100)}%</b>`;
      if (k[1] >= 0.01) t += ` <span class="tie">tie ${Math.round(k[1] * 100)}%</span>`;
      parts.push(t);
    }
    if (c && (!k || Math.abs(c[0] - k[0]) >= 0.005)) {
      parts.push(`<span class="cam">👁</span> <b style="color:${oddsColor(c[0], n)}">${Math.round(c[0] * 100)}%</b>` +
        (!k && c[1] >= 0.01 ? ` <span class="tie">tie ${Math.round(c[1] * 100)}%</span>` : ""));
    }
    const el = document.createElement("div");
    el.className = "odds";
    el.innerHTML = parts.join("<br>");
    el.title = `Even share with ${n} in the hand: ${fair}%. Green above ${Math.round(fair * 1.2)}%, ` +
      `amber ${Math.round(fair * 0.8)}–${Math.round(fair * 1.2)}%, red below ${Math.round(fair * 0.8)}%.` +
      (c ? " 👁 = hole cam (every player's real cards)." : "");
    box.appendChild(el);
  }
}

/* ------------------------------------------------------------------ controls */

function rawPreset(pct) {
  const v = S.view, L = S.turn.legal;
  const toCall = L.call || 0;
  return Math.round(v.current_bet + pct * (v.pot + toCall));
}

function renderControls() {
  const v = S.view, t = S.turn;
  const ctl = $("controls");
  const presets = $("presets");
  presets.innerHTML = "";
  ctl.classList.toggle("idle", !t);
  const slider = $("slider"), amount = $("amount");
  const [bf, bc, br, ba] = ["b-fold", "b-call", "b-raise", "b-allin"].map($);
  if (t) {
    const L = t.legal;
    bf.disabled = !L.fold;
    bc.disabled = !L.check && L.call == null;
    bc.textContent = L.check ? "Check" : (L.call != null ? `Call $${L.call}` : "Call");
    ba.disabled = L.all_in == null;
    ba.textContent = L.all_in != null && window.innerWidth >= 600 ? `All-In $${L.all_in + (L.your_bet || 0)}` : "All-In";
    if (L.raise) {
      slider.disabled = amount.disabled = false;
      slider.min = L.raise.min; slider.max = L.raise.max;
      S.amount = Math.max(L.raise.min, Math.min(S.amount || L.raise.min, L.raise.max));
      slider.value = S.amount; amount.value = S.amount;
      br.disabled = false;
      const narrow = window.innerWidth < 600;
      br.textContent = S.amount >= L.raise.max ? "All-In"
        : `${L.raise.kind === "bet" ? "Bet" : (narrow ? "Raise" : "Raise to")} $${S.amount}`;
      for (const [label, pct] of PRESETS) {
        const raw = rawPreset(pct);
        const amt = Math.max(L.raise.min, Math.min(raw, L.raise.max));
        const b = document.createElement("button");
        if (raw >= L.raise.max) { b.innerHTML = `${label}<br>All-in`; b.disabled = true; }
        else b.innerHTML = `${label}<br>$${amt}`;
        b.title = presetTip(label, pct, raw, amt);
        b.onclick = () => { S.amount = amt; renderControls(); };
        presets.appendChild(b);
      }
    } else {
      slider.disabled = amount.disabled = true;
      br.disabled = true; br.textContent = "Raise";
    }
  } else {
    [bf, bc, br, ba, slider, amount].forEach((b) => (b.disabled = true));
    bc.textContent = "Check"; br.textContent = "Raise"; ba.textContent = "All-In";
  }
  // flow buttons: Next Hand / Run It Out / New Game (first, so they're never scrolled away)
  const flowAt = presets.firstChild;
  const addFlow = (b) => presets.insertBefore(b, flowAt);
  if (v && v.started && v.phase === "between" && !v.game_over) {
    const nb = document.createElement("button");
    nb.className = "flow"; nb.textContent = "Next Hand"; nb.onclick = () => send({ t: "next_hand" });
    addFlow(nb);
    if (v.result && !v.result.run_out && v.board.length < 5) {
      const rb = document.createElement("button");
      rb.className = "flow runout"; rb.textContent = "Run It Out"; rb.onclick = () => send({ t: "run_out" });
      addFlow(rb);
    }
  } else if (v && v.started && (v.game_over || v.phase === "idle")) {
    const gb = document.createElement("button");
    gb.className = "flow"; gb.textContent = "New Game"; gb.onclick = () => openNewGame();
    addFlow(gb);
  }
}

function presetTip(label, pct, raw, amt) {
  const v = S.view, L = S.turn.legal;
  const part = (of) => pct === 1 ? `the ${of}` : pct > 1 ? `${label} the ${of}` : `${label} of the ${of}`;
  if (raw >= L.raise.max) return `This size would be $${raw} - more than you have. Use All-In.`;
  if (v.current_bet === 0) return `Bet $${amt} = ${part("$" + v.pot + " pot")}`;
  const toCall = L.call || 0, extra = raw - v.current_bet;
  return `Raise to $${amt} = the $${v.current_bet} bet + $${extra} more ($${extra} is ` +
    `${part("$" + (v.pot + toCall) + " pot")}${toCall ? ` after your $${toCall} call` : ""})` +
    (amt > raw ? `\nRaised to the minimum allowed ($${amt}).` : "");
}

$("slider").addEventListener("input", (e) => { S.amount = +e.target.value; renderControls(); });
$("amount").addEventListener("change", (e) => { S.amount = Math.round(+e.target.value || 0); renderControls(); });
$("b-fold").onclick = () => act("fold");
$("b-call").onclick = () => act(S.turn && S.turn.legal.check ? "check" : "call");
$("b-raise").onclick = () => {
  const L = S.turn && S.turn.legal;
  if (!L || !L.raise) return;
  if (S.amount >= L.raise.max) return act("all_in");
  act(L.raise.kind, S.amount);
};
$("b-allin").onclick = () => act("all_in");

function act(type, amount) {
  if (!S.turn) return;
  send({ t: "act", type, amount });
  S.turn = null;
  render();
}

/* ------------------------------------------------------------------ hints */

function renderHint() {
  const panel = $("hintpanel");
  panel.classList.toggle("hidden", !S.hints);
  $("b-hints").classList.toggle("on", S.hints);
  const box = $("hint");
  const h = S.turn ? S.turn.hint : null;
  if (!S.turn) { box.innerHTML = '<div class="nodata">Waiting for your turn…</div>'; return; }
  if (!h) { box.innerHTML = '<div class="nodata">No data for this spot.</div>'; return; }
  if (h.pending) {
    box.innerHTML = `<div class="hand">Hand: ${esc(h.hand_name || "")}</div>` +
      `<div class="src">Solving the ${esc(h.street || "street")}… the hint appears when it's ready.</div>`;
    return;
  }
  const strat = Object.entries(h.strategy || {}).sort((a, b) => b[1] - a[1]);
  if (!strat.length) { box.innerHTML = '<div class="nodata">No data for this spot.</div>'; return; }
  const rec = h.recommended_action || strat[0][0];
  box.innerHTML = `<div class="hand">Hand: ${esc(h.hand_name || "")}</div>` +
    `<div class="src">${esc(h.source || "")}</div>` +
    strat.map(([a, f]) => `<div class="row"><span style="color:${actionColor(a)}">${esc(a)}</span>` +
      `<div class="barbg"><div class="bar" style="width:${Math.round(f * 100)}%;background:${actionColor(a)}"></div></div>` +
      `<span>${Math.round(f * 100)}%</span></div>`).join("") +
    `<div class="rec">Recommended: <span style="color:${actionColor(rec)}">${esc(rec)}</span></div>`;
}

const ACTION_COLORS = [["fold", "#e74c3c"], ["check", "#95a5a6"], ["call", "#2ecc71"], ["all", "#9b59b6"],
  ["raise", "#f39c12"], ["bet", "#f39c12"], ["3bet", "#e67e22"], ["4bet", "#d35400"], ["5bet", "#8e44ad"]];
function actionColor(a) {
  const k = String(a).toLowerCase().replace(/[\s_-]/g, "");
  for (const [key, col] of ACTION_COLORS) if (k.startsWith(key)) return col;
  return "#3498db";
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function toggleHints() {
  S.hints = !S.hints;
  localStorage.setItem("hints", S.hints ? "1" : "0");
  renderHint();
  setTimeout(layout, 0);
}
$("b-hints").onclick = toggleHints;
$("b-hints-close").onclick = toggleHints;

/* ------------------------------------------------------------------ menu, new game, log */

function openNewGame(first = false) {
  const v = S.view, s = (v && v.settings) || {};
  pickSeg("opt-players", s.num_players || 6);
  pickSeg("opt-stack", s.stack_bb || 100);
  pickSeg("opt-rebuy", s.rebuy ? 1 : 0);
  $("b-new-cancel").style.display = first ? "none" : "";
  show("ov-new");
}

function pickSeg(id, val) {
  for (const b of $(id).children) b.classList.toggle("sel", +b.dataset.v === +val);
}
function segVal(id) {
  const b = $(id).querySelector(".sel");
  return b ? +b.dataset.v : null;
}
for (const id of ["opt-players", "opt-stack", "opt-rebuy"]) {
  $(id).addEventListener("click", (e) => { if (e.target.dataset.v) pickSeg(id, e.target.dataset.v); });
}
$("b-new-go").onclick = () => {
  send({ t: "new_game", players: segVal("opt-players"), stack_bb: segVal("opt-stack"), rebuy: !!segVal("opt-rebuy") });
  S.overShownFor = null;
  hide("ov-new"); hide("ov-over");
};
$("b-new-cancel").onclick = () => hide("ov-new");

$("b-menu").onclick = () => {
  const v = S.view || {};
  $("m-rebuy").textContent = `♻️ Rebuys: ${v.settings && v.settings.rebuy ? "on" : "off"}`;
  $("m-cam").textContent = `👁 Hole cam: ${v.you && v.you.hole_cam ? "on" : "off"}`;
  $("m-cam").style.display = v.hole_cam_allowed === false ? "none" : "";
  show("ov-menu");
};
$("b-menu-close").onclick = () => hide("ov-menu");
$("m-new").onclick = () => { hide("ov-menu"); openNewGame(); };
$("m-rebuy").onclick = () => { send({ t: "rebuy", on: !(S.view.settings && S.view.settings.rebuy) }); hide("ov-menu"); };
$("m-cam").onclick = () => { toggleCam(); hide("ov-menu"); };
$("m-log").onclick = () => { hide("ov-menu"); openLog(); };
$("b-log-close").onclick = () => hide("ov-log");

function toggleCam() {
  if (!S.view || !S.view.started || S.view.hole_cam_allowed === false) return;
  // flip locally right away so quick double-taps can't send the same request twice
  S.view.you.hole_cam = !S.view.you.hole_cam;
  send({ t: "hole_cam", on: S.view.you.hole_cam });
  $("b-cam").classList.toggle("on", S.view.you.hole_cam);
}
$("b-cam").onclick = toggleCam;

function openLog() {
  const r = S.view && S.view.result;
  const box = $("log");
  if (!r || !r.decisions || !r.decisions.length) { box.innerHTML = '<div class="nodata">No finished hand yet.</div>'; show("ov-log"); return; }
  let street = "", html = "";
  for (const d of r.decisions) {
    if (d.street !== street) { street = d.street; html += `<div class="log-street">${esc(street)}</div>`; }
    const who = d.is_bot ? `${esc(d.name)} <span style="color:var(--muted)">${esc(d.hand || "")}</span>` : "You";
    html += `<div class="log-row"><span>${esc(d.position)}</span><span>${who}</span>` +
      `<span>${esc(fmtAction(d.action + (d.amount ? " " + d.amount : "")))}` +
      `${d.is_bot ? ` <span style="color:var(--muted);font-size:11px">(${esc(d.source || "")})</span>` : ""}</span></div>`;
  }
  box.innerHTML = html;
  show("ov-log");
}

function show(id) { $(id).classList.remove("hidden"); }
function hide(id) { $(id).classList.add("hidden"); }

fetch("/api/about").then((r) => r.json()).then((d) => {
  $("sources").innerHTML = "Source code: " + d.sources.map(
    (s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>`).join(" · ");
}).catch(() => {});

/* ------------------------------------------------------------------ game over */

function renderGameOver() {
  const go = S.view.game_over;
  if (!go) return;
  const key = S.view.table + ":" + S.view.hand;
  if (S.overShownFor === key) return;
  S.overShownFor = key;
  setTimeout(() => {
    $("go-icon").textContent = go.won ? "🏆" : "🃏";
    $("go-title").textContent = go.won ? "You won the game!" : "You're out";
    $("go-title").style.color = go.won ? "var(--gold)" : "var(--red)";
    $("go-sub").textContent = go.won ? `Last player standing out of ${go.num_players}`
      : `Finished ${ordinal(go.place)} of ${go.num_players}${go.winner ? " · " + go.winner + " won the table" : ""}`;
    $("go-tiles").innerHTML = [
      ["Hands played", go.hands, ""], ["Won", go.hands_won, "var(--green)"], ["Lost", go.hands_lost, "var(--red)"],
      ["Biggest win", "$" + go.biggest_win.toLocaleString(), "var(--gold)"], ["Peak chips", "$" + go.peak.toLocaleString(), "#60a5fa"],
    ].map(([l, val, c]) => `<div><b style="color:${c}">${val}</b><span>${l}</span></div>`).join("");
    show("ov-over");
    drawChart(go);
    if (go.won) confetti();
  }, 1500);
}
$("b-over-close").onclick = () => hide("ov-over");
$("b-over-new").onclick = () => { hide("ov-over"); openNewGame(); };

function ordinal(n) {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

const BOT_COLORS = ["#e67e22", "#9b59b6", "#1abc9c", "#e74c3c", "#95a5a6", "#d35400", "#16a085", "#c0392b", "#8e44ad"];

function drawChart(go) {
  const cv = $("chart"), dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const c = cv.getContext("2d");
  c.scale(dpr, dpr);
  const hist = go.history, hands = hist.length - 1;
  const peak = Math.max(1, ...hist.flat());
  const raw = peak / 4, mag = 10 ** Math.floor(Math.log10(Math.max(raw, 1)));
  const tick = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((t) => t >= raw);
  const ymax = tick * 4;
  const L = 52, R = 10, T = 10, B = 24;
  const x = (i) => L + (W - L - R) * (hands ? i / hands : 0);
  const y = (val) => T + (H - T - B) * (1 - val / ymax);
  c.font = "11px sans-serif";
  for (let k = 0; k <= 4; k++) {
    const yy = y(tick * k);
    c.strokeStyle = "#2a3346"; c.beginPath(); c.moveTo(L, yy); c.lineTo(W - R, yy); c.stroke();
    c.fillStyle = "#7f8c9d"; c.textAlign = "right"; c.fillText("$" + (tick * k).toLocaleString(), L - 6, yy + 4);
  }
  c.textAlign = "center";
  for (const t of [...new Set([0, Math.round(hands / 2), hands])]) c.fillText(t, x(t), H - 8);
  const seats = [...go.names.keys()].filter((s) => s !== go.your_seat).concat([go.your_seat]);
  for (const s of seats) {
    c.beginPath();
    hist.forEach((row, i) => (i ? c.lineTo(x(i), y(row[s] || 0)) : c.moveTo(x(i), y(row[s] || 0))));
    c.strokeStyle = s === go.your_seat ? (go.won ? "#f1c40f" : "#3498db") : BOT_COLORS[s % BOT_COLORS.length] + "99";
    c.lineWidth = s === go.your_seat ? 3 : 1.4;
    c.stroke();
  }
}

function confetti() {
  const cv = $("confetti");
  cv.style.display = "block";
  const W = (cv.width = innerWidth), H = (cv.height = innerHeight), c = cv.getContext("2d");
  const cols = ["#f1c40f", "#e74c3c", "#2ecc71", "#3498db", "#9b59b6", "#e67e22"];
  const bits = Array.from({ length: 140 }, () => ({ x: Math.random() * W, y: -Math.random() * H, vy: 2 + Math.random() * 3,
    vx: Math.random() * 2 - 1, r: Math.random() * 6, vr: Math.random() * .2 - .1, s: 5 + Math.random() * 6,
    col: cols[Math.floor(Math.random() * cols.length)] }));
  let frame = 0;
  (function tick() {
    c.clearRect(0, 0, W, H);
    for (const b of bits) {
      b.y += b.vy; b.x += b.vx; b.r += b.vr;
      if (frame < 120 && b.y > H) b.y = -10;
      c.save(); c.translate(b.x, b.y); c.rotate(b.r); c.fillStyle = b.col; c.fillRect(-b.s / 2, -b.s / 4, b.s, b.s / 2); c.restore();
    }
    if (++frame < 260) requestAnimationFrame(tick); else cv.style.display = "none";
  })();
}

/* ------------------------------------------------------------------ misc */

function toast(text) {
  const t = $("toast");
  t.textContent = text; t.style.display = "block";
  clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), 2500);
}

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === "h") toggleHints();
  else if (k === "o") toggleCam();
  else if (k === "n" && S.view && S.view.phase === "between" && !S.view.game_over) send({ t: "next_hand" });
});

new ResizeObserver(() => layout()).observe($("tablewrap"));
window.addEventListener("orientationchange", () => setTimeout(layout, 200));
layout();
connect();
