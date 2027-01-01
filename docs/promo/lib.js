"use strict";
// The promo's small animation engine. Everything on screen is a pure function of the time `t` (seconds):
// `seek(t)` puts the page in the state of that moment, so a frame can be drawn alone, in any order, and
// drawn several times a little apart for real motion blur (render.mjs). Nothing uses CSS animations or timers.

const W = 1920, H = 1080;
const BEAT = 0.5, BAR = 2;                       // 120 beats a minute as written (scenes.js stretches it with PACE): the cuts and the music share this grid
const clamp = (v, a = 0, b = 1) => (v < a ? a : v > b ? b : v);
const lerp = (a, b, p) => a + (b - a) * p;
const prog = (t, a, b) => clamp((t - a) / (b - a));
const TAU = Math.PI * 2;

const ease = {
  lin: (p) => p,
  in2: (p) => p * p, out2: (p) => 1 - (1 - p) * (1 - p),
  in3: (p) => p * p * p, out3: (p) => 1 - Math.pow(1 - p, 3),
  io3: (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
  in4: (p) => p * p * p * p, out4: (p) => 1 - Math.pow(1 - p, 4),
  out5: (p) => 1 - Math.pow(1 - p, 5), in5: (p) => Math.pow(p, 5),
  io5: (p) => (p < 0.5 ? 16 * Math.pow(p, 5) : 1 - Math.pow(-2 * p + 2, 5) / 2),
  expoIn: (p) => (p <= 0 ? 0 : Math.pow(2, 10 * p - 10)),
  expoOut: (p) => (p >= 1 ? 1 : 1 - Math.pow(2, -10 * p)),
  expoIO: (p) => (p <= 0 ? 0 : p >= 1 ? 1 : p < 0.5 ? Math.pow(2, 20 * p - 10) / 2 : (2 - Math.pow(2, -20 * p + 10)) / 2),
  // a little too far, then back (s: how far)
  back: (s = 1.7) => (p) => 1 + (s + 1) * Math.pow(p - 1, 3) + s * Math.pow(p - 1, 2),
  backIn: (s = 1.7) => (p) => (s + 1) * p * p * p - s * p * p,
  // a spring that has come to rest by the end (d: damping, w: how fast it swings)
  spring: (d = 7, w = 12) => (p) => (p >= 1 ? 1 : 1 - Math.exp(-d * p) * Math.cos(w * p) * (1 - p * p * p * p)),
  steps: (n) => (p) => Math.min(n, Math.floor(p * n + 1e-9)) / n,
};

// ---- the page: scenes, what moves in them (actors), and functions called for every frame
const scenes = [], CUES = [], WITH_AUDIO = [];          // (WITH_AUDIO: functions called with the soundtrack once it exists)
let cur = null, built = false;
const stage = () => document.getElementById("stage");
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };

/** A scene is shown from t0 to t1 (they overlap during a transition). `build(root, t0)` fills it. */
function scene(name, t0, t1, build, z = 0) {
  const root = el(`<section class="scene" id="${name}" style="z-index:${z}"></section>`);
  stage().append(root);
  const s = { name, t0, t1, root, actors: new Map(), fns: [], on: true };
  scenes.push(s); cur = s; build(root, t0); cur = null;
  return s;
}
const DEF = { x: 0, y: 0, z: 0, s: 1, sx: 1, sy: 1, r: 0, rx: 0, ry: 0, skx: 0, o: 1, blur: 0, ct: 0, cr: 0, cb: 0, cl: 0, bright: 1 };
function actor(e) {
  let a = cur.actors.get(e);
  if (!a) { a = { el: e, tr: {}, last: {} }; cur.actors.set(e, a); }
  return a;
}
/** Move `e` from time t0 for `dur` seconds: props are {x: to} or {x: [from, to]}. Returns when it ends. */
function tw(e, t0, dur, props, ez = ease.expoOut) {
  if (!e) throw new Error("tw: no element");
  const a = actor(e);
  for (const k in props) {
    const v = props[k], [from, to] = Array.isArray(v) ? v : [undefined, v];
    (a.tr[k] || (a.tr[k] = [])).push({ t0, t1: t0 + dur, from, to, e: ez });
  }
  return t0 + dur;
}
const put = (e, t, props) => tw(e, t, 0, Object.fromEntries(Object.entries(props).map(([k, v]) => [k, [v, v]])));
/** Call f(t) for every frame while the scene shows. */
const each = (f) => { cur.fns.push(f); };
/** Something for the soundtrack at time t (audio.js plays them). */
const cue = (kind, t, o = {}) => { CUES.push({ kind, t, ...o }); };

