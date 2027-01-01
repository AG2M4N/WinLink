// WinLink's page with its sample data, in both engines it runs in (WebKit on a Mac and Linux, Chromium on Windows):
//   fresh    random changes at random moments, many half way through the last one: it ends up as if it were drawn afresh
//   jumps    how far any heading, card, row or screen moves from one frame to the next, whatever changes
//   still    what you're looking at stays where it is when something above it changes; so does a switch you click
//   drags    moving screens around, also when something comes in between
//   corner   the pop-ups at the bottom right of the screen: what shows, for how long, and what a click does
//   contrast with a Windows contrast theme, which takes away shadows and background colours: everything can still be told
//
//   npm i --no-save playwright && npx playwright install chromium webkit && node page_motion.mjs [webkit|chromium] [part]
import fs from "fs";
import http from "http";
import path from "path";
import { createRequire } from "module";
import { fileURLToPath } from "url";

const pw = createRequire(import.meta.url)(process.env.PLAYWRIGHT || "playwright");       // (or a copy somewhere else, and its browsers)
const WEB = path.join(path.dirname(fileURLToPath(import.meta.url)), "../../../src/webui"), BROWSER = {chromium: process.env.CHROMIUM, webkit: process.env.WEBKIT};
const engines = ["webkit", "chromium"].filter((e) => !process.argv[2] || process.argv[2] === e), only = process.argv[3];
let good = 0, bad = 0;
const check = (name, ok, info = "") => { ok ? good++ : bad++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  " + (typeof info === "string" ? info : JSON.stringify(info))}`); };

const server = http.createServer((q, r) => {
  if (q.url === "/favicon.ico") { r.writeHead(204); return r.end(); }        // (browsers ask for one)
  const f = path.join(WEB, decodeURIComponent(q.url.split("?")[0]));
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { r.writeHead(404); return r.end(); }
  r.writeHead(200, {"content-type": f.endsWith(".js") ? "text/javascript" : "text/html; charset=utf-8"}); r.end(fs.readFileSync(f));
}).listen(0);
const url = `http://127.0.0.1:${server.address().port}/index.html`;

// ---------------------------------------------------------------- these run in the page
function inPage() {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms)), frame = () => new Promise(requestAnimationFrame);
  /** The largest move of anything in one frame (at 60 a second) while `change` plays out. */
  window.jumps = async (change, ms = 1000) => {
    const look = () => { const m = new Map(); for (const e of document.querySelectorAll(".page.on h2, .page.on .card, .page.on .block, .page.on .row, .page.on .batch, .page.on .clip, .page.on .file, .arrange .tile")) { const r = e.getBoundingClientRect(); if (r.height && !e._gone) m.set(e, [r.left, r.top]); } return m; };
    let then = await frame(), was = look(), worst = 0, who = ""; const end = performance.now() + ms; change();
    while (performance.now() < end) {
      const t = await frame(), now = look(), frames = Math.max(1, (t - then) / 16.7);          // (by the clock the animations go by)
      for (const [e, [x, y]] of now) { const p = was.get(e), d = p ? Math.hypot(x - p[0], y - p[1]) / frames : 0; if (d > worst) { worst = d; who = e.dataset.key || e.id || e.className; } }
      was = now; then = t;
    }
    return [Math.round(worst), who];
  };
  /** How far something got from where it was while `change` plays out. */
  window.strays = async (sel, change) => {
    const el = document.querySelector(sel), m = document.getElementById("main"), t0 = performance.now(), path = []; let y0, far = 0, at;
    const note = () => { const y = el.getBoundingClientRect().top, line = [Math.round(performance.now() - t0), +(y - (y0 ?? y)).toFixed(1), m.scrollTop, m.scrollHeight, moves.size]; if (`${line.slice(1, 4)}` !== at) { at = `${line.slice(1, 4)}`; path.push(line.join("/")); } return y; };
    // first until it's at rest: nothing moving, and the same place for a quarter of a second
    let y = note(), calm = 0; while (calm < 15 && performance.now() < t0 + 8000) { await frame(); const now = note(); calm = now === y && !moves.size ? calm + 1 : 0; y = now; }
    y0 = y; at = ""; path.push(`| at rest after ${Math.round(performance.now() - t0)} ms |`); const look = () => { far = Math.max(far, Math.abs(note() - y0)); }, real = tick;
    window.tick = (t) => { real(t); look(); };          // (after the page's own step: that's what gets drawn)
    change(); await wait(1100); look(); window.tick = real;
    return [far, path.join("  ")];
  };
  /** As WebKit does now and then: a moment after the page was scrolled, it's back where it was. */
  window.loseSteps = () => {
    const d = Object.getOwnPropertyDescriptor(Element.prototype, "scrollTop");
    Object.defineProperty(document.getElementById("main"), "scrollTop", {get() { return d.get.call(this); },
      set(v) { const was = d.get.call(this); d.set.call(this, v); if (v !== was && Math.random() < .3) setTimeout(() => d.set.call(this, was), 0); }});
  };
  /** Random changes, then everything that's different from a page drawn afresh. */
  window.fresh = async (seed, steps) => {
    let x = seed, n = 100; const rnd = () => (x = (x * 1103515245 + 12345) % 2147483648) / 2147483648, any = (a) => a[Math.floor(rnd() * a.length)], some = (p) => rnd() < p;
    const s = structuredClone(S), cut = (a) => a.length && a.splice(Math.floor(rnd() * a.length), 1), mix = (a) => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } };
    const text = () => any(["Short", "A longer line that may need two rows when the window isn't very wide, and then some more of it to be sure", "On · signed in until 30 Apr"]);
    clearInterval(window.sampleTimer); window.sampleApi = {};
    const d = s.shared, change = {
      device: () => s.devices.splice(Math.floor(rnd() * (s.devices.length + 1)), 0, {id: String(++n), name: "PC " + n, os: any(["windows", "mac", "linux", "android"]), state: any(["on", "free", "busy", "away", "ask", "wait"]), route: any(["wifi", "tailscale"]), status: text(), code: any([undefined, "1234"]), trusted: some(.5)}),
      gone: () => cut(s.devices), none: () => some(.15) && (s.devices = []), other: () => s.devices.length && (any(s.devices).state = any(["on", "free", "busy", "away", "ask"])), order: () => mix(s.devices),
      anywhere: () => Object.assign(s.anywhere, {enabled: some(.5), tone: any(["good", "bad", "muted"]), text: text(), sign_in: some(.4), sign_out: some(.5), busy: some(.3)}),
      share: () => Object.assign(s.kvm, {share: some(.7), problem: some(.3) ? text() : "", can_elevate: some(.3)}),
      screens: () => { const spots = [[1, 0], [2, 0], [0, 1], [-1, 0], [0, -1], [3, 0], [1, 1], [2, 2]]; mix(spots); s.kvm.computers = s.kvm.computers.slice(0, 7); if (some(.4)) s.kvm.computers.push({id: String(++n), name: "S" + n, os: "windows"}); if (some(.3)) cut(s.kvm.computers); s.kvm.computers.forEach((c, i) => Object.assign(c, {pos: some(.7) ? spots[i] : null, on: some(.6), text: any(["", "Connected", "Doesn't accept keyboard and mouse from other computers"])})); },
      send: () => s.files.batches.unshift({key: "k" + ++n, dir: any(["in", "out"]), name: "File " + n, peer: "Msi", state: any(["active", "done", "failed"]), frac: rnd(), status: text(), files: any(["", "3 of 9 files"]), path: any(["", "/p"])}), unsend: () => cut(s.files.batches), further: () => s.files.batches.forEach((b) => { b.frac = rnd(); b.status = Math.round(b.frac * 100) + "%"; if (some(.2)) b.state = any(["active", "done"]); }),
      got: () => s.files.received.unshift({path: "/" + ++n, name: `f${n}.${any(["pdf", "zip", "txt"])}`, size: "1 KB", at: 1, from: "Msi", folder: "."}), ungot: () => cut(s.files.received), targets: () => { s.files.targets = [{id: "1", name: "Msi"}, {id: "2", name: "Studio PC"}, {id: "all", name: "All"}].slice(0, Math.floor(rnd() * 4)); s.files.target = any(["1", "2", "all"]); },
      clean: () => Object.assign(s.cleanup, {enabled: some(.5), days: any([1, 7, 30]), text: text()}), copy: () => s.clipboard.history.unshift({id: ++n, dir: any(["in", "out"]), kind: "text", preview: text(), peer: "Msi", at: 1, save: some(.3)}), uncopy: () => cut(s.clipboard.history), clip: () => Object.assign(s.clipboard, {enabled: some(.6), problem: some(.2) ? text() : ""}),
      sound: () => { Object.assign(s.sound.recv, {playing: some(.5), text: text()}); Object.assign(s.sound, {latency: any(["auto", "low", "smooth"]), quality: any(["auto", "cd"])}); Object.assign(s.sound.send, {enabled: some(.5), target: any(["1", "2", "5"]), fix: some(.3) ? "privacy" : null}); },
      printers: () => Object.assign(d, {printers: [1, 2, 3].filter(() => some(.5)).map((i) => ({peer: String(i), peer_name: "P" + i, name: "Printer " + i, default: some(.5)})), print_pending: some(.3) ? "a.pdf" : null, print_status: some(.3) ? text() : "", share_printers: some(.6)}),
      pads: () => { d.pads = [1, 2].filter(() => some(.6)).map((i) => ({peer: "1", peer_name: "Msi", id: "x" + i, name: "Pad " + i, key: "1/x" + i, using: some(.5), status: "In use", error: some(.3) ? text() : "", driver: some(.3)})); d.here.pads = [1, 2, 3].filter(() => some(.5)).map((i) => ({id: "m" + i, key: "here/m" + i, name: "Mine " + i, used_by: any(["", "Msi"]), shared: some(.5)})); d.can_use_pads = some(.7); d.pads_why_not = "Because"; },
      view: () => { s.screens.view = some(.3) ? null : {id: any(["1", "2", "3"]), name: "Studio PC", app: any(["Desktop", "Hades"]), stage: any(["busy", "open", "failed", "closed"]), text: some(.7) ? text() : "", picture: "2560 × 1440, 60 Hz, 36 Mbit/s", limits: ["monitor", "chip", "network", "pauses"].filter(() => some(.3)), since: 1}; s.screens.mode = any(["auto", "sharp", "light"]); },
      lookers: () => { s.screens.computers = [1, 2, 3].filter(() => some(.6)).map((i) => ({id: String(i), name: "PC " + i, os: any(["windows", "mac", "linux"]), shares: some(.7), ready: some(.7), games: ["Celeste", "Hades", "Portal 2", "Öko™ & <Räuber>"].filter(() => some(.5)), chip: any(["nvenc", "software"]), card: some(.5) ? "NVIDIA GeForce RTX 5060 Ti" : "", monitor: some(.8) ? {w: 2560, h: 1440, hz: 165} : null})); s.screens.can_show = some(.9); },
      air: () => { s.screens.air = some(.3) ? null : {on: some(.4), pauses: some(.6), asking: some(.2), problem: some(.2) ? text() : ""}; },
      shown: () => Object.assign(s.screens.share, {available: some(.9), on: some(.7), trying: some(.2), problem: some(.2) ? text() : "", chip: some(.6) ? {name: "Intel", card: "", none: some(.3)} : null, viewer: some(.4) ? {id: "1", name: "Msi", since: 1, picture: some(.7) ? "1920 × 1080, 60 Hz, 20 Mbit/s" : ""} : null, setup: some(.5) ? {firewall: some(.6), screen: some(.6), pads: some(.6), sound: some(.6), dark: some(.5)} : null, setting_up: some(.2), extra: any([null, "alone", "beside"]), may: {record: some(.7), control: some(.7)}}),
      test: () => { const all = [...d.pads, ...d.here.pads]; d.test = all.length && some(.75) ? {key: any(all).key, live: some(.7), error: some(.15) ? text() : "", rumble: some(.7), battery: any([null, 5, 70])} : null; },
      update: () => Object.assign(s.update, {available: some(.5), can_install: some(.7), state: any(["idle", "checking", "downloading", "installing", "failed"]), progress: rnd(), error: text(), auto: some(.5)}),
      settings: () => { Object.assign(s.startup, {login: some(.5), tray: some(.5), tray_note: some(.3) ? text() : ""}); Object.assign(s.notch, {available: some(.7), enabled: some(.5)}); s.debug_log = some(.5); s.sendto.available = some(.3); },
    };
    for (let i = 0; i < steps; i++) {
      for (let k = 1 + Math.floor(rnd() * 3); k--;) change[any(Object.keys(change))]();
      winlink.render(structuredClone(s));
      if (d.test?.live && some(.5)) winlink.pad(d.test.key, {b: Math.floor(rnd() * 65535), a: [1, 2, 3, 4].map(() => Math.floor(rnd() * 65535 - 32768)), t: [Math.floor(rnd() * 255), 0]});
      if (some(.14)) winlink.go(any(["devices", "files", "clipboard", "sound", "screens", "controllers", "activity", "settings"]));
      if (some(.1)) document.getElementById("main").scrollTop = rnd() * 900;
      await wait(rnd() * (seed % 2 ? 60 : 200));
    }
    await wait(2300);
    paintNav();
    const own = ["hop", "now", "ping", "done", "t-all"], wrong = [];        // (classes the page gives things by itself)
    const say = (n, top) => n.nodeType === 3 ? n.data.replace(/\s+/g, " ") : (top ? "" : `<${n.localName}${[...n.attributes].filter((a) => !["style", "class"].includes(a.name)).map((a) => ` ${a.name}=${a.value}`).sort().join("")} .${n.id === "t-again" ? "" : [...n.classList].filter((c) => !own.includes(c)).sort().join(".")} {${[...n.style].filter((p) => !/^--m[xyw]$/.test(p) || n.id === "arrange").sort().map((p) => p + ":" + n.style.getPropertyValue(p).trim()).join(";")}}>`)
      + (n.hasAttribute("data-js") ? "" : [...n.childNodes].filter((k) => k.nodeType === 1 || k.data?.trim()).map((k) => say(k)).join(""));
    for (const id in last) {
      const want = document.createElement("div"); want.innerHTML = last[id];
      const a = say(document.getElementById(id), true), b = say(want, true); let i = 0;
      if (a !== b) { while (a[i] === b[i]) i++; wrong.push(`#${id} has "${a.slice(Math.max(0, i - 60), i + 80)}" instead of "${b.slice(Math.max(0, i - 15), i + 80)}"`); }
    }
    for (const c of document.querySelectorAll("input[type=checkbox]")) if (c._was && c.checked !== ("checked" in c._was)) wrong.push("a switch shows the wrong state: " + c.dataset.act);
    for (const q of [".ghost", ".slot", ".cursor", ".going"]) if (document.querySelector(q)) wrong.push("left over: " + q);
    if ([...document.querySelectorAll("#main *")].some((e) => e._gone)) wrong.push("something that went is still there");
    if (moves.size) wrong.push(moves.size + " still moving");
    return wrong;
  };
}

