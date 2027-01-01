#!/usr/bin/env node
// Turns promo.html into a video, with what's already on a Mac plus ffmpeg: a headless Chrome draws every frame
// (several times a little apart where things move fast, added up in linear light: real motion blur), the page
// computes its own soundtrack, and ffmpeg encodes both. No npm packages.
//
//   node render.mjs                      the film: winlink-promo.mp4, 1920x1080, 60 frames a second (--jobs 1: one piece at a time)
//   node render.mjs --draft              a quick look: half size, 30 frames a second, no blur
//   node render.mjs --from 6 --to 10     only a part (seconds of the finished film)
//   node render.mjs --still 2.1,2.35     single frames as PNG (into --out, a folder)
//   node render.mjs --sheet 0:6:0.25     a contact sheet of frames from:to:step (into --out, a .jpg)
//   node render.mjs --watch              serve the page to watch it in a browser
//   node render.mjs --audio              only the soundtrack (winlink-promo.wav)
//
// Chrome: $CHROME, or Playwright's headless shell if there is one, or Google Chrome.
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => process.exit(1));          // stopped half way: still tidy up (see the "exit" handlers)
const argv = process.argv.slice(2);
const flag = (n) => argv.includes("--" + n);
const opt = (n, d) => { const i = argv.indexOf("--" + n); return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : d; };

// ---------------------------------------------------------------- the page, served from here
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml", ".ttf": "font/ttf", ".ttc": "font/collection", ".wav": "audio/wav" };
function serve(port = 0) {
  const server = http.createServer((q, r) => {
    const url = decodeURIComponent(q.url.split("?")[0]);
    let file;
    const font = /^\/sysfonts\/([\w .-]+\.tt[fc])$/.exec(url);           // the Mac's own fonts, not copied into the project
    if (font) file = ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts"].map((d) => path.join(d, font[1])).find((f) => fs.existsSync(f));
    else { file = path.join(HERE, path.normalize(url === "/" ? "/promo.html" : url)); if (!file.startsWith(HERE)) file = null; }
    if (!file || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { r.writeHead(404); return r.end(); }
    r.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream", "cache-control": "no-store" });
    r.end(fs.readFileSync(file));
  });
  return new Promise((res) => server.listen(port, "127.0.0.1", () => res({ server, url: `http://127.0.0.1:${server.address().port}/promo.html` })));
}

// ---------------------------------------------------------------- Chrome, by its DevTools protocol
function findChrome() {
  if (process.env.CHROME) return [process.env.CHROME, []];
  const cache = path.join(os.homedir(), "Library/Caches/ms-playwright");
  if (fs.existsSync(cache)) for (const d of fs.readdirSync(cache).filter((n) => n.startsWith("chromium_headless_shell")).sort().reverse()) {
    const inner = fs.readdirSync(path.join(cache, d)).map((n) => path.join(cache, d, n, "chrome-headless-shell")).find((f) => fs.existsSync(f));
    if (inner) return [inner, []];
  }
  const app = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
  if (fs.existsSync(app)) return [app, ["--headless=new"]];
  throw new Error("No Chrome found. Install Google Chrome, or set CHROME to a Chromium program.");
}
async function launch(width, height, scale) {
  const [chrome, extra] = findChrome();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "winlink-promo-"));
  const proc = spawn(chrome, [...extra, "--remote-debugging-port=0", `--user-data-dir=${dir}`, "--hide-scrollbars", `--window-size=${width},${height}`,
    "--force-device-scale-factor=1", "--no-first-run", "--no-default-browser-check", "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    "--autoplay-policy=no-user-gesture-required", "--mute-audio", "about:blank"], { stdio: ["ignore", "ignore", "pipe"], detached: true });
  // Chrome is several programs; they go together (one left alone would write into the folder again), then the folder
  const stop = () => { try { process.kill(-proc.pid, "SIGKILL"); } catch {} try { fs.rmSync(dir, { recursive: true, force: true, maxRetries: 8, retryDelay: 80 }); } catch {} };
  process.on("exit", stop);          // also when something fails half way
  let err = "";
  const wsUrl = await new Promise((res, rej) => {
    const to = setTimeout(() => rej(new Error("Chrome did not start: " + err)), 20000);
    proc.stderr.on("data", (d) => { err += d; const m = /DevTools listening on (ws:\/\/\S+)/.exec(err); if (m) { clearTimeout(to); res(m[1]); } });
    proc.on("exit", (c) => rej(new Error(`Chrome ended (${c}): ${err}`)));
  });
  const targets = await (await fetch(`http://127.0.0.1:${new URL(wsUrl).port}/json/list`)).json();
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = () => j(new Error("no connection to Chrome")); });
  let id = 0; const waiting = new Map(), listeners = new Map();
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id) { const w = waiting.get(m.id); waiting.delete(m.id); m.error ? w.rej(new Error(m.error.message)) : w.res(m.result); }
    else (listeners.get(m.method) || []).forEach((f) => f(m.params));
  };
  const send = (method, params = {}) => new Promise((res, rej) => { waiting.set(++id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
  const on = (method, f) => listeners.set(method, [...(listeners.get(method) || []), f]);
  const evaluate = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error("in the page: " + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  };
  const close = () => { try { ws.close(); } catch {} stop(); };
  await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable");
  on("Runtime.exceptionThrown", (p) => console.error("page error:", p.exceptionDetails.exception?.description || p.exceptionDetails.text));
  on("Runtime.consoleAPICalled", (p) => { if (p.type === "error" || p.type === "warning") console.error("page:", p.args.map((a) => a.value ?? a.description).join(" ")); });
  on("Log.entryAdded", (p) => { if (p.entry.level === "error") console.error("page:", p.entry.text, p.entry.url || ""); });
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile: false });
  return { send, on, evaluate, close };
}
async function open(scale = 1) {
  const { server, url } = await serve();
  const c = await launch(1920, 1080, scale);
  const loaded = new Promise((r) => c.on("Page.loadEventFired", r));
  await c.send("Page.navigate", { url: url + "?render" });
  await loaded;
  const info = await c.evaluate("window.ready");
  const shot = async (t) => {
    await c.evaluate(`seek(${t})`);
    return Buffer.from((await c.send("Page.captureScreenshot", { format: "png", optimizeForSpeed: true })).data, "base64");
  };
  return { ...c, info, shot, end: () => { c.close(); server.close(); } };
}

