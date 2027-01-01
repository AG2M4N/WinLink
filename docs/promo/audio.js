"use strict";
// The soundtrack, computed here (nothing recorded, nothing licensed): a groove in A minor / C major, and a sound for what
// happens on screen. Scenes ask for those with cue(kind, time) while they are built; the bars below follow the same times
// (T in scenes.js). Those times are the film's as written; here they become seconds of sound: P(x) = x * PACE. Only when
// something sounds is stretched (and how long a held note lasts), not the sounds themselves: at a slower PACE it is the same
// band playing slower, not a tape running slow. Web Audio renders it faster than real time.
const SR = 48000;
const P = (x) => x * PACE;
const hz = (m) => 440 * Math.pow(2, (m - 69) / 12);
const CHORD = {            // bass note, then the notes of the stab
  Am: [45, 57, 60, 64, 69], F: [41, 57, 60, 65, 69], C: [48, 55, 60, 64, 67], G: [43, 55, 59, 62, 67], Em: [40, 55, 59, 64, 67],
};
// one chord a bar (2 s) from the first beat of "Mac" on; the last bars change every beat pair
const BARS = ["Am", "Am", "F", "C", "G", "Am", "F", "C", "G", "Am", "F", "C", "G", "Em", ["F", "G"], ["Am", "G"], "C", "C"];

