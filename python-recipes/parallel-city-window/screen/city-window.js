/* City Window: the screen. device/player.html inlines it for the Raspberry Pi; any page can mount it.
   CityWindow.mount(root, pack, opts) draws a 600-tall screen into root (1024 wide, or opts.width up to 1067 to fill a 16:9 panel) and returns { setSky, setBlocks, flip, open, close, hits, busy, destroy }.
   opts.prefs ({ at, blocks, more, less }) and opts.onPrefs(prefs) add the board's "more of / less of" control (the device passes them).
   Everything that changes comes from the pack (made by citypack); the sky, weather, street and board logic are shared code.
   This file is the source of truth for the screen. */
(function () {
const SCREEN_HTML = `<div class="screen" id="screen">
  <section class="variant" id="v-window">
    <div class="skyhost v1-sky" id="sky-v1"></div>
    <button class="v1-city" data-open="clock"><b data-city></b><span data-when></span><span class="sub" data-here></span></button>
    <button class="wx" data-open="weather"><div><b data-temp></b><span data-wxlabel></span></div></button>
    <div class="board"><div id="v1rows" style="display: flex; flex-direction: column; gap: 3px"></div><div class="bfoot"><span class="dots" id="v1dots"></span><span>TAP A ROW FOR MORE</span><button class="prefs-btn" data-prefs aria-label="Display settings" hidden><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg><i></i></button></div></div>
  </section>
  <div class="sheet" id="sheet" hidden><div class="panel" id="panel"></div></div>
</div>`;
const EMPTY = { slug: "", city: "", now: { day: "monday", min: 720, there: "", thereDay: "", here: "", hereDay: "", hereCity: "", offsetH: 0 },
  weather: { temp: null, unit: "F", sky: "Clear", wind: "", tomorrow: "", sunrise: "", sunset: "", riseMin: 400, setMin: 1000 },
  places: [], events: [], news: [], custom: [], fares: [], photos: {}, art: null, transit: {}, landmarks: [], board: { blocks: [], custom: null }, visit: { to: [], fromLabel: "" } };
function mount(root, pack, opts = {}) {
const DATA = Object.assign({}, EMPTY, pack || {});
DATA.now = Object.assign({}, EMPTY.now, DATA.now); DATA.weather = Object.assign({}, EMPTY.weather, DATA.weather || {});
root.innerHTML = SCREEN_HTML;
const SW = Math.min(1067, Math.max(1024, Math.round(opts.width || 1024)));  // 1067 x 600 is 16:9, the Touch Display 2's shape
root.querySelector("#screen").style.setProperty("--sw", SW + "px");
if (opts.touch) root.querySelector("#screen").classList.add("touch");  // a real touch screen: bigger close button, no sticky hover
const $ = (s, r = root) => r.querySelector(s);
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
let alive = true;
const NAME = opts.name || DATA.fromName || "";  // the person who lives here and sent the frame
const WHOSE = NAME ? NAME + "'s" : "home";
/* ---------- data helpers ---------- */
const P = {}; DATA.places.forEach(p => P[p.key] = { ...p, type: "place" });
const E = {}; DATA.events.forEach(e => E[e.key] = { ...e, type: "event" });
const N = {}; DATA.news.forEach(n => N[n.key] = { ...n, type: "news" });
const LM = {}; (DATA.landmarks || []).forEach(l => LM[l.key] = l);
const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
const TODAY = DATA.now.day, NOW = DATA.now.min;
const toMin = s => { const [h, m] = s.split(":").map(Number); return h * 60 + m; };
const fmt = (m, compact) => { m = ((m % 1440) + 1440) % 1440; const h = Math.floor(m / 60), mm = m % 60; if (h === 0 && mm === 0) return compact ? "12AM" : "midnight"; const ap = h < 12 ? "AM" : "PM"; const h12 = h % 12 || 12; return compact ? `${h12}${mm ? ":" + String(mm).padStart(2, "0") : ""}${ap}` : `${h12}${mm ? ":" + String(mm).padStart(2, "0") : ""} ${ap}`; };
const spans = (p, day) => (p.hours[day] || []).map(s => { const o = toMin(s.opens); let c = toMin(s.closes); if (c <= o) c += 1440; return [o, c]; });
function status(p) {
  for (const [o, c] of spans(p, TODAY)) if (o <= NOW && NOW < c) return { open: true, text: `Open till ${fmt(c)}`, flap: `OPEN TIL ${fmt(c, 1)}`, close: c };
  for (const [o] of spans(p, TODAY)) if (NOW < o) return { open: false, text: `Opens ${fmt(o)}`, flap: `OPENS ${fmt(o, 1)}` };
  const i = DAYS.indexOf(TODAY);
  for (let k = 1; k <= 7; k++) { const d = DAYS[(i + k) % 7]; const s = spans(p, d); if (s.length) return { open: false, text: `Closed now · opens ${k === 1 ? "tomorrow " : d[0].toUpperCase() + d.slice(1, 3) + " "}${fmt(s[0][0])}`, flap: k === 1 ? `OPENS ${fmt(s[0][0], 1)}` : `OPENS ${d.slice(0, 3).toUpperCase()}` }; }
  return { open: false, text: "No hours listed", flap: "NO HOURS" };
}
const OPEN_NOW = DATA.places.filter(p => !p.new && p.walk <= 6 && status(p).open).sort((a, b) => status(a).close - status(b).close);
const cheapest = DATA.fares.length ? DATA.fares.reduce((a, b) => (b.p < a.p ? b : a)) : null;
const dt = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });

/* ---------- split-flap ---------- */
const CH = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$:'&·→★+-./";
function flaps(n) { const el = document.createElement("span"); el.className = "flaps"; for (let i = 0; i < n; i++) { const c = document.createElement("span"); c.className = "c"; c.dataset.v = " "; c.innerHTML = "&nbsp;"; el.append(c); } return el; }
function setFlaps(el, text, animate = true) {
  const cells = [...el.children]; text = text.toUpperCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").padEnd(cells.length).slice(0, cells.length);
  cells.forEach((c, i) => {
    const t = text[i]; if (c.dataset.v === t) return; c.dataset.v = t;
    const done = () => { c.innerHTML = t === " " ? "&nbsp;" : t; c.classList.remove("spin"); };
    if (!animate || reduce) return done();
    let k = 3 + Math.floor(Math.random() * 7);
    const tick = () => { if (k-- <= 0) return done(); c.textContent = CH[1 + Math.floor(Math.random() * (CH.length - 1))]; c.classList.remove("spin"); void c.offsetWidth; c.classList.add("spin"); setTimeout(tick, 55); };
    setTimeout(tick, i * 14);
  });
}

/* ---------- the board: the blocks in the config's "board", one page per block ---------- */
const C = {}; (DATA.custom || []).forEach(c => C[c.key] = { ...c, type: "custom" });
const wk = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { weekday: "short" }).toUpperCase();
const pRow = (p, when) => { const s = status(p); return { when: when || (s.open ? "OPEN" : "SHUT"), name: p.name + (p.star ? " ★" : ""), status: s.flap, tone: s.open ? "open" : "closed", open: p.key }; };
const newRow = p => { const s = status(p); return { when: "NEW", name: p.name + (p.what && (p.name + " " + p.what).length <= 23 ? " " + p.what : ""), status: s.flap, tone: "new", open: p.key }; };
const eRow = e => ({ when: e.ongoing || !e.date ? "NOW" : e.tonight ? (e.time.replace(":00 ", "").replace(" ", "")) : wk(e.date), name: e.short || e.title,
  status: e.tonight && e.status ? "TONIGHT" : e.status || (e.tonight ? "TONIGHT " : "") + (/free/i.test(e.price) ? "FREE" : e.price.replace(/from /i, "").replace(/\.\d+/g, "").replace(/\s*[–-]\s*\$?\d+/, "+")), tone: "tonight", open: e.key });