// ---------------------------------------------------------------- pictures: PNG to pixels, and adding frames up
function decodePNG(buf) {
  let p = 8, w = 0, h = 0, bpp = 0; const parts = [];
  while (p < buf.length) {
    const len = buf.readUInt32BE(p), type = buf.toString("latin1", p + 4, p + 8);
    if (type === "IHDR") {
      w = buf.readUInt32BE(p + 8); h = buf.readUInt32BE(p + 12);
      const depth = buf[p + 16], ct = buf[p + 17], lace = buf[p + 20];
      if (depth !== 8 || lace || (ct !== 2 && ct !== 6)) throw new Error(`PNG of a kind this doesn't read (${depth} bit, colour type ${ct})`);
      bpp = ct === 6 ? 4 : 3;
    } else if (type === "IDAT") parts.push(buf.subarray(p + 8, p + 8 + len));
    else if (type === "IEND") break;
    p += 12 + len;
  }
  const raw = zlib.inflateSync(parts.length === 1 ? parts[0] : Buffer.concat(parts)), stride = w * bpp, out = Buffer.allocUnsafe(h * stride);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], src = y * (stride + 1) + 1, dst = y * stride, up = dst - stride;
    if (f === 0) raw.copy(out, dst, src, src + stride);
    else if (f === 1) { for (let i = 0; i < bpp; i++) out[dst + i] = raw[src + i]; for (let i = bpp; i < stride; i++) out[dst + i] = (raw[src + i] + out[dst + i - bpp]) & 255; }
    else if (f === 2) { if (!y) raw.copy(out, dst, src, src + stride); else for (let i = 0; i < stride; i++) out[dst + i] = (raw[src + i] + out[up + i]) & 255; }
    else if (f === 3) for (let i = 0; i < stride; i++) out[dst + i] = (raw[src + i] + (((i >= bpp ? out[dst + i - bpp] : 0) + (y ? out[up + i] : 0)) >> 1)) & 255;
    else if (f === 4) for (let i = 0; i < stride; i++) {
      const a = i >= bpp ? out[dst + i - bpp] : 0, b = y ? out[up + i] : 0, c = i >= bpp && y ? out[up + i - bpp] : 0;
      const pa = Math.abs(b - c), pb = Math.abs(a - c), pc = Math.abs(a + b - 2 * c);
      out[dst + i] = (raw[src + i] + (pa <= pb && pa <= pc ? a : pb <= pc ? b : c)) & 255;
    } else throw new Error("PNG: unknown filter " + f);
  }
  return { w, h, bpp, data: out };
}
const LIN = new Float32Array(256), TO8 = new Uint8Array(65536);          // sRGB to light and back, so blur adds up as light does
for (let i = 0; i < 256; i++) { const v = i / 255; LIN[i] = v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }
for (let i = 0; i < 65536; i++) { const v = i / 65535; TO8[i] = Math.round(255 * (v <= 0.0031308 ? v * 12.92 : 1.055 * Math.pow(v, 1 / 2.4) - 0.055)); }
function toRGB(img) {
  if (img.bpp === 3) return img.data;
  const n = img.w * img.h, d = img.data, out = Buffer.allocUnsafe(n * 3);
  for (let i = 0, j = 0, k = 0; i < n; i++, j += 3, k += 4) { out[j] = d[k]; out[j + 1] = d[k + 1]; out[j + 2] = d[k + 2]; }
  return out;
}
function addUp(acc, img) {
  const n = img.w * img.h, d = img.data, b = img.bpp;
  for (let i = 0, j = 0, k = 0; i < n; i++, j += 3, k += b) { acc[j] += LIN[d[k]]; acc[j + 1] += LIN[d[k + 1]]; acc[j + 2] += LIN[d[k + 2]]; }
}
function average(acc, count) {
  const out = Buffer.allocUnsafe(acc.length), k = 65535 / count;
  for (let i = 0; i < acc.length; i++) out[i] = TO8[(acc[i] * k + 0.5) | 0];
  return out;
}

