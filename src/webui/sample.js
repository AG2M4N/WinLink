// What the page shows in a plain browser, where there's no WinLink behind it: sample data, and a stand-in for the Python
// side that answers clicks like the real one does. For working on the page, its tests and the README's pictures; the
// app itself never loads this. #page=sound opens a page standing still, for a screenshot.
const shot = location.hash.match(/page=(\w+)/)?.[1], now = Date.now() / 1000;
const S = {
  me: {name: "Sam’s MacBook Air", kind: "mac"},
  devices: [
    {id: "1", name: "Msi", os: "windows", state: "on", route: "tailscale", status: "Connected", trusted: true},
    {id: "2", name: "Studio PC", os: "windows", state: "on", route: "wifi", status: "Connected", trusted: true},
    {id: "5", name: "Pixel 9", os: "android", state: "on", route: "wifi", status: "Connected", trusted: true},
    {id: "4", name: "Office iMac", os: "mac", state: "away", status: "Offline", trusted: true},
    {id: "3", name: "Studio Laptop", os: "windows", state: "ask", code: "4821", trusted: false},
  ],
  anywhere: {enabled: true, tone: "good", text: "On · signed in until 30 Apr", sign_in: false, sign_out: true},
  clipboard: {enabled: true, history: [
    {id: 4, dir: "in", kind: "files", preview: "12V_LM_DRV + 2 more · 48.1 MB", peer: "Studio PC", at: now - 20, save: true},
    {id: 3, dir: "in", kind: "text", preview: "Meeting moved to 4:30, same room as last week. Bring the gerbers for the 12V driver board.", peer: "Msi", at: now - 40},
    {id: 2, dir: "out", kind: "image", preview: "Image · 1470 × 956", peer: "Msi", at: now - 600},
    {id: 1, dir: "out", kind: "text", preview: "https://login.tailscale.com/admin/machines", peer: "Msi, Studio PC", at: now - 5400}]},
  files: {targets: [{id: "1", name: "Msi"}, {id: "2", name: "Studio PC"}, {id: "all", name: "All devices"}], target: "1", downloads: "/Users/sam/Downloads",
    received: [
      {path: "/a", name: "12V G.zip", size: "29.9 KB", at: now - 300, from: "Msi", folder: "12V_LM_DRV"},
      {path: "/b", name: "Quarterly report final v3.pdf", size: "4.2 MB", at: now - 4000, from: "Studio PC", folder: "."},
      {path: "/c", name: "IMG_2041.HEIC", size: "3.1 MB", at: now - 90000, from: "Msi", folder: "."}],
    batches: [
      {key: "a", dir: "out", name: "12V_LM_DRV", peer: "Msi", state: "active", frac: .42, status: "42% · retrying: no response in time", files: "17 of 44 files", size: "2.1 MB"},
      {key: "b", dir: "in", name: "Quarterly report final v3.pdf", peer: "Studio PC", state: "done", frac: 1, status: "Saved · 4.2 MB", path: "/x", files: ""},
      {key: "c", dir: "in", name: "Holiday photos", peer: "Msi", state: "cancelled", frac: .3, status: "Cancelled on Msi · removed", files: "12 of 80 files"}]},
  cleanup: {enabled: true, days: 7, text: "On · 12 received files (48.3 MB) · next goes to the Trash in 3 days"},
  sound: {can_send: true, can_receive: true, quality: "auto", latency: "auto",
    send: {enabled: false, text: "Off. Turn it on to play this Mac's sound on another device.", tone: "muted",
      targets: [{id: "1", name: "Msi"}, {id: "2", name: "Studio PC"}, {id: "5", name: "Pixel 9"}], target: "5", fix: null},
    qualities: [["auto", "Auto"], ["lossless", "Lossless"], ["cd", "CD quality"], ["saver", "Data saver"]],
    latencies: [["auto", "Auto"], ["lowest", "Lowest"], ["low", "Low"], ["balanced", "Balanced"], ["smooth", "Smooth"]],
    recv: {playing: true, text: "Playing from Studio PC · 48 kHz 32-bit float · 45 ms behind", volume: .8, from: "Studio PC"}},
  notch: {available: true, enabled: true}, sendto: {available: false, enabled: true}, popups: {available: false, enabled: true}, debug_log: false,
  kvm: {available: true, share: true, allow: true, swap_keys: true, role: "server", following: null, problem: "", needs_accessibility: false,
    status: "Move the pointer off this screen's edge to reach the computers placed below.", download: "",
    me: {name: "Sam’s MacBook Air", os: "mac"},
    computers: [{id: "1", name: "Msi", os: "windows", pos: [1, 0], text: "Connected · 4 ms · Wi-Fi", on: true, reachable: true},
                {id: "2", name: "Studio PC", os: "windows", pos: [2, 0], text: "Connected · 18 ms · Wi-Fi", on: true, reachable: true},
                {id: "6", name: "Office iMac", os: "mac", pos: [0, 1], text: "Connected · 62 ms · Tailscale, relayed (fra)", on: true, reachable: true}]},
  shared: {test: {key: "here/x0", live: true, error: "", rumble: true, battery: 70}, printers: [{peer: "1", peer_name: "Msi", name: "HP LaserJet M110w", default: true}], print_pending: null, print_status: "",
           pads: [{peer: "2", peer_name: "Studio PC", id: "x0", name: "Xbox controller", key: "2/x0", using: true, status: "In use here, from Studio PC", error: "", driver: false}],
           can_use_pads: true, pads_why_not: "", share_printers: true, share_pads: true,
           here: {printers: [{name: "Brother HL-L2350DW", default: true, shared: true}, {name: "Canon PIXMA G3010", default: false, shared: true},
                   {name: "Microsoft Print to PDF", default: false, shared: false}],
                 pads: [{id: "x0", key: "here/x0", name: "Xbox One controller", used_by: "Msi", shared: true}, {id: "x1", key: "here/x1", name: "DualSense Wireless Controller", used_by: "", shared: false}],
                 can_read_pads: true}},
  screens: {can_show: true, leave: "Control-Option-Shift-Q", mode: "auto", keys: true, pads: true, air: {on: false, pauses: false, asking: false, problem: ""},
    share: {available: true, on: true, control: true, trying: false, problem: "", chip: {name: "Apple", card: "", none: false}, viewer: null},
    computers: [{id: "2", name: "Studio PC", os: "windows", shares: true, games: ["Celeste", "Hades", "Hollow Knight", "Portal 2", "Stardew Valley"], chip: "nvenc", card: "NVIDIA GeForce RTX 5060 Ti", monitor: {w: 2560, h: 1440, hz: 165}},
                {id: "1", name: "Msi", os: "windows", shares: false}],
    view: null},
  update: {current: "2026.11.16", latest: "2026.12.1", available: true, can_install: true, state: "idle", progress: 0,
           error: "", checked_at: now, auto: false, url: ""},
  about: {version: "2026.11.16", id: "3f9c2e1d7b8a4c605e1f2a9d8c7b6e54", port: 50555, paired: ["Msi", "Pixel 9", "Studio PC"]},
  startup: {login: true, login_error: "", tray: true, tray_ok: true, tray_kind: "menubar", tray_note: ""},
};
if (!shot) {                                     // somebody to answer, a screen to place
  S.kvm.computers.push({id: "7", name: "Den PC", os: "linux", pos: null, text: "", on: false});
} else {                                         // no fades, no moving meter
  still = true;
  document.head.appendChild(Object.assign(document.createElement("style"), {textContent: "*, *::before, *::after { transition: none !important; animation: none !important; }"}));
}