function finish() {
  for (const s of scenes) for (const a of s.actors.values()) for (const k in a.tr) {
    const list = a.tr[k]; list.forEach((x, i) => (x.i = i)); list.sort((p, q) => p.t0 - q.t0 || p.i - q.i);
    let prev = DEF[k];
    for (const x of list) { if (x.from === undefined) x.from = prev; if (x.from === undefined) throw new Error(`no start value for ${k} in ${s.name}`); prev = x.to; }
  }
  built = true;
}
function valueAt(list, t) {
  let v = list[0].from;
  for (const k of list) {
    if (t < k.t0) break;
    v = t >= k.t1 ? k.to : lerp(k.from, k.to, k.e((t - k.t0) / (k.t1 - k.t0)));
  }
  return v;
}
const n3 = (v) => Math.round(v * 1000) / 1000;
function apply(a, t) {
  const v = {}, tr = a.tr, st = a.el.style, last = a.last;
  for (const k in tr) v[k] = valueAt(tr[k], t);
  if ("x" in v || "y" in v || "z" in v || "s" in v || "sx" in v || "sy" in v || "r" in v || "rx" in v || "ry" in v || "skx" in v) {
    let s = "";
    if (v.x || v.y || v.z) s += `translate3d(${n3(v.x || 0)}px,${n3(v.y || 0)}px,${n3(v.z || 0)}px) `;
    if (v.rx) s += `rotateX(${n3(v.rx)}deg) `;
    if (v.ry) s += `rotateY(${n3(v.ry)}deg) `;
    if (v.r) s += `rotate(${n3(v.r)}deg) `;
    if (v.skx) s += `skewX(${n3(v.skx)}deg) `;
    const sx = (v.s ?? 1) * (v.sx ?? 1), sy = (v.s ?? 1) * (v.sy ?? 1);
    if (sx !== 1 || sy !== 1) s += `scale(${n3(sx)},${n3(sy)})`;
    s = s || "none";
    if (last.tf !== s) st.transform = last.tf = s;
  }
  if ("o" in v) { const o = n3(clamp(v.o)); if (last.o !== o) { st.opacity = last.o = o; } }
  if ("blur" in v || "bright" in v) {
    let f = "";
    if (v.blur > 0.05) f += `blur(${n3(v.blur)}px) `;
    if ("bright" in v && Math.abs(v.bright - 1) > 0.002) f += `brightness(${n3(v.bright)})`;
    f = f || "none";
    if (last.f !== f) st.filter = last.f = f;
  }
  if ("ct" in v || "cr" in v || "cb" in v || "cl" in v) {
    const c = `inset(${n3(v.ct || 0)}% ${n3(v.cr || 0)}% ${n3(v.cb || 0)}% ${n3(v.cl || 0)}%)`;
    if (last.c !== c) st.clipPath = last.c = c;
  }
  for (const k in v) {
    if (k in DEF) continue;
    const val = n3(v[k]);
    if (last[k] === val) continue;
    last[k] = val;
    if (k[0] === "-") st.setProperty(k, val);
    else if (k === "w") st.width = val + "px";
    else if (k === "h") st.height = val + "px";
    else if (k === "left") st.left = val + "px";
    else if (k === "top") st.top = val + "px";
    else if (k === "ls") st.letterSpacing = val + "em";
    else if (k === "fs") st.fontSize = val + "px";
    else throw new Error("unknown property " + k);
  }
}
let NOW = 0;
/** Puts the page in the state of second `at` of the film as it plays (the scenes' own times are those divided by PACE). */
function seek(at) {
  if (!built) finish();
  NOW = at;
  const t = at / PACE;
  for (const s of scenes) {
    const on = t >= s.t0 && t < s.t1;
    if (on !== s.on) { s.root.style.display = on ? "" : "none"; s.on = on; }
    if (!on) continue;
    for (const a of s.actors.values()) apply(a, t);
    for (const f of s.fns) f(t);
  }
}
const HINTS = [];
/** Tells the blur that something moves about `px` a frame from t0 to t1 that the page can't measure (a stroke that grows, say). */
const moves = (t0, t1, px) => { HINTS.push({ t0, t1, px }); };
/** A smooth line through points: where it is at u (0 to 1). */
function spline(pts, u) {
  const n = pts.length - 1, x = clamp(u) * n, i = Math.min(n - 1, Math.floor(x)), f = x - i;
  const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(n, i + 2)];
  const c = (a, b, c2, d) => 0.5 * (2 * b + (-a + c2) * f + (2 * a - 5 * b + 4 * c2 - d) * f * f + (-a + 3 * b - 3 * c2 + d) * f * f * f);
  return [c(p0[0], p1[0], p2[0], p3[0]), c(p0[1], p1[1], p2[1], p3[1])];
}
/** How far (in pixels) the fastest thing on screen moves from t to t+dt: render.mjs takes more samples for a blurrier frame. */
function motion(t, dt) {
  const boxes = (at) => {
    seek(at); const m = new Map();
    for (const s of scenes) if (s.on) for (const a of s.actors.values()) {
      const r = a.el.getBoundingClientRect();
      if (!r.width || !r.height || r.right < 0 || r.bottom < 0 || r.left > W || r.top > H) continue;
      if (a.last.o !== undefined && a.last.o < 0.03) continue;
      m.set(a.el, r);
    }
    return m;
  };
  const a = boxes(t), b = boxes(t + dt); let far = 0;
  for (const [e, p] of a) {
    const q = b.get(e); if (!q) continue;
    far = Math.max(far, Math.abs(p.left - q.left), Math.abs(p.right - q.right), Math.abs(p.top - q.top), Math.abs(p.bottom - q.bottom));
  }
  for (const h of HINTS) if (t / PACE >= h.t0 && t / PACE < h.t1) far = Math.max(far, h.px / PACE);
  return Math.min(far, 4000);
}