const nRow = (n, when) => ({ when: n.urgent ? "ALERT" : when, name: n.flap, status: n.status, tone: n.urgent ? "alert" : "news", open: n.key });  // urgent: a red light
const cRow = c => ({ when: (c.when && /\d/.test(c.when) ? c.when : "PICK").slice(0, 6), name: c.flap, status: c.status, tone: "custom", open: c.key });
const byBlock = (list, b) => list.filter(x => x.block === b);
const RANK = {}; [...DATA.places, ...DATA.events, ...DATA.news].forEach(x => { if (x.rank != null) RANK[x.key] = x.rank; });
const BLOCKS = {
  new_restaurants: { title: "NEW OPENINGS", form: "New openings", rows: () => byBlock(DATA.places, "new_restaurants").map(newRow) },
  coffee:          { title: "COFFEE NEARBY", form: "Coffee shops nearby", rows: () => byBlock(DATA.places, "coffee").sort((a, b) => (status(b).open - status(a).open) || (a.walk || 0) - (b.walk || 0)).map(p => pRow(p, p.walk ? `${p.walk} MIN` : null)) },
  music:           { title: "MUSIC THIS WEEK", form: "Music near them", rows: () => byBlock(DATA.events, "music").map(eRow) },
  comedy:          { title: "COMEDY THIS WEEK", form: "Comedy near them", rows: () => byBlock(DATA.events, "comedy").map(eRow) },
  whats_on:        { title: "WHAT'S ON", form: "What's on in the city", rows: () => byBlock(DATA.events, "whats_on").map(eRow) },
  local_news:      { title: "CITY NEWS", form: "City news", rows: () => byBlock(DATA.news, "local_news").sort((a, b) => !!b.urgent - !!a.urgent).map(n => nRow(n, "NEWS")) },
  custom:          { title: DATA.board && DATA.board.custom ? DATA.board.custom.label.toUpperCase() : "YOUR PICKS", form: DATA.board && DATA.board.custom ? `Your words: "${DATA.board.custom.ask}"` : "", rows: () => (DATA.custom || []).map(cRow) },
};
let SELECTED = (DATA.board && DATA.board.blocks || Object.keys(BLOCKS)).filter(b => BLOCKS[b]);
if (DATA.board && DATA.board.custom && !SELECTED.includes("custom")) SELECTED.push("custom");
// What the display asked for (opts.prefs, kept by the device): which interests show now, and more of / less of for the
// next research. Only the device passes it; without it the control stays hidden.
const boardWords = k => (DATA.board && DATA.board[k]) || [];
let PREF = opts.prefs ? { blocks: (opts.prefs.blocks || SELECTED).filter(b => BLOCKS[b]), more: opts.prefs.more || boardWords("more"), less: opts.prefs.less || boardWords("less"), at: opts.prefs.at || null } : null;
if (PREF) SELECTED = PREF.blocks.slice();
let PAGES = [], ALL = [], MIXED = [];
const ROWS = 6;
function makePages() {
  ALL = SELECTED.map(b => ({ block: b, title: BLOCKS[b].title, rows: BLOCKS[b].rows() })).filter(b => b.rows.length);
  MIXED = [];
  const ranked = ALL.flatMap(b => b.rows).filter(r => RANK[r.open] != null).sort((a, b) => RANK[a.open] - RANK[b.open]);
  if (ranked.length) {
    // the city's list, best first, with an urgent alert on top; each page also gets one of their own picks and one coffee spot
    ranked.sort((a, b) => (b.tone === "alert") - (a.tone === "alert"));
    const own = ALL.filter(b => b.block === "custom").flatMap(b => b.rows.slice(0, 6)), cafe = ALL.filter(b => b.block === "coffee").flatMap(b => b.rows.slice(0, 6));
    const plan = ["r", "r", "r", "c", "r", "k"];
    for (let i = 0; ranked.length || own.length || cafe.length; i++) {
      const want = plan[i % plan.length], q = want === "c" ? own : want === "k" ? cafe : ranked;
      MIXED.push((q.length ? q : ranked.length ? ranked : own.length ? own : cafe).shift());
    }
  } else {  // a pack made before the city list: deal one row from each picked block in turn
    const queues = ALL.map(b => b.rows.slice(0, 6));
    while (queues.some(q => q.length)) queues.forEach(q => { if (q.length) MIXED.push(q.shift()); });
  }
  PAGES = [];
  for (let i = 0; i < MIXED.length; i += ROWS) PAGES.push({ rows: MIXED.slice(i, i + ROWS) });
}
makePages();
const lightClass = t => "light l-" + t;

let V1 = null;
function buildV1() {
  const box = $("#v1rows"); box.innerHTML = "";
  const rows = [];
  for (let i = 0; i < ROWS; i++) {
    const b = document.createElement("button"); b.className = "brow";
    const l = document.createElement("span"); l.className = "light";
    const w = flaps(6), n = flaps(23 + Math.max(0, Math.floor((SW - 1011) / 22))), s = flaps(13);  // a wider screen gets longer names
    b.append(l, w, n, s); box.append(b); rows.push({ b, l, w, n, s });
  }
  let page = 0;
  const show = animate => {
    if (!PAGES.length) { rows.forEach(R => R.b.style.visibility = "hidden"); $("#v1dots").innerHTML = ""; return; }
    page = page % PAGES.length;
    const P2 = PAGES[page];
    rows.forEach((R, i) => {
      const r = P2.rows[i];
      R.b.style.visibility = r ? "visible" : "hidden"; if (!r) return;
      R.b.dataset.open = r.open; R.l.className = lightClass(r.tone); R.s.className = "flaps t-" + r.tone; R.n.className = "flaps" + (r.tone === "closed" ? " t-closed" : "");
      setFlaps(R.w, r.when, animate); setFlaps(R.n, r.name, animate); setFlaps(R.s, r.status, animate);
    });
    $("#v1dots").innerHTML = PAGES.map((_, i) => `<i class="${i === page ? "on" : ""}"></i>`).join("");
  };
  show(false);
  V1 = { next: () => { page++; show(true); }, reset: () => { page = 0; show(true); } };
  return V1.next;
}