let pushing = 0;
const push = (ms = 60) => { clearTimeout(pushing); pushing = setTimeout(() => winlink.render(structuredClone(S)), ms); };
const later = (ms, what) => setTimeout(() => { what(); push(0); }, ms);
const set = (on, key) => (v) => { on()[key] = v; push(); };
const device = (id) => S.devices.find((d) => d.id === id), pads = () => [...S.shared.pads, ...S.shared.here.pads];
const drop1 = (list, test) => { const i = list.findIndex(test); if (i >= 0) list.splice(i, 1); push(); };
function connected(d) { Object.assign(d, {state: "on", route: "wifi", status: "Connected", trusted: true, code: undefined});
  if (d.os !== "ios" && !S.kvm.computers.some((c) => c.id === d.id)) S.kvm.computers.push({id: d.id, name: d.name, os: d.os, pos: null, text: "", on: false}); }
function send(name) {
  const b = {key: "s" + Math.random(), dir: "out", name, peer: S.files.targets.find((t) => t.id === S.files.target)?.name || "Msi", state: "active", frac: 0, status: "0%", files: "", size: "48.1 MB"};
  S.files.batches.unshift(b); push();
  const go = setInterval(() => {
    if (b.state !== "active") return clearInterval(go);
    b.frac = Math.min(1, b.frac + .07); b.status = `${Math.round(b.frac * 100)}% · 12 MB/s`;
    if (b.frac === 1) Object.assign(b, {state: "done", status: "Sent · 48.1 MB", path: "/x"});
    push(0);
  }, 320);
}
window.sampleApi = {
  answer: (id, yes) => { const d = device(id); if (yes) { connected(d); push(); } else drop1(S.devices, (x) => x === d); },
  connect: (id) => { Object.assign(device(id), {state: "busy", status: "Connecting…"}); push(); later(1300, () => connected(device(id))); },
  disconnect: (id) => { Object.assign(device(id), {state: "free", status: "Disconnected"}); push(); },
  forget: (id) => drop1(S.devices, (d) => d.id === id),
  set_anywhere: (on) => { Object.assign(S.anywhere, {enabled: on, tone: on ? "good" : "muted", text: on ? "On · signed in until 30 Apr" : "Reach your computers on any network, using Tailscale.", sign_out: on}); push(); },
  kvm_share: (on) => { Object.assign(S.kvm, {share: on, role: on ? "server" : null}); push(); },
  kvm_allow: set(() => S.kvm, "allow"), kvm_swap_keys: set(() => S.kvm, "swap_keys"),
  kvm_grid: (json) => {
    const grid = JSON.parse(json);
    for (const c of S.kvm.computers) {
      const isNew = grid[c.id] && !c.pos;
      c.pos = grid[c.id] || null;
      if (!c.pos) Object.assign(c, {on: false, text: ""});
      if (isNew) { c.text = "Waiting…"; later(1900, () => { if (c.pos) Object.assign(c, {on: true, text: "Connected"}); }); }
    }
    push();
  },
  set_clipboard: set(() => S.clipboard, "enabled"), clip_clear: () => { S.clipboard.history = []; push(); },
  clip_delete: (id) => drop1(S.clipboard.history, (h) => String(h.id) === id),
  clip_copy: (id) => { const h = S.clipboard.history.find((x) => String(x.id) === id); S.clipboard.history.unshift({...h, id: Math.round(Math.random() * 1e9), dir: "out", at: Date.now() / 1000}); S.clipboard.history.splice(8); push(); toast("Copied."); },
  choose_files: () => send("Holiday video.mov"), choose_folder: () => send("Board files"), set_file_target: set(() => S.files, "target"),
  cancel: (key) => { Object.assign(S.files.batches.find((b) => b.key === key), {state: "cancelled", status: "Cancelled"}); push(); },
  dismiss: (key) => drop1(S.files.batches, (b) => b.key === key), file_delete: (path) => drop1(S.files.received, (f) => f.path === path),
  set_cleanup: (on) => { S.cleanup.enabled = on; S.cleanup.text = on ? "On · 12 received files (48.3 MB) · next goes to the Trash in 3 days" : "Received files stay until you delete them."; push(); },
  set_cleanup_days: set(() => S.cleanup, "days"),
  set_audio: (on) => { Object.assign(S.sound.send, {enabled: on, tone: on ? "good" : "muted", text: on ? "Playing on Pixel 9 · lossless" : "Off. Turn it on to play this Mac's sound on another device."}); push(); },
  set_audio_target: (id) => { S.sound.send.target = id; push(); }, set_quality: set(() => S.sound, "quality"), set_latency: set(() => S.sound, "latency"),
  stop_playing: () => { Object.assign(S.sound.recv, {playing: false, text: "Share the sound of another device to hear it here."}); push(); later(6000, () => Object.assign(S.sound.recv, {playing: true, text: "Playing from Studio PC · 48 kHz 32-bit float · 45 ms behind"})); },
  set_share_printers: set(() => S.shared, "share_printers"), set_share_pads: set(() => S.shared, "share_pads"),
  set_share_printer: (name, on) => { S.shared.here.printers.find((p) => p.name === name).shared = on; push(); },
  set_share_pad: (name, on) => { S.shared.here.pads.find((p) => p.name === name).shared = on; push(); },
  pad_test: (key) => { S.shared.test = {key, live: false, error: "", rumble: true, battery: key === "here/x1" ? 5 : 70}; push(); later(600, () => { if (S.shared.test?.key === key) S.shared.test.live = true; }); },
  pad_test_stop: () => { S.shared.test = null; push(); }, pad_shake: () => new Promise((done) => setTimeout(done, 600)),
  screen_open: (id, app) => {
    const c = S.screens.computers.find((x) => x.id === id), v = S.screens.view = {id, name: c.name, app, stage: "busy", text: "Testing the connection…", picture: "", limits: [], since: 0}, at = (ms, more) => later(ms, () => { if (S.screens.view === v && v.stage === "busy") Object.assign(v, more); });
    push(); at(1500, {text: `Starting on ${c.name}…`}); at(2700, {text: "Opening…"}); at(3700, {stage: "open", text: "", picture: "2560 × 1440, 60 Hz, 36 Mbit/s", limits: ["pauses"], hands: {keys: S.screens.keys, pads: S.screens.pads}, may: {keys: S.screens.keys, pads: S.screens.pads}, since: Date.now() / 1000});
  },
  screen_close: () => { S.screens.view = null; push(); }, screen_dismiss: () => { S.screens.view = null; push(); }, screen_mode: set(() => S.screens, "mode"),
  screen_use: (what, here) => { S.screens[what] = here === "here"; push(); }, screen_control: (on) => { S.screens.share.control = on; push(); },
  screen_setup: () => { if (S.screens.air?.pauses) { S.screens.air.asking = true; push(); later(2500, () => Object.assign(S.screens.air, {asking: false, on: true})); return; } S.screens.share.setting_up = true; push(); later(2500, () => Object.assign(S.screens.share, {setting_up: false, setup: {firewall: true, screen: true, pads: true, sound: true, speaker: null, dark: true}})); },
  screen_setup_undo: () => { if (S.screens.air?.on) { S.screens.air.on = false; push(); return; } S.screens.share.setup = {firewall: false, screen: false, pads: true, sound: false, speaker: "own", dark: true}; push(); },
  share_screen: (on) => { Object.assign(S.screens.share, {on, trying: on}); push(); later(900, () => { S.screens.share.trying = false; }); }, screen_stop_viewer: () => { S.screens.share.viewer = null; push(); },
  pad_use: (peer, id) => { const p = S.shared.pads.find((x) => x.peer === peer && x.id === id); Object.assign(p, {using: true, status: "Connecting…"}); push(); later(700, () => { p.status = `In use here, from ${p.peer_name}`; }); },
  pad_stop: (key) => { Object.assign(pads().find((p) => p.key === key), {using: false}); push(); },
  set_notch: set(() => S.notch, "enabled"), set_popups: set(() => S.popups, "enabled"), set_autostart: set(() => S.startup, "login"), set_tray: set(() => S.startup, "tray"), set_debug_log: set(() => S, "debug_log"), set_auto_update: set(() => S.update, "auto"),
  check_update: () => { S.update.state = "checking"; push(); later(1100, () => { S.update.state = "idle"; }); },
  install_update: () => { Object.assign(S.update, {state: "downloading", progress: 0}); push(); const go = setInterval(() => { S.update.progress = Math.min(1, S.update.progress + .06); if (S.update.progress === 1) { S.update.state = "installing"; clearInterval(go); later(2500, () => Object.assign(S.update, {state: "idle", available: false, current: S.update.latest})); } push(0); }, 200); },
  copy_logs: () => toast("Copied."),
};