// ---- text
/** Wraps every letter (or word) of `e` in a span, and returns the spans. Letters keep the places they had in the whole
    word (spans on their own would lose the kerning between pairs like "yo"). */
function split(e, by = "char") {
  const text = e.textContent, out = [];
  if (by === "word") {
    e.textContent = "";
    for (const p of text.split(/(\s+)/)) {
      if (!p) continue;
      if (/^\s+$/.test(p)) { e.append(document.createTextNode(p)); continue; }
      const sp = el(`<span class="ch"></span>`); sp.textContent = p; e.append(sp); out.push(sp);
    }
    return out;
  }
  const chars = [...text], node = e.firstChild, r = document.createRange(), want = [];
  let off = 0;
  for (const c of chars) { r.setStart(node, off); r.setEnd(node, off + c.length); want.push(r.getBoundingClientRect().left); off += c.length; }
  e.textContent = "";
  for (const c of chars) { const sp = el(`<span class="ch"></span>`); sp.textContent = c; e.append(sp); out.push(sp); }
  out.forEach((sp, i) => { const d = want[i] - sp.getBoundingClientRect().left; if (Math.abs(d) > 0.02) sp.style.left = d.toFixed(2) + "px"; });
  return out;
}
/** Letters come up from behind the line's lower edge, one after another. Returns when the last has landed. */
function rise(e, t0, { step = 0.022, dur = 0.5, by = "char", from = null, ez = ease.expoOut } = {}) {
  const parts = split(e, by);
  if (from === null) from = parseFloat(getComputedStyle(e).fontSize) * 1.25;
  e.classList.add("mask");
  parts.forEach((p, i) => tw(p, t0 + i * step, dur, { y: [from, 0] }, ez));
  return t0 + (parts.length - 1) * step + dur;
}
/** Types `text` into `e` from t0, `per` seconds a letter; a tick for the soundtrack on each. */
function type(e, text, t0, per = 0.06, { sound = true, caret = null, vol = 1 } = {}) {
  const n = [...text].length;
  if (sound) for (let i = 0; i < n; i++) if (text[i] !== " ") cue("tick", t0 + i * per, { vol });
  each((t) => {
    const k = clamp(Math.floor((t - t0) / per + 1e-6) + 1, 0, n), s = t < t0 ? "" : [...text].slice(0, k).join("");
    if (e._typed !== s) { e.textContent = e._typed = s; }
  });
  return t0 + n * per;
}
/** A caret that is on while typing and blinks otherwise. `busy` is a list of [from, to] times when it stays on. */
function blink(e, busy = [], rate = 0.5) {
  each((t) => {
    const solid = busy.some(([a, b]) => t >= a && t < b + 0.12);
    const o = solid || ((t / rate) % 1) < 0.55 ? 1 : 0;
    if (e._o !== o) e.style.opacity = e._o = o;
  });
}
/** A number that counts from a to b. */
function count(e, t0, dur, a, b, fmt = (v) => Math.round(v), ez = ease.io3) {
  each((t) => { const s = String(fmt(lerp(a, b, ez(prog(t, t0, t0 + dur))))); if (e._n !== s) e.textContent = e._n = s; });
}

