// Another computer's screen, opened on this phone. The other side is src/stream.py, whose first lines say what the two tell each
// other. Moonlight, inside this app (modules/winlink-moonlight), shows the picture.
import type { Node, Peer } from "./node";
import type { Conn } from "./wire";

/** What a computer says about its screen while it shares it. */
export interface SharedScreen {
  games: string[];
  ready: boolean;             // false: somebody has to allow it on the computer first
}

export function cleanScreen(s: any): SharedScreen | null {
  if (!s || typeof s !== "object") return null;
  const games = (Array.isArray(s.games) ? s.games : []).filter((g: unknown): g is string => typeof g === "string" && g.length > 0).map((g: string) => g.slice(0, 80)).slice(0, 300);
  return { games, ready: s.ready !== false };
}

/** The part of the native module that's needed here (a stand-in in tests/screen.ts). Its errors have a `code`: NO_ANSWER where nothing
 *  answers, another one for what went wrong on this phone. */
export interface Player {
  display(): { w: number; h: number; hz: number; scale: number };
  look(host: string, port: number, cert: string | null): Promise<{ id: string; paired: boolean }>;
  pair(host: string, port: number, digits: string): Promise<string>;
  open(where: { host: string; port: number; cert: string; id: string; name: string; app: string },
    how: { w: number; h: number; hz: number; kbit: number; direct: boolean; buttons: boolean }): Promise<void>;
  close(): void;
}

/** What of this phone controls the computer while its screen is open: direct, a finger touches the spot itself; keys, fingers and a keyboard at
 *  all; pads, controllers. Its own keyboard, mouse and controllers always do. */
export interface Hands { direct: boolean; keys: boolean; pads: boolean }

export type ScreenStage = "busy" | "open" | "closed" | "failed";
/** Computers this phone may open: by their sending program's number. */
export type KnownScreens = Record<string, { cert: string; device: string }>;

const STILL = 4000;            // between signs of life
const GONE = 15000;            // without one for so long, the other side is gone

export class ScreenView {
  stage: ScreenStage = "busy";
  text = "Connecting…";
  picture = "";
  private note = "";           // what the computer wants to say about it
  private conn: Conn | null = null;
  private stopped = false;
  private why = "";
  private beat: ReturnType<typeof setInterval> | null = null;
  private tunnel: { close(): void } | null = null;

  constructor(private node: Node, readonly peer: Peer, readonly app: string, private hands: Hands, private player: Player,
    private known: KnownScreens, private remember: () => void, private changed: () => void, private digits: () => string) {
    void this.run();
  }

  get running() {
    return this.stage === "busy" || this.stage === "open";
  }

  /** By the person, here. */
  stop() {
    this.stopped = true;
    this.player.close();
    this.conn?.close();
  }

  /** Moonlight's picture is gone: the person left it, or it ended by itself. */
  closed() {
    if (this.stage === "open" || this.stage === "busy") this.finish(this.why && !this.stopped ? "failed" : "closed", this.why && !this.stopped ? this.why : this.stage === "open" ? this.note : "");
  }

  private say(stage: ScreenStage, text = "") {
    this.stage = stage;
    this.text = text;
    this.changed();
  }

  private finish(stage: ScreenStage, text: string) {
    if (this.beat) clearInterval(this.beat);
    this.beat = null;
    const { conn, tunnel } = this;
    this.conn = this.tunnel = null;
    conn?.close();
    tunnel?.close();
    this.say(stage, text);
  }