// ---------------------------------------------------------------- what to do
const run = (cmd, args, input, keep) => new Promise((res, rej) => {
  const p = spawn(cmd, args, { stdio: [input ? "pipe" : "ignore", "ignore", "pipe"] }); let err = "";
  p.stderr.on("data", (d) => { err += d; if (!keep && err.length > 20000) err = err.slice(-10000); });
  p.on("exit", (c) => (c ? rej(new Error(`${cmd} failed:\n${err.slice(-1500)}`)) : res(err)));
  if (input) Promise.resolve(input(p.stdin)).catch((e) => { p.kill(); rej(e); });
});
function wav(pcm, rate) {
  const h = Buffer.alloc(44);
  h.write("RIFF", 0); h.writeUInt32LE(36 + pcm.length, 4); h.write("WAVEfmt ", 8); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(2, 22);
  h.writeUInt32LE(rate, 24); h.writeUInt32LE(rate * 4, 28); h.writeUInt16LE(4, 32); h.writeUInt16LE(16, 34); h.write("data", 36); h.writeUInt32LE(pcm.length, 40);
  return Buffer.concat([h, pcm]);
}
async function soundtrack(page, file) {
  const n = await page.evaluate("renderAudio().then((a) => { window._pcm = a; return a ? a.length : 0; })");
  if (!n) return null;
  const parts = [];
  for (let i = 0; i < n; i += 3 << 20) parts.push(Buffer.from(await page.evaluate(`_pcm.slice(${i}, ${i + (3 << 20)})`), "base64"));
  const pcm = Buffer.concat(parts), raw = file + ".raw.wav";
  fs.writeFileSync(raw, wav(pcm, 48000));
  // as loud as films on the web are: -14 LUFS, and no peak above -1 dB
  const report = await run("ffmpeg", ["-hide_banner", "-nostats", "-i", raw, "-af", "ebur128=peak=true", "-f", "null", "-"], null, true);
  const loud = +(/Integrated loudness:\s+I:\s+(-?[\d.]+) LUFS/.exec(report) || [])[1], peak = +(/True peak:\s+Peak:\s+(-?[\d.]+) dBFS/.exec(report) || [])[1];
  const up = Number.isFinite(loud) ? Math.min(-14 - loud, Number.isFinite(peak) ? -1 - peak : 0) : 0;
  await run("ffmpeg", ["-v", "error", "-y", "-i", raw, "-af", `volume=${up.toFixed(2)}dB`, "-c:a", "pcm_s16le", file]);
  fs.rmSync(raw, { force: true });
  console.log(`soundtrack: ${loud} LUFS, peak ${peak} dB, changed by ${up.toFixed(1)} dB`);
  return file;
}

