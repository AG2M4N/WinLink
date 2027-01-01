"use strict";
// The film, scene by scene. Times are in seconds as it was first written, at 120 beats a minute: the cuts sit on the
// music's beats (BEAT = half a second). PACE then stretches all of it, picture and music alike: 1 is as written, 7/6 is a
// sixth longer (103 beats a minute; a beat is then 35 frames, so cuts still fall between two frames).
const PACE = 7 / 6, FILM = 36, DURATION = FILM * PACE;
const T = { plat: 2, one: 4, clip: 6, kvm: 10, files: 14, sound: 18, pad: 20, game: 22, any: 24, priv: 26, pair: 28, logo: 30 };
const S = {};
const PLATS = [
  { id: "mac", name: "Mac", cap: "macOS 13 +", c: "purple", art: ART.mac },
  { id: "win", name: "Windows", cap: "Windows 10 · 11", c: "indigo", art: ART.windows },
  { id: "linux", name: "Linux", cap: "X11 · Wayland", c: "rust", art: ART.linux },
  { id: "android", name: "Android", cap: "Android 10 +", c: "green", lite: true, art: ART.android },
];

/** Scene a leaves and b arrives, as one fast move of the camera: half way at tc. */
function whip(a, b, tc, dir = "up", d = 0.5, ez = ease.expoIO) {
  const [k, far] = dir === "up" ? ["y", -H] : dir === "down" ? ["y", H] : dir === "left" ? ["x", -W] : ["x", W];
  cur = a; tw(a.root, tc - d / 2, d, { [k]: [0, far] }, ez);
  cur = b; tw(b.root, tc - d / 2, d, { [k]: [-far, 0] }, ez);
  cur = null; cue("whoosh", tc - 0.14);
}


/** Key caps that pop up over `root` around (x, y), are pressed at t, and go again. */
function keys(root, labels, t, x, y, hold = 0.36) {
  const k = el(`<div class="abs keys">${labels.map((l) => `<span class="key">${l}</span>`).join("")}</div>`);
  root.append(k); k.style.left = x + "px"; k.style.top = y + "px";
  tw(k, t - 0.16, 0.2, { s: [0.5, 1], o: [0, 1] }, ease.back(2.2));
  $$(".key", k).forEach((c, i) => { tw(c, t + i * 0.012, 0.05, { "--d": [6, 0] }, ease.lin); tw(c, t + 0.11, 0.22, { "--d": 6 }, ease.back(2)); });
  tw(k, t + hold, 0.22, { o: 0, y: 26 }, ease.in3);
  cue("key", t);
  return k;
}
/** A colour that comes on: --p from 0 to 1 (see .chip in scenes.css). */
const light = (e, t, d = 0.18) => tw(e, t, d, { "--p": [0, 1] }, ease.out3);