winlink.render(structuredClone(S));
addLogs([
  {n: 1, t: now - 70, level: "info", msg: "WinLink started on Sam’s MacBook Air (mac)"},
  {n: 2, t: now - 64, level: "info", msg: "connected to Pixel 9 via wifi (192.168.1.42)"},
  {n: 3, t: now - 58, level: "info", msg: "sent Quarterly report final v3.pdf (4401152 bytes) to Studio PC via wifi (192.168.1.20) in 0.4s"},
  {n: 4, t: now - 45, level: "warning", msg: "sending 12V_LM_DRV/gerbers.zip to Msi stopped at 39% (sending: no response in time); resuming"},
  {n: 5, t: now - 38, level: "info", msg: "12V_LM_DRV/gerbers.zip to Msi moved from Tailscale to Wi-Fi at 41%"},
  {n: 6, t: now - 30, level: "info", msg: "Msi: moved from Tailscale to Wi-Fi"},
  {n: 7, t: now - 22, level: "info", msg: "keeping the computer awake: playing sound from Studio PC"},
  {n: 8, t: now - 12, level: "warning", msg: "203.0.113.7 failed to prove it's paired; ignoring that address for a minute"}]);
let t = 0;
window.sampleTimer = shot ? null : setInterval(() => {
  t += .5;
  if (S.sound.recv.playing) level(.55 + .4 * Math.sin(t));
  if (S.shared.test?.live) samplePad(S.shared.test.key, t / 4);
}, 60);
if (shot) { level(.72); go(shot); samplePad("here/x0", 1.9); }
function samplePad(key, t) {                     // somebody playing (or, in a screenshot, in the middle of it)
  const keys = Object.values(BITS), n = Math.floor(t * 2.2), turn = (v) => Math.round(Math.max(-1, Math.min(1, v)) * 32767);
  const at = (k) => ({b: keys[k % 14] | (k % 3 ? 0 : 0x100), a: [turn(Math.cos(t * 3)), turn(Math.sin(t * 3)), turn(.5 * Math.cos(t * 2)), turn(.45 * Math.sin(t))], t: [Math.round(127 + 127 * Math.sin(t * 1.7)), Math.round(127 - 127 * Math.cos(t))]});
  if (shot) for (let k = 0; k < 9; k++) { const s = at(k); for (let a = 0; a < 7; a++) { s.a[0] = turn(Math.cos(a / 3.4 + k / 5)); s.a[1] = turn(Math.sin(a / 3.4 + k / 5)); onPad(key, {...s, a: [...s.a]}); } }
  onPad(key, at(n));
}