/* ---------- cards ---------- */
function hbar(p, day, now, theme) {
  const t0 = 6 * 60, t1 = 30 * 60; const sp = spans(p, day);
  const segs = sp.map(([o, c]) => { const a = Math.max(o < t0 ? o + 1440 : o, t0), b = Math.min(c < t0 ? c + 1440 : c, t1); return b > a ? `<i style="left:${((a - t0) / (t1 - t0) * 100).toFixed(2)}%;width:${((b - a) / (t1 - t0) * 100).toFixed(2)}%"></i>` : ""; }).join("");
  const mark = now ? `<u style="left:${((NOW - t0) / (t1 - t0) * 100).toFixed(2)}%"></u>` : "";
  return `<div class="hbar${sp.length ? "" : " closedtoday"}"${theme === "dark" ? ' style="background:#2A2A26"' : ""}>${segs}${mark}</div>`;
}
const ticks = () => `<div class="ticks"><span>6a</span><span>noon</span><span>6p</span><span>midnight</span><span>6a</span></div>`;
function qr(seed) {
  const n = 25, cv = document.createElement("canvas"); cv.width = cv.height = n; const g = cv.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, n, n); g.fillStyle = "#111";
  let x = seed * 9301 + 49297; const rnd = () => (x = (x * 9301 + 49297) % 233280) / 233280;
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) if (rnd() > 0.52) g.fillRect(i, j, 1, 1);
  [[0, 0], [n - 7, 0], [0, n - 7]].forEach(([a, b]) => { g.fillStyle = "#111"; g.fillRect(a, b, 7, 7); g.fillStyle = "#fff"; g.fillRect(a + 1, b + 1, 5, 5); g.fillStyle = "#111"; g.fillRect(a + 2, b + 2, 3, 3); });
  return cv.toDataURL();
}
const qrBlock = (seed, cap) => `<div style="display: flex; flex-direction: column; align-items: center; gap: 8px"><img class="qr" alt="QR code placeholder" src="${qr(seed)}"><div class="qrcap">${cap}</div></div>`;
const photoBlock = (key, fallback) => { const ph = key && DATA.photos[key]; return ph ? `<div class="photo" style="background-image:url(${ph.src})"></div><div class="credit">Photo found with Parallel Images · ${ph.credit}</div>` : `<div class="photo nophoto">${fallback}</div><div class="credit">No photo yet</div>`; };
function placeCard(p) {
  const s = status(p);
  const chips = [`<span class="chip ${s.open ? "open" : "closed"}">● ${s.text.toUpperCase()}</span>`];
  if (p.star) chips.push(`<span class="chip star">★ ${NAME ? NAME.toUpperCase() + "'S SPOT" : "A FAVOURITE"}</span>`);
  if (p.new) chips.push(`<span class="chip new">NEW</span>`);
  const why = p.star ? (NAME ? "One of [Name]'s spots, picked when the gift was made." : "A favourite spot, picked when the gift was made.") : p.new ? `${p.new}. On the board because it opened in the last 60 days.` : `${s.open ? "Open now, " : ""}${p.walk} minutes from [Name]'s.`;
  const week = DAYS.map(d => `<span>${d.slice(0, 3).toUpperCase()}</span>${hbar(p, d, d === TODAY)}`).join("");
  return `<div class="pcard">
    <div>${photoBlock(p.photo, p.name[0])}</div>
    <div style="display: flex; flex-direction: column; gap: 10px; min-width: 0">
      <div style="display: flex; gap: 6px; flex-wrap: wrap">${chips.join("")}</div>
      <div><div class="big">${p.name}</div><div style="font-size: 16px; color: #3C3A35">${[p.what, p.walk ? `${p.walk} min walk from [Name]'s` : p.km ? `${p.km} km from [Name]'s` : ""].filter(Boolean).join(" · ")}</div>${p.blurb ? `<div style="font-size: 15px; margin-top: 4px">${p.blurb}</div>` : ""}</div>
      <div><div class="k" style="margin-bottom: 5px">TODAY</div>${hbar(p, TODAY, true)}${ticks()}</div>
      <div class="week">${week}</div>
      <div class="why">${why}</div>
      <div class="foot">Hours and walk: Parallel Places${p.source ? ` · ${p.source}` : ""}.</div>
    </div>
    <div style="padding-top: 40px">${qrBlock(p.name.length, "Scan to open it on your phone")}</div>
  </div>`;
}
function eventCard(e) {
  return `<div class="pcard">
    <div>${photoBlock(e.photo, e.time)}</div>
    <div style="display: flex; flex-direction: column; gap: 10px">
      <div><span class="chip tonight">${e.tonight ? "TONIGHT · " + e.time : !e.date ? "THIS WEEK" : e.ongoing ? "ON NOW" + (e.until ? " · UNTIL " + dt(e.until).toUpperCase() : "") : dt(e.date).toUpperCase() + (e.time && e.time.includes(":") ? " · " + e.time : "")}</span></div>
      <div><div class="big">${e.title}</div><div style="font-size: 16px; color: #3C3A35">${e.venue}${e.walk ? ` · ${e.walk} min walk` : e.km ? ` · ${e.km} km away` : ""}${e.price ? " · " + e.price : ""}</div></div>
      <div class="why">${e.blurb}</div>
      <div class="foot">Found with ${e.via || "the Parallel Responses API"} · ${e.source}${e.walk ? " · walk: Parallel Places" : ""}</div>
    </div>
    <div style="padding-top: 40px">${qrBlock(e.title.length + 7, "Scan for tickets and details")}</div>
  </div>`;
}
function newsCard(focus) {
  if (!DATA.news.length) return `<div class="k">LOCAL NEWS</div><p>No local news this week.</p>`;
  const items = [...DATA.news].sort((a, b) => (b.key === focus) - (a.key === focus)), f = items[0], ph = DATA.photos[f.photo];
  return `<div class="k">LOCAL NEWS · ${DATA.city.toUpperCase()} · THIS WEEK</div>
    <div class="ncard">
      <div>${ph ? `<div class="photo-wide" style="height: 230px; background-image:url(${ph.src})"></div><div class="credit">Photo found with Parallel Images · ${ph.credit}</div>` : ""}</div>
      <div style="display: flex; flex-direction: column; gap: 8px; min-width: 0">
        <h3 style="margin: 0; font: 800 28px/1.1 var(--f-display)">${f.h}</h3><p style="margin: 0; font-size: 15px; line-height: 1.5">${f.sum}</p><div class="foot">${f.outlet} · ${f.date}${f.place ? ` · ${f.place}${f.walk ? `, ${f.walk} min walk` : f.km ? `, ${f.km} km away` : ""}` : ""} · found with ${f.via || "the Parallel Responses API"}</div>
        <div class="nthumbs" style="margin-top: 10px; border-top: 1px solid #DCD6C8; padding-top: 12px">${items.slice(1, 3).map(n => `<button class="nthumb" data-open="${n.key}"><div style="background-image:url(${(DATA.photos[n.photo] || {}).src || ""})"></div><div><div style="font: 700 16px/1.25 var(--f-display)">${n.h}</div><div class="foot">${n.outlet} · ${n.date}</div></div></button>`).join("")}</div>
      </div>
    </div>`;
}
function flightCard() {
  if (!cheapest) return `<div class="k">COME VISIT</div><p>No fares yet.</p>`;
  const f = DATA.fares, max = Math.max(...f.map(x => x.p));
  return `<div style="display: grid; grid-template-columns: minmax(0, 1fr) 150px; gap: 24px">
    <div>
      <div class="k">COME VISIT · CHEAPEST OF ${f.length} DAYS CHECKED</div>
      <div class="big" style="font-size: 56px">$${cheapest.p}</div>
      <div style="font-size: 16px; color: #3C3A35">${dt(cheapest.d)} · ${cheapest.from} → ${DATA.visit.to.join("/")} · ${cheapest.stops ? cheapest.stops + " stop" + (cheapest.stops > 1 ? "s" : "") : "nonstop"} · ${cheapest.num} · leaves ${fmt(toMin(cheapest.dep.slice(11, 16)))}</div>
      <div class="fare-bars">${f.map(x => `<div class="fb${x.p === cheapest.p ? " lo" : ""}"><span>$${x.p}</span><div style="height:${Math.round(x.p / max * 120)}px"></div><span>${dt(x.d).replace(",", "")}</span><span style="font-weight: 400">${x.from}</span></div>`).join("")}</div>
      <div class="foot" style="margin-top: 10px">One-way fares${DATA.visit.fromLabel ? " from " + DATA.visit.fromLabel : ""}, from Parallel Flights, as of the last board update.</div>
    </div>
    <div style="padding-top: 40px">${qrBlock(cheapest.p, "Scan to book on your phone")}</div>
  </div>`;
}
function clockCard() {
  // A city that hasn't been researched yet has no weather or local clock: leave those parts out rather than print
  // empty values.
  const w = DATA.weather, n = DATA.now, hasWx = w.temp != null;
  const thereLine = [n.thereDay, w.sunrise && w.sunset ? `sunrise ${w.sunrise}, sunset ${w.sunset}` : ""].filter(Boolean).join(" · ");
  return `<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 28px">
    <div><div class="k">THERE · ${DATA.city.toUpperCase()}</div>${n.there ? `<div class="big" style="font-size: 64px">${n.there}</div>` : ""}${thereLine ? `<div style="font-size: 16px">${thereLine}</div>` : ""}</div>
    ${n.hereCity ? `<div><div class="k">HERE · ${n.hereCity.toUpperCase()}</div><div class="big" style="font-size: 64px; color: #6B6559">${n.here}</div><div style="font-size: 16px">${n.hereDay}${n.offsetH ? ` · they're ${Math.abs(n.offsetH)} hours ${n.offsetH > 0 ? "behind" : "ahead of"} you` : ""}</div></div>` : "<div></div>"}
    ${hasWx ? `<div style="grid-column: 1 / 3; border-top: 1px solid #DCD6C8; padding-top: 16px; display: grid; grid-template-columns: 1fr 1fr; gap: 28px">
      <div><div class="k">RIGHT NOW THERE</div><div style="font: 700 28px var(--f-display)">${TF}°F / ${TC}°C · ${w.sky}</div>${w.wind ? `<div style="font-size: 15px">Wind ${w.wind}</div>` : ""}</div>
      ${w.tomorrow ? `<div><div class="k">TOMORROW</div><div style="font: 700 22px/1.25 var(--f-display)">${w.tomorrow}</div></div>` : "<div></div>"}
    </div>` : ""}
    <div class="foot" style="grid-column: 1 / 3">${hasWx ? "Weather found with Parallel. Clocks and sun times are worked out on the device." : "The weather and local time show up once the city is researched."}</div>
  </div>`;
}
function openCard() {
  return `<div class="k">LIGHTS ON · OPEN NOW NEAR [NAME]'S · CLOSING SOONEST FIRST</div>
    <div class="olist">${OPEN_NOW.slice(0, 16).map(p => { const s = status(p); return `<button class="orow" data-open="${p.key}"><span class="light l-open"></span><span style="white-space: nowrap; overflow: hidden; text-overflow: ellipsis"><b>${p.name}</b>${p.star ? " ★" : ""} <span style="color: #6B6559">${p.what}</span></span><span style="font: 600 12px var(--f-mono)">${fmt(s.close, 1)}</span><span style="font: 600 12px var(--f-mono); color: #6B6559; text-align: right">${p.walk} MIN</span>${hbar(p, TODAY, true)}</button>`; }).join("")}</div>
    <div class="foot" style="margin-top: 10px">Hours from Parallel Places. The red tick is now.</div>`;
}
function allCard() { return `<div class="k">EVERYTHING ON THE BOARD</div><div class="alist">${ALL.map(b => `<div class="k" style="margin: 10px 0 2px">${b.title}</div>` + b.rows.map(r => `<button class="arow" data-open="${r.open}"><span class="${lightClass(r.tone)}"></span><span>${r.when}</span><span>${r.name}</span><span style="text-align: right">${r.status}</span></button>`).join("")).join("")}</div>`; }
function customCard(c) {
  return `<div class="pcard" style="grid-template-columns: 300px minmax(0, 1fr)">
    <div>${photoBlock(c.photo, c.title[0])}</div>
    <div style="display: flex; flex-direction: column; gap: 10px">
      <div><span class="chip">${(DATA.board.custom.label || "YOUR PICKS").toUpperCase()}</span></div>
      <div class="big">${c.title}</div>
      <div style="font-size: 16px; color: #3C3A35">${[c.where && c.where + (c.walk ? `, ${c.walk} min walk` : ""), c.when].filter(Boolean).join(" · ")}</div>
      <div class="why">${c.detail}</div>
      <div class="foot">Asked for: "${DATA.board.custom.ask}". Found with the Parallel Responses API · ${c.source}</div>
    </div>
  </div>`;
}
function transitCard(kind) {
  const t = DATA.transit[kind], ph = DATA.photos[t.photo];
  return `<div class="pcard" style="grid-template-columns: 420px minmax(0, 1fr)">
    <div><div class="photo" style="width: 420px; height: 280px; background-image:url(${ph.src})"></div><div class="credit">Photo found with Parallel Images · ${ph.credit}</div></div>
    <div style="display: flex; flex-direction: column; gap: 12px">
      <div><span class="chip">${t.line.toUpperCase()}</span></div>
      <div class="big">${t.name}</div>
      <div class="why">${t.text}</div>
      <div style="background: #E3DDCF; border-radius: 8px; padding: 14px; display: flex; align-items: center; gap: 14px"><img alt="" src="${DATA.art[kind]}" style="width: 200px"><span class="foot">The drawing on the screen was made once from this photo, in the same style as the skyline.</span></div>
    </div>
  </div>`;
}
function landmarkCard(l) {
  const m = l.more || {};
  const tiles = [l.height_ft && [`${Number(l.height_ft).toLocaleString()} ft`, "tall"], m.floors && [m.floors, "floors"], l.year && [l.year, "finished"], m.architect && [m.architect, "architect"]].filter(Boolean);
  return `<div class="lmcard">
    <div style="display: flex; flex-direction: column; gap: 10px">${photoBlock(l.photo, l.name[0])}${m.visit ? `<div class="lmvisit"><div class="k">GO UP OR IN</div><div>${m.visit}</div></div>` : ""}</div>
    <div class="lmbody">
      <div style="display: flex; gap: 6px; flex-wrap: wrap"><span class="chip">IN THE SKYLINE</span>${m.style ? `<span class="chip">${m.style.toUpperCase()}</span>` : ""}</div>
      <div><div class="big">${l.name}</div>${m.also_known_as ? `<div class="foot">Also called ${m.also_known_as}</div>` : ""}</div>
      <div class="lmtiles">${tiles.map(([b, s]) => `<div><b style="font-size:${String(b).length > 11 ? 15 : 24}px">${b}</b><span class="foot">${s}</span></div>`).join("")}</div>
      <div class="why">${m.story || l.fact}</div>
      ${m.facts && m.facts.length ? `<ul class="lmlist">${m.facts.slice(0, 3).map(f => `<li>${f}</li>`).join("")}</ul>` : ""}
      <div class="foot">Spot it: ${l.look}.${m.nickname_or_quirk ? " " + m.nickname_or_quirk : ""} Researched with Parallel Task; placed in the drawing by Gemini.</div>
    </div>
  </div>`;
}

