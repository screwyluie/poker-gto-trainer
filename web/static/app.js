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
  draws: localStorage.getItem("draws") === "1",
  seatEls: {}, geo: null, lastHint: null, overShownFor: null, amount: 0, dealing: false,
};

/* ------------------------------------------------------------------ socket */

function pref(key, fallback) {
  try { const v = localStorage.getItem(key); return v === null ? fallback : v; } catch { return fallback; }
}
function savePref(key, val) {
  try { localStorage.setItem(key, val); } catch { /* private mode etc. */ }
}
const CARD_STYLES = { classic: "Classic", band: "Color band" };
function applyCardStyle() {
  const st = pref("cardStyle", "classic");
  document.body.classList.toggle("cards-band", st === "band");
  return st;
}
applyCardStyle();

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
  S.geo = { W, H, cx: W / 2, cy: H / 2, rx: fw / 2, ry: fh / 2, cardW, landscape, seatOut, big,
            font: Math.max(11, Math.min(14, base * 0.27)) * big };
  S.layout = null;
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
    // One rank + one suit; the card style (classic corner / color band) is pure CSS.
    // \uFE0E keeps Safari from drawing the suit as an emoji.
    face.innerHTML = `<div class="rank${r.length > 1 ? " ten" : ""}">${r}</div><div class="suit-big">${SUITS[s]}\uFE0E</div>`;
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
  } else if (e.type === "level_up") {
    toast(`Blinds up: ${e.sb}/${e.bb} (level ${e.level})`, true);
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
  renderHands();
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

function renderBlinds() {
  const b = S.view && S.view.started && S.view.blinds, el = $("blinds");
  if (!b) { el.innerHTML = ""; return; }
  const cur = `<b>${b.sb}/${b.bb}</b>`;
  if (b.next_in == null) { el.innerHTML = `Blinds ${cur}`; el.title = "Blinds"; return; }
  el.innerHTML = `<span class="lv">Lv ${b.level} · </span>${cur}<span class="nx"> · next in </span><span class="up"> ↑</span>${b.next_in}`;
  el.title = `Level ${b.level}: blinds ${b.sb}/${b.bb}. Next level (${b.next[0]}/${b.next[1]}) in ${b.next_in} hand${b.next_in === 1 ? "" : "s"}`;
}

function renderStatus() {
  const v = S.view;
  renderBlinds();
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

// one word for the compact corner tag: "Raise", "Call", "Fold", "All-in"
function fmtActionShort(a) {
  if (!a) return "";
  if (/^all[-_]in/.test(a)) return "All-in";
  return fmtAction(a).split(" ")[0];
}

// short money for tight spots: 950, 1.25k, 12.5k
function fmtK(n) {
  if (n < 1000) return String(n);
  const k = n / 1000;
  return (k < 10 ? +k.toFixed(2) : k < 100 ? +k.toFixed(1) : Math.round(k)) + "k";
}

function renderSeats() {
  const v = S.view, g = S.geo, table = $("table");
  const n = v.players.length;
  for (const k of Object.keys(S.seatEls)) if (+k >= n) { S.seatEls[k].remove(); delete S.seatEls[k]; }
  const bets = new Set();
  const pending = [];
  const L = computeLayout();
  table.classList.toggle("compact", !!L.compact);
  table.classList.toggle("short", !!g.short);
  const mid = $("center");
  mid.style.left = g.cx + "px"; mid.style.top = L.midY + "px";
  S.midY = L.midY;
  for (const p of v.players) {
    let el = S.seatEls[p.seat];
    if (!el) {
      el = document.createElement("div");
      el.className = "seat";
      el.innerHTML = '<div class="oddsrow"></div><div class="cards"></div><div class="plate"><span class="pos"></span><span class="dbtn">D</span>' +
        '<div class="nm"><div class="name"></div><span class="mini"></span></div><div class="stack"></div></div><div class="act"></div>';
      table.appendChild(el);
      S.seatEls[p.seat] = el;
    }
    const pt = L.seats[p.seat];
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
    else if (L.compact && p.bet > 0 && v.phase !== "runout")
      // compact seats: the bet sits in the plate, no loose chips around the table
      stack.innerHTML = "$" + p.stack.toLocaleString() + ` <span class="pb" title="$${p.bet.toLocaleString()}">●$${fmtK(p.bet)}</span>`;
    else stack.textContent = "$" + p.stack.toLocaleString();
    const act = el.querySelector(".act");
    const won = v.result && v.result.winnings ? v.result.winnings[p.seat] : null;
    act.classList.toggle("won", !!won);
    const tag = L.compact && !p.is_you;       // compact: a small corner tag, amount is in the plate
    act.innerHTML = won ? (tag ? `🏆+${won.toLocaleString()}` : `🏆 +$${won.toLocaleString()}`)
      : v.to_act === p.seat && p.is_bot ? `<span class="thinking">${tag ? "…" : "thinking…"}</span>`
      : (p.in_hand || p.folded ? esc(tag ? fmtActionShort(p.last_action) : fmtAction(p.last_action)) : "");
    renderSeatCards(el, p);
    if (p.bet > 0 && v.phase !== "runout" && !L.compact) pending.push({ p, el, pt });
  }
  for (const { p, pt } of pending) {
    bets.add(p.seat);
    let b = table.querySelector(`.bet[data-seat="${p.seat}"]:not([data-flying])`);
    const spot = L.chips[p.seat];
    if (!b) {
      b = document.createElement("div");
      b.className = "bet";
      b.dataset.seat = p.seat;
      b.style.left = pt.x + "px"; b.style.top = pt.y + "px";
      table.appendChild(b);
      requestAnimationFrame(() => { b.style.left = spot.x + "px"; b.style.top = spot.y + "px"; });
    }
    b.textContent = "$" + p.bet;
  }
  table.querySelectorAll(".bet:not([data-flying])").forEach((b) => { if (!bets.has(+b.dataset.seat)) b.remove(); });
}

// Compact plates: measure the widest a plate can get (two face-up cards, or the
// hole cam's %, and a big stack with a bet) in this browser's own fonts, so phones
// with wider text or a bigger font setting still get seats that don't overlap.
function compactPlateW() {
  const v = S.view, table = $("table");
  const total = v.players.reduce((t, p) => t + (p.stack || 0) + (p.bet || 0), 0);
  const name = v.players.reduce((a, p) => !p.is_you && (p.name || "").length > a.length ? p.name : a, "Bot8");
  const cam = !!S.geo.cam;
  const ck = [S.geo.W, S.geo.font, name, total, cam].join(":");
  if (S.plateProbe && S.plateProbe.ck === ck) return S.plateProbe.w;
  const had = table.classList.contains("compact");
  table.classList.add("compact");
  const stack = `$${total.toLocaleString()} <span class="pb">●$${fmtK(Math.min(total, 9990))}</span>`;   // e.g. "$9,000 ●$9.99k"
  const tile = (t) => `<span class="mc red">${t}\uFE0E</span>`;
  // two face-up cards, and the hole cam's % after them when the cam is on
  const minis = [`<span class="mini">${tile("Q♥") + tile("Q♦")}</span>` + (cam ? '<span class="odds"><b>100%</b></span>' : "")];
  let w = 0;
  for (const m of minis) {
    const el = document.createElement("div");
    el.className = "seat";
    el.style.cssText = "visibility:hidden;left:0;top:0";
    el.innerHTML = `<div class="plate"><div class="nm"><div class="name">${esc(name)}</div>${m}</div>` +
      `<div class="stack">${stack}</div></div>`;
    table.appendChild(el);
    w = Math.max(w, el.querySelector(".plate").offsetWidth);
    el.remove();
  }
  if (!had) table.classList.remove("compact");
  w = Math.max(w, 96);                       // the plates' min-width
  S.plateProbe = { ck, w };
  return w;
}

/* ---- fixed layout ----------------------------------------------------------
 * Seats, the middle block and every chip spot are worked out once per screen
 * size / table size, from fixed full-size boxes (both cards, longest labels, a
 * full board, a wide chip). Nothing moves because of what happens in a hand.
 */

function nominal(you) {
  const g = S.geo, s = g.big, f = g.font;
  if (g.compact && !you) {
    // compact seat: "Bot4 ▮▮" over "$1,000" in one small plate, action label below
    const tile = 11 * 0.62 * 3 + 6;                     // a face-up mini card, "10♥"
    // name + two mini cards face up, or two backs plus the hole cam's "👁23%"
    const top = Math.max(f * 0.62 * 4 + 2 * tile + 4, f * 0.62 * 4 + 2 * 10 + 30 + 12);
    const bottom = f * 0.62 * 13;                       // "$1,000 ●$1,000": stack plus bet
    const plateW = Math.max(top, bottom) + 18;
    const plateH = f * 1.2 * 2 + 6 + 2 + 3;              // two lines (measured 34px at 11px)
    // position, dealer button and action sit in a row above the plate (16px)
    return { w: (Math.max(plateW, f * 0.62 * 7 + 18, compactPlateW() + 6)) / 2, h: (plateH + TAG_ROW) / 2 };
  }
  const cw = g.cardW * (you ? (g.youK || (s > 1 ? 1.15 : 1.25)) : 1);
  const cardsW = 2 * cw + 3 * s, cardsH = cw * 1.4;
  const plateW = Math.max(g.cardW * 1.9, f * 0.6 * 7) + 18 * s + 2;      // "$1,000" fits
  const plateH = f * 1.2 * 2 + 6 * s + 2;
  const w = Math.max(cardsW, plateW);
  if (!g.compact) {
    // every layout except the compact one: as before, plus room so your own
    // action label isn't cut off at the bottom of the table
    const actH = 11 * s * 1.45;                    // action label: short, may overhang a little
    return { w: w / 2, h: (cardsH + plateH + actH + 9 * s + (you ? 19 * s + 9 : 0)) / 2 };
  }
  // compact layout, your seat: action label can become the larger "🏆 +$1,234";
  // the Win badge sits above your cards, up to two lines (the hole cam adds one),
  // as wide as "Win 44% tie 4% · need 40%" (the $ detail is hidden on phones)
  const actH = Math.max(11 * s * 1.45, (f + 1) * 1.45) + 2;
  const badgeW = f * 0.6 * 27 + 16 * s;
  const badgeH = (g.cam ? 2 : 1) * 17 * s + 4;
  const h = cardsH + plateH + actH + 9 * s + badgeH + 6;
  return { w: w / 2, h: h / 2, badgeW, badgeH };
}

function midNominal() {
  const g = S.geo, s = g.big, f = g.font, bw = g.cardW * (g.boardK || 1);
  const boardW = 5 * bw + 4 * bw * 0.08, boardH = bw * 1.4;
  const streetsH = g.short ? 0 : 10 * s * 1.25 + 4 * s + 2, potH = ((f + 2) * 1.25 + 6 * s + 2) * 1.8;
  return { w: Math.max(boardW, bw * 6) / 2, h: (streetsH + potH + boardH + 12) / 2 };
}

// Phones held upright: fixed seat plans (x%, y% of the table area), clockwise
// from you at the bottom. The middle block sits at MID_Y%.
const PORTRAIT_SLOTS = {
  6: [[50, 90], [14, 66], [14, 31], [50, 9], [86, 31], [86, 66]],
  9: [[50, 90], [19, 76], [11, 53], [13, 28], [32, 8], [68, 8], [87, 28], [89, 53], [81, 76]],
};
const PORTRAIT_MID_Y = { 6: 48, 9: 45 };
// 9 players on a phone: compact seats (no full-size card backs), placed so no
// seat sits level with the board: the side seats are above or below it.
const COMPACT_X_9 = [50, 15, 10, 10, 25, 75, 90, 90, 85];   // x% per seat, clockwise from you
const COMPACT_X_6 = [50, 12, 15, 50, 85, 88];               // you, then clockwise around the table
const TAG_ROW = 16;                      // compact seats: height of the tag row above the plate

// 6 players, curving round the table: one seat top centre, one each side a little
// lower, the board, one each side just above your Win bar, then you
function compactRows6(g, seatH, midH, youH, seatW) {
  const youTop = g.H - youH;
  const slack = Math.max(0, youTop - (2 * seatH + midH));
  // how much lower the upper sides sit; a whole seat lower if three won't fit side by side
  const tight = 3 * seatW + 12 > g.W;
  const drop = Math.min(tight ? seatH : seatH * 0.6, tight ? slack : slack * 0.35);
  const spare = (slack - drop) / 4;
  const rows = { top: seatH / 2 + spare };
  rows.side = rows.top + drop;
  rows.mid = rows.side + seatH / 2 + spare + midH / 2;
  rows.lower = youTop - seatH / 2;                            // right above your Win bar
  rows.you = g.H - youH / 2;
  return rows;
}

// Rows from the top: top pair, upper sides, the board, lower sides, bottom sides
// (level with your cards), and you. Each row gets its real height; spare height
// is shared out between the gaps, so no seat ever sits level with the board.
function compactRows(g, seatH, midH, youH, badgeH, aboveBadge) {
  const youTop = g.H - youH;
  if (aboveBadge) {
    // narrow phones: the lower side seats would run into your Win bar, so the side
    // column (top, upper, board, lower) all fits above it
    const spare = Math.max(0, youTop - (4 * seatH + midH)) / 4;
    const rows = { top: seatH / 2 + spare / 2 };
    rows.upper = rows.top + seatH + spare;
    rows.mid = rows.upper + seatH / 2 + spare + midH / 2;
    rows.lower = rows.mid + midH / 2 + spare + seatH / 2;
    rows.you = g.H - youH / 2;
    rows.bottom = youTop + badgeH + seatH / 2 + 1;
    return rows;
  }
  const rows = { top: seatH / 2 };
  const need = 4 * seatH + midH;               // side column: top, upper, board, lower, bottom
  const spare = Math.max(0, g.H - Math.max(need, need - seatH + youH)) / 5;
  rows.upper = rows.top + seatH + spare;
  rows.mid = rows.upper + seatH / 2 + spare + midH / 2;
  rows.lower = rows.mid + midH / 2 + spare + seatH / 2;
  rows.you = g.H - youH / 2;
  // the bottom side seats sit beside your cards, below your (wide) Win badge
  rows.bottom = Math.max(rows.lower + seatH + spare, rows.you - youH / 2 + badgeH + seatH / 2 + 1);
  return rows;
}
const COMPACT_BOARD = 1.2;               // board cards this much bigger when seats are compact

function computeLayout() {
  const v = S.view, g = S.geo, n = v.players.length;
  const key = [g.W, g.H, n, v.you.seat, g.big, !!(v.you && v.you.hole_cam)].join(":");
  if (S.layout && S.layout.key === key) return S.layout;
  const gap = 6;
  const compact = !g.landscape && (n === 9 || n === 6);
  g.compact = compact;
  // short phones (table area under ~560px) get a normal-size board and smaller
  // cards for you, so the side seats still clear the board
  const short = compact && g.H < 560;
  g.short = short;                         // also hides the street markers (the board shows the street)
  g.cam = !!(v.you && v.you.hole_cam);
  g.boardK = compact ? (short ? 1.0 : COMPACT_BOARD) : 1;
  g.youK = short ? 1.1 : null;
  document.documentElement.style.setProperty("--board-card-w", (g.cardW * g.boardK).toFixed(1) + "px");
  let slots = !g.landscape && PORTRAIT_SLOTS[n];
  let midY = slots ? g.H * PORTRAIT_MID_Y[n] / 100 : g.cy;
  if (compact) {
    // (the solver below pads the board block by a full gap on each side, seats by half)
    const seatH = 2 * nominal(false).h + gap, youH = 2 * nominal(true).h + gap;
    let midH = 2 * midNominal().h + 2 * gap;
    if (n === 9) {
      // do the lower side seats reach your Win bar sideways? then they go above it,
      // with the board made a little smaller if that's what it takes to fit
      const sw = 2 * nominal(false).w + gap, yb = nominal(true);
      const aboveBadge = Math.max(g.W * 0.10, sw / 2) + sw / 2 > g.W / 2 - yb.badgeW / 2;
      if (aboveBadge) {
        while (g.boardK > 0.8 && 4 * seatH + midH > g.H - youH) {
          g.boardK = Math.round((g.boardK - 0.05) * 100) / 100;
          midH = 2 * midNominal().h + 2 * gap;
        }
        document.documentElement.style.setProperty("--board-card-w", (g.cardW * g.boardK).toFixed(1) + "px");
      }
      const r = compactRows(g, seatH, midH, youH, yb.badgeH, aboveBadge);
      const ys = [r.you, r.bottom, r.lower, r.upper, r.top, r.top, r.upper, r.lower, r.bottom];
      slots = COMPACT_X_9.map((x, k) => [x, 100 * ys[k] / g.H]);
      midY = r.mid;
    } else {
      const r = compactRows6(g, seatH, midH, youH, 2 * nominal(false).w + gap);
      const ys = [r.you, r.lower, r.side, r.top, r.side, r.lower];
      slots = COMPACT_X_6.map((x, k) => [x, 100 * ys[k] / g.H]);
      midY = r.mid;
    }
  }
  const C = { x: g.cx, y: midY, ...midNominal() };
  C.w += gap; C.h += gap;
  const yLim = g.ry * 0.45, midY0 = C.y;
  const me = v.you.seat ?? 0;
  const boxes = v.players.map((p) => {
    const k = (p.seat - me + n) % n;
    const pt = slots ? { x: g.W * slots[k][0] / 100, y: g.H * slots[k][1] / 100 } : seatPoint(p.seat);
    const nb = nominal(p.seat === v.you.seat);
    return { seat: p.seat, x: pt.x, y: pt.y, w: nb.w + gap / 2, h: nb.h + gap / 2,
             badgeW: nb.badgeW, badgeH: nb.badgeH };
  });
  // your Win badge is wider than your cards: keep seats out of it too
  const badgeRect = (b) => ({ l: b.x - b.badgeW / 2, r: b.x + b.badgeW / 2, t: b.y - b.h, b: b.y - b.h + b.badgeH });
  const fitsX = (b, x) => x >= b.w - 0.5 && x <= g.W - b.w + 0.5;
  const fitsY = (b, y) => y >= b.h - 0.5 && y <= g.H - b.h + 0.5;
  const clamp = (b) => { b.x = Math.max(b.w, Math.min(g.W - b.w, b.x)); b.y = Math.max(b.h, Math.min(g.H - b.h, b.y)); };
  for (let it = 0; it < 150; it++) {
    let moved = false;
    for (const b of boxes) {                       // seat vs the middle block
      const px = C.w + b.w - Math.abs(b.x - C.x), py = C.h + b.h - Math.abs(b.y - C.y);
      if (px > 0.5 && py > 0.5) {         // ignore sub-pixel touches (they'd make it creep)
        const sx = b.x >= C.x ? 1 : -1, sy = b.y >= C.y ? 1 : -1;
        if (px <= py && fitsX(b, b.x + sx * px)) b.x += sx * px;
        else { b.y += sy * py * 0.75; C.y -= sy * py * 0.25; }
        moved = true;
      }
    }
    const youBox = compact && boxes.find((b) => b.badgeW);   // (other layouts have room already)
    if (youBox) for (const b of boxes) {                   // seat vs your Win badge
      if (b === youBox) continue;
      const r = badgeRect(youBox);
      const px = Math.min(r.r, b.x + b.w) - Math.max(r.l, b.x - b.w), py = Math.min(r.b, b.y + b.h) - Math.max(r.t, b.y - b.h);
      if (px > 0.5 && py > 0.5) {
        const sx = b.x >= youBox.x ? 1 : -1;
        if (fitsX(b, b.x + sx * px)) b.x += sx * px; else b.y -= py;
        moved = true;
      }
    }
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {   // seat vs seat
      const a = boxes[i], b = boxes[j];
      const px = a.w + b.w - Math.abs(a.x - b.x), py = a.h + b.h - Math.abs(a.y - b.y);
      if (px <= 0.5 || py <= 0.5) continue;
      const sx = a.x <= b.x ? -1 : 1, sy = a.y <= b.y ? -1 : 1;
      const xRoom = fitsX(a, a.x + sx * px / 2) && fitsX(b, b.x - sx * px / 2);
      const yRoom = fitsY(a, a.y + sy * py / 2) && fitsY(b, b.y - sy * py / 2);
      if ((px <= py && xRoom) || !yRoom) { a.x += sx * px / 2; b.x -= sx * px / 2; }
      else { a.y += sy * py / 2; b.y -= sy * py / 2; }
      moved = true;
    }
    boxes.forEach(clamp);
    C.y = Math.max(midY0 - yLim, Math.min(midY0 + yLim, C.y));
    if (!moved) break;
  }
  // chip spots: one fixed spot per seat, clear of every seat, the middle and each other
  const s = g.big, f = g.font;
  const cw = 14 * s + 6 + f * 0.62 * 6, ch = Math.max(14 * s, f * 1.2) + 4;
  const rect = (b) => ({ l: b.x - b.w, r: b.x + b.w, t: b.y - b.h, b: b.y + b.h });
  const mid = rect(C);
  const seatRects = boxes.map(rect);
  boxes.filter((b) => b.badgeW).forEach((b) => seatRects.push(badgeRect(b)));
  const placed = [];
  const chips = {};
  boxes.forEach((b, i) => {
    if (compact) return;                             // compact: every bet shows in its plate
    const own = seatRects[i];
    const blocked = [mid, ...seatRects.filter((_, j) => j !== i), ...placed];
    const area = (x, y) => {
      const c = { l: x - cw / 2, r: x + cw / 2, t: y - ch / 2, b: y + ch / 2 };
      const ov = (o) => Math.max(0, Math.min(c.r, o.r) - Math.max(c.l, o.l)) * Math.max(0, Math.min(c.b, o.b) - Math.max(c.t, o.t));
      let a = ov(own) * 4 + blocked.reduce((sum, o) => sum + ov(o), 0);
      if (c.l < 0 || c.t < 0 || c.r > g.W || c.b > g.H) a += 1e6;
      return a;
    };
    const dx = C.x - b.x, dy = C.y - b.y, d = Math.hypot(dx, dy) || 1, ux = dx / d, uy = dy / d;
    const dirs = [[ux, uy], [Math.sign(dx) || 1, 0], [0, Math.sign(dy) || 1], [-uy, ux], [uy, -ux],
      [(ux - uy) / Math.SQRT2, (uy + ux) / Math.SQRT2], [(ux + uy) / Math.SQRT2, (uy - ux) / Math.SQRT2]];
    let best = null, bestA = Infinity;
    for (const [dxu, dyu] of dirs) {
      // distance at which the chip just clears its own seat box along this direction
      const tx = Math.abs(dxu) > 1e-6 ? (b.w + cw / 2) / Math.abs(dxu) : Infinity;
      const ty = Math.abs(dyu) > 1e-6 ? (b.h + ch / 2) / Math.abs(dyu) : Infinity;
      const t0 = Math.min(tx, ty);
      for (const t of [t0 + 6, t0 + 3, t0, t0 + 12, t0 + 20, t0 + 30, t0 + 42]) {
        const x = b.x + dxu * t, y = b.y + dyu * t, a = area(x, y);
        if (a < bestA) { bestA = a; best = { x, y }; }
        if (a === 0) break;
      }
      if (bestA === 0) break;
    }
    chips[b.seat] = best;
    placed.push({ l: best.x - cw / 2 - 4, r: best.x + cw / 2 + 4, t: best.y - ch / 2 - 3, b: best.y + ch / 2 + 3 });
  });
  const seats = {};
  for (const b of boxes) seats[b.seat] = { x: b.x, y: b.y };
  S.layout = { key, seats, chips, midY: C.y, compact };
  return S.layout;
}

function renderMini(el, p) {
  // compact seats: two tiny card backs while in the hand, the real cards as small
  // text tiles when they're shown (showdown, hole cam)
  const mini = el.querySelector(".mini");
  let html = "";
  if (p.cards && !(p.out && !p.cards)) {
    html = p.cards.map((c) => {
      const r = c[0], s = c.slice(-1);                 // "T" for ten keeps the plate narrow
      return `<span class="mc${s === "h" || s === "d" ? " red" : ""}">${r}${SUITS[s]}\uFE0E</span>`;
    }).join("");
  } else if (p.has_cards && p.in_hand) html = '<i class="mb"></i><i class="mb"></i>';
  if (mini.dataset.html !== html) { mini.innerHTML = html; mini.dataset.html = html; }
  mini.classList.toggle("faded", !!p.folded);
}

function renderSeatCards(el, p) {
  const box = el.querySelector(".cards");
  const v = S.view;
  if (S.layout && S.layout.compact && !p.is_you) {
    if (box.childElementCount) { box.innerHTML = ""; box.dataset.state = "none"; }
    renderMini(el, p);
    return;
  }
  const mini = el.querySelector(".mini");
  if (mini && mini.childElementCount) { mini.innerHTML = ""; mini.dataset.html = ""; }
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
  const k = S.geo.youK || (S.geo.big > 1 ? 1.15 : 1.25);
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
    if (!cards) continue;
    if (S.layout && S.layout.compact && !p.is_you) {
      // compact seat: the hole cam's % goes in the plate, after the cards
      const mini = seatEl.querySelector(".mini");
      if (!c || !mini || !mini.childElementCount) continue;
      const tag = document.createElement("span");
      tag.className = "odds";
      tag.innerHTML = `<b style="color:${oddsColor(c[0], n)}">${Math.round(c[0] * 100)}%</b>`;
      tag.title = "Hole cam: this player's real chance of winning";
      seatEl.querySelector(".nm").appendChild(tag);
      continue;
    }
    if (!cards.childElementCount) continue;
    const box = p.is_you ? seatEl.querySelector(".oddsrow") : cards;
    const parts = [];
    if (k) {
      let t = `Win <b style="color:${oddsColor(k[0], n)}">${Math.round(k[0] * 100)}%</b>`;
      if (k[1] >= 0.01) t += ` <span class="tie">tie ${Math.round(k[1] * 100)}%</span>`;
      if (p.is_you) t += potOddsText(k);
      parts.push(t);
    }
    if (c && (!k || Math.abs(c[0] - k[0]) >= 0.005)) {
      parts.push(`<span class="cam">👁</span> <b style="color:${oddsColor(c[0], n)}">${Math.round(c[0] * 100)}%</b>` +
        (!k && c[1] >= 0.01 ? ` <span class="tie">tie ${Math.round(c[1] * 100)}%</span>` : ""));
    }
    const el = document.createElement("div");
    el.className = "odds";
    el.innerHTML = parts.join("<br>");
    const po = p.is_you && k ? potOdds() : null;
    el.title = (po ? `Pot odds: call ${money(po.call)} to win ${money(po.pot)}, so you need to win ` +
      `${Math.round(po.need * 100)}% of the time to break even.\n` : "") +
      `Even share with ${n} in the hand: ${fair}%. Green above ${Math.round(fair * 1.2)}%, ` +
      `amber ${Math.round(fair * 0.8)}–${Math.round(fair * 1.2)}%, red below ${Math.round(fair * 0.8)}%.` +
      (c ? " 👁 = hole cam (every player's real cards)." : "");
    box.appendChild(el);
  }
}

/* Pot odds when you face a bet: the share of the final pot your call is, i.e. how
   often you need to win for calling to break even. Green when your win chance
   (ties count half) beats it, red when it doesn't. */
const money = (n) => "$" + Math.round(n).toLocaleString();

function potOdds() {
  const v = S.view, t = S.turn;
  const call = t && t.legal && t.legal.call;
  if (!v || !call) return null;
  return { call, pot: v.pot, need: call / (v.pot + call) };
}

function potOddsText(k) {
  const po = potOdds();
  if (!po) return "";
  const eq = k[0] + k[1] / 2, ok = eq >= po.need;
  return ` · need <b style="color:${ok ? "#2ecc71" : "#e74c3c"}">${Math.round(po.need * 100)}%</b>` +
    `<span class="po-detail"> (${money(po.call)} to win ${money(po.pot)})</span>`;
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

// Desktop: the side panel is always open, with the advisor on top when H is on and
// the hand breakdown under it. Smaller screens: the panel is just the advisor card.
const DESKTOP = window.matchMedia("(min-width: 1000px)");
function isDesktop() { return DESKTOP.matches; }

function renderHint() {
  const panel = $("hintpanel");
  // your hand only shows while you're in a live hand (the server stops sending it
  // once you fold or the hand ends)
  const made = !!(S.draws && S.view && S.view.started && S.view.you && S.view.you.made);
  panel.classList.toggle("hidden", !S.hints && !made && !isDesktop());
  $("advsec").classList.toggle("hidden", !S.hints);
  $("madesec").classList.toggle("hidden", !made);
  $("b-hints").classList.toggle("on", S.hints);
  $("b-draws").classList.toggle("on", S.draws);
  renderMade();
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

/* ------------------------------------------------------------------ hand breakdown (desktop panel) */

// colours by hand class, best first (matches hand_summary.CATEGORY)
const HAND_COLORS = ["#f1c40f", "#f1c40f", "#e67e22", "#e67e22", "#9b59b6", "#3498db", "#1abc9c", "#2ecc71", "#95a5a6", "#64748b"];

function tileHtml(code, cls = "") {
  const r = code[0] === "T" ? "10" : code[0], s = code.slice(-1);
  return `<span class="mc${s === "h" || s === "d" ? " red" : ""}${cls ? " " + cls : ""}">${r}${SUITS[s]}\uFE0E</span>`;
}

function renderHands() {
  if (!isDesktop()) return;
  const v = S.view, r = v && v.started ? v.result : null;
  // shown from the end of a hand until the next one is dealt
  const last = r && r.hands ? { hand: r.hand, hands: r.hands, board: r.hands_board || [], runOut: !!r.run_out } : null;
  const box = $("hands"), key = JSON.stringify(last);
  if (key === S.handsKey) return;
  S.handsKey = key;
  document.querySelector("#handsec h3").classList.toggle("hidden", !last);
  if (!last) { box.innerHTML = ""; return; }
  $("hands-title").textContent = `Hand #${last.hand}` + (last.runOut ? " · run out" : "");
  if (!last.hands.length) { box.innerHTML = '<div class="nodata">No hands to show.</div>'; return; }
  const board = last.board.length
    ? `<div class="hb-board"><span>${last.runOut ? "Run-out board" : "Board"}</span><span class="mini">${last.board.map((c) => tileHtml(c)).join("")}</span></div>`
    : '<div class="hb-board"><span>No board: the hand ended before the flop</span></div>';
  box.innerHTML = board + last.hands.map((h) => {
    const hole = new Set(h.hole);
    const used = h.cards.map((c) => tileHtml(c, hole.has(c) ? "own" : "")).join("");
    const tags = (h.best ? '<span class="hb-best">★ best</span>' : "") + (h.won > 0 ? `<span class="hb-won">🏆 +$${h.won.toLocaleString()}</span>` : "") +
      (h.folded ? '<span class="hb-fold">folded</span>' : "");
    return `<div class="hb${h.folded ? " folded" : ""}${h.best ? " best" : ""}">` +
      `<div class="hb-top"><span class="hb-name">${esc(h.name)}</span><span class="mini">${h.hole.map((c) => tileHtml(c)).join("")}</span>${tags}</div>` +
      `<div class="hb-hand"><span style="color:${HAND_COLORS[h.cat] || "#cbd5e1"}">${esc(h.hand)}</span></div>` +
      `<div class="hb-five mini">${used}</div></div>`;
  }).join("");
}

/* ------------------------------------------------------------------ your hand and draws (D) */

function renderMade() {
  const box = $("made");
  if (!S.draws) return;
  const v = S.view, m = v && v.started && v.you ? v.you.made : null;
  if (!m) { box.innerHTML = ""; return; }
  const n = (v.board || []).length;
  let html = `<div class="mk-now"><b style="color:${HAND_COLORS[m.cat] || "#cbd5e1"}">${esc(m.hand)}</b>` +
    (m.board_plays ? '<span class="mk-note">on the board</span>' : "") + "</div>";
  const pct = (p) => p < 1 ? "<1%" : (p < 10 ? p.toFixed(1) : Math.round(p)) + "%";
  if (n >= 3 && n < 5) {
    html += `<div class="mk-title">Drawing to <span>${n === 3 ? "by the river" : "on the river"}</span></div>`;
    html += m.draws.length
      ? '<div class="mk-draws">' + m.draws.map((d) =>
          `<div class="drow${d.backdoor ? " bd" : ""}" title="Chance to make at least this hand by the river` +
          `${d.backdoor ? " (needs both the turn and the river)" : ""}">` +
          `<span class="dn" style="color:${HAND_COLORS[d.cat] || "#cbd5e1"}">${esc(d.name)}</span>` +
          `${d.backdoor ? '<span class="dbd">backdoor</span>' : ""}<span class="dp">${pct(d.pct)}</span></div>`).join("") + "</div>"
      : '<div class="mk-none">Nothing better to draw to</div>';
  } else if (n === 0) {
    html += '<div class="mk-none">Draws show from the flop</div>';
  }
  box.innerHTML = html;
}

function toggleDraws() {
  S.draws = !S.draws;
  savePref("draws", S.draws ? "1" : "0");
  renderHint();
  setTimeout(layout, 0);
}
$("b-draws").onclick = toggleDraws;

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
  pickSeg("opt-blinds", Math.max(0, BLIND_SPEEDS.indexOf(s.blind_speed || "fixed")));
  blindsNote();
  $("b-new-cancel").style.display = first ? "none" : "";
  show("ov-new");
}

const BLIND_SPEEDS = ["fixed", "slow", "normal", "turbo"];
const BLIND_NOTES = ["Blinds stay at 5/10 all game", "Blinds go up every 3 orbits of the button",
  "Blinds go up every 2 orbits of the button", "Blinds go up every orbit of the button"];
function blindsNote() { $("blinds-note").textContent = BLIND_NOTES[segVal("opt-blinds") || 0]; }

function pickSeg(id, val) {
  for (const b of $(id).children) b.classList.toggle("sel", +b.dataset.v === +val);
}
function segVal(id) {
  const b = $(id).querySelector(".sel");
  return b ? +b.dataset.v : null;
}
for (const id of ["opt-players", "opt-stack", "opt-rebuy", "opt-blinds"]) {
  $(id).addEventListener("click", (e) => {
    if (e.target.dataset.v) { pickSeg(id, e.target.dataset.v); if (id === "opt-blinds") blindsNote(); }
  });
}
$("b-new-go").onclick = () => {
  send({ t: "new_game", players: segVal("opt-players"), stack_bb: segVal("opt-stack"), rebuy: !!segVal("opt-rebuy"),
         blind_speed: BLIND_SPEEDS[segVal("opt-blinds") || 0] });
  S.overShownFor = null;
  hide("ov-new"); hide("ov-over");
};
$("b-new-cancel").onclick = () => hide("ov-new");

$("b-menu").onclick = () => {
  const v = S.view || {};
  $("m-rebuy").textContent = `♻️ Rebuys: ${v.settings && v.settings.rebuy ? "on" : "off"}`;
  $("m-cam").textContent = `👁 Hole cam: ${v.you && v.you.hole_cam ? "on" : "off"}`;
  $("m-cam").style.display = v.hole_cam_allowed === false ? "none" : "";
  $("m-cards").textContent = `🂡 Card style: ${CARD_STYLES[applyCardStyle()]}`;
  show("ov-menu");
};
$("b-menu-close").onclick = () => hide("ov-menu");
$("m-new").onclick = () => { hide("ov-menu"); openNewGame(); };
$("m-rebuy").onclick = () => { send({ t: "rebuy", on: !(S.view.settings && S.view.settings.rebuy) }); hide("ov-menu"); };
$("m-cam").onclick = () => { toggleCam(); hide("ov-menu"); };
$("m-log").onclick = () => { hide("ov-menu"); openLog(); };
$("m-cards").onclick = () => {
  savePref("cardStyle", applyCardStyle() === "band" ? "classic" : "band");
  $("m-cards").textContent = `🂡 Card style: ${CARD_STYLES[applyCardStyle()]}`;
};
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
  const r = S.view && S.view.last_hand;
  const box = $("log");
  if (!r || !r.decisions || !r.decisions.length) { box.innerHTML = '<div class="nodata">No hands finished yet.</div>'; show("ov-log"); return; }
  let street = "", html = `<div class="log-street">Hand #${esc(String(r.hand))}</div>`;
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
  // Timed in seconds (not frames) so 60/120/144 Hz screens all get the same show:
  // pieces keep raining for RAIN seconds, then the rest fall off the bottom.
  const cv = $("confetti"), dpr = window.devicePixelRatio || 1;
  cancelAnimationFrame(cv._raf);
  cv.style.display = "block";
  const W = innerWidth, H = innerHeight;
  cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + "px"; cv.style.height = H + "px";
  const c = cv.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  const RAIN = 5, cols = ["#f1c40f", "#e74c3c", "#2ecc71", "#3498db", "#9b59b6", "#e67e22"];
  const n = Math.round(Math.min(260, Math.max(120, W * H / 6000)));
  const piece = (top) => ({ x: Math.random() * W, y: top ? -10 - Math.random() * 40 : -Math.random() * H * 0.6,
    vy: 140 + Math.random() * 160, vx: Math.random() * 80 - 40, r: Math.random() * 6, vr: Math.random() * 8 - 4,
    sway: Math.random() * 6.28, s: 6 + Math.random() * 7, col: cols[Math.floor(Math.random() * cols.length)] });
  const bits = Array.from({ length: n }, () => piece(false));
  const t0 = performance.now();
  let last = t0;
  (function tick(now) {
    const dt = Math.min(0.05, (now - last) / 1000), t = (now - t0) / 1000;
    last = now;
    c.clearRect(0, 0, W, H);
    let alive = 0;
    for (const b of bits) {
      b.y += b.vy * dt; b.x += (b.vx + Math.sin(t * 3 + b.sway) * 30) * dt; b.r += b.vr * dt;
      if (b.y > H + 20) { if (t < RAIN) Object.assign(b, piece(true)); else continue; }
      alive++;
      c.save(); c.translate(b.x, b.y); c.rotate(b.r); c.fillStyle = b.col;
      c.fillRect(-b.s / 2, -b.s / 4, b.s, b.s / 2); c.restore();
    }
    if (alive && t < RAIN + 6) cv._raf = requestAnimationFrame(tick);
    else { c.clearRect(0, 0, W, H); cv.style.display = "none"; }
  })(t0);
}

/* ------------------------------------------------------------------ misc */

function toast(text, info = false) {
  const t = $("toast");
  t.textContent = text; t.style.display = "block";
  t.classList.toggle("info", info);              // gold notice instead of the red error style
  clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), info ? 3500 : 2500);
}

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === "h") toggleHints();
  else if (k === "d") toggleDraws();
  else if (k === "o") toggleCam();
  else if (k === "n" && S.view && S.view.phase === "between" && !S.view.game_over) send({ t: "next_hand" });
});

new ResizeObserver(() => layout()).observe($("tablewrap"));
DESKTOP.addEventListener("change", () => { S.handsKey = null; renderHint(); renderHands(); setTimeout(layout, 0); });
window.addEventListener("orientationchange", () => setTimeout(layout, 200));
layout();
connect();