// ---- WinLink's own drawings, as in the app (src/webui/index.html): boxes seen from above, flat shapes on their sides
const iso = (x, y, z) => [(x - y) * 0.866, (x + y) * 0.5 - z].map((v) => +v.toFixed(1));
const side = (cls, ...pts) => `<path class="${cls}" d="M${pts.map((p) => iso(...p).join(" ")).join("L")}Z"/>`;
const box = (x, y, z, w, d, h, c = "") => side(`t ${c}`, [x, y, z + h], [x + w, y, z + h], [x + w, y + d, z + h], [x, y + d, z + h])
  + side(`l ${c}`, [x, y + d, z + h], [x + w, y + d, z + h], [x + w, y + d, z], [x, y + d, z])
  + side(`r ${c}`, [x + w, y + d, z + h], [x + w, y, z + h], [x + w, y, z], [x + w, y + d, z]);
const onSide = (s, x, y, z, svg) => `<g transform="matrix(${s === "t" ? ".866 .5 -.866 .5" : ".866 .5 0 1"} ${iso(x, y, z).join(" ")})">${svg}</g>`;
const art = (view, svg) => `<svg class="art" viewBox="${view}">${svg}</svg>`;
const PC_ART = art("-24 -49 67 93", box(16, 10, 0, 34, 24, 3, "k") + box(29, 18, 3, 8, 6, 13) + box(0, 20, 15, 66, 5, 42)
  + onSide("l", 0, 25, 57, `<rect class="f0" x="4" y="4" width="58" height="31"/><rect class="f1 n" x="9" y="9" width="27" height="17"/><path d="M42 12h14M42 18h14M42 24h8" stroke="#fff"/>`));
const PHONE_ART = art("-19 -60 59 92", box(-7, -7, -6, 44, 20, 6, "k") + box(0, 0, 0, 30, 4, 58)
  + onSide("l", 0, 4, 58, `<rect class="f0" x="3" y="4" width="24" height="50"/><rect class="f1 n" x="6" y="13" width="18" height="9"/><rect class="f4 n" x="6" y="25" width="18" height="9"/><path d="M11 8h8M6 40h18M6 45h11" stroke="#fff"/>`));
const ART = {
  windows: PC_ART, linux: PC_ART, android: PHONE_ART,
  mac: art("-40 -54 108 110", side("t", [0, -10, 46], [64, -10, 46], [64, -13, 46], [0, -13, 46]) + side("r", [64, 2, 4], [64, -10, 46], [64, -13, 46], [64, -1, 4])
    + side("l", [0, 2, 4], [64, 2, 4], [64, -10, 46], [0, -10, 46]) + side("f0", [3.5, 1, 7.5], [60.5, 1, 7.5], [60.5, -9, 42.5], [3.5, -9, 42.5])
    + side("f1 n", [10, -3, 21.5], [34, -3, 21.5], [34, -7.6, 37.5], [10, -7.6, 37.5]) + box(0, 0, 0, 64, 44, 4)
    + onSide("t", 0, 0, 4, `<rect class="f0" x="7" y="9" width="50" height="17"/><rect class="o" x="23" y="30" width="18" height="9"/>`)),
  files: art("-63 -31 114 96", [box(0, 0, 0, 56, 70, 3, "v"), box(5, 5, 18, 56, 70, 3, "y"), box(10, 10, 36, 56, 70, 3)
    + onSide("t", 10, 10, 39, `<rect class="f4 n" x="8" y="9" width="20" height="16"/><path d="M34 11h15M34 17h15M34 23h9M8 34h41M8 41h41M8 48h41M8 55h24"/>`)].map((g, i) => `<g class="sheet s${i}">${g}</g>`).join("")),
  clipboard: art("-22 -68 82 112", box(-8, -9, -6, 66, 24, 6, "k") + box(0, 0, 0, 50, 5, 66, "y")
    + onSide("l", 0, 5, 66, `<rect x="6" y="9" width="38" height="51" fill="#fff"/><path d="M12 22h26M12 29h26M12 36h16"/><rect class="f3 n" x="12" y="43" width="26" height="11"/><rect class="f0" x="15" y="4" width="20" height="10"/>`)),
  sound: art("-31 -72 69 112", box(0, 0, 0, 42, 34, 70, "k")
    + onSide("l", 0, 34, 70, `<circle class="f2" cx="21" cy="47" r="15"/><circle class="f0" cx="21" cy="47" r="6.5"/><circle class="f1" cx="21" cy="17" r="9"/><circle class="f0" cx="21" cy="17" r="3.5"/>`)),
};
// the two linked rings: each passes over the other once
const RINGS = (id = "r") => `<svg class="rings" viewBox="0 0 24 24"><clipPath id="${id}u"><path d="M-9 -9H33V12H-9Z"/></clipPath><clipPath id="${id}l"><path d="M-9 12H33V33H-9Z"/></clipPath>
  <g clip-path="url(#${id}u)"><circle class="y" cx="8.4" cy="12" r="6.2"/><circle class="gap" cx="15.6" cy="12" r="6.2"/><circle class="w" cx="15.6" cy="12" r="6.2"/></g>
  <g clip-path="url(#${id}l)"><circle class="w" cx="15.6" cy="12" r="6.2"/><circle class="gap" cx="8.4" cy="12" r="6.2"/><circle class="y" cx="8.4" cy="12" r="6.2"/></g></svg>`;