/* ---------- sky: one cut-out drawing per city; light, weather, street and depth are shared code ---------- */
const ART = DATA.art || { cityMeta: { w: 1024, h: 448, skyTop: 120, ground: 300, peakX: 512 } }, CM = ART.cityMeta, BH = Math.max(40, CM.ground - CM.skyTop);
// layout per screen. The home screen fills the full width; the street sits on the city's ground line.
function hostLayout(id) {
  const water = ART.water;
  const s = Math.max(1, SW / CM.w);  // a wider screen scales the drawing up a little so the city still spans it
  if (id === "sky-v1") return { w: SW, h: 346, s, ground: 304, road: 300, water: null, train: 36, bus: 38, plane: 92 };
  if (id === "sky-v2") { const s = Math.min(2.2, 300 / BH); return { w: 286, h: 488, s, ground: 470, road: null, water: null, cx: 143 }; }
  const full = id === "sky-out", g = water ? 430 : (full ? 520 : 490);
  return { w: SW, h: 600, s, ground: g, water: water ? [g, full ? 534 : 490] : null, road: water ? (full ? 534 : 490) : g - 4, train: 44, bus: 46, plane: 104, boat: water && !full };
}
// Time of day grades the drawing without shifting its hues: gentle brightness, then a colour wash multiplied onto the buildings only.
const TIMES = {
  dawn:   { sky: ["#2A2D57", "#7A5C8F", "#E9A48F", "#F6CFA0"], grey: ["#4E4B63", "#8E7F92", "#C6A9A6"], f: "brightness(0.95) saturate(0.92)", tint: ["#F0B7BE", 0.45], win: 0.25, stars: 0.25, orb: { k: "glow", x: 0.18, y: 0.98, r: 60 }, cloud: ["#F2C9C7", "#B994A8"], light: false, dark: true },
  day:    { sky: ["#5FA4DA", "#8DC0E6", "#BFDDF1", "#DCEFF8"], grey: ["#8A929D", "#A7AEB7", "#C6CBD1"], f: "brightness(1.03) saturate(1.04)", tint: null, win: 0, stars: 0, orb: { k: "sun", x: 0.8, y: 0.22, r: 20 }, cloud: ["#FBF8F1", "#D9D6CF"], light: true },
  golden: { sky: ["#7FA2C4", "#C7B49C", "#E9B985", "#F7D29A"], grey: ["#9A928F", "#BDA894", "#D9BE9E"], f: "saturate(1.08)", tint: ["#F8C58A", 0.4], win: 0.08, stars: 0, orb: { k: "sun", x: 0.6, y: 0.82, r: 32 }, cloud: ["#FCE3C0", "#E3AE84"], light: true },
  dusk:   { sky: ["#141A3E", "#3E3366", "#B4607A", "#E58C62"], grey: ["#24253A", "#4A4258", "#7C6670"], f: "brightness(0.88) saturate(0.9)", tint: ["#9B86C4", 0.55], win: 0.55, stars: 0.35, orb: null, cloud: ["#8E7398", "#5F4E70"], light: false, dark: true },
  night:  { sky: ["#03060F", "#081027", "#0F1A3A", "#1A2547"], grey: ["#0B0E1A", "#151A2B", "#20263A"], f: "brightness(0.9) saturate(0.85)", tint: ["#5A6FAE", 0.72], win: 1, stars: 1, orb: { k: "moon", x: 0.72, y: 0.2, r: 14 }, cloud: ["#323B57", "#242A40"], light: false, dark: true },
};
// Weather is a few dials on the same shared systems: how much of the one cloud field shows, how dark it is, what falls, fog, haze, wind.
const WX = {
  clear:  { cover: 0.12, ink: null, cityF: "" },
  cloudy: { cover: 0.6, ink: null, cityF: " saturate(0.94)" },
  rain:   { cover: 1, ink: "rain", overcast: 0.6, cityF: " saturate(0.82) brightness(0.95)", wash: "#9AA3B4", precip: "rain", rate: 1, wind: 0.2, hideOrb: true },
  storm:  { cover: 1, ink: "storm", overcast: 1, cityF: " saturate(0.75) brightness(0.88)", wash: "#7C8496", precip: "rain", rate: 1.7, wind: 0.42, lightning: true, hideOrb: true },
  snow:   { cover: 1, ink: "snow", overcast: 0.5, cityF: " saturate(0.8) brightness(1.03)", wash: "#DDE3EC", precip: "snow", rate: 1, wind: 0.08, hideOrb: true, light: true },
  fog:    { cover: 0.3, ink: "fog", overcast: 0.7, cityF: " saturate(0.85) contrast(0.92)", wash: "#D7DCE2", fog: true, hideOrb: true, light: true },
  haze:   { cover: 0.15, ink: "haze", overcast: 0, cityF: " saturate(0.9) contrast(0.94)", wash: "#E2B37C", haze: true },
};
const INKS = { // [light sky, dark sky] -> [top, shade]
  rain: [["#C9CDD3", "#A2A7AF"], ["#2C3248", "#1E2334"]], storm: [["#7B818B", "#5C626C"], ["#1C2030", "#131623"]],
  snow: [["#F2F4F7", "#D3D7DD"], ["#4C536A", "#3B4158"]], fog: [["#E9EBEE", "#D0D4D9"], ["#3A4152", "#2E3444"]], haze: [["#EED6B4", "#D7B48C"], ["#5A4A44", "#463A36"]],
};
const HAZE_SKY = { light: ["#B8956E", "#CFA97E", "#E2C298", "#EBD3AE"], dark: ["#1A140F", "#2E241B", "#46362A", "#5A4636"] };
const hex = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
const mix = (a, b, t) => { const A = hex(a), B = hex(b); return "#" + A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, "0")).join(""); };
function seeded(seed) { let s = seed; return () => (s = (s * 16807) % 2147483647) / 2147483647; }