// ---- the pop-ups at the bottom right (index.html#corner): a stand-in for corner.py
if (window.corner) {
  const C = window.C = {asks: [], moves: [], on: []}, size = (x) => `${(x * 48.1).toFixed(1)} MB`;
  const tell = window.popTell = (hush = false, over) => corner.live(structuredClone(C), hush, over);
  window.popAsk = (more) => { C.asks.push({id: "7", name: "Studio Laptop", os: "windows", code: "4821", repair: false, ...more}); tell(); };
  window.popFile = (more, seconds = 4) => {
    const m = {key: "k" + Math.random(), out: false, name: "Board files.zip", peer: "Studio PC", frac: 0, state: "active", detail: "", here: false, ...more};
    const say = () => { m.detail = m.state === "done" ? `${size(1)} · ${m.out ? "it's there" : "in Downloads"}` : m.state === "active" ? `${size(m.frac)} of ${size(1)}` : m.detail || "It stopped."; };
    say(); C.moves.push(m); tell();
    const go = seconds && setInterval(() => {
      if (m.state !== "active") return clearInterval(go);
      m.frac = Math.min(1, m.frac + .15 / seconds);
      if (m.frac === 1) { Object.assign(m, {state: "done", here: !m.out}); setTimeout(() => { C.moves = C.moves.filter((x) => x !== m); tell(); }, 6000); }
      say(); tell();
    }, 150);
    return m;
  };
  Object.assign(sampleApi, {
    pop_up: () => {}, pop_size: (h, _calm, w) => { window.popped = h; window.poppedWide = w; if (h) setTimeout(corner.rise, 20); }, pop_open: (page) => { window.opened = page; },
    pop_act: (what, id) => {
      (window.acted ??= []).push([what, id]);
      if (what === "allow" || what === "decline") C.asks = C.asks.filter((a) => a.id !== id);
      if (what === "allow") setTimeout(() => { C.on.push(id); tell(); }, 1100);
      if (what === "cancel") Object.assign(C.moves.find((m) => m.key === id), {state: "cancelled", detail: "You stopped it."});
      tell();
    },
  });
  if (location.hash === "#corner") { setTimeout(popFile, 500); setTimeout(popAsk, 2500); setTimeout(() => corner.tell("Sent 3 items to Pixel 9."), 16000); }
}