function buildScenes() {
  // ------------------------------------------------------------ "your devices", typed; its caret becomes the screen
  S.intro = scene("intro", 0, T.plat + 0.25, (root) => {
    root.innerHTML = `<div class="wrap"><div class="abs line serif"><span class="txt">your devices</span></div><div class="abs car"></div></div>`;
    const wrap = $(".wrap", root), line = $(".line", root), txt = $(".txt", root), car = $(".car", root), text = "your devices";
    const pre = [0];
    for (let k = 1; k <= text.length; k++) { txt.textContent = text.slice(0, k); pre.push(txt.getBoundingClientRect().width); }
    const left = (W - pre[text.length] - 34) / 2;
    line.style.left = left + "px"; line.style.width = pre[text.length] + "px"; txt.textContent = "";
    const t0 = 0.36, per = 0.068, end = type(txt, text, t0, per);
    const zoom = T.plat - 0.27;
    each((t) => {
      const k = clamp(Math.floor((t - t0) / per + 1e-6) + 1, 0, text.length);
      car.style.left = left + (t < t0 ? 0 : pre[k]) + 16 + "px";
      const onNow = t < 0.17 || (t >= 0.3 && t < end + 0.1) || t >= end + 0.26;
      car.style.visibility = onNow ? "visible" : "hidden";
    });
    tw(wrap, 0, T.plat, { s: [0.95, 1] }, ease.out2);
    tw(line, zoom, 0.25, { o: [1, 0], blur: [0, 10] }, ease.in3);
    tw(car, zoom, 0.27, { sx: [1, 300], sy: [1, 8] }, ease.expoIn);
    cue("riser", 0, { dur: T.plat });
  }, 1);

  // ------------------------------------------------------------ Mac. Windows. Linux. Android. One on every beat
  S.plat = scene("plat", T.plat, T.one + 0.6, (root, t0) => {
    PLATS.forEach((p, i) => {
      const t = t0 + i * BEAT;
      const card = el(`<div class="block plat ${p.id} ${p.lite ? "lite" : ""}" style="--c:var(--${p.c})">
          <div class="cap">${p.cap}</div><div class="name">${p.name}</div><div class="artbox">${p.art}</div></div>`);
      root.append(card);
      const name = $(".name", card), a = $(".artbox", card), cap = $(".cap", card);
      tw(card, t, 0.2, [{ ct: [100, 0] }, { cl: [100, 0] }, { cb: [100, 0] }, { cr: [100, 0] }][i]);
      cue(i ? "slam" : "boom", t, { n: i });
      tw(cap, t + 0.04, 0.3, { x: [-50, 0], o: [0, 1] });
      tw(a, t + 0.02, 0.5, { s: [0.5, 1], r: [i % 2 ? 9 : -9, 0], y: [90, 0] }, ease.spring(6.5, 11));
      tw(a, t + 0.5, 1.2, { s: 1.05 }, ease.lin);
      if (p.id === "mac") rise(name, t + 0.01, { step: 0.035, dur: 0.42 });
      else if (p.id === "win") tw(name, t, 0.4, { x: [620, 0], skx: [-18, 0] });
      else if (p.id === "linux") { name.innerHTML = `<span></span><i></i>`; type(name.firstChild, p.name, t + 0.03, 0.05, { vol: 0.8 }); }
      else { tw(name, t, 0.36, { s: [1.5, 1] }); tw(name, t, 0.1, { o: [0, 1] }, ease.lin); }
    });
  }, 2);

  // ------------------------------------------------------------ the four side by side, then linked: "working as one."
  S.one = scene("one", T.one, T.clip + 0.25, (root, t0) => {
    root.innerHTML = `<div class="abs tagline serif nowrap"><span class="mask" style="display:inline-block"><span class="ch">working</span> <span class="ch">as</span> <span class="ch y one">one.</span></span></div><div class="abs under"></div>`;
    const CW = 396, GAP = 52, X0 = (W - 4 * CW - 3 * GAP) / 2, Y0 = 118, CH = 470, link = t0 + 1;
    PLATS.forEach((p, i) => {
      if (i) {
        const l = el(`<div class="abs link" style="left:${X0 + i * (CW + GAP) - GAP - 10}px;top:${Y0 + CH / 2 - 10}px;width:${GAP + 20}px"></div>`);
        root.prepend(l); tw(l, link + 0.3 + (i - 1) * 0.125, 0.2, { sx: [0, 1] }); cue("click", link + 0.3 + (i - 1) * 0.125, { n: i });
      }
      const st = el(`<div class="block stripe ${p.lite ? "lite" : ""}" style="--c:var(--${p.c})"><div class="mid"><div class="a">${p.art}</div><div class="big nm">${p.name}</div></div></div>`);
      root.append(st);
      put(st, t0, { left: i * 480, top: 0, w: 480, h: H });
      tw(st, t0 + i * 0.05, 0.4, { y: [i % 2 ? H : -H, 0] });
      tw($(".a", st), t0 + BEAT + i * 0.03, 0.35, { s: [1.16, 1] });
      tw(st, link, 0.6, { left: X0 + i * (CW + GAP), top: Y0, w: CW, h: CH }, ease.back(0.9));
      tw($(".a", st), link, 0.5, { s: [1.1, 1] }, ease.spring(6, 10));
    });
    cue("whoosh", t0 - 0.1); cue("hit", t0, { soft: 1 }); cue("hit", link);
    $$(".tagline .ch", root).forEach((w, i) => tw(w, link + 0.04 + i * 0.1, 0.55, { y: [300, 0] }));
    const one = $(".one", root).getBoundingClientRect(), under = $(".under", root);
    Object.assign(under.style, { left: one.left + 6 + "px", top: one.bottom - 34 + "px", width: one.width - 28 + "px" });
    tw(under, link + 0.5, 0.35, { sx: [0, 1] });
  }, 3);

  // ------------------------------------------------------------ one clipboard: text, a picture and files, each copied once
  S.clip = scene("clip", T.clip - 0.25, T.kvm + 0.25, (root) => {
    const t0 = T.clip, TOP = 344, BH = 640, B = [{ x: 110, w: 550 }, { x: 685, w: 550 }, { x: 1260, w: 550 }];
    const DEV = [["mac", "purple", "Mac", "MacBook Air", ["⌘", "C"], ["⌘", "V"]], ["windows", "indigo", "Windows PC", "Studio PC", ["Ctrl", "C"], ["Ctrl", "V"]], ["android", "green", "Android phone", "Pixel 9", ["Copy"], ["Paste"]]];
    root.innerHTML = `<div class="abs h1" style="left:108px;top:44px">one clipboard</div>
      <div class="abs sub" style="left:116px;top:236px">Copy on one device, paste on the others.</div>
      <div class="abs chips" style="right:110px;top:232px"><span class="chip">text</span><span class="chip">pictures</span><span class="chip">files</span></div>`;
    rise($(".h1", root), t0 + 0.02, { step: 0.02, dur: 0.5 });
    tw($(".sub", root), t0 + 0.18, 0.4, { o: [0, 1], y: [24, 0] });
    const chips = $$(".chip", root); chips.forEach((c, i) => tw(c, t0 + 0.26 + i * 0.05, 0.3, { s: [0.6, 1], o: [0, 1] }, ease.back(1.8)));
    DEV.forEach(([kind, c, cap, name], i) => {
      const b = el(`<div class="block dev ${c === "green" ? "lite" : ""}" style="--c:var(--${c});left:${B[i].x}px;top:${TOP}px;width:${B[i].w}px;height:${BH}px">
        <div class="a">${ART[kind]}</div><div class="cap">${cap}</div><div class="big">${name}</div></div>`);
      root.append(b); tw(b, t0 + 0.05 + i * 0.07, 0.6, { y: [220, 0], o: [0, 1] }, ease.spring(6, 9.5));
    });
    const slot = (d, k) => ({ x: B[d].x + 32, y: TOP + 154 + k * 150, w: B[d].w - 64 });
    const CARD = [`<b>Meeting moved to 4:30</b>`, `<i class="pic"></i><span>Photo · 2.4 MB</span>`, `<i class="fic">${ART.files}</i><span><b>Board files</b> · 48 MB</span>`];
    const card = (k, d) => { const p = slot(d, k), e = el(`<div class="abs clipcard" style="left:${p.x}px;top:${p.y}px;width:${p.w}px"><div class="lift"><div class="hot"></div><div class="in">${CARD[k]}</div></div></div>`); root.append(e); return e; };
    // item k is copied on device `from` at time t (a beat), and pasted on the others half a beat later
    // (files go from computer to computer: a phone can't paste them)
    [[0, 0, t0 + 1, [1, 2]], [1, 2, t0 + 2, [0, 1]], [2, 1, t0 + 3, [0]]].forEach(([k, from, t, to]) => {
      const src = card(k, from), hot = $(".hot", src), a = slot(from, k);
      tw(src, t - 0.58, 0.3, { s: [0.7, 1], o: [0, 1] }, ease.back(1.6)); cue("pop", t - 0.58);
      tw(hot, t - 0.42, 0.28, { cr: [100, 0] }, ease.io3);
      keys(root, DEV[from][4], t, B[from].x + B[from].w / 2, TOP + BH - 6);
      light(chips[k], t);
      tw(hot, t + 0.5, 0.3, { o: 0 }, ease.lin);
      to.forEach((d, j) => {
        const e = card(k, d), b = slot(d, k), lift = $(".lift", e);
        put(e, 0, { o: 0 }); put(e, t, { o: 1 });
        tw(e, t, 0.42, { x: [a.x - b.x, 0], y: [a.y - b.y, 0], w: [a.w, b.w] }, ease.io3);
        tw(lift, t, 0.21, { y: [0, -70 - 24 * j], s: [1, 1.06], r: [0, j ? 3 : -3] }, ease.out2);
        tw(lift, t + 0.21, 0.21, { y: 0, s: 1, r: 0 }, ease.in2);
        tw(lift, t + 0.42, 0.25, { s: [0.94, 1] }, ease.spring(5, 12));
        keys(root, DEV[d][5], t + 0.5, B[d].x + B[d].w / 2, TOP + BH - 6);
        tw($(".hot", e), t + 0.5, 0.3, { o: 0 }, ease.lin);
      });
      cue("send", t);
    });
  }, 4);

  // ------------------------------------------------------------ one keyboard and mouse: the pointer walks across four screens
  S.kvm = scene("kvm", T.kvm - 0.25, T.files + 0.25, (root) => {
    const t0 = T.kvm, TOP = 372, SH = 400;
    const SCR = [["Mac", 95, 500, "type here"], ["Windows", 595, 500, "and here"], ["Linux", 1095, 500, "and here"], ["Android", 1595, 230, "here too"]];
    root.innerHTML = `<div class="block even fill" style="--c:var(--indigo)"></div>
      <div class="abs h1" style="left:108px;top:44px">one keyboard and mouse</div>
      <div class="abs sub" style="left:116px;top:236px;color:rgba(255,255,255,.78)">Move the pointer off one screen, onto the next.</div>
      <div class="abs desk"><div class="kb"></div><div class="mouse"></div><div class="note"><div class="cap">The same keyboard and mouse</div><div>⌘ and Ctrl swap between Mac and PC.</div></div></div>`;
    rise($(".h1", root), t0 + 0.05, { step: 0.014, dur: 0.5 });
    tw($(".sub", root), t0 + 0.2, 0.4, { o: [0, 1], y: [24, 0] });
    const kb = $(".kb", root); for (let i = 0; i < 48; i++) kb.append(el(`<i></i>`));
    const keycaps = $$("i", kb), desk = $(".desk", root), mouse = $(".mouse", root);
    tw(desk, t0 + 0.2, 0.55, { y: [160, 0], o: [0, 1] }, ease.spring(6, 9));
    const ptr = el(POINTER); 
    const REST = [[352, 664], [846, 650], [1350, 668], [1712, 700]], GO = [t0 + 0.28, t0 + 1, t0 + 2, t0 + 3];
    SCR.forEach(([name, x, w, text], i) => {
      const sc = el(`<div class="abs scr ${i === 3 ? "ph" : ""}" style="left:${x}px;top:${TOP}px;width:${w}px;height:${SH}px"><div class="cap">${name}</div>
        <div class="typed"><span class="tx"></span><span class="caret"></span></div><div class="glow"></div></div>`);
      root.append(sc);
      tw(sc, t0 + 0.08 + i * 0.06, 0.55, { y: [260, 0], o: [0, 1] }, ease.spring(6, 9.5));
      const arrive = GO[i] + (i ? 0.22 : 0.2), leave = i < 3 ? GO[i + 1] + 0.22 : 99, start = GO[i] + (i ? 0.46 : 0.3), per = 0.043;
      const end = type($(".tx", sc), text, start, per, { vol: 0.9 });
      const caret = $(".caret", sc), glow = $(".glow", sc);
      each((t) => { const o = t >= arrive && t < leave && (t < end + 0.1 || ((t - end) / 0.4) % 1 < 0.55) ? 1 : 0; if (caret._o !== o) caret.style.opacity = caret._o = o; });
      tw(glow, arrive, 0.16, { o: [0, 1] }, ease.out3); if (i < 3) tw(glow, leave, 0.2, { o: 0 }, ease.lin);
      if (i) cue("cross", arrive, { n: i });
      [...text].forEach((ch, j) => { if (ch === " ") return; const key = keycaps[(i * 17 + j * 7 + ch.charCodeAt(0)) % 44]; tw(key, start + j * per, 0.03, { "--p": [0, 1] }, ease.lin); tw(key, start + j * per + 0.05, 0.16, { "--p": 0 }, ease.lin); });
    });
    root.append(ptr);
    put(ptr, 0, { x: 430, y: 1120 });
    REST.forEach(([x, y], i) => { tw(ptr, GO[i], i ? 0.44 : 0.4, { x, y }, i ? ease.io5 : ease.out4); if (i) { tw(mouse, GO[i], 0.22, { x: 22 }, ease.out2); tw(mouse, GO[i] + 0.22, 0.3, { x: 0 }, ease.io3); } });
  }, 5);

  // ------------------------------------------------------------ send anything: dragged to the Mac's notch, dropped on a device
  S.files = scene("files", T.files - 0.25, T.sound, (root) => {
    const t0 = T.files, drop = t0 + 1.25, sendAt = t0 + 1.5, done = t0 + 3;
    const TO = [["Windows PC", "Msi", "indigo", "windows"], ["Windows PC", "Studio PC", "violet", "windows"], ["Android phone", "Pixel 9", "green", "android"], ["Everyone", "All devices", "olive", "files"]];
    root.innerHTML = `<div class="block fill desk" style="--c:var(--plum)"></div>
      <div class="abs bar"><span class="lg">${RINGS("m")}</span><b>WinLink</b><span>File</span><span>Edit</span><span>View</span><span>Window</span><em>9:41</em></div>
      <div class="abs h1" style="left:108px;top:600px">send anything</div>
      <div class="abs sub" style="left:116px;top:800px;color:rgba(255,255,255,.78)">Files and folders, in any direction.</div>
      <div class="abs sub small" style="left:116px;top:866px;color:rgba(255,255,255,.55)">It carries on where it stopped if the connection drops.</div>
      <div class="abs icon"><div class="a">${ART.files}</div><div class="lbl">Board files</div></div><div class="abs icon ghost"><div class="a">${ART.files}</div></div>
      <div class="abs notch"><div class="sendto"><div class="st serif">send to</div><div class="items">1 item · 48.1 MB</div>
          <div class="row">${TO.map(([cap, name, c, a]) => `<div class="block to ${c === "green" ? "lite" : ""}" style="--c:var(--${c})"><div class="cap">${cap}</div><div class="big">${name}</div><div class="a">${ART[a]}</div><div class="pick"></div></div>`).join("")}</div></div>
        <div class="xfer"><div class="block even move" style="--c:var(--violet)"><div class="fillbar"></div><div class="edge"></div><div class="a">${ART.files}</div>
          <div class="cap">Sending to Studio PC</div><div class="big">Board files.zip</div><div class="soft"><span class="mb">0.0</span> MB of 48.1 MB</div><div class="pct serif"><span class="num">0</span>%</div></div>
          <div class="block lite donebox" style="--c:var(--green)"><div class="tick"><svg viewBox="0 0 24 24"><path d="m5 12.5 4.8 4.8L19.5 7.5"/></svg></div><div class="cap">Sent to Studio PC</div><div class="big">Board files.zip</div><div class="soft">48.1 MB · in its Downloads</div></div></div></div>`;
    rise($(".h1", root), t0 + 0.1, { step: 0.02, dur: 0.5 });
    tw($(".sub", root), t0 + 0.28, 0.4, { o: [0, 1], y: [24, 0] }); tw($(".small", root), t0 + 0.36, 0.4, { o: [0, 1], y: [24, 0] });
    const notch = $(".notch", root), icon = $(".icon", root), ghost = $(".ghost", root), sendto = $(".sendto", root), xfer = $(".xfer", root), ptr = el(POINTER); root.append(ptr);
    const shape = (t, d, w, h, ez = ease.spring(5.5, 9)) => tw(notch, t, d, { left: (W - w) / 2, w, h }, ez);
    put(notch, 0, { left: (W - 320) / 2, w: 320, h: 50 });
    tw(icon, t0 + 0.12, 0.55, { s: [0.4, 1], o: [0, 1] }, ease.spring(6, 10));
    // the pointer comes to the file, takes a copy of it up to the notch, and drops it on Studio PC
    const P0 = [1500, 800], P1 = [800, 372];
    put(ptr, 0, { x: 1800, y: 1140 }); tw(ptr, t0 + 0.1, 0.36, { x: P0[0], y: P0[1] }, ease.out4);
    tw(icon, t0 + 0.48, 0.12, { s: 0.94 }, ease.out3); tw(icon, t0 + 0.6, 0.3, { s: 1 }, ease.spring(5, 12)); cue("pop", t0 + 0.5);
    put(ghost, 0, { o: 0 }); put(ghost, t0 + 0.5, { o: 0.92 });
    tw(ptr, t0 + 0.55, 0.62, { x: P1[0], y: P1[1] }, ease.io3);
    tw(ghost, t0 + 0.55, 0.62, { x: P1[0] - P0[0], y: P1[1] - P0[1] + 24, s: 0.56, r: -7 }, ease.io3);
    shape(t0 + 0.66, 0.55, 1520, 560); cue("open", t0 + 0.66);
    tw(sendto, t0 + 0.72, 0.25, { o: [0, 1] }, ease.lin);
    $$(".to", root).forEach((c, i) => { tw(c, t0 + 0.74 + i * 0.045, 0.45, { y: [70, 0], o: [0, 1] }, ease.spring(6, 10)); });
    const pick = $$(".to", root)[1];
    tw(pick, t0 + 1.02, 0.2, { x: -8, y: -8 }, ease.back(2)); tw($(".pick", pick), t0 + 1.02, 0.14, { o: [0, 1] }, ease.lin);
    $$(".to", root).forEach((c, i) => { if (i !== 1) tw(c, t0 + 1.02, 0.2, { "--dim": [0, 1] }, ease.lin); });
    tw(ghost, drop, 0.16, { s: 0.12, o: 0 }, ease.in3); cue("drop", drop);
    tw(pick, drop + 0.02, 0.1, { x: 0, y: 0 }, ease.lin);
    tw(ptr, drop + 0.12, 0.5, { x: 1130, y: 590 }, ease.io3);
    // the panel becomes the transfer
    tw(sendto, drop + 0.1, 0.14, { o: 0 }, ease.lin);
    shape(drop + 0.16, 0.5, 1400, 334);
    put(xfer, 0, { o: 0 }); tw(xfer, drop + 0.24, 0.2, { o: [0, 1] }, ease.lin);
    tw($(".fillbar", root), sendAt, done - sendAt, { "--f": [0, 100] }, ease.io3); tw($(".edge", root), sendAt, done - sendAt, { "--f": [0, 100] }, ease.io3);
    count($(".num", root), sendAt, done - sendAt, 0, 100); count($(".mb", root), sendAt, done - sendAt, 0, 48.1, (v) => v.toFixed(1));
    cue("fill", sendAt, { dur: done - sendAt });
    tw($(".donebox", root), done, 0.16, { ct: [100, 0] }); tw($(".tick", root), done + 0.04, 0.4, { s: [0, 1], r: [-40, 0] }, ease.back(2.4)); cue("done", done);
    tw($(".pct", root), done - 0.02, 0.14, { s: 1.16 }, ease.out3);
    shape(t0 + 3.55, 0.3, 320, 50, ease.io3); tw(xfer, t0 + 3.5, 0.12, { o: 0 }, ease.lin);
  }, 6);

  // ------------------------------------------------------------ sound, anywhere: the bars of the Sound page, as wide as the screen, moving to the music
  S.sound = scene("sound", T.sound, T.pad, (root) => {
    const t0 = T.sound, N = 34;
    root.innerHTML = `<div class="block lite even fill" style="--c:var(--pink)"></div><div class="abs bars"></div>
      <div class="abs h1 ink" style="left:108px;top:44px">sound, anywhere</div>
      <div class="abs sub" style="left:116px;top:236px;color:rgba(0,0,0,.68)">Play any device's sound on another one.</div>
      <div class="abs route"><div class="a">${ART.windows}</div><div class="go">${ARROW}</div><div class="a">${ART.android}</div></div>
      <div class="abs tagline2"><span>lossless at home</span><span>about 40 ms behind</span></div>`;
    rise($(".h1", root), t0 - 0.09, { step: 0.018, dur: 0.45 });
    tw($(".sub", root), t0 + 0.1, 0.35, { o: [0, 1], y: [24, 0] });
    $$(".route > *", root).forEach((e, i) => tw(e, t0 + 0.1 + i * 0.09, 0.5, { s: [0.3, 1], o: [0, 1] }, ease.spring(6, 11)));
    $$(".tagline2 span", root).forEach((e, i) => tw(e, t0 + 0.5 + i * 0.5, 0.3, { s: [0.6, 1], o: [0, 1] }, ease.back(2)));
    // the bars are a spectrum display of the film's own music: low notes on the left, every bar 0..1 of its band's range
    const bars = $(".bars", root), list = [];
    for (let i = 0; i < N; i++) { const b = el(`<i></i>`); bars.append(b); put(b, 0, { o: 1 }); list.push(b); }
    // (read a moment ahead, so that a bar is already on its way up when its sound is heard)
    let sp = null; WITH_AUDIO.push((audio) => { sp = spectrum(audio, (t0 - 0.4) * PACE, (T.pad + 0.2) * PACE, N); });
    each((t) => {
      const now = t * PACE + 0.03;
      list.forEach((b, i) => {
        const u = i / (N - 1), level = sp ? 0.2 * sp.at(Math.max(0, i - 1), now) + 0.6 * sp.at(i, now) + 0.2 * sp.at(Math.min(N - 1, i + 1), now) : 0;
        const arch = 0.66 + 0.34 * Math.pow(Math.sin(Math.PI * (0.06 + 0.88 * u)), 0.9), come = ease.out4(prog(t, t0 - 0.12 + u * 0.16, t0 + 0.3 + u * 0.16));
        b.style.transform = `scaleY(${n3((0.07 + 0.93 * Math.pow(level, 0.85)) * arch * come)})`;
      });
    });
  }, 7);

  // ------------------------------------------------------------ the phone as a trackpad: a finger there, the pointer here
  S.pad = scene("pad", T.pad, T.game, (root) => {
    const t0 = T.pad, tap = t0 + 1.5;
    const TILES = ["purple", "yellow", "pink", "indigo", "mint", "rust", "violet", "olive"];
    root.innerHTML = `<div class="block lite even fill" style="--c:var(--green)"></div>
      <div class="abs h1 ink" style="left:108px;top:44px;font-size:156px">your phone as a trackpad</div>
      <div class="abs sub" style="left:116px;top:228px;color:rgba(0,0,0,.68)">Move, click, scroll and drag on any of your computers.</div>
      <div class="abs phone"><div class="scr"><div class="cap">Trackpad</div><svg class="trail" viewBox="0 0 296 560"><path/></svg><div class="finger"></div><div class="ring"></div><div class="lr"><span>Left</span><span>Right</span></div></div></div>
      <div class="abs monitor"><div class="scr">${TILES.map((c) => `<i style="background:var(--${c})"></i>`).join("")}<div class="ring"></div></div><div class="neck"></div><div class="foot"></div></div>`;
    rise($(".h1", root), t0 - 0.09, { step: 0.013, dur: 0.45 });
    tw($(".sub", root), t0 + 0.16, 0.35, { o: [0, 1], y: [24, 0] });
    const phone = $(".phone", root), mon = $(".monitor", root), finger = $(".finger", root), trail = $(".trail path", root), ptr = el(POINTER);
    $(".monitor .scr", root).append(ptr);
    tw(phone, t0 + 0.02, 0.55, { y: [500, 0], r: [-8, 0] }, ease.spring(6, 9.5)); tw(mon, t0 + 0.08, 0.55, { y: [560, 0] }, ease.spring(6, 9.5));
    // the same path, small under the finger and large under the pointer (0..1 both ways)
    const PATH = [[0.12, 0.74], [0.26, 0.3], [0.56, 0.2], [0.82, 0.44], [0.7, 0.8], [0.42, 0.84]];
    const where = (t) => spline(PATH, ease.io3(prog(t, t0 + 0.3, tap - 0.08)));
    put(finger, 0, { o: 1 }); put(ptr, 0, { o: 1 });
    each((t) => {
      const [u, v] = where(t), down = 1 - 0.16 * Math.exp(-Math.pow((t - tap) / 0.05, 2));
      finger.style.transform = `translate(${n3(30 + u * 236)}px,${n3(70 + v * 380)}px) scale(${n3(down)})`;
      ptr.style.transform = `translate(${n3(60 + u * 1020)}px,${n3(40 + v * 420)}px)`;
      let d = ""; for (let k = 0; k <= 14; k++) { const [a, b] = where(t - k * 0.016); d += `${k ? "L" : "M"}${n3(30 + a * 236)} ${n3(70 + b * 380)}`; }
      trail.setAttribute("d", d);
    });
    const tiles = $$(".monitor i", root), hit = tiles[5];
    tw(hit, tap, 0.4, { s: [1, 1.12] }, ease.spring(5, 13)); tw(hit, tap, 0.1, { "--p": [0, 1] }, ease.lin);
    $$(".ring", root).forEach((r) => { put(r, 0, { o: 0 }); tw(r, tap, 0.5, { s: [0.2, 1.7], o: [0.9, 0] }, ease.out3); });
    cue("tap", tap);
    tiles.forEach((e, i) => tw(e, t0 + 0.3 + i * 0.03, 0.4, { s: [0, 1] }, ease.back(1.8)));
  }, 8);

  // ------------------------------------------------------------ game controllers: every button lights, the pad shakes
  S.game = scene("game", T.game, T.any + 0.3, (root) => {
    const t0 = T.game, ORDER = ["A", "B", "X", "Y", "Up", "Right", "Down", "Left", "LB", "RB", "LT", "RT", "Back", "Start", "L3", "R3", "Guide", "A"];
    root.innerHTML = `<div class="block even fill" style="--c:var(--violet)"></div>
      <div class="abs h1" style="left:108px;top:44px">game controllers</div>
      <div class="abs sub" style="left:116px;top:236px;color:rgba(255,255,255,.78)">Play on another computer. Vibration comes back.</div>
      <div class="abs tried"><div class="line"><b class="serif num">0</b><span>of 18 tried</span></div><div class="dashes">${"<i></i>".repeat(18)}</div>
        <div class="cap">Xbox · PlayStation · Switch Pro</div></div>
      <div class="abs padbox"><div class="buzz l"></div><div class="buzz r"></div>${PAD_ART}</div>`;
    rise($(".h1", root), t0 - 0.06, { step: 0.018, dur: 0.45 });
    tw($(".sub", root), t0 + 0.12, 0.35, { o: [0, 1], y: [24, 0] });
    const box = $(".padbox", root), svg = $(".padsvg", root), dashes = $$(".dashes i", root), num = $(".num", root);
    tw(box, t0, 0.5, { s: [1.9, 1], r: [-14, 0] }, ease.expoOut); cue("slam", t0, { n: 2 });
    tw($(".tried", root), t0 + 0.2, 0.4, { o: [0, 1], x: [-60, 0] });
    const times = ORDER.map((_, i) => t0 + 0.2 + i * 0.094);
    ORDER.forEach((k, i) => {
      const g = $(`[data-k="${k}"]`, svg), t = times[i];
      tw(g, t, 0.03, { "--on": [0, 1] }, ease.lin); tw(g, t + 0.12, 0.16, { "--on": 0 }, ease.lin);
      tw(dashes[i], t, 0.08, { "--p": [0, 1] }, ease.lin); cue("blip", t, { n: i });
    });
    each((t) => { const k = String(times.filter((x) => t >= x).length); if (num._n !== k) num.textContent = num._n = k; });
    const knobs = $$(".knobg", svg);
    each((t) => { knobs.forEach((g, i) => { const a = TAU * (1.1 * (t - t0) + i * 0.4), r = 7 * ease.out2(prog(t, t0 + 0.3, t0 + 0.7)); g.setAttribute("transform", `translate(${n3(Math.cos(a) * r)} ${n3(Math.sin(a * (i ? -1 : 1)) * r)})`); }); });
    $$(".buzz", root).forEach((b) => put(b, 0, { o: 0 }));
    // vibration, on the two last beats
    [t0 + 1, t0 + 1.5].forEach((t) => {
      each((now) => { if (now < t - 0.01 || now > t + 0.32) return; const k = Math.exp(-9 * (now - t)) * (now >= t ? 1 : 0); svg.style.transform = `translate(${n3(13 * k * Math.sin(TAU * 31 * (now - t)))}px,${n3(7 * k * Math.cos(TAU * 27 * (now - t)))}px)`; });
      $$(".buzz", root).forEach((b) => tw(b, t, 0.34, { s: [0.7, 1.25], o: [1, 0] }, ease.out3));
      cue("buzz", t); moves(t, t + 0.25, 14);
    });
  }, 9);

  // ------------------------------------------------------------ from anywhere: the two move apart, the link holds
  S.any = scene("any", T.any, T.priv, (root) => {
    const t0 = T.any, CX = 960, CY = 2700, R = 1960, apart = t0 + 0.5;
    root.innerHTML = `<div class="block lite even fill" style="--c:var(--mint)"></div>
      <svg class="abs globe" viewBox="0 0 1920 1080"><circle cx="${CX}" cy="${CY}" r="${R}"/><path class="lat"/><path class="link"/><path class="link dots"/></svg>
      <div class="abs h1 ink" style="left:108px;top:44px">from anywhere</div>
      <div class="abs sub" style="left:116px;top:236px;color:rgba(0,0,0,.68)">At home on Wi‑Fi, or across the internet with built-in Tailscale.</div>
      <div class="abs dev d0"><div class="a">${ART.mac}</div></div><div class="abs dev d1"><div class="a">${ART.android}</div></div>
      <div class="abs where w0 cap">Home</div><div class="abs where w1 cap">Anywhere</div>
      <div class="abs badge"><div class="face f0">Wi‑Fi · at home</div><div class="face f1">Tailscale · encrypted</div></div>`;
    rise($(".h1", root), t0 + 0.04, { step: 0.02, dur: 0.45 });
    tw($(".sub", root), t0 + 0.18, 0.35, { o: [0, 1], y: [24, 0] });
    tw(root, t0, 0.24, { ct: [100, 0] }); cue("whoosh", t0 - 0.12);
    const d = $$(".dev", root), wh = $$(".where", root), link = $$(".link", root), badge = $(".badge", root), lat = $(".lat", root);
    let lats = ""; for (const k of [0.82, 0.64, 0.46]) lats += `M${CX - R * k} ${CY}A${R * k} ${R} 0 0 1 ${CX + R * k} ${CY}`;
    lat.setAttribute("d", lats);
    d.forEach((e, i) => { put(e, 0, { o: 1 }); tw(e, t0 + 0.06 + i * 0.08, 0.5, { "--pop": [0, 1] }, ease.spring(6, 11)); });
    put(badge, 0, { o: 1 });
    each((t) => {
      const gap = lerp(190, 640, ease.io3(prog(t, apart, apart + 0.75))), up = ease.io3(prog(t, apart, apart + 0.75));
      const P = [-1, 1].map((sg, i) => {
        const x = CX + sg * gap, y = CY - Math.sqrt(R * R - (x - CX) * (x - CX)), ang = Math.asin((x - CX) / R) * 180 / Math.PI, pop = +d[i].style.getPropertyValue("--pop") || 0;
        d[i].style.transform = `translate(${n3(x)}px,${n3(y)}px) rotate(${n3(ang)}deg) scale(${n3(pop)})`;
        wh[i].style.transform = `translate(${n3(x)}px,${n3(y)}px) rotate(${n3(ang)}deg) translate(-50%, 34px)`; wh[i].style.opacity = n3(up);
        return [x, y - 250];
      });
      const top = Math.min(P[0][1], P[1][1]) - lerp(40, 250, up), dd = `M${n3(P[0][0])} ${n3(P[0][1])}Q${CX} ${n3(top)} ${n3(P[1][0])} ${n3(P[1][1])}`;
      link.forEach((l) => l.setAttribute("d", dd)); link[1].style.strokeDashoffset = n3(-(t - t0) * 260);
      badge.style.transform = `translate(${CX}px,${n3((P[0][1] + top) / 2 - 6)}px) scale(${+badge.style.getPropertyValue("--pop") || 0})`;
    });
    moves(apart + 0.1, apart + 0.65, 18);
    tw($(".f0", badge), apart + 0.28, 0.16, { rx: [0, 90] }, ease.in3); tw($(".f1", badge), apart + 0.44, 0.3, { rx: [-90, 0] }, ease.back(2)); cue("flip", apart + 0.4);
    tw(badge, t0 + 0.3, 0.3, { "--pop": [0, 1] }, ease.back(2));
  }, 10);

  // ------------------------------------------------------------ free. no cloud. encrypted. only your devices.
  S.priv = scene("priv", T.priv, T.pair, (root) => {
    const t0 = T.priv;
    root.innerHTML = `<div class="block lite fill slam s0" style="--c:var(--yellow)"><div class="tx heavy">free.</div></div>
      <div class="block fill slam s1" style="--c:var(--ink)"><div class="tx heavy y">no cloud.</div></div>
      <div class="block even fill slam s2" style="--c:var(--indigo)"><div class="cap">End to end</div><div class="tx heavy">encrypted.</div></div>
      <div class="block fill slam s3" style="--c:var(--bg)"><div class="tx serif"><span class="ch">only</span> <span class="ch">your</span> <span class="ch">devices.</span></div></div>`;
    const c = $$(".slam", root), tx = $$(".tx", root);
    c.forEach((e, i) => { put(e, 0, { o: 0 }); put(e, t0 + i * BEAT, { o: 1 }); cue("slam", t0 + i * BEAT, { n: i, soft: i === 3 ? 1 : 0 }); });
    tw(tx[0], t0, 0.32, { s: [1.7, 1], r: [-4, 0] });
    tw(tx[1], t0 + BEAT, 0.34, { x: [-700, 0], skx: [18, 0] });
    tw(tx[2], t0 + 2 * BEAT, 0.42, { ls: [0.22, -0.035], s: [0.86, 1] }); tw($(".s2 .cap", root), t0 + 2 * BEAT + 0.08, 0.3, { o: [0, 1], y: [30, 0] });
    $$(".s3 .ch", root).forEach((w, i) => tw(w, t0 + 3 * BEAT - 0.06 + i * 0.06, 0.4, { y: [260, 0] }));
  }, 11);

  // ------------------------------------------------------------ pair once: the code comes in on four beats, then Allow
  S.pair = scene("pair", T.pair, T.logo, (root) => {
    const t0 = T.pair, CODE = "4821";
    root.innerHTML = `<div class="abs toph serif">pair them once, with a code</div>
      <div class="block lite ask" style="--c:var(--yellow)"><div class="a">${ART.windows}</div><div class="cap">New device</div><div class="big">Studio Laptop</div>
        <div class="soft">Wants to connect.<br>Check both show the same code.</div>
        <div class="code">${[...CODE].map((c) => `<span><b>${c}</b></span>`).join("")}</div>
        <div class="acts"><span class="btn ink allow">Allow ${ARROW}</span><span class="btn line">Decline</span></div></div>`;
    const ask = $(".ask", root), ptr = el(POINTER), allow = $(".allow", root); root.append(ptr);
    tw($(".toph", root), t0, 0.45, { y: [60, 0], o: [0, 1] });
    tw(ask, t0, 0.55, { y: [420, 0] }, ease.spring(6.5, 9.5));
    $$(".code span", root).forEach((sp, i) => {
      put(sp, 0, { o: 0 }); put(sp, t0 + i * BEAT, { o: 1 });
      tw(sp, t0 + i * BEAT, 0.42, { rx: [92, 0] }, ease.spring(5, 12)); cue("digit", t0 + i * BEAT, { n: i });
    });
    put(ptr, 0, { x: 1560, y: 1140 });
    tw(ptr, t0 + 0.9, 0.85, { x: 700, y: 742 }, ease.io3);
    tw(allow, T.logo - 0.09, 0.07, { x: 7, y: 7, "--press": [0, 1] }, ease.lin); cue("key", T.logo - 0.09);
  }, 12);

  // ------------------------------------------------------------ Allow: the yellow takes the screen, closes into a ring, and the white ring links into it
  S.logo = scene("logo", T.logo, FILM + 1, (root) => {
    const t0 = T.logo, CX = 960, CY = 318, R = 112, D = 65, SW = 41.5, GAP = 3.9 / 2.3, from = [700, 742], link = t0 + 0.72;
    root.innerHTML = `<div class="abs lbox"><svg class="abs lsvg" viewBox="0 0 1920 1080"><defs><clipPath id="lu"><rect x="-4000" y="-4000" width="10000" height="${4000 + CY + 0.8}"/></clipPath><clipPath id="ll"><rect x="-4000" y="${CY}" width="10000" height="5000"/></clipPath></defs>
        <g clip-path="url(#lu)"><path class="yr"/><circle class="gw"/><circle class="wr"/></g><g clip-path="url(#ll)"><circle class="wr"/><path class="gy"/><path class="yr"/></g><circle class="shock" cx="${CX}" cy="${CY}"/></svg></div>
      <div class="abs word">WinLink</div>
      <div class="abs tag serif"><span class="tx"></span><span class="caret"></span></div>
      <div class="abs plats">${PLATS.map((p) => `<span class="${p.lite ? "lite" : ""}" style="background:var(--${p.c})">${p.name}</span>`).join("")}</div>
      <div class="abs free">Free and open source · <b>github.com/AG2M4N/WinLink</b></div>`;
    const yr = $$(".yr", root), wr = $$(".wr", root), gw = $(".gw", root), gy = $(".gy", root), shock = $(".shock", root), lbox = $(".lbox", root);
    for (const c of [...wr, gw]) { c.setAttribute("cy", CY); c.setAttribute("r", R); }
    for (const c of [...yr, ...wr]) put(c, 0, { o: 1 });
    const band = (x, y, wide) => [R + wide / 2, Math.max(0, R - wide / 2)].map((r) => (r > 0.01 ? `M${n3(x - r)} ${n3(y)}a${n3(r)} ${n3(r)} 0 1 0 ${n3(2 * r)} 0a${n3(r)} ${n3(r)} 0 1 0 ${n3(-2 * r)} 0Z` : "")).join("");
    each((t) => {
      const p = ease.expoOut(prog(t, t0, t0 + 0.62)), sw = lerp(2900, SW, p), yx = lerp(from[0], CX - D, p), yy = lerp(from[1], CY, ease.out4(prog(t, t0, t0 + 0.5)));
      const k2 = prog(t, link, link + 0.4), wx = CX + D + 1500 * (1 - ease.out5(prog(t, link - 0.4, link))) - 26 * Math.sin(Math.PI * k2) * (1 - k2);
      for (const c of yr) c.setAttribute("d", band(yx, yy, sw));
      gy.setAttribute("d", band(yx, yy, sw * GAP));
      for (const c of wr) c.setAttribute("cx", n3(wx)); gw.setAttribute("cx", n3(wx));
      const k = prog(t, link, link + 0.55); shock.setAttribute("r", n3(lerp(R, 620, ease.out3(k)))); shock.style.opacity = n3(0.55 * (1 - k) * (t >= link ? 1 : 0));
    });
    for (const c of wr) c.setAttribute("stroke-width", SW); gw.setAttribute("stroke-width", SW * GAP);
    cue("boom", t0); cue("whoosh", link - 0.3); cue("link", link);
    tw(lbox, link, 0.5, { s: [1.1, 1] }, ease.spring(5, 13));
    // the name, what it is, where it runs, where to get it
    const word = $(".word", root); rise(word, t0 + 1, { step: 0.03, dur: 0.5 }); cue("pop", t0 + 1);
    const tag = $(".tag", root), tx = $(".tx", tag), line = "your devices, working as one.";
    tx.textContent = line; const wide = tag.getBoundingClientRect().width; tag.style.left = (W - wide) / 2 + "px"; tag.style.width = wide + 20 + "px"; tx.textContent = "";
    const typed = type(tx, line, t0 + 1.5, 0.036, { vol: 0.7 }); blink($(".caret", tag), [[t0 + 1.5, typed]]); put(tag, 0, { o: 0 }); put(tag, t0 + 1.46, { o: 1 });
    $$(".plats span", root).forEach((e, i) => { tw(e, t0 + 2.75 + i * 0.125, 0.4, { s: [0.5, 1], o: [0, 1], y: [30, 0] }, ease.back(2)); cue("pop", t0 + 2.75 + i * 0.125, { n: i }); });
    tw($(".free", root), t0 + 3.4, 0.5, { o: [0, 1], y: [20, 0] });
    tw(lbox, t0 + 4, 0.5, { s: [1.07, 1] }, ease.spring(5, 12));
    tw(root, FILM - 0.5, 0.45, { o: [1, 0] }, ease.io3);
  }, 13);

  whip(S.one, S.clip, T.clip, "up");
  whip(S.clip, S.kvm, T.kvm, "left");
  whip(S.kvm, S.files, T.files, "down");
}