let AUDIO = null;            // the finished soundtrack, once player.js has had it made
async function buildAudio(raw = false) {
  const ctx = new OfflineAudioContext(2, Math.ceil(DURATION * SR), SR);
  let seed = 12345; const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  const noiseBuf = ctx.createBuffer(1, SR * 2, SR); { const d = noiseBuf.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = rnd() * 2 - 1; }
  const gain = (v, to) => { const g = ctx.createGain(); g.gain.value = v; if (to) g.connect(to); return g; };
  const pan = (v, to) => { const p = ctx.createStereoPanner(); p.pan.value = v; p.connect(to); return p; };
  const filter = (type, f, q, to) => { const b = ctx.createBiquadFilter(); b.type = type; b.frequency.value = f; b.Q.value = q; if (to) b.connect(to); return b; };

  // ---- the desk: everything ends in a soft limiter
  const out = gain(raw ? 1 : 0.85, ctx.destination);
  const clip = ctx.createWaveShaper(); { const c = new Float32Array(2049); for (let i = 0; i < 2049; i++) { const x = (i / 1024 - 1) * 1.1; c[i] = Math.tanh(x) / Math.tanh(1.1); } clip.curve = c; clip.oversample = "4x"; } clip.connect(out);
  const pre = raw ? out : clip;
  const glue = ctx.createDynamicsCompressor(); glue.threshold.value = -14; glue.knee.value = 10; glue.ratio.value = 3; glue.attack.value = 0.008; glue.release.value = 0.16; glue.connect(pre);
  const master = gain(0.9, glue);
  const music = gain(1, master), drums = gain(1, master), fx = gain(1, master), ui = gain(1, master);
  // a room: decaying noise as the impulse
  const room = ctx.createConvolver(); {
    const len = SR * 2.4, ir = ctx.createBuffer(2, len, SR);
    for (let ch = 0; ch < 2; ch++) { const d = ir.getChannelData(ch); let lp = 0; for (let i = 0; i < len; i++) { const t = i / SR, x = (rnd() * 2 - 1) * Math.exp(-t * 3.1) * (t < 0.012 ? t / 0.012 : 1); lp += (x - lp) * (0.55 - 0.3 * Math.min(1, t)); d[i] = lp; } }
    room.buffer = ir;
  }
  const roomOut = gain(0.55, master); room.connect(filter("highpass", 260, 0.5, roomOut));
  const wet = gain(1, room);
  // an echo on the dotted eighth, left then right
  const dL = ctx.createDelay(1), dR = ctx.createDelay(1), fb = gain(0.34), echoIn = gain(1), echoOut = gain(0.5, master);
  dL.delayTime.value = P(0.375); dR.delayTime.value = P(0.375); echoIn.connect(dL); dL.connect(dR); dR.connect(fb); fb.connect(dL);
  dL.connect(pan(-0.6, echoOut)); dR.connect(pan(0.6, echoOut));

  const env = (g, t, a, peak, d, floor = 0.0001) => { g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(Math.max(peak, 0.0002), t + a); g.gain.exponentialRampToValueAtTime(Math.max(floor, 0.0001), t + a + d); };
  const noise = (t, dur, to, offset = rnd() * 1.5) => { const s = ctx.createBufferSource(); s.buffer = noiseBuf; s.loop = true; s.connect(to); s.start(t, offset); s.stop(t + dur + 0.05); return s; };
  const osc = (type, f, t, dur, to, detune = 0) => { const o = ctx.createOscillator(); o.type = type; o.frequency.setValueAtTime(f, t); o.detune.value = detune; o.connect(to); o.start(t); o.stop(t + dur + 0.05); return o; };

  // ---- drums
  const kicks = [];
  function kick(t, v = 1) {
    const g = gain(0, drums), o = osc("sine", 170, t, 0.4, g);
    o.frequency.exponentialRampToValueAtTime(52, t + 0.07); o.frequency.exponentialRampToValueAtTime(41, t + 0.3);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.8 * v, t + 0.004); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.3);
    const cg = gain(0, drums); noise(t, 0.02, filter("highpass", 2500, 0.7, cg)); env(cg, t, 0.001, 0.4 * v, 0.018);
    kicks.push(t);
  }
  function clap(t, v = 1) {
    const g = gain(0, drums), bp = filter("bandpass", 2100, 0.7, g); noise(t, 0.3, bp); g.connect(gain(0.28, wet));
    g.gain.setValueAtTime(0.0001, t);
    for (const [dt, a] of [[0, 0.5], [0.011, 0.35], [0.022, 0.6]]) { g.gain.exponentialRampToValueAtTime(a * v * 1.1, t + dt + 0.002); g.gain.exponentialRampToValueAtTime(0.12 * v, t + dt + 0.01); }
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.24);
  }
  function snare(t, v = 1) {
    const g = gain(0, drums); noise(t, 0.16, filter("bandpass", 2600, 0.7, g)); env(g, t, 0.001, 0.6 * v, 0.11); g.connect(gain(0.2, wet));
    const b = gain(0, drums), o = osc("triangle", 230, t, 0.1, b); o.frequency.exponentialRampToValueAtTime(170, t + 0.06); env(b, t, 0.001, 0.3 * v, 0.07);
  }
  function hat(t, v = 1, open = false) {
    const g = gain(0, pan(0.25 * (rnd() - 0.5), drums)); noise(t, open ? 0.22 : 0.06, filter("highpass", open ? 6000 : 7500, 0.8, filter("lowpass", 11500, 0.6, g))); env(g, t, 0.001, (open ? 0.3 : 0.26) * v, open ? 0.16 : 0.035);
  }
  function crash(t, v = 1) { const g = gain(0, fx); noise(t, 2.2, filter("highpass", 4200, 0.5, filter("lowpass", 11000, 0.5, g))); env(g, t, 0.002, 0.26 * v, 1.9); g.connect(gain(0.5, wet)); }

  // ---- notes
  function bass(t, m, dur = 0.2, v = 1) {
    const f = hz(m), g = gain(0, music), lp = filter("lowpass", 260, 1.6, g);
    osc("sawtooth", f, t, dur, lp, -4); osc("square", f, t, dur, gain(0.35, lp), 5); osc("sine", f, t, dur, gain(0.45, g));
    lp.frequency.setValueAtTime(1500, t); lp.frequency.exponentialRampToValueAtTime(420, t + dur * 0.9);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25 * v, t + 0.008); g.gain.setValueAtTime(0.25 * v, t + dur * 0.6); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  }
  function stab(t, notes, v = 1, dur = 0.26, bright = 1) {
    const g = gain(0, music), lp = filter("lowpass", 800, 1.1, g);
    g.connect(gain(0.3, wet)); g.connect(gain(0.22, echoIn));
    notes.forEach((m, i) => { const p = pan((i / (notes.length - 1) - 0.5) * 0.9, lp); osc("sawtooth", hz(m), t, dur + 0.1, gain(0.16, p), -9); osc("sawtooth", hz(m), t, dur + 0.1, gain(0.16, p), 9); osc("square", hz(m - 12), t, dur + 0.1, gain(0.05, p)); });
    lp.frequency.setValueAtTime(900, t); lp.frequency.exponentialRampToValueAtTime(6500 * bright, t + 0.012); lp.frequency.exponentialRampToValueAtTime(1400, t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(1.0 * v, t + 0.006); g.gain.exponentialRampToValueAtTime(0.3 * v, t + dur * 0.7); g.gain.exponentialRampToValueAtTime(0.0001, t + dur + 0.08);
  }
  function pad(t, notes, dur, v = 1) {
    const g = gain(0, music), lp = filter("lowpass", 2400, 0.5, g); g.connect(gain(0.5, wet));
    notes.forEach((m, i) => { const p = pan(i % 2 ? 0.5 : -0.5, lp); osc("sawtooth", hz(m), t, dur + 0.5, gain(0.05, p), -11); osc("triangle", hz(m), t, dur + 0.5, gain(0.1, p), 7); });
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(0.6 * v, t + Math.min(0.5, dur * 0.4)); g.gain.setValueAtTime(0.6 * v, t + dur - 0.1); g.gain.linearRampToValueAtTime(0.0001, t + dur + 0.4);
  }
  function pluck(t, m, v = 1, to = music) {
    const g = gain(0, pan(0.5 * (rnd() - 0.5), to)), lp = filter("lowpass", 3200, 1, g); g.connect(gain(0.5, echoIn)); g.connect(gain(0.25, wet));
    osc("triangle", hz(m), t, 0.2, lp); osc("square", hz(m), t, 0.2, gain(0.18, lp), 6);
    lp.frequency.setValueAtTime(7000, t); lp.frequency.exponentialRampToValueAtTime(1500, t + 0.16); env(g, t, 0.003, 0.42 * v, 0.17);
  }
  function bell(t, m, v = 1, dur = 0.9) {
    const g = gain(0, pan(0.3 * (rnd() - 0.5), ui)); g.connect(gain(0.6, wet));
    osc("sine", hz(m), t, dur, g); osc("sine", hz(m) * 2.76, t, dur * 0.5, gain(0.22, g)); osc("sine", hz(m) * 5.4, t, dur * 0.25, gain(0.08, g)); env(g, t, 0.002, 0.2 * v, dur);
  }

  // ---- what happens on screen
  function sweep(t, dur, f0, f1, v, to = fx, q = 1.3, shape = 0.5) {         // filtered noise that moves: whooshes and risers
    const g = gain(0, to), bp = filter("bandpass", f0, q, g); noise(t, dur, bp);
    bp.frequency.setValueAtTime(f0, t); bp.frequency.exponentialRampToValueAtTime(f1, t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(v, t + dur * shape); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    return g;
  }
  function thump(t, v = 1, f = 95, dur = 0.5) {
    const g = gain(0, fx), o = osc("sine", f * 1.6, t, dur, g); o.frequency.exponentialRampToValueAtTime(f * 0.45, t + dur * 0.7); env(g, t, 0.003, 0.8 * v, dur);
    const n = gain(0, fx); noise(t, 0.12, filter("lowpass", 900, 0.6, n)); env(n, t, 0.002, 0.3 * v, 0.1); n.connect(gain(0.5, wet)); g.connect(gain(0.2, wet));
  }
  const blip = (t, f0, f1, dur, v, type = "sine", to = ui) => { const g = gain(0, to), o = osc(type, f0, t, dur, g); o.frequency.exponentialRampToValueAtTime(f1, t + dur * 0.8); env(g, t, 0.002, v, dur); return g; };
  const PENTA = [57, 60, 62, 64, 67, 69, 72, 74, 76, 79, 81, 84];
  let ticks = 0;
  const CUE = {
    tick: (c) => { const k = ticks++, g = gain(0, pan(((k * 37) % 11) / 11 * 0.5 - 0.25, ui)); noise(c.t, 0.02, filter("highpass", 3600, 1, g)); env(g, c.t, 0.001, 0.1 * (c.vol || 1), 0.014); blip(c.t, 2100 + ((k * 53) % 7) * 90, 1500, 0.02, 0.035 * (c.vol || 1)); },
    riser: (c) => { sweep(c.t, c.dur, 240, 7000, 0.34, fx, 1.1, 0.97); sweep(c.t + c.dur * 0.5, c.dur * 0.5, 900, 11000, 0.16, fx, 2, 0.98); const g = gain(0, fx), o = osc("sine", 110, c.t, c.dur, g); o.frequency.exponentialRampToValueAtTime(440, c.t + c.dur); g.gain.setValueAtTime(0.0001, c.t); g.gain.exponentialRampToValueAtTime(0.12, c.t + c.dur * 0.96); g.gain.exponentialRampToValueAtTime(0.0001, c.t + c.dur); },
    whoosh: (c) => { const g = sweep(c.t, 0.34, 500, 5200, 0.2, null, 1.2, 0.45), p = ctx.createStereoPanner(); g.connect(p); p.connect(fx); p.pan.setValueAtTime(-0.7, c.t); p.pan.linearRampToValueAtTime(0.7, c.t + 0.34); g.connect(gain(0.3, wet)); },
    hit: (c) => thump(c.t, c.soft ? 0.5 : 0.8),
    slam: (c) => { thump(c.t, c.soft ? 0.4 : 0.75, 100 + (c.n || 0) * 6, 0.4); const g = gain(0, fx); noise(c.t, 0.1, filter("bandpass", 1300, 0.8, g)); env(g, c.t, 0.001, c.soft ? 0.1 : 0.2, 0.07); },
    click: (c) => { blip(c.t, 1500 + (c.n || 0) * 260, 1200 + (c.n || 0) * 260, 0.07, 0.12, "triangle").connect(gain(0.4, wet)); const g = gain(0, ui); noise(c.t, 0.01, filter("highpass", 5000, 1, g)); env(g, c.t, 0.001, 0.12, 0.008); },
    pop: (c) => blip(c.t, 760 + (c.n || 0) * 90, 380 + (c.n || 0) * 45, 0.07, 0.16),
    key: (c) => { blip(c.t, 240, 130, 0.05, 0.3); const g = gain(0, ui); noise(c.t, 0.02, filter("bandpass", 2400, 1.2, g)); env(g, c.t, 0.001, 0.16, 0.014); },
    send: (c) => { sweep(c.t, 0.4, 700, 4200, 0.1, fx, 2.2, 0.4); pluck(c.t, 76, 0.55, ui); pluck(c.t + P(0.42), 81, 0.6, ui); },
    cross: (c) => { blip(c.t, 620 + c.n * 140, 940 + c.n * 140, 0.09, 0.13, "triangle"); },
    open: (c) => { blip(c.t, 210, 100, 0.2, 0.32); sweep(c.t, 0.3, 300, 1800, 0.08, fx, 1.5, 0.3); },
    drop: (c) => { blip(c.t, 300, 110, 0.12, 0.36); pluck(c.t + 0.02, 72, 0.5, ui); },
    fill: (c) => { const n = Math.round(c.dur / 0.0625); for (let i = 0; i < n; i++) blip(c.t + i * 0.0625, 900 + 900 * i / n, 860 + 900 * i / n, 0.03, 0.028 + 0.022 * i / n, "triangle"); },
    done: (c) => { [72, 76, 79, 84].forEach((m, i) => bell(c.t + i * 0.055, m, 0.8, 0.9)); },
    tap: (c) => { blip(c.t, 900, 420, 0.08, 0.2); bell(c.t, 81, 0.4, 0.4); },
    blip: (c) => { blip(c.t, hz(PENTA[(c.n * 5) % PENTA.length] + 12), hz(PENTA[(c.n * 5) % PENTA.length] + 12), 0.07, 0.05, "square").connect(gain(0.5, echoIn)); },
    buzz: (c) => { const g = gain(0, fx), lp = filter("lowpass", 240, 2, g), tr = gain(0.14, g.gain); osc("sawtooth", 58, c.t, 0.3, lp); osc("square", 31, c.t, 0.3, tr); env(g, c.t, 0.004, 0.26, 0.26); },
    flip: (c) => { sweep(c.t - 0.1, 0.22, 900, 3600, 0.09, fx, 2, 0.5); blip(c.t + 0.06, 1300, 1700, 0.06, 0.1, "triangle"); },
    digit: (c) => { const m = [57, 60, 64, 69][c.n]; thump(c.t, 0.5, 110 + c.n * 18, 0.3); stab(c.t, [m, m + 7, m + 12], 0.75, 0.32, 0.6 + c.n * 0.25); bell(c.t, m + 24, 0.5, 0.5); },
    boom: (c) => { thump(c.t, 1.15, 78, 1.1); crash(c.t, 1); },
    link: (c) => { for (const [f, v, d] of [[1975, 0.22, 0.9], [2960, 0.13, 0.6], [4180, 0.07, 0.4], [987, 0.1, 0.5]]) { const g = gain(0, ui); osc("sine", f, c.t, d, g); env(g, c.t, 0.001, v, d); g.connect(gain(0.7, wet)); } const g = gain(0, ui); noise(c.t, 0.02, filter("highpass", 4500, 1, g)); env(g, c.t, 0.001, 0.25, 0.012); thump(c.t, 0.45, 120, 0.25); },
  };
  for (const c of CUES) if (CUE[c.kind] && c.t >= 0 && P(c.t) < DURATION) CUE[c.kind]({ ...c, t: P(c.t), dur: c.dur && P(c.dur) }); else if (!CUE[c.kind]) console.warn("no sound for", c.kind);

  // ---- the bars. Bar b starts at T.plat + 2b (the intro before it has only the riser and a pad)
  const B0 = T.plat, at = (b, beat = 0) => P(B0 + b * BAR + beat * BEAT), chordAt = (b, beat) => { const c = BARS[b]; return CHORD[Array.isArray(c) ? c[beat < 2 ? 0 : 1] : c]; };
  pad(0.15, [57, 64, 69, 72], P(B0 - 0.35), 0.55);
  const build = (T.pair - B0) / BAR, drop = (T.logo - B0) / BAR, last = drop + 2, slams = (T.priv - B0) / BAR;      // bars 13, 14, 16, 12
  for (let b = 0; b < last; b++) {
    const busy = b >= (T.sound - B0) / BAR && b < slams, quiet = b === build, fin = b >= drop;
    for (let beat = 0; beat < 4; beat++) {
      const t = at(b, beat), ch = chordAt(b, beat);
      if (quiet) continue;
      if (!(b === slams && beat === 3)) kick(t, b === 0 ? 0.9 : 1);
      if (b >= 1 && (beat === 1 || beat === 3) && b !== slams) clap(t, b === 1 ? 0.8 : 1);
      if (b >= 1 && !(b === slams && beat === 3)) { hat(t + P(0.25), 1, true); hat(t + P(0.125), busy || fin ? 0.55 : 0.3); hat(t + P(0.375), busy || fin ? 0.6 : 0.34); if (!busy && !fin) hat(t, 0.4); }
      // bass on the off-beats, with a push into the next beat now and then
      if (b === 0) { bass(t, CHORD[["Am", "F", "C", "G"][beat]][0], P(0.36), 0.9); hat(t + P(0.25), 0.8, true); }
      if (b >= 1 && !(b === slams && beat === 3)) { bass(t + P(0.25), ch[0], P(0.2)); if (beat === 3 || (busy && beat === 1)) bass(t + P(0.375), ch[0] + (beat === 3 ? 7 : 12), 0.1, 0.7); else if (fin || busy) bass(t + P(0.125), ch[0], 0.09, 0.5); }
    }
    if (quiet) continue;
    // the stabs: on the first bar one for each of the four names, then a pattern of three-three-two
    if (b === 0) ["Am", "F", "C", "G"].forEach((c, i) => stab(at(0, i), CHORD[c].slice(1), 0.95, 0.34, 1.1));
    else if (b === slams) [0, 1, 2].forEach((i) => stab(at(b, i), chordAt(b, 0).slice(1), 0.95, 0.34, 1.1));
    else for (const s16 of [0, 3, 6, 10, 13]) { const beat = s16 / 4; stab(at(b) + P(s16 * 0.125), chordAt(b, beat).slice(1), s16 === 0 ? 0.8 : 0.6, 0.22, fin ? 1.2 : 0.9); }
    if (b >= 1) pad(at(b), chordAt(b, 0).slice(1, 4), P(Array.isArray(BARS[b]) ? 1 : 2), 0.3), Array.isArray(BARS[b]) && pad(at(b, 2), chordAt(b, 2).slice(1, 4), P(1), 0.3);
    // sixteenths running up and down the chord while a lot happens
    if (busy || fin) for (let i = 0; i < 16; i++) { const ch = chordAt(b, i / 4).slice(1), m = ch[[0, 1, 2, 3, 2, 1, 2, 3][i % 8]] + 12 + (i % 8 === 7 ? 12 : 0); pluck(at(b) + P(i * 0.125), m, fin ? 0.75 : 0.55); }
    // a fill into the next scene, at the end of every second bar
    if (b % 2 === 0 && b > 0 && b < slams) { snare(at(b, 3) + P(0.25), 0.6); snare(at(b, 3) + P(0.375), 0.8); }
  }
  // "only your devices.": the drums stop for a beat
  sweep(at(slams, 3), P(0.5), 3000, 300, 0.12, fx, 1.5, 0.1); pad(at(slams, 3), CHORD.Em.slice(1), P(0.4), 0.5);
  // the code: a roll that gets denser, and everything rising to the click on Allow
  { const t = at(build); CUE.riser({ t, dur: P(BAR - 0.05) }); pad(t, [45, 52, 57, 64], P(BAR - 0.2), 0.5);
    let i = 0; for (const [from, to, step] of [[0, 1, 0.25], [1, 1.5, 0.125], [1.5, 1.94, 0.0625]]) for (let x = from; x < to - 1e-6; x += step) snare(t + P(x), 0.25 + 0.5 * (i++ / 24)); }
  // the end: one chord that rings
  { const t = at(last); kick(t); thump(t, 1, 80, 1.2); crash(t, 0.9); stab(t, [48, 55, 60, 64, 67, 72], 1.1, 1.6, 1.3); pad(t, [48, 60, 64, 67, 72], DURATION - t - 0.6, 0.8); [84, 88, 91, 96].forEach((m, i) => bell(t + 0.06 + i * 0.09, m, 0.6, 1.6)); }
  // every kick pushes the music down for a moment (the pumping of a dance record)
  music.gain.setValueAtTime(1, 0);
  for (const t of kicks) { music.gain.setValueAtTime(1, Math.max(0, t - 0.005)); music.gain.linearRampToValueAtTime(0.38, t + 0.012); music.gain.setTargetAtTime(1, t + 0.05, 0.075); }
  master.gain.setValueAtTime(0.9, DURATION - 1.1); master.gain.linearRampToValueAtTime(0.0001, DURATION - 0.05);

  const buf = await ctx.startRendering();
  if (raw) return buf;
  let peak = 0; for (let ch = 0; ch < 2; ch++) { const d = buf.getChannelData(ch); for (let i = 0; i < d.length; i++) peak = Math.max(peak, Math.abs(d[i])); }
  const k = 0.7 / (peak || 1);          // (render.mjs then brings the film's sound to -14 LUFS) for (let ch = 0; ch < 2; ch++) { const d = buf.getChannelData(ch); for (let i = 0; i < d.length; i++) d[i] *= k; }
  return buf;
}
/** For render.mjs: the soundtrack as 16-bit stereo, in base64. */
async function renderAudio() {
  const buf = AUDIO || await buildAudio(), L = buf.getChannelData(0), R = buf.getChannelData(1), pcm = new Int16Array(L.length * 2);
  for (let i = 0; i < L.length; i++) { pcm[2 * i] = Math.round(clamp(L[i], -1, 1) * 32767); pcm[2 * i + 1] = Math.round(clamp(R[i], -1, 1) * 32767); }
  const bytes = new Uint8Array(pcm.buffer); let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

/** How loud the mix is before the limiter: its peak, and the share of samples above full scale. */
async function audioLevels() {
  const buf = await buildAudio(true), d = buf.getChannelData(0), e = buf.getChannelData(1); let peak = 0, over = 0, sum = 0;
  for (let i = 0; i < d.length; i++) { const v = Math.max(Math.abs(d[i]), Math.abs(e[i])); peak = Math.max(peak, v); if (v > 1) over++; sum += d[i] * d[i] + e[i] * e[i]; }
  const sec = []; for (let t = 0; t + 1 <= DURATION; t++) { let m = 0; for (let i = t * SR; i < (t + 1) * SR; i++) m = Math.max(m, Math.abs(d[i]), Math.abs(e[i])); sec.push(+m.toFixed(2)); }
  return { peak: +peak.toFixed(2), overPercent: +(100 * over / d.length).toFixed(2), rmsDb: +(10 * Math.log10(sum / (2 * d.length))).toFixed(1), peakEachSecond: sec.join(" ") };
}

// ---- what a spectrum display shows of the soundtrack (the bars of the Sound scene are the film's own music)
function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) { let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit; if (i < j) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; } }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = -TAU / len, wr = Math.cos(ang), wi = Math.sin(ang), h = len >> 1;
    for (let i = 0; i < n; i += len) for (let k = 0, cr = 1, ci = 0; k < h; k++) {
      const a = i + k, b = a + h, vr = re[b] * cr - im[b] * ci, vi = re[b] * ci + im[b] * cr;
      re[b] = re[a] - vr; im[b] = im[a] - vi; re[a] += vr; im[a] += vi;
      const t = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = t;
    }
  }
}
/** The level of `n` bands of the soundtrack (low notes first) from t0 to t1, `rate` times a second. Each is 0..1 of what that
    band does in this stretch; it rises quickly with the sound (but never in one jump) and falls back slowly, as the bars of a
    real display do. */
