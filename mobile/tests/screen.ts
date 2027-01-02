// A computer's screen on the phone: the phone's side (src/core/screen.ts) against a real desktop node (src/stream.py), with stand-ins
// for Sunshine and for Moonlight inside the app. The real ones: tests.yml, "Android app".
import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import * as fs from "node:fs";
import * as net from "node:net";
import * as os from "node:os";
import * as path from "node:path";
import { webcrypto } from "node:crypto";
(globalThis as any).crypto ??= webcrypto;
import { HARNESS, PYTHON } from "./paths";
import { Node, Peer, Platform, delay } from "../src/core/node";
import { KnownScreens, Player, ScreenView } from "../src/core/screen";
import { hex, randomBytes } from "../src/core/bytes";

const T = fs.mkdtempSync(path.join(os.tmpdir(), "wlscreen")), DESK = path.join(HARNESS, "stream_desk.py"), results: boolean[] = [];
const check = (name: string, ok: unknown, info: unknown = "") => { results.push(!!ok); console.log(`${ok ? "PASS" : "FAIL"} ${name}`, info); };
const until = async (f: () => any, ms = 10000) => { const end = Date.now() + ms; while (Date.now() < end) { const v = f(); if (v) return v; await delay(50); } return null; };
const desk = spawn(PYTHON, ["-u", DESK, path.join(T, "desk")], { env: { ...process.env, LINK_HOME: path.join(T, "home"), LINK_PORT: "51570", LINK_NO_BEACON: "1", LINK_NAME: "ZZ Desk 7731" } });
const said: any[] = []; let part = "";
desk.stdout.on("data", (d) => { part += d; for (let i; (i = part.indexOf("\n")) >= 0;) { try { said.push(JSON.parse(part.slice(0, i))); } catch {} part = part.slice(i + 1); } });
desk.stderr.on("data", (d) => process.stderr.write("desk: " + d));
const tell = (what: string) => desk.stdin.write(JSON.stringify({ do: what }) + "\n"), last = () => said.filter((m) => m.ev === "state").at(-1) ?? {};

const plat: Platform = { net: { createConnection: (o, cb) => net.createConnection(o, cb) as any, createServer: (cb) => net.createServer(cb as any) as any }, os: "android", saveSettings: () => undefined, saver: null as any, soundOut: null as any, soundIn: null, log: () => undefined };
const phone = new Node({ id: hex(randomBytes(16)), name: "ZZ Phone 7731", trusted: {} as any }, plat, () => undefined);
const py = async (...a: string[]) => JSON.parse((await promisify(execFile)(PYTHON, [DESK, a[0], path.join(T, "me"), ...a.slice(1)])).stdout);
let opened: any = null, closes = 0, view: ScreenView, pairs = 0, trouble: any = null;
const player: Player = {
  display: () => ({ w: 2400, h: 1080, hz: 120, scale: 263 }), look: async (host, port, cert) => { if (trouble) throw trouble; return py("look", host, String(port), ...(cert ? [cert] : [])); },
  pair: async (host, port, digits) => { pairs++; return (await py("pair", host, String(port), digits)).cert; },
  open: async (where, how) => { if (where.app === "broken") throw new Error("no"); opened = { ...where, ...how }; }, close: () => { closes++; },
};
const known: KnownScreens = {}, stages: string[] = []; let hands = { direct: false, keys: true, pads: true };
const open = (peer: Peer, app = "Desktop") => { opened = null; stages.length = 0; view = new ScreenView(phone, peer, app, hands, player, known, () => undefined, () => stages.push(`${view?.stage ?? "busy"}: ${view?.text ?? ""}`), () => "0042"); return view; };