const ARROW = `<svg class="arrow" viewBox="0 0 20 10"><path d="M1 5h17M14 1l4 4-4 4"/></svg>`;
const POINTER = `<svg class="pointer" viewBox="0 0 28 40"><path d="M3 2.5v30l7.6-6.7 5.1 11.9 5-2.2-5-11.6h10z"/></svg>`;

// the controller of the Controllers page, seen from above
const PAD_BODY = "M118 60C95 60 78 73 70 96L34 204C21 243 33 275 61 279C85 282 104 267 118 245L138 215C146 203 156 198 170 198H290C304 198 314 203 322 215L342 245C356 267 375 282 399 279C427 275 439 243 426 204L390 96C382 73 365 60 342 60Z";
const PAD_ART = (() => {
  const key = (k, c, shape, x, y, text) => `<g class="key2" data-k="${k}" ${c ? `style="--kc:var(--${c})"` : ""}>${shape}${text ? `<text x="${x}" y="${y}">${text}</text>` : ""}</g>`;
  const round = (k, c, x, y) => key(k, c, `<circle class="cap2" cx="${x}" cy="${y}" r="13"/>`, x, y + 0.5, k);
  const trigger = (k, x) => `<g class="key2" data-k="${k}"><path class="cap2" d="M${x} 38V16Q${x} 4 ${x + 12} 4H${x + 54}Q${x + 66} 4 ${x + 66} 16V38Z"/><text x="${x + 33}" y="20">${k}</text></g>`;
  const stick = (k, i, x, y) => `<g class="key2" data-k="${k}"><circle class="well" cx="${x}" cy="${y}" r="31"/><g class="knobg" data-knob="${i}"><circle class="knob cap2" cx="${x}" cy="${y}" r="20"/><circle cx="${x}" cy="${y}" r="13" fill="none" stroke="rgba(0,0,0,.45)" stroke-width="1.5"/></g></g>`;
  const bar = (k, x, y, w, h) => key(k, "", `<rect class="cap2" x="${x}" y="${y}" width="${w}" height="${h}"/>`);
  return `<svg class="padsvg" viewBox="14 0 442 294">${trigger("LT", 92)}${trigger("RT", 302)}
    <g class="key2" data-k="LB"><rect class="cap2" x="80" y="43" width="104" height="24"/><text x="132" y="52">LB</text></g><g class="key2" data-k="RB"><rect class="cap2" x="276" y="43" width="104" height="24"/><text x="328" y="52">RB</text></g>
    ${[9, 8, 7, 6, 5, 4, 3, 2, 1].map((i) => `<path class="deep" transform="translate(${i} ${i})" d="${PAD_BODY}"/>`).join("")}<path class="body" d="${PAD_BODY}"/>
    ${stick("L3", 0, 126, 122)}${stick("R3", 1, 281, 164)}
    <rect x="174" y="157" width="15" height="15" fill="#242424"/>${bar("Up", 174, 139, 15, 18)}${bar("Down", 174, 172, 15, 18)}${bar("Left", 156, 157, 18, 15)}${bar("Right", 189, 157, 18, 15)}
    ${round("Y", "yellow", 334, 95)}${round("X", "indigo", 307, 122)}${round("B", "pink", 361, 122)}${round("A", "green", 334, 149)}
    ${key("Back", "", '<rect class="cap2" x="194" y="111" width="20" height="12" rx="6"/>')}${key("Start", "", '<rect class="cap2" x="246" y="111" width="20" height="12" rx="6"/>')}
    ${key("Guide", "", '<circle class="cap2" cx="230" cy="86" r="12"/><circle cx="227.3" cy="86" r="4" fill="none" stroke="#9a9a9a" stroke-width="1.4"/><circle cx="232.7" cy="86" r="4" fill="none" stroke="#9a9a9a" stroke-width="1.4"/>')}</svg>`;
})();