// ---------------------------------------------------------------- the parts
const PARTS = {
  fresh: (open) => [1, 2, 3, 4].map((seed) => async (say) => {
    const p = await open(seed % 3 ? 940 : 760), wrong = await p.evaluate((seed) => fresh(seed, 80), seed + 40);
    say(`80 random changes end up as drawn afresh (${seed})`, !wrong.length, wrong.slice(0, 2));
  }),

  jumps: (open) => [
    ["a device asks to connect", "devices", "S.devices.push({id: '90', name: 'New', os: 'mac', state: 'ask', code: '1234'}); push(0)"],
    ["a card starts another row", "devices", "S.devices.push({id: '91', name: 'A', os: 'mac', state: 'on', route: 'wifi'}, {id: '92', name: 'B', os: 'linux', state: 'on', route: 'wifi'}); push(0)"],
    ["sharing the keyboard and mouse off", "devices", "document.querySelector('input[data-act=kvm_share]').click()"],
    ["a screen is placed", "devices", "sampleApi.kvm_grid(JSON.stringify({1: [1, 0], 2: [2, 0], 6: [0, 1], 7: [0, -1]}))"],
    ["a file starts sending", "files", "sampleApi.choose_files()"],
    ["something is copied", "clipboard", "sampleApi.clip_copy('2')"],
    ["another computer's screen is opened", "screens", "sampleApi.screen_open('2', 'Hades')"],
    ["somebody looks at this screen", "screens", "S.screens.share.viewer = {id: '1', name: 'Msi', since: Date.now() / 1000, picture: '1920 × 1080, 60 Hz, 20 Mbit/s'}; push(0)"],
    ["the controller is unplugged", "controllers", "S.shared.test = null; S.shared.here.pads = []; S.shared.pads = []; push(0)"],
  ].map(([name, page, change]) => async (say) => {
    const p = await open(); await p.evaluate((page) => winlink.go(page), page); await p.waitForTimeout(900);
    const [px, who] = await p.evaluate((change) => jumps(new Function(change)), change);
    say(`${name}: at most 60 px a frame`, px <= 60, `${px} px (${who})`);
  }).concat([["dragging the window's edge, three cards a row to two", 980, 880, 10], ["maximising it", 800, 1400, 600, 90]].map(([name, from, to, step, most = 70]) => async (say) => {
    const p = await open(from); await p.evaluate(() => winlink.go("devices")); await p.waitForTimeout(900);
    const r = p.evaluate(() => jumps(() => {}, 1600)); await p.waitForTimeout(100);
    for (let w = from; w !== to;) { w += Math.sign(to - w) * step; await p.setViewportSize({width: w, height: 660}); await p.waitForTimeout(16); }
    const [px, who] = await r; say(`${name}: at most ${most} px a frame`, px <= most, `${px} px (${who})`);
  })),

  still: (open) => [
    ["a device asks, above", "S.devices.push({id: '90', name: 'Above', os: 'mac', state: 'ask', code: '1111'}); push(0)"], ["requests are answered, above", "S.devices = S.devices.filter((d) => d.state !== 'ask'); push(0)"],
    ["three more cards, above", "for (const i of [1, 2, 3]) S.devices.push({id: 'n' + i, name: 'N' + i, os: 'mac', state: 'on', route: 'wifi'}); push(0)"], ["three cards go, above", "S.devices.splice(1, 3); push(0)"], ["the update notice goes, above", "S.update.available = false; push(0)"],
    ["sharing turned off: its switch stays under the pointer", "document.querySelector('input[data-act=kvm_share]').click()", "input[data-act=kvm_share]"],
    ["three more cards, above, and scroll steps get lost", "loseSteps(); for (const i of [1, 2, 3]) S.devices.push({id: 'n' + i, name: 'N' + i, os: 'mac', state: 'on', route: 'wifi'}); push(0)"],
    ["the first one connects, and the icon above stops pulsing", "Object.assign(S.devices[0], {state: 'on', route: 'wifi'}); push(0)", "#arrange", "for (const d of S.devices) d.state = 'away'; push(0)"],
  ].map(([name, change, sel = "#arrange", first]) => async (say) => {
    const p = await open(); if (first) { await p.evaluate((first) => new Function(first)(), first); await p.waitForTimeout(700); } await toArrangement(p); if (first) await p.waitForTimeout(500 + Math.random() * 900);
    const [far, path] = await p.evaluate(([sel, change]) => strays(sel, new Function(change)), [sel, change]);
    const [, before, ms] = path.match(/^(.*)\| at rest after (\d+) ms/) || []; if (ms > 450) console.log(`     (${name}: still moving when it began, at rest after ${ms} ms: ${before.slice(0, 900)})`);
    say(name, far <= 1.5, `it moved ${far.toFixed(1)} px. Each frame: ms/moved/scrolled/page's height/moves  ${path}`.slice(0, 1800));          // (the last step, of one pixel, can still get lost once all is at rest; and heights are rounded)
  }),

  screens: (open) => [async (say) => {          // each screen looks as it is, with the texts computers really send
    const p = await open(); await toArrangement(p);
    await p.evaluate(() => { S.kvm.computers = [
      {id: "1", name: "Near", os: "windows", pos: [0, 1], on: true, text: "Connected · 18 ms · Wi-Fi"}, {id: "2", name: "Far", os: "linux", pos: [1, 0], on: true, text: "Connected · 62 ms · Tailscale, relayed (fra)"},
      {id: "3", name: "Shut", os: "windows", pos: [-1, 0], on: false, text: "Shut doesn't accept keyboard and mouse from other computers"}, {id: "4", name: "Soon", os: "windows", pos: [1, 1], on: false, text: "Starting…"}]; push(0); });
    await p.waitForTimeout(1200); await atRest(p);
    const look = await p.evaluate(() => Object.fromEntries([...document.querySelectorAll("#arrange .tile:not(.me)")].map((t) => { const c = (q) => getComputedStyle(t.querySelector(q)).color; return [t.querySelector(".nm").textContent, [t.querySelector(".st").textContent, c(".st"), c("svg"), getComputedStyle(t).boxShadow]]; })));
    const {Near, Far, Shut, Soon} = look, info = JSON.stringify(look);
    say("a connected screen is green, also once its delay is known", Near[0] === "Connected" && Far[0] === "Connected" && Near[1] === Near[2] && Near.join() === Far.join() && Near[1] !== Soon[1] && Near[3] === Soon[3], info);
    say("one that can't be used stands out, and says why below", Shut[0] === "Not available" && Shut[3] !== Near[3] && ![Near[1], Soon[1]].includes(Shut[1]) && await p.evaluate(() => document.querySelector(".kvm-notes").textContent.includes("Shut doesn't accept")), info);
    const over = await p.evaluate(() => [...document.querySelectorAll("#arrange .link")].map((l) => { const r = l.getBoundingClientRect(), v = r.height > r.width, at = (k) => document.elementFromPoint(v ? r.left + r.width / 2 : r.left + r.width * k, v ? r.top + r.height * k : r.top + r.height / 2); return [at(.06), at(.5), at(.94)].map((e) => e === l ? "line" : e?.closest(".tile") ? "screen" : "nothing").join(); }));
    say("a line between two screens covers neither", over.length === 5 && over.every((x) => x === "screen,line,screen"), over.join(" | "));
  }],

  drags: (open) => [
    ["a waiting screen goes to the free spot it's dropped on", async (d) => { await d.drag("7", [0, -1]); return await d.at("Den PC") === "0,-1" && await d.sent() === 1; }],
    ["a click places it at the nearest free spot", async (d) => { await d.p.mouse.click(...await d.mid("7")); await d.rest(); return ["-1,0", "0,-1"].includes(await d.at("Den PC")); }],
    ["a click on a placed one changes nothing", async (d) => { await d.p.mouse.click(...await d.mid("2")); await d.rest(); return await d.at("Studio PC") === "2,0" && await d.sent() === 0; }],
    ["a placed one moves", async (d) => { await d.drag("2", [1, -1]); return await d.at("Studio PC") === "1,-1"; }],
    ["dropped outside, it's taken out", async (d) => { const f = await d.mid("2"); await d.carry(f, [f[0], 640]); await d.rest(); return await d.at("Studio PC") === ""; }],
    ["dropped on another screen, it goes back", async (d) => { await d.carry(await d.mid("2"), await d.mid("me")); await d.rest(); return await d.at("Studio PC") === "2,0" && await d.sent() === 0; }],
    ["news while dragging waits until it's dropped", async (d) => { await d.carry(await d.mid("7"), await d.spot([0, -1]), false); await d.p.evaluate(() => { S.devices.push({id: "55", name: "Late", os: "mac", state: "on", route: "wifi"}); push(0); }); await d.p.waitForTimeout(600); const held = await d.p.evaluate(() => !!document.querySelector(".ghost")); await d.p.mouse.move(...await d.spot([0, -1])); await d.p.mouse.up(); await d.rest(); return held && await d.at("Den PC") === "0,-1"; }],
    ["sharing is turned off while it flies", async (d) => { await d.carry(await d.mid("7"), await d.spot([0, -1])); await d.p.waitForTimeout(60); await d.p.evaluate(() => { S.kvm.share = false; push(0); }); await d.rest(); return await d.p.evaluate(() => !document.querySelector("#kvm .tile")); }],
    ["the page changes while dragging", async (d) => { await d.carry(await d.mid("7"), await d.spot([0, -1]), false); await d.p.evaluate(() => winlink.go("files")); await d.p.mouse.up(); await d.rest(); await d.p.evaluate(() => winlink.go("devices")); await d.rest(); return true; }],
    ["five moves in a row", async (d) => { for (const to of [[0, -1], [1, -1], [-1, 0], [1, 1], [3, 0]]) { await d.carry(await d.mid("7"), await d.spot(to)); await d.p.waitForTimeout(90); } await d.rest(); return await d.at("Den PC") === "3,0"; }],
  ].map(([name, go]) => async (say) => {
    const p = await open(); await toArrangement(p);
    await p.evaluate(() => { window.sent = 0; const real = sampleApi.kvm_grid; sampleApi.kvm_grid = (j) => { sent++; real(j); }; });
    const d = {p, rest: async () => { await p.waitForTimeout(900); await atRest(p); }, sent: () => p.evaluate(() => sent), at: (name) => p.evaluate((name) => String(state.kvm.computers.find((c) => c.name === name).pos || ""), name),
      mid: (id) => p.evaluate((id) => { const r = screenOf(id).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }, id),
      spot: ([x, y]) => p.evaluate(([x, y]) => { const r = document.getElementById("arrange").getBoundingClientRect(); return [r.left + r.width / 2 + (x - kvmFit.mx) * CELL_W * kvmK, r.top + 8 + (y - kvmFit.my + .5) * CELL_H * kvmK]; }, [x, y]),
      carry: async (a, b, drop = true) => { await p.mouse.move(...a); await p.mouse.down(); for (let i = 1; i <= 8; i++) { await p.mouse.move(a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8); await p.waitForTimeout(12); } if (drop) await p.mouse.up(); },
      drag: async (id, to) => { await d.carry(await d.mid(id), await d.spot(to)); await d.rest(); }};
    const ok = await go(d), left = await p.evaluate(() => [".ghost", ".slot", ".lifted", ".away", "#kvm .now"].filter((q) => document.querySelector(q)));
    say(name, ok && !left.length, {ok, left});
  }),

  corner: (open) => [
    ["a device that wants to pair stays until it's answered", async (c) => { await c.do(() => popAsk()); const a = await c.text(); await c.pass(60000); return /New device.*Studio Laptop.*4821.*Allow.*Decline/i.test(a) && await c.text() === a && await c.fits(); }],
    ["Allow: it's pairing, then it's paired, then the panel goes", async (c) => { await c.do(() => popAsk()); await c.press("allow"); const a = await c.text(); await c.pass(1200); const b = await c.text(); await c.pass(3200); return /Pairing/i.test(a) && !/Decline/i.test(a) && /Paired.*connected to this PC/i.test(b) && await c.gone() && await c.acted() === "allow 7" || [a, b, await c.acted()]; }],
    ["allowed, but it never connects: it says so", async (c) => { await c.do(() => { popAsk(); sampleApi.pop_act = () => { C.asks = []; popTell(); }; }); await c.press("allow"); await c.pass(12500); return /didn't connect/i.test(await c.text()) && !/Pairing/i.test(await c.text()); }],
    ["Decline: it's gone", async (c) => { await c.do(() => popAsk()); await c.press("decline"); await c.pass(600); return await c.gone() && await c.acted() === "decline 7"; }],
    ["a click in the first half second doesn't count", async (c) => { await c.p.evaluate(() => popAsk()); await c.p.clock.runFor(200); await c.click("allow"); await c.p.clock.runFor(200); return await c.acted() === "" && /Allow/i.test(await c.text()); }],
    ["a file shows when it starts, and again when it's there", async (c) => { await c.do(() => popFile({}, 30)); const a = await c.text(); await c.pass(7500); const away = await c.gone(); await c.pass(23500); const b = await c.text(); await c.press("show"); await c.pass(600); return /Receiving from Studio PC.*Board files.zip.*%/i.test(a) && away && /From Studio PC.*in Downloads.*Show/i.test(b) && await c.gone() && /^show k/i.test(await c.acted()); }],
    ["a quick one stays from start to end", async (c) => { await c.do(() => popFile({out: true}, 7)); let gone = 0; for (let i = 0; i < 24; i++) { await c.pass(450); gone += await c.gone(); } const b = await c.text(); await c.pass(4000); return !gone && /Sent to Studio PC/i.test(b) && await c.gone(); }],
    ["nothing goes while the pointer is on it", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.over(true); await c.pass(40000); const a = await c.gone(); await c.over(false); await c.pass(1600); return !a && await c.gone(); }],
    ["a file can be stopped", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.press("cancel"); await c.pass(300); return /Cancelled.*You stopped it/i.test(await c.text()) && /^cancel k/i.test(await c.acted()); }],
    ["a click on it opens WinLink at the right page", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.p.evaluate(() => document.querySelector(".pop-move .big").click()); await c.pass(600); return await c.p.evaluate(() => window.opened) === "files" && await c.gone(); }],
    ["put away, a request doesn't come back, a new one does", async (c) => { await c.do(() => popAsk()); await c.press("away"); await c.pass(600); const a = await c.gone(); await c.do(() => popTell()); const b = await c.gone(); await c.do(() => popAsk({id: "8", name: "Den PC"})); return a && b && /Den PC/i.test(await c.text()) && !/Studio/i.test(await c.text()); }],
    ["during a game nothing shows; afterwards a device that still waits does", async (c) => { await c.do(() => { C.asks.push({id: "7", name: "Studio Laptop", os: "windows", code: "4821"}); popTell(true); }); const a = await c.gone(); await c.pass(20000); const b = await c.gone(); await c.do(() => popTell()); return a && b && /Studio Laptop/i.test(await c.text()); }],
    ["after a click on Show the next one, under the same resting mouse, goes by itself", async (c) => { await c.do(() => popFile({state: "active", frac: .97}, .5)); await c.pass(1500); await c.over(true, 250, 60); await c.tap("show"); await c.pass(700); const a = await c.gone(); await c.do(() => corner.tell("Something else.", 3)); const b = await c.gone(); await c.pass(3500); return a && !b && await c.gone() || [a, b, await c.text(), await c.state()]; }],
    ["one that comes up under a resting mouse goes by itself, and stays once the mouse moves on it", async (c) => { await c.p.mouse.move(200, 590); await c.do(() => corner.tell("One.", 3)); await c.pass(3500); const a = await c.gone(); await c.do(() => corner.tell("Two.", 3)); for (const x of [204, 209, 215]) await c.p.mouse.move(x, 592); await c.pass(9000); const b = await c.gone(); await c.over(false); await c.pass(1600); return a && !b && await c.gone() || [a, b, await c.text(), await c.state()]; }],
    ["a mouse that left without the page noticing doesn't hold it", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.over(true); await c.pass(9000); const a = await c.gone(); await c.do(() => popTell(false, false)); await c.pass(1600); return !a && await c.gone() || [a, await c.text(), await c.state()]; }],
    ["three files, and how many more", async (c) => { await c.do(() => { for (let i = 0; i < 5; i++) popFile({name: `Part ${i}.zip`, frac: .1}, 0); }); return await c.p.evaluate(() => document.querySelectorAll(".pcard.in").length) === 3 && /and 2 more/i.test(await c.text()) && await c.fits(); }],
    ["a message shows for as long as it's given", async (c) => { await c.do(() => corner.tell("Sent 3 items to Pixel 9.", 5)); const a = await c.text(); await c.pass(3500); const b = await c.gone(); await c.pass(2500); return /Sent 3 items/i.test(a) && !b && await c.gone(); }],
    ["minimised, it's a small bar that says how far the file is, for as long as it takes", async (c) => { await c.do(() => popFile({frac: .2}, 60)); const a = await c.p.evaluate(() => [popped, poppedWide]); await c.press("mini"); const b = await c.text(), fits = await c.fits(); await c.pass(20000); const d = await c.text(); await c.pass(30000); const e = await c.text(); await c.pass(7000); return a.join() === "114,384" && /^Board files.zip \d+%$/i.test(b) && fits && +d.match(/(\d+)%/)[1] > +b.match(/(\d+)%/)[1] && /^Board files.zip$/i.test(e) && await c.gone() || [a, b, fits, d, e, await c.text()]; }],
    ["a click opens it again", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.press("mini"); await c.pass(9000); const a = await c.p.evaluate(() => corner.high); await c.p.evaluate(() => document.querySelector(".pop-head .say").click()); await c.pass(300); return a === 38 && /Receiving from Studio PC/i.test(await c.text()) && await c.fits() && await c.acted() === ""; }],
    ["a request can be minimised and waits there", async (c) => { await c.do(() => popAsk()); await c.press("mini"); await c.pass(90000); const a = await c.text(); await c.p.evaluate(() => document.querySelector(".pop-head .say").click()); await c.pass(700); await c.press("allow"); return /^Pair Studio Laptop\?$/i.test(a) && await c.acted() === "allow 7"; }],
    ["a new device opens it, a new file doesn't", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.press("mini"); await c.do(() => popFile({name: "B.zip", frac: .4}, 0)); const a = await c.text(), h = await c.p.evaluate(() => corner.high); await c.do(() => popAsk()); return /^2 transfers 30%$/i.test(a) && h === 38 && /New device.*Allow/i.test(await c.text()) && await c.fits() || [a, h]; }],
    ["closed from the bar, it's gone, and the next one is open again", async (c) => { await c.do(() => popFile({frac: .2}, 0)); await c.press("mini"); await c.pass(600); await c.press("away"); await c.pass(600); const a = await c.gone(); await c.do(() => popFile({name: "B.zip"}, 0)); return a && /Receiving from.*B.zip/i.test(await c.text()) && !/Board/.test(await c.text()) && await c.fits(); }],
    ["what's there stays where it is when a card comes and goes on top", async (c) => { await c.do(() => popFile({frac: .2}, 0)); const at = () => c.p.evaluate(() => { const r = document.querySelector(".pop-move").getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round).join(); }); const a = await at(), all = new Set(); await c.p.evaluate(() => popAsk()); for (let i = 0; i < 20; i++) { await c.p.waitForTimeout(25); all.add(await at()); } await c.pass(900); const up = await c.fits(); await c.press("decline"); for (let i = 0; i < 20; i++) { await c.p.waitForTimeout(25); all.add(await at()); } await c.pass(900); return all.size === 1 && all.has(a) && up && await c.fits() || [a, [...all]]; }],
  ].map(([name, go]) => async (say) => {
    const p = await open(384, {}, "#corner=off");
    // (time is the test's to pass: only what the styles animate takes its own)
    const c = {p, pass: async (ms) => { await p.clock.runFor(ms); await p.waitForTimeout(40); }, do: async (what) => { await p.evaluate(what); await p.clock.runFor(900); await p.waitForTimeout(520); },
      text: () => p.evaluate(() => corner.high ? (corner.wide < 384 ? document.querySelector(".pop-head") : document.getElementById("corner")).innerText.trim().replace(/\s+/g, " ").replace(/(\d) (?=\d)/g, "$1") : ""), gone: () => p.evaluate(() => !corner.high && !document.querySelector("#corner.up")),
      click: (what) => p.evaluate((what) => document.querySelector(`[data-pop=${what}]`).click(), what), press: async (what) => { await c.click(what); await p.clock.runFor(150); await p.waitForTimeout(30); },
      over: async (on, x = 120, y = 12) => { const b = await p.evaluate(() => { const r = document.getElementById("corner").getBoundingClientRect(); return [r.left, r.top]; }); if (!on) return p.mouse.move(3, 3); await p.mouse.move(b[0] + x, b[1] + y); await p.mouse.move(b[0] + x + 9, b[1] + y + 4); },
      tap: async (what) => { const b = await p.evaluate((what) => { const r = document.querySelector(`[data-pop=${what}]`).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }, what); await p.mouse.move(...b); await p.mouse.down(); await p.mouse.up(); await p.clock.runFor(150); await p.waitForTimeout(30); }, state: () => p.evaluate(() => JSON.stringify(corner.state)), acted: () => p.evaluate(() => (window.acted || []).map((a) => a.join(" ")).join()),
      // the window shows exactly the panel: what it was told is how high it is
      fits: async () => { await p.waitForTimeout(480); return p.evaluate(() => { const r = document.getElementById("corner").getBoundingClientRect(); return Math.abs(r.height - popped) <= 1 && Math.abs(r.bottom - innerHeight) <= 1 && Math.abs(r.width - poppedWide) <= 1 && Math.abs(r.right - innerWidth) <= 1; }); }};
    const ok = await go(c); say(name, ok === true, ok === true ? "" : {ok, text: await c.text()});
  }),

  contrast: (open) => ["dark", "light"].map((colorScheme) => async (say) => {
    const p = await open(940, {forcedColors: "active", colorScheme, reducedMotion: "reduce"});
    await p.evaluate(() => { S.startup.tray = false; clearInterval(window.sampleTimer); push(0); });
    const go = async (page) => { await p.evaluate((page) => winlink.go(page), page); await p.waitForTimeout(350); };
    const all = async (sel) => { const a = []; for (const e of await p.$$(sel)) if (await e.isVisible()) { await e.evaluate((e) => e.scrollIntoView({block: "center"})); a.push(await pixels(p, e)); } return a; };          // (not under the strip at the top)
    const filled = (a) => a.at(5, 5), edged = (a) => [0, 1, 2].some((i) => a.at(i, a.h >> 1) !== a.at(5, a.h >> 1) || a.at(a.w >> 1, i) !== a.at(a.w >> 1, 5));
    const chosen = async (sel) => { const on = await all(sel + ".on"), off = await all(sel + ":not(.on)"); return on.length > 0 && off.length > 0 && on.every((a) => off.every((b) => filled(a) !== filled(b))); };

    await go("settings");
    const [on] = await all(".page.on .switch:has(:checked)"), [off] = await all(".page.on .switch:has(input:not(:checked))");
    say(`a switch shows whether it's on (${colorScheme})`, edged(off) && filled(on) !== filled(off) && [on, off].every((w) => w.at(12, 12) !== w.at(30, 12)));        // (and its knob stands out)
    say(`the page you're on is marked (${colorScheme})`, await chosen(".nav"));
    const head = async (y) => { await p.evaluate((y) => { document.getElementById("main").scrollTop = y; }, y); await p.waitForTimeout(150); return (await pixels(p, await p.$(".who"))).all.join(); };
    say(`nothing shows through the strip at the top (${colorScheme})`, await head(0) === await head(112));

    await go("sound"); const seg = await chosen(".page.on .seg button"), chip = await chosen(".page.on .chip"), [volume] = await all("#volume"), y = volume.h >> 1;
    say(`which one of several is chosen (${colorScheme})`, seg && chip, {seg, chip});
    await go("files"); const [bar] = await all(".page.on .bar");
    say(`how loud it is, and how far a file is (${colorScheme})`, new Set([volume.at(9, y), volume.at(volume.w - 9, y), volume.at(9, 1)]).size === 3 && bar.at(9, 2) !== bar.at(bar.w - 9, 2));

    await go("devices"); await p.evaluate(() => { [...document.querySelectorAll(".page.on details.pick")].at(-1).open = true; }); await p.waitForTimeout(350);
    const ticks = await all(".page.on .pick-item .tick"), want = await p.$$eval(".page.on .pick[open] .pick-item input", (l) => l.map((i) => i.checked));
    const inside = (t) => { const c = new Set(); for (let x = 3; x < t.w - 3; x++) for (let y = 3; y < t.h - 3; y++) c.add(t.at(x, y)); return c.size; };
    say(`what's ticked in a list, and what isn't (${colorScheme})`, want.includes(true) && want.includes(false) && ticks.length === want.length && ticks.every((t, i) => edged(t) && inside(t) > 1 === want[i]), [want, ticks.map(inside)]);
    const plain = []; for (const sel of [".btn", ".card", ".block", ".tile", ".go"]) for (const e of await all(".page.on " + sel)) if (!edged(e)) plain.push(sel);
    say(`where buttons, cards and screens end (${colorScheme})`, !plain.length, plain);
  }),
};
/** What an element looks like, whatever drew it: at(x, y) is the colour there. */
async function pixels(p, el) {
  const {w, h, all} = await p.evaluate(async (png) => {
    const i = await createImageBitmap(await (await fetch("data:image/png;base64," + png)).blob()), c = new OffscreenCanvas(i.width, i.height).getContext("2d"); c.drawImage(i, 0, 0);
    return {w: i.width, h: i.height, all: [...new Uint32Array(c.getImageData(0, 0, i.width, i.height).data.buffer)]};
  }, (await el.screenshot()).toString("base64"));
  return {w, h, all, at: (x, y) => all[y * w + x]};
}
async function toArrangement(p) {
  await p.evaluate(() => winlink.go("devices")); await p.waitForTimeout(150); await atRest(p);
  await p.evaluate(() => { const m = document.getElementById("main"); m.scrollTop += document.getElementById("kvm").getBoundingClientRect().top - 80; }); await p.waitForTimeout(150); await atRest(p);
}
/** Waits until nothing moves any more: a slow machine is still opening the page when a fast one has long finished. */
function atRest(p) {
  return p.evaluate(async () => {
    const look = () => [...document.querySelectorAll(".page.on > *, .arrange > *")].map((e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); }).join("|");
    let was = "", calm = 0; const end = performance.now() + 8000;
    while (calm < 12 && performance.now() < end) { await new Promise(requestAnimationFrame); const now = look(); calm = now === was && !moves.size ? calm + 1 : 0; was = now; }
  });
}