(async () => {
  try {
    await until(() => said.some((m) => m.ev === "ready")); await phone.start();
    const pc = await phone.probe("127.0.0.1", 51570); phone.connect(pc, true); check("paired", await until(() => pc.control));
    open(pc); check("not shared: said in words", await until(() => view.stage === "failed") && view.text.includes("doesn't share"), view.text);
    tell("share"); check("the phone hears that it's shared, with its games", await until(() => pc.screen?.games.length), pc.screen);
    const error = (code: string, message: string) => Object.assign(new Error(`Call to function 'WinlinkMoonlight.look' has been rejected.\n→ Caused by: ${message}`), { code });
    trouble = error("NO_ANSWER", "ConnectException: no"); open(pc); check("nothing answers there: the firewall", await until(() => view.stage === "failed", 20000) && view.text.includes("firewall"), view.text);
    trouble = error("MOONLIGHT", "NoSuchAlgorithmException: no such algorithm: RSA"); open(pc); check("its own fault isn't called a firewall", await until(() => view.stage === "failed", 20000) && view.text === "This phone couldn't open it (NoSuchAlgorithmException: no such algorithm: RSA).", view.text); trouble = null;
    open(pc); check("opened: getting to know each other without a word", await until(() => !view.running || view.stage === "open") && view.stage === "open", stages);
    check("Moonlight is told where and how", opened?.app === "Desktop" && opened.w % 2 === 0 && opened.w / opened.h > 1.7 && opened.kbit > 1000 && opened.id === Object.keys(known)[0], opened);
    check("the computer knows who's looking", await until(() => last().viewer), last()); await delay(5000); check("it stays open", view.stage === "open" && last().viewer);
    view.closed(); check("left on the phone: the computer hears it", await until(() => last().viewer === null || last().viewer === undefined), last()); check("and nothing is said", (view.stage as string) === "closed" && !view.text);
    open(pc, "Hades"); check("a game, and no second pairing", await until(() => view.stage === "open") && opened.app === "Hades" && pairs === 1, { pairs });
    view.closed(); tell("mute"); await delay(300); open(pc); await until(() => view.stage === "open"); view.closed(); check("a PC without speakers: after that, the phone says why it was silent", (view.stage as string) === "closed" && view.text.includes("no speakers"), view.text);
    tell("sound"); await delay(300); open(pc, "Hades"); await until(() => view.stage === "open");
    view.closed(); hands = { direct: false, keys: false, pads: true }; open(pc); await until(() => view.stage === "open"); await delay(300); check("only to watch: the computer hears what may control it", last().input?.keys === false && last().input?.pads === true, last()); view.closed(); check("which was wanted, so nothing is said", !view.text, view.text);
    hands = { direct: false, keys: true, pads: true }; tell("watch"); await delay(200); open(pc); await until(() => view.stage === "open"); view.closed(); check("the computer only lets others watch: after that, the phone says so", view.text.includes("only lets others watch"), view.text); tell("control"); await delay(200);
    open(pc, "Hades"); await until(() => view.stage === "open");
    closes = 0; tell("stop"); check("ended on the computer: the picture goes, and it's said", await until(() => view.stage === "failed") && closes > 0 && view.text.includes("closed on"), view.text);
    open(pc); await until(() => view.stage === "open"); tell("kill"); check("its program dies", await until(() => view.stage === "failed", 12000) && view.text.includes("stopped sending"), view.text);
    open(pc, "nothing like that"); check("something unknown opens the desktop", await until(() => view.stage === "open") && opened.app === "Desktop"); view.stop(); check("closed here", await until(() => view.stage === "closed" && !last().viewer), view.stage);
    open(pc); view.stop(); check("closed while it's opening", await until(() => !view.running) && !view.text, [view.stage, view.text]);
    open(pc); await until(() => view.stage === "open"); tell("unshare"); check("no longer shared: it ends", await until(() => view.stage === "failed") && view.text.includes("doesn't share"), view.text); check("and isn't offered any more", await until(() => pc.screen === null));
  } catch (e) { console.error(e); results.push(false); }
  console.log(`${results.filter(Boolean).length}/${results.length} passed`); tell("quit"); await delay(600); desk.kill(); process.exit(results.every(Boolean) ? 0 : 1);
})();