// Lit windows sit on a regular grid on the buildings (not trees, not sky), so at night they read as windows, not noise.
let WIN = null;
function windowsFrom(img) {
  const c = document.createElement("canvas"); c.width = CM.w; c.height = CM.h; const g = c.getContext("2d"); g.drawImage(img, 0, 0, CM.w, CM.h);
  const px = g.getImageData(0, 0, CM.w, CM.h).data, pts = [], rnd = seeded(7);
  for (let y = CM.skyTop + 6; y < CM.ground - 10; y += 8) for (let x = 3; x < CM.w - 3; x += 7) {
    const k = (y * CM.w + x) * 4, r = px[k], gr = px[k + 1], b = px[k + 2], a = px[k + 3];
    const up = ((y - 6) * CM.w + x) * 4;
    if (a < 250 || px[up + 3] < 250 || (gr > r + 8 && gr > b + 8) || r + gr + b < 120) continue;
    if (rnd() < 0.32) pts.push([x, y, 0.55 + rnd() * 0.45]);
  }
  return pts;
}
function paintWindows(cv) { const g = cv.getContext("2d"); g.clearRect(0, 0, cv.width, cv.height); WIN.forEach(([x, y, a]) => { g.fillStyle = `rgba(255,216,150,${a})`; g.fillRect(x - 1, y - 1.5, 3, 4); }); }
const roadHTML = top => `<div class="sk-road" style="top:${top}px"><i class="r-glow"></i><i class="r-posts"></i><i class="r-heads"></i><i class="r-verge"></i><i class="r-bed"></i><i class="r-rail1"></i><i class="r-rail2"></i><i class="r-curb"></i><i class="r-road"></i><i class="r-dash"></i><i class="r-sheen"></i><i class="r-curb2"></i></div>`;
const vehicleHTML = (kind, top, h, left, delay) => !ART[kind] ? "" : `<button class="vehicle ${kind}${left ? " left" : ""}" data-open="${kind}" aria-label="${DATA.transit[kind].name}" style="top:${top}px;width:${Math.round(h * DATA.transit[kind].aspect)}px;animation-delay:${delay}s"><img alt="" src="${ART[kind]}"></button>`;
const planeHTML = top => `<button class="plane" data-open="flight" style="left: 260px; top: ${top}px"><span class="banner">${fareBanner()}</span><span class="rope"></span><span class="jet">&#9992;&#xFE0E;</span></button>`;
const boatHTML = top => `<button class="boat" data-open="news" style="left: 0; top: ${top}px" aria-label="Local news"><svg width="92" height="54" viewBox="0 0 92 54"><path d="M46 4 L46 34" stroke="#F1EDE2" stroke-width="2"/><path d="M47 5 L80 12 L47 19 Z" fill="#A9C1F5"/><text x="51" y="15" font-family="Martian Mono, monospace" font-size="7" font-weight="600" fill="#0B0D14">NEWS</text><path d="M10 34 L82 34 L72 46 L20 46 Z" fill="#F1EDE2"/><rect x="30" y="28" width="22" height="7" fill="#D9D3C5"/></svg></button>`;
const SKYSTATE = new Map();
// Depth, back to front: sky, far weather, sun/moon/clouds, the plane, the city (tinted, then lit windows), water and boat, street, vehicles, near weather.
function mountSky(host) {
  const L = hostLayout(host.id), dpr = Math.min(2, window.devicePixelRatio || 1);
  const cw = CM.w * L.s, ch = CM.h * L.s;
  const cx = L.cx != null ? L.cx - CM.peakX * L.s : (L.w - cw) / 2, cy = L.ground - CM.ground * L.s;
  const lms = (DATA.landmarks || []).map(l => { const [x0, y0, x1, y1] = l.box; return `<button class="lm" data-open="${l.key}" aria-label="${l.name}" style="left:${(x0 / CM.w * 100).toFixed(2)}%;top:${(y0 / CM.h * 100).toFixed(2)}%;width:${((x1 - x0) / CM.w * 100).toFixed(2)}%;height:${((y1 - y0) / CM.h * 100).toFixed(2)}%"><span class="lm-hint">${l.name.toUpperCase()}</span></button>`; }).join("");
  const water = L.water ? `<div class="sk-water" style="top:${L.water[0]}px;height:${L.water[1] - L.water[0]}px"><img class="refl" alt="" src="${ART.city}" style="left:${cx}px;top:${-(ch - CM.ground * L.s) - 2}px;width:${cw}px;height:${ch}px"></div>` : "";
  let veh = "";
  if (L.road != null && ART.city) {
    if (DATA.transit.train) veh += vehicleHTML("train", L.road + 16 - L.train, L.train, false, -6);
    if (DATA.transit.bus) veh += vehicleHTML("bus", L.road + 44 - L.bus, L.bus, true, -20);
  }
  host.innerHTML = `<div class="sk sk-fill"></div><canvas class="sk sk-back"></canvas>
    ${L.plane ? planeHTML(L.plane) : ""}
    <div class="sk-city" style="left:${cx}px;top:${cy}px;width:${cw}px;height:${ch}px;${ART.city ? "" : "display:none"}"><img alt="" src="${ART.city || ""}"><div class="tint"></div><canvas width="${CM.w}" height="${CM.h}"></canvas>${lms}</div>
    ${water}${L.boat ? boatHTML(L.water[0] + 6) : ""}${L.road != null ? roadHTML(L.road) : ""}${veh}<canvas class="sk sk-front"></canvas>`;
  if (ART.city) host.querySelector(".sk-city .tint").style.setProperty("--m", `url(${ART.city})`);
  host.querySelectorAll("canvas.sk").forEach(cv => { cv.width = L.w * dpr; cv.height = L.h * dpr; cv.style.width = L.w + "px"; cv.style.height = L.h + "px"; });
  if (WIN) paintWindows(host.querySelector(".sk-city canvas"));
  const skyH = Math.max(80, (L.ground - BH * L.s * 0.55));
  const rnd = seeded(host.id.length * 97 + 13);
  // one cloud field per screen, ranked; weather decides how many of them show and how dark they are
  const clouds = Array.from({ length: 16 }, () => {
    const s = (46 + rnd() * 90) * Math.min(1, L.w / 1024 + 0.3), k = 4 + Math.floor(rnd() * 4), puffs = [];
    for (let j = 0; j < k; j++) { const u = j / (k - 1) - 0.5, r = s * (0.24 + rnd() * 0.2) * (1 - Math.abs(u) * 0.55); puffs.push([u * s * 1.6, -r * 0.45 - rnd() * 0.22 * s * (1 - Math.abs(u)), r]); }
    return { x: rnd() * (L.w + 300) - 150, y0: skyH * (0.08 + rnd() * 0.6) + s * 0.25, s, puffs, v: 0.05 + rnd() * 0.12, rank: rnd() };
  }).sort((a, b) => a.rank - b.rank);
  SKYSTATE.set(host, { L, dpr, skyH, t: 0, clouds, stars: Array.from({ length: Math.round(L.w * skyH / 2600) }, () => [rnd() * L.w, rnd() * skyH * 0.95, rnd() < 0.15 ? 1.6 : 1, 0.35 + rnd() * 0.6, rnd() * 6]), far: [], near: [], splash: [], key: "", flash: 0, bolt: null, nextBolt: 2000 });
}
function drawCloud(g, cl, y, top, shade) {
  const s = cl.s, P2 = cl.puffs;
  const body = (off, shrink) => { g.beginPath(); P2.forEach(([dx, dy, r]) => { const rr = Math.max(1, r - shrink); g.moveTo(cl.x + dx + rr, y + dy + off); g.arc(cl.x + dx, y + dy + off, rr, 0, Math.PI * 2); }); };
  g.fillStyle = shade; body(0, 0); g.fill();
  g.fillStyle = top; body(-s * 0.07, s * 0.035); g.fill();
}
let skyT = "live", skyW = "live", CUR = null;
function liveTime() { const n = NOW, rise = DATA.weather.riseMin, set = DATA.weather.setMin; if (n >= rise - 40 && n < rise + 30) return "dawn"; if (n >= rise + 30 && n < set - 70) return "day"; if (n >= set - 70 && n < set + 5) return "golden"; if (n >= set + 5 && n < set + 50) return "dusk"; return "night"; }
function liveWx() { const s = DATA.weather.sky.toLowerCase(); return /thunder|storm/.test(s) ? "storm" : /snow|sleet|flurr/.test(s) ? "snow" : /rain|shower|drizzle/.test(s) ? "rain" : /fog|mist/.test(s) ? "fog" : /haze|smoke/.test(s) ? "haze" : /cloud|overcast/.test(s) ? "cloudy" : "clear"; }
function liveDials(w) { const s = DATA.weather.sky.toLowerCase(); if (w === "rain" && /light|drizzle/.test(s)) return { rate: 0.45 }; if (w === "cloudy" && /partly|few/.test(s)) return { cover: 0.4 }; if (w === "cloudy" && /mostly|overcast/.test(s)) return { cover: 0.85 }; return {}; }
const cap = s => s[0].toUpperCase() + s.slice(1);
function applySky() {
  const t = skyT === "live" ? liveTime() : skyT, w = skyW === "live" ? liveWx() : skyW, T = TIMES[t];
  const X = { ...WX[w], ...(skyW === "live" ? liveDials(w) : {}) };
  CUR = { t, w, T, X };
  let stops = T.sky;
  if (X.haze) stops = T.dark ? HAZE_SKY.dark : HAZE_SKY.light;
  else if (X.overcast) stops = T.sky.map((c, i) => mix(c, T.grey[Math.min(i, T.grey.length - 1)], X.overcast));
  if (w === "storm") stops = stops.map(c => mix(c, "#0E1018", 0.35));
  const grad = `linear-gradient(180deg, ${stops.map((c, i) => `${c} ${Math.round(i / (stops.length - 1) * 100)}%`).join(", ")})`;
  $("#screen").dataset.sky = (X.light && !T.dark) || (!X.light && T.light && w !== "storm") || (X.haze && !T.dark) ? "light" : "dark";
  const filt = T.f + X.cityF;
  // one colour wash for the buildings: the time of day's, blended with the weather's
  let wash = T.tint ? T.tint[0] : null, washA = T.tint ? T.tint[1] : 0;
  if (X.wash) { wash = wash ? mix(wash, X.wash, 0.5) : X.wash; washA = Math.max(washA, 0.35); }
  const [cTop, cShade] = X.ink ? INKS[X.ink][T.dark ? 1 : 0] : T.cloud;
  root.querySelectorAll(".skyhost").forEach(h => {
    const st = SKYSTATE.get(h); if (!st) return;
    h.querySelector(".sk-fill").style.background = grad;
    h.querySelector(".sk-city").style.filter = filt;
    const tint = h.querySelector(".sk-city .tint"); tint.style.background = wash || "transparent"; tint.style.opacity = wash ? washA : 0;
    h.querySelector(".sk-city canvas").style.opacity = X.fog || X.haze ? T.win * 0.6 : T.win;
    const wat = h.querySelector(".sk-water");
    if (wat) { wat.style.background = `linear-gradient(180deg, ${mix(stops[stops.length - 1], "#0A0F1E", 0.35)}, ${mix(stops[1], "#050810", 0.55)})`; wat.querySelector(".refl").style.filter = `blur(1.2px) ${filt} brightness(${T.dark ? 0.6 : 0.9})`; }
    const road = h.querySelector(".sk-road");
    if (road) {
      road.style.filter = `${filt} brightness(${T.dark ? 0.62 : 1})`;
      road.classList.toggle("snowy", X.precip === "snow");
      road.querySelector(".r-glow").style.opacity = T.dark || w === "storm" ? 1 : 0;
      road.querySelector(".r-sheen").style.opacity = X.precip === "rain" ? (T.dark ? 1 : 0.6) : 0;
    }
    h.querySelectorAll(".vehicle").forEach(v => { v.querySelector("img").style.filter = `${filt} brightness(${T.dark ? 0.78 : 1})`; v.classList.toggle("snowy", X.precip === "snow"); v.classList.toggle("lit", !!T.dark); });
    const pl = h.querySelector(".plane"); if (pl) pl.style.filter = T.dark ? "brightness(0.85)" : "";
    st.cTop = cTop; st.cShade = cShade; st.show = Math.round(st.clouds.length * X.cover); st.low = X.cover >= 1 ? 1 : 0;
    const key = t + w + (X.rate || 1);
    if (st.key !== key) {
      st.key = key;
      const area = st.L.w * st.L.h, n = X.precip === "rain" ? area / 2300 * X.rate : X.precip === "snow" ? area / 3000 * X.rate : 0;
      st.far = Array.from({ length: Math.round(n * 0.55) }, () => newParticle(st, X.precip, true, true));
      st.near = Array.from({ length: Math.round(n * 0.45) }, () => newParticle(st, X.precip, false, true));
      st.splash = [];
    }
    drawSky(h, st, 0);
  });
  const prev = !(skyT === "live" && skyW === "live");
  if (opts.onSky) opts.onSky({ t, w, live: [liveTime(), liveWx()], preview: prev });
  root.querySelectorAll("[data-wxlabel]").forEach(el => el.textContent = prev ? `${cap(w)} (preview)` : DATA.weather.temp == null ? "" : DATA.weather.sky);
}
// A particle is either far (falls behind the buildings, small and faint) or near (falls in front and lands on the street, the water or a vehicle roof).
function newParticle(st, kind, far, anywhere) {
  const L = st.L, land = landingY(L);
  if (kind === "snow") {
    const r = far ? 0.8 + Math.random() * 0.7 : 1.6 + Math.random() * 1.6;
    return { kind, far, x: Math.random() * L.w, y: anywhere ? Math.random() * land : -6, r, v: far ? 0.3 + Math.random() * 0.25 : 0.6 + Math.random() * 0.6, a: far ? 0.55 : 0.92, ph: Math.random() * 6.28, sw: 0.3 + Math.random() * 0.6, land: far ? cityBase(st) : land };
  }
  return { kind, far, x: Math.random() * (L.w + 200) - 60, y: anywhere ? Math.random() * land : -20 - Math.random() * 60, len: far ? 6 + Math.random() * 5 : 13 + Math.random() * 10, v: far ? 7 + Math.random() * 3 : 12 + Math.random() * 5,
           a: far ? 0.14 + Math.random() * 0.1 : 0.34 + Math.random() * 0.2, wdt: far ? 0.8 : 1.3, land: far ? cityBase(st) : land };
}
// where a near particle lands: somewhere across the depth of the street (or water), so splashes spread out like perspective
function landingY(L) {
  if (L.road != null) return L.road + 6 + Math.random() * 38;
  return L.h - 4;
}
const cityBase = st => st.L.ground - 2;
// vehicle boxes in screen-layout units, read from the live animation so rain and snow stop on their roofs
function vehicleBoxes(h, L) {
  const hr = h.getBoundingClientRect(); if (!hr.width) return [];
  const k = hr.width / L.w;
  return [...h.querySelectorAll(".vehicle")].map(v => { const r = v.getBoundingClientRect(); return { x0: (r.left - hr.left) / k + 4, x1: (r.right - hr.left) / k - 4, y0: (r.top - hr.top) / k + 2 }; });
}
function drawPrecip(g, st, list, dt, T, X, w, boxes) {
  const k = dt / 16, L = st.L, slant = X.wind || 0.2;
  g.lineCap = "round";
  list.forEach((p, i) => {
    if (p.kind === "rain") { p.y += p.v * k; p.x -= p.v * slant * k; } else { p.y += p.v * k; p.x += Math.sin(st.t * 0.001 * p.sw + p.ph) * 0.35 * k + (X.wind || 0.08) * k; }
    let hit = p.y >= p.land ? p.land : null;
    if (!p.far && hit === null) for (const b of boxes) if (p.x > b.x0 && p.x < b.x1 && p.y >= b.y0 && p.y - p.v * k * 1.5 < b.y0 + 6) { hit = b.y0; break; }
    if (hit !== null) {
      if (!p.far && (p.kind === "rain" ? Math.random() < 0.6 : Math.random() < 0.3)) st.splash.push({ x: p.x, y: hit, t: 0, kind: p.kind, water: L.water && hit > L.water[0] && hit < L.water[1] });
      list[i] = newParticle(st, p.kind, p.far, false); return;
    }
    if (p.kind === "rain") {
      g.strokeStyle = T.dark || w === "storm" ? `rgba(210,222,240,${p.a})` : `rgba(96,108,128,${p.a + 0.12})`; g.lineWidth = p.wdt;
      g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(p.x + p.len * slant, p.y - p.len); g.stroke();
    } else {
      g.globalAlpha = p.a; g.fillStyle = "#FFFFFF"; g.beginPath(); g.arc(p.x, p.y, p.r, 0, 7); g.fill(); g.globalAlpha = 1;
    }
  });
}
function drawSky(h, st, dt) {
  if (!CUR) return;
  const { T, X, w } = CUR, L = st.L, s = st.dpr, k = dt / 16;
  st.t += dt;
  const b = h.querySelector(".sk-back").getContext("2d"); b.setTransform(s, 0, 0, s, 0, 0); b.clearRect(0, 0, L.w, L.h);
  const starA = T.stars * (X.cover <= 0.2 ? 1 : X.cover < 1 ? 0.6 : 0) * (X.haze ? 0.3 : 1);
  if (starA > 0) st.stars.forEach(([x, y, r, a, p]) => { b.globalAlpha = starA * a * (0.75 + 0.25 * Math.sin(st.t * 0.002 + p)); b.fillStyle = "#FFFFFF"; b.fillRect(x, y, r, r); });
  b.globalAlpha = 1;
  if (T.orb && !X.hideOrb) {
    const o = T.orb, ox = o.x * L.w, oy = o.y * st.skyH, kind = X.haze && o.k === "sun" ? "haze" : o.k;
    const gc = kind === "moon" ? "255,246,220" : kind === "glow" ? "255,200,170" : kind === "haze" ? "235,120,60" : "255,236,190";
    const glow = b.createRadialGradient(ox, oy, 0, ox, oy, o.r * 4); glow.addColorStop(0, `rgba(${gc},${kind === "moon" ? 0.35 : 0.55})`); glow.addColorStop(1, `rgba(${gc},0)`);
    b.fillStyle = glow; b.beginPath(); b.arc(ox, oy, o.r * 4, 0, 7); b.fill();
    if (kind !== "glow") { b.fillStyle = kind === "moon" ? "#F3EBD3" : kind === "haze" ? "#E9824A" : "#FFF3D2"; b.beginPath(); b.arc(ox, oy, o.r, 0, 7); b.fill(); }
    if (kind === "moon") { b.fillStyle = "rgba(190,180,150,0.35)"; b.beginPath(); b.arc(ox - 4, oy - 3, 3.2, 0, 7); b.arc(ox + 4, oy + 4, 2.2, 0, 7); b.fill(); }
  }
  // lightning lives in the sky: behind the buildings, which stay dark against the flash
  if (X.lightning && !reduce) {
    st.nextBolt -= dt;
    if (st.nextBolt <= 0) { st.flash = 1; st.nextBolt = 3500 + Math.random() * 6000; let x = L.w * (0.15 + Math.random() * 0.7), y = st.skyH * 0.2; const pts = [[x, y]]; while (y < L.ground) { y += 10 + Math.random() * 16; x += (Math.random() - 0.5) * 26; pts.push([x, y]); } st.bolt = pts; }
    if (st.flash > 0) {
      b.fillStyle = `rgba(225,232,255,${0.45 * st.flash})`; b.fillRect(0, 0, L.w, L.h);
      if (st.bolt && st.flash > 0.45) { b.strokeStyle = `rgba(255,255,240,${st.flash})`; b.lineWidth = 2.2; b.beginPath(); st.bolt.forEach(([x, y], i) => i ? b.lineTo(x, y) : b.moveTo(x, y)); b.stroke(); }
      st.flash = Math.max(0, st.flash - dt / 280);
    }
  }
  const wind = 1 + (X.wind || 0) * 6;
  st.clouds.forEach((cl, i) => {
    cl.x += cl.v * k * wind; if (cl.x - cl.s * 1.2 > L.w) cl.x = -cl.s * 1.2;
    if (i < st.show) drawCloud(b, cl, cl.y0 * (st.low ? 0.7 : 1), st.cTop, st.cShade);
  });
  // far weather: behind the buildings, so towers block it
  if (X.precip) drawPrecip(b, st, st.far, dt, T, X, w, []);
  if (X.fog) {
    const col = T.dark ? "92,98,116" : "228,231,235", y = L.ground - BH * L.s * 0.45;
    const gr = b.createLinearGradient(0, y - 60, 0, y + 60); gr.addColorStop(0, `rgba(${col},0)`); gr.addColorStop(0.5, `rgba(${col},0.55)`); gr.addColorStop(1, `rgba(${col},0)`); b.fillStyle = gr; b.fillRect(0, y - 60, L.w, 120);
  }
  // near layer: in front of everything, but it stops on the street, the water and vehicle roofs
  const f = h.querySelector(".sk-front").getContext("2d"); f.setTransform(s, 0, 0, s, 0, 0); f.clearRect(0, 0, L.w, L.h);
  if (X.haze) { const hz = f.createLinearGradient(0, 0, 0, L.ground); hz.addColorStop(0, "rgba(214,160,96,0)"); hz.addColorStop(1, `rgba(214,150,86,${T.dark ? 0.12 : 0.2})`); f.fillStyle = hz; f.fillRect(0, 0, L.w, L.ground); }
  if (X.fog) {
    // fog hugs the ground: it softens the bases of the buildings and leaves the towers readable
    const col = T.dark ? "92,98,116" : "236,238,240", base = L.ground;
    [[base - 24, 34, 0.5], [base + 8, 26, 0.38]].forEach(([y, fh, fa], i) => {
      const a = fa * (0.85 + 0.15 * Math.sin(st.t * 0.0006 + i * 2));
      const gr = f.createLinearGradient(0, y - fh, 0, y + fh); gr.addColorStop(0, `rgba(${col},0)`); gr.addColorStop(0.5, `rgba(${col},${a})`); gr.addColorStop(1, `rgba(${col},0)`);
      f.fillStyle = gr; f.fillRect(0, y - fh, L.w, fh * 2);
    });
  }
  if (X.precip) {
    const boxes = vehicleBoxes(h, L);
    drawPrecip(f, st, st.near, dt, T, X, w, boxes);
    st.splash = st.splash.filter(p => (p.t += dt) < (p.kind === "snow" ? 400 : 260));
    st.splash.forEach(p => {
      const q = p.t / (p.kind === "snow" ? 400 : 260);
      if (p.kind === "snow") { f.fillStyle = `rgba(255,255,255,${0.7 * (1 - q)})`; f.beginPath(); f.ellipse(p.x, p.y, 2 + q * 2, 1, 0, 0, 7); f.fill(); return; }
      f.strokeStyle = `rgba(220,230,245,${0.5 * (1 - q)})`; f.lineWidth = 1; f.beginPath();
      if (p.water) f.ellipse(p.x, p.y, 2 + q * 9, 0.6 + q * 1.8, 0, 0, 7); else { f.moveTo(p.x - 3 - q * 3, p.y - q * 3); f.lineTo(p.x, p.y); f.lineTo(p.x + 3 + q * 3, p.y - q * 3); }
      f.stroke();
    });
  }
  if (X.lightning && st.flash > 0) { f.fillStyle = `rgba(225,232,255,${0.08 * st.flash})`; f.fillRect(0, 0, L.w, L.h); }
}
let lastT = 0;
function skyLoop(now) {
  const dt = Math.min(48, lastT ? now - lastT : 16); lastT = now;
  if (!alive) return;
  if (!reduce && !document.hidden) root.querySelectorAll(".skyhost").forEach(h => { if (h.offsetParent) { const st = SKYSTATE.get(h); if (st) drawSky(h, st, dt); } });
  requestAnimationFrame(skyLoop);
}
const fareBanner = () => cheapest ? `$${cheapest.p} TO VISIT · ${dt(cheapest.d).replace(",", "").toUpperCase().replace(/^\w+ /, "")}` : "COME VISIT";