for (const engine of engines) {
  const browser = await pw[engine].launch({executablePath: BROWSER[engine]});
  for (const part in PARTS) {
    if (only && only !== part || part === "contrast" && engine === "webkit") continue;          // (those themes are Windows')
    const jobs = PARTS[part](null).length, atOnce = part === "jumps" ? 2 : 4;         // (measuring needs a machine that isn't busy)
    for (let i = 0; i < jobs; i += atOnce) await Promise.all([...Array(Math.min(atOnce, jobs - i)).keys()].map(async (k) => {
      const errors = []; let p;          // (the pop-ups' clock stands still: time passes when the test says so)
      const open = async (width = 940, as = {}, hash = "") => { p = await browser.newPage({viewport: {width, height: 660}, ...as}); if (hash) await p.clock.install({time: new Date("2027-01-01T12:00:00")}); p.on("pageerror", (e) => errors.push(e.message)); p.on("console", (m) => m.type() === "error" && errors.push(m.text())); await p.goto(url + hash); if (hash) { await p.clock.runFor(1000); await p.waitForFunction(() => window.popFile); await p.clock.pauseAt(new Date("2027-01-01T12:10:00")); return p; } await p.waitForTimeout(1600); await p.evaluate(inPage); return p; };
      await PARTS[part](open)[i + k]((name, ok, info) => check(`${engine} ${part}: ${name}`, ok && !errors.length, errors.length ? errors[0] : info)).catch((e) => check(`${engine} ${part} ${i + k}`, false, e.message.slice(0, 300)));
      await p?.close();
    }));
  }
  await browser.close();
}
server.close();
console.log(`\n${good}/${good + bad} passed`);
process.exit(bad ? 1 : 0);