  private async run() {
    const name = this.peer.name;
    try {
      this.say("busy", `Asking ${name}…`);
      const conn = (this.conn = await this.node.dial(this.peer, "screen"));
      if (this.stopped) throw new Error("stopped");
      conn.setTimeout(20000);                    // (it says every few seconds that it's still at it)
      const mine = this.player.display();
      const ts = conn.route === "tailscale" && this.node.tailnet?.up ? this.node.tailnet : null;      // the built-in one
      await conn.sendJson({ want: "open", app: this.app, screen: mine, mode: "auto", link: { mbit: null, stalls: 0, wifi: true }, tunes: {},
        input: { keys: this.hands.keys, pads: this.hands.pads },
        ...(ts ? { ts: ts.ip ?? null } : {}) });
      const there = await this.answer(conn, "ok");
      const port = Number(there.port), id = String(there.id), p = there.picture ?? {};
      this.note = typeof there.note === "string" ? there.note.slice(0, 200) : this.hands.keys && there.input?.keys === false ? `${name} only lets others watch.` : "";
      const [w, h, hz, kbit] = [p.w, p.h, p.hz, p.kbit].map(Number);
      if (![port, w, h, hz, kbit].every((n) => Number.isInteger(n) && n > 0)) throw new Said("that didn't make sense. Update WinLink on both");
      if (ts?.screenView) this.tunnel = await ts.screenView(conn.addr, port);           // (Moonlight can't see it: its helper carries what the two send each other)
      const host = ts ? "127.0.0.1" : await this.reach(conn, there, port, id);
      let cert = this.known[id]?.cert ?? null;
      if (!cert || !(await this.player.look(host, port, cert)).paired) {
        this.say("busy", `Getting to know ${name}…`);
        const digits = this.digits();
        await conn.sendJson({ pair: digits });
        cert = await this.player.pair(host, port, digits);
        if (!(await this.answer(conn, "paired")).paired) throw new Said(`${name} didn't let this phone in. Try again`);
        this.known[id] = { cert, device: this.peer.id };
        this.remember();
      }
      await conn.sendJson({ go: true });
      await this.answer(conn, "ready");
      if (this.stopped) throw new Error("stopped");
      this.picture = `${w} × ${h}, ${hz} Hz`;
      this.say("busy", "Opening…");
      await this.player.open({ host, port, cert, id, name, app: String(there.app || "Desktop") }, { w, h, hz, kbit, direct: this.hands.direct, buttons: false });
      this.say("open");
      conn.setTimeout(GONE);
      this.beat = setInterval(() => void conn.sendJson({ still: 1 }).catch(() => undefined), STILL);
      for (;;) {
        const msg = await conn.recvJson();
        if (typeof msg.bye === "string") {
          this.why = msg.bye.slice(0, 200) + ".";
          break;
        }
      }
      this.player.close();
      this.closed();
    } catch (e) {
      if (!this.running) return;
      if (this.stage === "open") {               // the link broke; the picture can't go on without it
        this.why = `The connection to ${name} broke.`;
        this.player.close();
        return this.closed();
      }
      this.player.close();
      const text = e instanceof Said ? e.message : ownFault(e) ? this.fault(e) : `${name} can't be reached right now`;
      this.finish(this.stopped ? "closed" : "failed", this.stopped ? "" : text[0].toUpperCase() + text.slice(1) + (/[.?!]$/.test(text) ? "" : "."));
    }
  }

  /** The next line that has it; on the way there it may say what takes so long. */
  private async answer(conn: Conn, what: string): Promise<any> {
    for (;;) {
      const msg = await conn.recvJson();
      if (typeof msg.bye === "string") throw new Said(msg.bye.slice(0, 200));
      if (typeof msg.wait === "string") this.say("busy", msg.wait.slice(0, 120));
      else if (what in msg) {
        if (what === "ok" && !msg.ok) throw new Said(String(msg.error || "it said no").slice(0, 240));
        return msg;
      }
    }
  }

  /** Where the sending program answers: where this link goes, or another address of that computer. */
  private async reach(conn: Conn, there: any, port: number, id: string): Promise<string> {
    const all = [conn.addr, ...(Array.isArray(there.addresses) ? there.addresses : [])]
      .map((a) => String(a).replace(/^::ffff:/, "")).filter((a) => /^\d{1,3}(\.\d{1,3}){3}$/.test(a));
    let fault: unknown = null;
    for (const host of new Set(all)) {
      try {
        if ((await this.player.look(host, port, null)).id.toLowerCase() === id.toLowerCase()) return host;
      } catch (e) {
        if (ownFault(e)) fault ??= e;            // (the next one; but if none works, it isn't a firewall's fault)
      }
    }
    throw fault ?? new Said(`${this.peer.name}'s firewall doesn't let the picture through`);
  }

  /** What nobody expected, with Moonlight's own words: whoever reports it has something to report. */
  private fault(e: any): string {
    if (e.code === "NOT_PAIRED") return `${this.peer.name} and this phone didn't get to know each other. Try again`;
    if (e.code === "NO_APP") return `${this.peer.name} has nothing to open`;
    return `this phone couldn't open it (${String(e.message).split("Caused by: ").at(-1)!.trim().slice(0, 160)})`;
  }
}

/** Did it go wrong on this phone, and not on the way to that computer? */
const ownFault = (e: any) => /^(MOONLIGHT|NOT_PAIRED|NO_APP|ERR_)/.test(String(e?.code ?? ""));

/** In words for the person. */
class Said extends Error {}