function spectrum(buf, t0, t1, n, { rate = 120, range = 24, rise = 8, fall = 2.4, low = 55, high = 9000 } = {}) {
  const N = 4096, half = N / 2, L = buf.getChannelData(0), R = buf.getChannelData(1), sr = buf.sampleRate;
  const win = new Float32Array(N); for (let i = 0; i < N; i++) win[i] = 0.5 - 0.5 * Math.cos(TAU * i / N);
  const edge = (i) => low * Math.pow(high / low, i / n) * N / sr;                    // where band i starts, in steps of the transform
  const re = new Float32Array(N), im = new Float32Array(N), pw = new Float32Array(half), rows = [], top = new Float32Array(n).fill(-200);
  for (let f = 0; f < Math.ceil((t1 - t0) * rate) + 2; f++) {
    const from = Math.round((t0 + f / rate) * sr) - half, row = new Float32Array(n);
    for (let i = 0; i < N; i++) { const k = from + i; re[i] = k >= 0 && k < L.length ? (L[k] + R[k]) * 0.5 * win[i] : 0; im[i] = 0; }
    fft(re, im);
    for (let k = 0; k < half; k++) pw[k] = re[k] * re[k] + im[k] * im[k];
    for (let b = 0; b < n; b++) {
      const a = edge(b), z = Math.max(edge(b + 1), a + 1); let sum = 0;
      for (let k = Math.floor(a); k < z && k < half; k++) sum += pw[k] * (Math.min(k + 1, z) - Math.max(k, a));
      row[b] = 10 * Math.log10(sum / (z - a) + 1e-12); if (row[b] > top[b]) top[b] = row[b];
    }
    rows.push(row);
  }
  rows.forEach((row, f) => { for (let b = 0; b < n; b++) { row[b] = clamp((row[b] - top[b] + range) / range); if (f) row[b] = Math.min(Math.max(row[b], rows[f - 1][b] - fall / rate), rows[f - 1][b] + rise / rate); } });
  return { t0, rate, rows, at(b, t) { const x = clamp((t - t0) * rate, 0, rows.length - 1.001), i = Math.floor(x); return lerp(rows[i][b], rows[i + 1][b], x - i); } };
}