/* ---------- sheet ---------- */
const sheet = $("#sheet"), panel = $("#panel");
let sheetOpen = false;

/* ---------- preferences: which interests show (now), and more of / less of (the next research) ---------- */
const PREF_LABEL = { new_restaurants: "New openings", coffee: "Coffee nearby", music: "Live music", comedy: "Comedy", whats_on: "What's on", local_news: "City news" };
const SUGGEST = { more: ["jazz", "markets", "art shows", "theatre", "football", "bookshops"], less: ["sports", "politics", "nightlife", "fine dining", "kids' events"] };
const KEYS = ["QWERTYUIOP", "ASDFGHJKL&", "ZXCVBNM'-"];
const MAXW = 6, MAXC = 24;  // words per list, letters per word (the flap row)
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const has = (list, w) => list.some(x => x.toLowerCase() === w.toLowerCase());
let prefsOpen = false, draft = null, typing = null, typed = "", idle = null;
const prefsBtn = $("[data-prefs]");
const markPending = () => prefsBtn.classList.toggle("pending", !!(PREF && PREF.at && PREF.at > ((DATA.board && DATA.board.prefs_at) || "")));
if (PREF) { prefsBtn.hidden = false; prefsBtn.parentElement.classList.add("gear"); markPending(); }
function poke() { clearTimeout(idle); idle = setTimeout(() => { if (prefsOpen) { typing = null; finishPrefs(); } }, 90 * 1000); }  // a kiosk goes back to the board
function openPrefs() {
  draft = { blocks: PREF.blocks.slice(), more: PREF.more.slice(), less: PREF.less.slice() }; typing = null; prefsOpen = true;
  panel.className = "panel prefs"; renderPrefs();
  sheet.hidden = false; requestAnimationFrame(() => sheet.classList.add("on")); sheetOpen = true; poke();
}
function renderPrefs() {
  if (typing) return renderKeys();
  const ids = Object.keys(BLOCKS).filter(b => b !== "custom" || (DATA.board && DATA.board.custom));
  const ticks = ids.map(b => {
    const label = b === "custom" ? `${NAME ? esc(NAME) + "'s" : "Their"} picks: ${esc(DATA.board.custom.ask)}` : PREF_LABEL[b];
    return `<button class="pf-row${draft.blocks.includes(b) ? " on" : ""}" data-act="tick" data-v="${b}"><i></i><span>${label}</span><em>${BLOCKS[b].rows().length}</em></button>`;
  }).join("");
  const group = k => `<div><div class="k">${k === "more" ? "MORE OF" : "LESS OF"}</div>
    <div class="pf-words">${draft[k].map((w, i) => `<span class="pf-word">${esc(w)}<button data-act="rm" data-k="${k}" data-v="${i}" aria-label="Remove ${esc(w)}">×</button></span>`).join("")}${draft[k].length < MAXW ? `<button class="pf-add" data-act="add" data-k="${k}">${draft[k].length ? "+ add" : "+ add something"}</button>` : ""}</div>
    <div class="pf-try">${SUGGEST[k].filter(w => !has(draft.more, w) && !has(draft.less, w)).slice(0, 4).map(w => `<button data-act="sug" data-k="${k}" data-v="${esc(w)}">+ ${esc(w)}</button>`).join("")}</div></div>`;
  panel.innerHTML = `<button class="x" aria-label="Close">×</button><div class="pf-q">What should the board show?</div>
    <div class="pf-cols"><div class="pf-ticks">${ticks}</div><div class="pf-side">${group("more")}${group("less")}</div></div>
    <button class="pf-done" data-act="done">Done</button>`;
}
function renderKeys() {
  const key = c => `<button data-act="key" data-v="${esc(c)}">${esc(c)}</button>`;
  panel.innerHTML = `<button class="x" aria-label="Close">×</button><div class="pf-q">${typing === "more" ? "More of" : "Less of"}</div>
    <div class="pf-input"></div>
    <div class="pf-keys">${KEYS.map((r, i) => `<div>${[...r].map(key).join("")}${i === 2 ? `<button class="wide" data-act="back" aria-label="Delete">⌫</button>` : ""}</div>`).join("")}
      <div><button class="wide" data-act="cancel">Cancel</button><button class="space" data-act="key" data-v=" ">space</button><button class="wide go" data-act="enter">Add</button></div></div>`;
  panel.querySelector(".pf-input").append(flaps(MAXC)); showTyped(false);
}
function showTyped(animate) {
  const f = panel.querySelector(".pf-input .flaps"); if (!f) return;
  setFlaps(f, typed, animate); [...f.children].forEach((c, i) => c.classList.toggle("cur", i === typed.length));
}
function typeKey(c) { typed = c == null ? typed.slice(0, -1) : typed.length < MAXC && !(c === " " && (!typed || typed.endsWith(" "))) ? typed + c.toLowerCase() : typed; showTyped(true); }
function addWord(k, w) {
  w = w.trim(); if (!w || has(draft[k], w) || draft[k].length >= MAXW) return;
  draft[k].push(w); const other = k === "more" ? "less" : "more"; draft[other] = draft[other].filter(x => x.toLowerCase() !== w.toLowerCase());
}
function finishPrefs() {
  typing = null; clearTimeout(idle);
  const key = p => JSON.stringify([p.blocks.slice().sort(), p.more, p.less]);
  if (key(draft) === key(PREF)) { prefsOpen = false; return close(); }
  PREF = { blocks: draft.blocks.slice(), more: draft.more.slice(), less: draft.less.slice(), at: new Date().toISOString() };
  SELECTED = PREF.blocks.filter(b => BLOCKS[b]); makePages(); if (V1) V1.reset();  // ticks change the board now
  if (opts.onPrefs) opts.onPrefs({ ...PREF });  // more of / less of go to the next research
  markPending(); prefsOpen = false;
  panel.innerHTML = `<div class="pf-saved">Great! The preferences are saved for the next update.</div>`;
  setTimeout(() => { if (sheetOpen && !prefsOpen && panel.querySelector(".pf-saved")) close(); }, 2600);
}
panel.addEventListener("click", e => {
  const b = e.target.closest("[data-act]"); if (!b || !prefsOpen) return;
  e.stopPropagation(); poke();
  const { act, k, v } = b.dataset;
  if (act === "tick") draft.blocks = draft.blocks.includes(v) ? draft.blocks.filter(x => x !== v) : draft.blocks.concat(v);
  else if (act === "rm") draft[k].splice(+v, 1);
  else if (act === "sug") addWord(k, v);
  else if (act === "add") { typing = k; typed = ""; }
  else if (act === "key") return typeKey(v);
  else if (act === "back") return typeKey(null);
  else if (act === "cancel") typing = null;
  else if (act === "enter") { addWord(typing, typed); typing = null; }
  else if (act === "done") return finishPrefs();
  renderPrefs();
});

