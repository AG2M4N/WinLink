"use strict";
// Builds the scenes once the fonts are there (text is measured while building). For render.mjs that's all;
// opened by a person, the film also plays here, with its sound.
const RENDER = location.search.includes("render");
let stampEl = null;
function stamp(on) {                                   // the time in a corner, for contact sheets
  if (on && !stampEl) { stampEl = el(`<div style="position:absolute;left:0;top:0;z-index:99;background:#000;color:#fff;font:700 44px/1.3 Menlo,monospace;padding:2px 14px"></div>`); stage().append(stampEl); }
  const inner = seek; window.seek = (t) => { inner(t); if (stampEl) stampEl.textContent = t.toFixed(2); };
}
window.ready = (async () => {
  await Promise.all(["500 90px NY", "italic 500 90px NY", "700 90px Mono", "500 90px 'Avenir Next'", "600 90px 'Avenir Next'", "700 90px 'Avenir Next'", "900 90px 'Avenir Next'"].map((f) => document.fonts.load(f)));
  buildScenes();
  AUDIO = await buildAudio();                    // (after the scenes: they say which sounds come when)
  for (const f of WITH_AUDIO) f(AUDIO);
  finish(); seek(0);
  if (!RENDER) play();
  return { duration: DURATION, cues: CUES.length };
})();

async function play() {
  const bar = document.getElementById("bar"), hint = document.getElementById("hint");
  const fit = () => { const k = Math.min(innerWidth / W, innerHeight / H); stage().style.transform = `translate(${(innerWidth - W * k) / 2}px, ${(innerHeight - H * k) / 2}px) scale(${k})`; };
  addEventListener("resize", fit); fit();
  let t = 0, playing = false, ctx = null, src = null, buf = null, base = 0;
  const show = () => { seek(Math.min(t, DURATION - 1e-3)); bar.style.width = (100 * t / DURATION) + "%"; hint.textContent = playing ? "" : `${t.toFixed(2)} s · space: play · ← →: step (shift: a second) · 0: start`; };
  const stop = () => { playing = false; try { src && src.stop(); } catch {} src = null; show(); };
  const start = async () => {
    if (t >= DURATION - 0.05) t = 0;
    ctx = ctx || new AudioContext({ sampleRate: 48000 });
    buf = buf || AUDIO;
    await ctx.resume();
    if (buf) { src = ctx.createBufferSource(); src.buffer = buf; src.connect(ctx.destination); src.start(0, t); }
    base = ctx.currentTime - t; playing = true;
    const tick = () => { if (!playing) return; t = ctx.currentTime - base; if (t >= DURATION) { t = DURATION; return stop(); } show(); requestAnimationFrame(tick); };
    tick();
  };
  addEventListener("keydown", (e) => {
    if (e.key === " ") { e.preventDefault(); playing ? stop() : start(); }
    else if (e.key === "ArrowRight" || e.key === "ArrowLeft") { if (playing) stop(); t = clamp(t + (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 1 : 1 / 30), 0, DURATION); show(); }
    else if (e.key === "0") { if (playing) stop(); t = 0; show(); }
  });
  stage().addEventListener("click", () => (playing ? stop() : start()));
  show();
}