if (flag("watch")) {
  const { url } = await serve(+opt("port", 8765));
  console.log(`Open ${url} in Chrome. Space plays or pauses, the arrow keys step, 0 goes back to the start. Ctrl+C here to stop.`);
} else if (opt("still")) {
  const page = await open(+opt("scale", 1)), dir = opt("out", "stills"); fs.mkdirSync(dir, { recursive: true });
  for (const t of opt("still").split(",").map(Number)) { const f = path.join(dir, `t${t.toFixed(3)}.png`); fs.writeFileSync(f, await page.shot(t)); console.log(f); }
  page.end();
} else if (opt("sheet")) {
  const [a, b, step] = opt("sheet").split(":").map(Number), out = opt("out", "sheet.jpg"), cols = +opt("cols", 4), wide = +opt("wide", 480);
  const page = await open(+opt("scale", 0.5)); await page.evaluate("stamp(true)");
  const times = []; for (let t = a; t < b - 1e-9; t += step) times.push(+t.toFixed(4));
  // (as pixels, not as PNGs: Chrome writes some with and some without transparency, and ffmpeg starts the sheet afresh when that changes)
  const first = decodePNG(await page.shot(times[0])), kinds = {};
  await run("ffmpeg", ["-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", `${first.w}x${first.h}`, "-i", "-", "-vf", `scale=${wide}:-2,tile=${cols}x${Math.ceil(times.length / cols)}:padding=4:color=0x444444`, "-frames:v", "1", "-update", "1", "-q:v", "3", out],
    async (stdin) => { for (const t of times) { const img = decodePNG(await page.shot(t)); kinds[img.bpp] = (kinds[img.bpp] || 0) + 1; if (!stdin.write(toRGB(img))) await new Promise((r) => stdin.once("drain", r)); } stdin.end(); });
  if (flag("kinds")) console.log("bytes a pixel:", kinds);
  console.log(`${out}: ${times.length} frames, ${times[0]} to ${times[times.length - 1]} s`);
  page.end();
} else if (opt("eval")) {              // for looking into the page: --eval "expression" [--at seconds]
  const page = await open(); await page.evaluate(`seek(${+opt("at", 0)})`); console.log(await page.evaluate(opt("eval"))); page.end();
} else if (flag("plan")) {            // how many drawings a render takes, for a given --blur (the most samples a frame gets)
  const page = await open(), fps = +opt("fps", 60), shutter = +opt("shutter", 0.9), dur = page.info.duration; let hist = {};
  for (let f = 0; f < Math.round(dur * fps); f++) { const far = await page.evaluate(`motion(${f / fps}, ${shutter / fps})`), k = far < 1.5 ? 0 : Math.ceil(far / 2.5); hist[k] = (hist[k] || 0) + 1; }
  for (const most of [16, 24, 32, 48, 64, 96]) { let n = 0; for (const k in hist) n += hist[k] * Math.max(1, Math.min(most, Math.max(2, +k))); console.log(`--blur ${most}: ${n} drawings`); }
  const still = hist[0] || 0, all = Object.values(hist).reduce((a, b) => a + b, 0); console.log(`${still} of ${all} frames have nothing moving; ${Object.entries(hist).filter(([k]) => +k > 24).reduce((a, [, v]) => a + v, 0)} move more than 60 pixels`);
  page.end();
} else if (flag("levels")) {          // how loud the mix is before its limiter (see audioLevels in audio.js)
  const page = await open(); console.log(await page.evaluate("audioLevels()")); page.end();
} else if (flag("audio")) {
  const page = await open(); console.log(await soundtrack(page, opt("out", path.join(HERE, "winlink-promo.wav"))) || "the page has no soundtrack"); page.end();
} else {
  const draft = flag("draft"), fps = +opt("fps", draft ? 30 : 60), scale = +opt("scale", draft ? 0.5 : 1), most = +opt("blur", draft ? 1 : 64), shutter = +opt("shutter", 0.9), crf = opt("crf", draft ? "20" : "15");
  const part = flag("part"), whole = !part && !opt("from") && !opt("to");
  const jobs = +opt("jobs", whole && !draft ? Math.max(1, Math.min(4, Math.floor(os.cpus().length / 2.5))) : 1);
  const page = await open(scale), dur = page.info.duration, from = +opt("from", 0), to = Math.min(+opt("to", dur), dur);
  const out = opt("out", path.join(HERE, draft ? "draft.mp4" : "winlink-promo.mp4")), w = Math.round(1920 * scale), h = Math.round(1080 * scale), frames = Math.round((to - from) * fps);
  const audio = flag("silent") ? null : await soundtrack(page, path.join(os.tmpdir(), `winlink-promo-${process.pid}.wav`));
  if (audio) process.on("exit", () => fs.rmSync(audio, { force: true }));
  const encode = ["-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p", "-c:v", "libx264", "-preset", draft ? "veryfast" : "slow",
    "-crf", crf, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"];
  const sound = audio ? ["-ss", String(from), "-t", String(to - from), "-i", audio] : [], soundOut = audio ? ["-c:a", "aac", "-b:a", "256k", "-shortest"] : [];
  const started = Date.now(), seconds = () => ((Date.now() - started) / 1000).toFixed(0);
  if (jobs > 1 && frames > fps * 8) {
    // Several at once: the film in pieces of about four seconds, each drawn and encoded by its own copy of this program
    // (a frame depends on nothing but its time, so the pieces are exactly what one run would make), then joined.
    page.end();
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "winlink-promo-parts-")), count = Math.ceil(frames / (fps * 4)), parts = [], running = new Set();
    for (let i = 0; i < count; i++) { const a = Math.round(i * frames / count), b = Math.round((i + 1) * frames / count); parts.push({ a, b, file: path.join(dir, `${String(i).padStart(3, "0")}.mp4`), done: 0, drawn: 0 }); }
    const show = () => process.stdout.write(`\r${(100 * parts.reduce((n, p) => n + p.done, 0) / frames).toFixed(0).padStart(3)}%  ${parts.reduce((n, p) => n + p.done, 0)} of ${frames} frames, ${parts.reduce((n, p) => n + p.drawn, 0)} drawn, ${jobs} at once, ${seconds()} s   `);
    const one = (p) => new Promise((res, rej) => {
      const c = spawn(process.execPath, [fileURLToPath(import.meta.url), "--part", "--silent", "--from", String(from + p.a / fps), "--to", String(from + p.b / fps), "--out", p.file,
        "--fps", String(fps), "--scale", String(scale), "--blur", String(most), "--shutter", String(shutter), "--crf", crf, ...(draft ? ["--draft"] : [])], { stdio: ["ignore", "pipe", "pipe"] });
      let err = ""; running.add(c);
      c.stdout.on("data", (d) => { const m = [...String(d).matchAll(/frame (\d+) of \d+, (\d+) drawn/g)].pop(); if (m) { p.done = +m[1]; p.drawn = +m[2]; } });
      c.stderr.on("data", (d) => (err += d));
      c.on("exit", (code) => { running.delete(c); if (code) rej(new Error(`a piece failed (${(from + p.a / fps).toFixed(2)} s on):\n${err.slice(-1200)}`)); else { p.done = p.b - p.a; res(); } });
    });
    const ticker = setInterval(show, 1000); let next = 0;
    try {
      await Promise.all(Array.from({ length: jobs }, async () => { while (next < parts.length) await one(parts[next++]); }));
      clearInterval(ticker); show();
      const list = path.join(dir, "list.txt"); fs.writeFileSync(list, parts.map((p) => `file '${p.file}'\nduration ${(p.b - p.a) / fps}\n`).join(""));
      await run("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", list, ...sound, "-c:v", "copy", ...soundOut, "-movflags", "+faststart", out]);
    } finally { clearInterval(ticker); for (const c of running) c.kill(); fs.rmSync(dir, { recursive: true, force: true }); if (audio) fs.rmSync(audio, { force: true }); }
  } else {
    const args = ["-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", `${w}x${h}`, "-r", String(fps), "-i", "-", ...sound, ...encode, ...soundOut, ...(part ? ["-f", "mp4"] : ["-movflags", "+faststart"]), out];
    let shots = 0;
    await run("ffmpeg", args, async (stdin) => {
      const write = (b) => new Promise((r) => (stdin.write(b) ? r() : stdin.once("drain", r)));
      for (let f = 0; f < frames; f++) {
        const t = from + f / fps;
        // more samples the further things move in this frame: about one for every 2.5 pixels
        const far = most > 1 ? await page.evaluate(`motion(${t}, ${shutter / fps})`) : 0;
        const n = far < 1.5 ? 1 : Math.min(most, Math.max(2, Math.ceil(far / 2.5)));
        if (n === 1) await write(toRGB(decodePNG(await page.shot(t))));
        else {
          const acc = new Float32Array(w * h * 3);
          let next = page.shot(t + (0.5 / n) * shutter / fps);
          for (let i = 0; i < n; i++) {
            const png = await next;
            if (i + 1 < n) next = page.shot(t + ((i + 1.5) / n) * shutter / fps);          // Chrome draws the next while this one is added
            addUp(acc, decodePNG(png));
          }
          await write(average(acc, n));
        }
        shots += n;
        if (f % 10 === 0 || f === frames - 1) process.stdout.write(`\r${(100 * (f + 1) / frames).toFixed(0).padStart(3)}%  frame ${f + 1} of ${frames}, ${shots} drawn, ${seconds()} s   `);
      }
      stdin.end();
    });
    if (audio) fs.rmSync(audio, { force: true });
    page.end();
  }
  if (!part) console.log(`\n${out}  (${(fs.statSync(out).size / 1e6).toFixed(1)} MB, ${seconds()} s)`);
}