function open(key) {
  prefsOpen = false;
  let html, full = false;
  if (P[key]) html = placeCard(P[key]); else if (E[key]) html = eventCard(E[key]); else if (N[key]) html = newsCard(key); else if (LM[key]) html = landmarkCard(LM[key]);
  else if (key === "news") html = newsCard(DATA.news[0] && DATA.news[0].key); else if (key === "flight") html = flightCard(); else if (key === "clock" || key === "weather") html = clockCard();
  else if (key === "opennow") html = openCard(); else if (key === "all") html = allCard(); else if (key === "train" || key === "bus") html = transitCard(key); else if (C[key]) html = customCard(C[key]);
  if (!html) return;
  panel.className = "panel" + (full ? " full" : "");
  panel.innerHTML = `<button class="x" aria-label="Close">×</button>` + html.split("[Name]'s").join(WHOSE).split("[NAME]'S").join(WHOSE.toUpperCase()).split("[Name]").join(NAME || "them").split("[NAME]").join((NAME || "them").toUpperCase());
  sheet.hidden = false; const so = panel.querySelector("#sky-out"); if (so) { mountSky(so); applySky(); }
  requestAnimationFrame(() => sheet.classList.add("on")); sheetOpen = true;
}
function close() {
  if (prefsOpen) return finishPrefs();  // closing the preferences saves them
  sheet.classList.remove("on"); sheetOpen = false; setTimeout(() => { if (!sheetOpen) sheet.hidden = true; }, 220);
}
if (opts.interactive !== false) $("#screen").addEventListener("click", e => {
  if (e.target.closest(".x") || e.target === sheet) return close();
  if (e.target.closest("[data-prefs]")) { e.stopPropagation(); return openPrefs(); }
  const t = e.target.closest("[data-open]"); if (t) { e.stopPropagation(); open(t.dataset.open); }
});
const onKey = e => {
  if (prefsOpen && typing) {  // a keyboard plugged in types too
    if (e.key.length === 1 && /[a-z0-9' &-]/i.test(e.key)) { e.preventDefault(); return typeKey(e.key); }
    if (e.key === "Backspace") { e.preventDefault(); return typeKey(null); }
    if (e.key === "Enter") { addWord(typing, typed); typing = null; return renderPrefs(); }
    if (e.key === "Escape") { typing = null; return renderPrefs(); }
  }
  if (e.key === "Escape" && sheetOpen) close();
};
document.addEventListener("keydown", onKey);

/* ---------- text and boot ---------- */
const n = DATA.now, W = DATA.weather;
root.querySelectorAll("[data-city]").forEach(el => el.textContent = DATA.city);
root.querySelectorAll("[data-when]").forEach(el => el.textContent = n.there ? `${n.thereDay} ${n.there}` : "");
root.querySelectorAll("[data-here]").forEach(el => el.textContent = n.hereCity && n.here ? `Your time: ${n.hereDay} ${n.here}` : "");
const TF = W.temp == null ? null : W.unit === "C" ? Math.round(W.temp * 9 / 5 + 32) : W.temp, TC = W.temp == null ? null : W.unit === "C" ? W.temp : Math.round((W.temp - 32) * 5 / 9);
root.querySelectorAll("[data-temp]").forEach(el => el.innerHTML = TF == null ? "" : `${TF}°F <small>${TC}°C</small>`);
if (opts.sky) { skyT = opts.sky[0] || "live"; skyW = opts.sky[1] || "live"; }
if (opts.blocks) { SELECTED = opts.blocks.filter(b => BLOCKS[b]); makePages(); }
root.querySelectorAll(".screen .skyhost").forEach(mountSky);
if (ART.city) { const cityImg = new Image(); cityImg.onload = () => { if (!alive) return; WIN = windowsFrom(cityImg); root.querySelectorAll(".sk-city canvas").forEach(paintWindows); }; cityImg.src = ART.city; }
applySky(); requestAnimationFrame(skyLoop);
const nextV1 = buildV1();
if (opts.animateIn && V1) V1.reset();
const timer = setInterval(() => { if (!alive || sheetOpen || document.hidden || opts.paused) return; nextV1(); }, opts.pageMs || 8000);
if (opts.hits) $("#screen").classList.add("hits");
return {
  setSky(t, w) { skyT = t || "live"; skyW = w || "live"; applySky(); },
  setBlocks(list) { SELECTED = list.filter(b => BLOCKS[b]); makePages(); if (V1) V1.reset(); },
  blocks: () => Object.keys(BLOCKS).filter(b => b !== "custom" || (DATA.board && DATA.board.custom)).map(b => ({ id: b, label: BLOCKS[b].form, count: BLOCKS[b].rows().length, on: SELECTED.includes(b) })),
  flip() { if (V1) V1.reset(); },
  open, close,
  hits(on) { $("#screen").classList.toggle("hits", !!on); },
  busy: () => sheetOpen,  // a card or the preferences are open: the device waits before redrawing
  destroy() { alive = false; clearInterval(timer); clearTimeout(idle); document.removeEventListener("keydown", onKey); root.innerHTML = ""; },
};
}
window.CityWindow = { mount, SCREEN: { w: 1024, h: 600 } };
})();
