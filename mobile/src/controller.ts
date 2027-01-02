// Runs WinLink on the phone: the protocol node, Bonjour discovery, the background service,
// clipboard, shared files and sound. The screens read `snapshot()` and call the actions here.
import * as Clipboard from "expo-clipboard";
import { AppState, Linking, PermissionsAndroid, Platform as RN } from "react-native";
import Zeroconf from "react-native-zeroconf";
import Moonlight from "../modules/winlink-moonlight";
import Native from "../modules/winlink-native";
import { Anywhere, AnywhereView } from "./anywhere";
import { Batch, Node, NodeEvent, Peer, PORT, SoundSender } from "./core/node";
import { ScreenStage, ScreenView } from "./core/screen";
import { setOnScreen } from "./core/wire";
import { PhoneUpdates, UpdateView } from "./updates";
import { runDue } from "./bgtimers";
import { randomBytes } from "./core/bytes";
import { AppSettings, ReceivedFile, fileSource, loadSettings, logLines, platform, saveSettings, soundStats } from "./platform";

export interface DeviceView {
  id: string;
  name: string;
  os: string;
  state: "on" | "connecting" | "pairing" | "available" | "away";
  route: string | null;
  trusted: boolean;
  anywhere: boolean;          // it told us its Tailscale address, so it's reachable from other networks
  code: string | null;
  error: string;
  /** It shares its screen, and this app can show it: the games there, and whether it's ready. */
  screen: { games: string[]; ready: boolean } | null;
}

/** A computer's screen that's being opened on this phone, or is open, or wasn't. */
export interface OpenScreenView {
  id: string;
  name: string;
  app: string;
  stage: ScreenStage;
  text: string;
}

export interface TransferView {
  key: string;
  dir: "in" | "out";
  name: string;
  peer: string;
  state: Batch["state"];
  frac: number;
  files: string;
  error: string | null;
}

export interface Snapshot {
  ready: boolean;
  me: { name: string; os: string };
  devices: DeviceView[];
  transfers: TransferView[];
  received: ReceivedFile[];
  clipboard: { enabled: boolean; history: ClipItem[] };
  sound: {
    canShare: boolean;
    sharing: boolean;
    shareText: string;
    shareTone: "good" | "bad" | "muted";
    target: string | null;
    playingFrom: string | null;
    playingInfo: string;
    latency: AppSettings["latency"];
    volume: number;
  };
  keepAlive: boolean;
  background: { unrestricted: boolean; running: boolean } | null;    // Android only
  autoClip: AutoClipView | null;                                      // Android only
  trackpad: { id: string; name: string; on: boolean } | null;         // the computer the trackpad drives
  remote: RemoteView | null;                                          // Android only
  tailscale: TailscaleView;
  anywhere: AnywhereView | null;
  notice: { text: string; at: number } | null;
  update: UpdateView | null;                                         // Android release builds
  printers: PrinterView[];                                           // computers' printers
  screen: OpenScreenView | null;
  screenTouch: AppSettings["screenTouch"];
  screenPads: boolean;
}

/** A computer's mouse and keyboard on this phone (WinLink's accessibility service). */
export interface RemoteView {
  available: boolean;     // false: WinLink-Basic.apk, which leaves this out
  on: boolean;            // the service is running
  enabled: boolean;       // turned on in Settings (it may still be starting)
  keyboard: boolean;      // Android 13+: types like a real keyboard
  from: string | null;    // the computer whose mouse and keyboard it has right now
}

/** "Send copies automatically": on, and which of its two permissions the person has given. */
export interface AutoClipView {
  on: boolean;
  logs: boolean;        // READ_LOGS, given once over ADB
  overlay: boolean;     // display over other apps, given in Settings
  running: boolean;
  paused: boolean;      // Android ended the log reader: waiting for WinLink to be opened
  refused: boolean;     // Android's "read the device logs?" prompt wasn't allowed
  mode: "auto" | "bubble" | null;   // send every copy, or show a "Send to PC" button; null: iPhone
  pkg: string;
}

export interface PrinterView {
  peer: string;
  peerName: string;
  name: string;
  default: boolean;
}

export interface TailscaleView {
  installed: boolean | null;    // null: can't tell (iPhone)
  on: boolean;
  ips: string[];
}

export interface ClipItem {
  id: number;
  dir: "in" | "out";
  text: string;
  peer: string;
  at: number;
}

const LATENCY_MS: Record<string, number | null> = { auto: null, lowest: 20, low: 50, balanced: 120, smooth: 300 };

class Controller {
  node: Node | null = null;
  settings: AppSettings | null = null;
  private zc: Zeroconf | null = null;
  private announced: string | null = null;      // name and port last announced with Bonjour
  private announcedAs: string | null = null;    // the Bonjour name it went out under
  private listeners = new Set<() => void>();
  private clipHistory: ClipItem[] = [];
  private clipNext = 0;
  private sender: SoundSender | null = null;
  private soundText = "";
  private soundTone: "good" | "bad" | "muted" = "muted";
  private soundSharing = false;
  private playingInfo = "";
  private notice: Snapshot["notice"] = null;
  readonly updates = new PhoneUpdates(() => this.changed());
  private bonjourNames = new Map<string, string>();    // service name -> device id
  private dirtyTimer: ReturnType<typeof setTimeout> | null = null;
  private keepAliveOn = false;
  private tailscale: TailscaleView = { installed: null, on: false, ips: [] };
  private anywhere: Anywhere | null = null;
  private soundCheck: ReturnType<typeof setInterval> | null = null;
  private keepAliveText = "";
  private waiting: boolean | null = null;
  private delayTick: ReturnType<typeof setInterval> | null = null;
  private screen: ScreenView | null = null;
  private screenClosed: { remove(): void } | null = null;

  private background(): Snapshot["background"] {
    if (RN.OS !== "android") return null;
    const b = Native.backgroundStatus();
    return { unrestricted: b.unrestricted, running: b.serviceRunning };
  }

  private autoClipCache: AutoClipView | null = null;
  private autoClipAt = 0;

  /** Asked at most every few seconds (it also starts or stops the watcher to match). */
  private autoClip(): AutoClipView | null {
    if (RN.OS !== "android") return null;
    if (Date.now() - this.autoClipAt < 3000) return this.autoClipCache;
    this.autoClipAt = Date.now();
    try {
      const a = Native.autoClipStatus();
      this.autoClipCache = { on: a.on, logs: a.logs, overlay: a.overlay, running: a.running,
        paused: !!a.paused, refused: !!a.refused, mode: a.mode ?? null, pkg: a.package };
    } catch {
      this.autoClipCache = null;          // not on iPhone
    }
    return this.autoClipCache;
  }

  setAutoClip(on: boolean) {
    try {
      Native.setAutoClip(on);
    } catch {
      return;
    }
    this.autoClipAt = 0;
    this.changed();
  }

  // ---- printing on a computer's printer
  private printersShown = "";
  /** Android: the computers' printers, for every app's Print screen. */
  private syncPrinters() {
    if (RN.OS !== "android" || !this.node) return;
    const list = this.printerList().map((p) => ({ id: `${p.peer}\n${p.name}`, name: `${p.name} (${p.peerName})` }));
    const key = JSON.stringify(list);
    if (key === this.printersShown) return;
    this.printersShown = key;
    try {
      Native.setPrinters(list);
    } catch {
      /* not on iPhone */
    }
  }

  printerList(): PrinterView[] {
    return (this.node?.connected() ?? []).flatMap((p) =>
      p.printers.map((pr) => ({ peer: p.id, peerName: p.name, name: pr.name, default: pr.default })));
  }

  /** Print a PDF or picture on a computer's printer. */
  async printFile(peerId: string, printer: string, uri: string, name: string, size?: number | null) {
    const peer = this.node?.peers.get(peerId);
    if (!peer?.control) {
      this.setNotice("That computer isn't connected.");
      return;
    }
    try {
      const msg = await this.node!.print(peer, printer, fileSource(uri, name, size));
      this.setNotice(`${msg} (${peer.name}).`);
    } catch (e) {
      this.setNotice(`Couldn't print: ${(e as Error).message}`);
    }
  }

  private async onPrintJob(e: { id: string; computer: string; printer: string; path: string; name: string; copies: number }) {
    const peer = this.node?.peers.get(e.computer);
    let error: string | null = null;
    try {
      if (!peer?.control) throw new Error(`${peer?.name ?? "That computer"} isn't connected`);
      await this.node!.print(peer, e.printer, fileSource(e.path, e.name), Math.max(1, Math.min(99, e.copies || 1)));
    } catch (err) {
      error = (err as Error).message;
      platform.log("warn", `printing ${e.name} on ${e.printer} failed: ${error}`);
    }
    try {
      Native.printJobDone(e.id, error === null, error);
    } catch {
      /* not on iPhone */
    }
  }

  openPrintSettings() {
    try {
      Native.openPrintSettings();
    } catch {
      /* not on iPhone */
    }
  }

  setAutoClipMode(mode: "auto" | "bubble") {
    try {
      Native.setAutoClipMode(mode);
    } catch {
      return;
    }
    this.autoClipAt = 0;
    this.changed();
  }

  openOverlaySettings() {
    try {
      Native.openOverlaySettings();
    } catch {
      this.setNotice("Allow it in Android Settings › Apps › WinLink › Display over other apps.");
    }
  }

  /** WinLink sets the clipboard itself: tell the watcher, so it isn't sent straight back. */
  private markOwnClip() {
    if (RN.OS !== "android") return;
    try {
      Native.markOwnClip();
    } catch {
      /* not on iPhone */
    }
  }

  // ---- trackpad: this phone moves a computer's pointer (pointer.py on the computer)
  private trackpadFor: string | null = null;
  private moveX = 0;
  private moveY = 0;
  private scrollX = 0;
  private scrollY = 0;
  private padTimer: ReturnType<typeof setTimeout> | null = null;

  openTrackpad(id: string) {
    this.trackpadFor = id;
    this.changed();
  }

  closeTrackpad() {
    this.flushPad();
    this.trackpadFor = null;
    this.changed();
  }

  /** Finger movement comes many times a frame: add it up and send at most once every 16 ms. */
  pointerMove(dx: number, dy: number) {
    this.moveX += dx;
    this.moveY += dy;
    this.schedulePad();
  }

  pointerScroll(dx: number, dy: number) {
    this.scrollX += dx;
    this.scrollY += dy;
    this.schedulePad();
  }

  pointerButton(b: "left" | "right", down: boolean) {
    this.flushPad();
    if (this.trackpadFor) this.node?.sendPointer(this.trackpadFor, { op: "button", b, down });
  }

  pointerClick(b: "left" | "right", n: 1 | 2) {
    this.flushPad();
    if (this.trackpadFor) this.node?.sendPointer(this.trackpadFor, { op: "click", b, n });
  }

  private schedulePad() {
    if (!this.padTimer) this.padTimer = setTimeout(() => this.flushPad(), 16);
  }

  private flushPad() {
    if (this.padTimer) clearTimeout(this.padTimer);
    this.padTimer = null;
    const id = this.trackpadFor;
    const r = (v: number) => Math.round(v * 10) / 10;
    if (id && (this.moveX || this.moveY)) this.node?.sendPointer(id, { op: "move", dx: r(this.moveX), dy: r(this.moveY) });
    if (id && (this.scrollX || this.scrollY)) this.node?.sendPointer(id, { op: "scroll", dx: r(this.scrollX), dy: r(this.scrollY) });
    this.moveX = this.moveY = this.scrollX = this.scrollY = 0;
  }

  private busy: boolean | null = null;

  /** Battery: the phone stays awake with the screen off only while sound plays or is shared, or a
   * file is moving. Otherwise it sleeps like any app and reconnects when the screen comes on. */
  private syncBusy() {
    if (RN.OS !== "android" || !this.node) return;
    const busy = !!this.node.playingFrom || !!this.sender?.running
      || [...this.node.batches.values()].some((b) => b.state === "active");
    if (busy === this.busy) return;
    this.busy = busy;
    try {
      Native.setBusy(busy);
    } catch {
      /* not on iPhone */
    }
  }

  /** The screen came on: reconnect straight away instead of waiting for the next retry. */
  private onScreenOn() {
    if (!this.node) return;
    for (const p of this.node.peers.values()) {
      if (!p.control) p.retryAt = 0;
    }
    this.anywhere?.nudge();
    this.changed();
  }

  /** Off screen, React Native stops JS timers: a native clock runs them instead (see bgtimers.ts). */
  private setTicking(on: boolean) {
    if (RN.OS !== "android") return;
    try {
      Native.setTicking(on);
    } catch {
      /* not on iPhone */
    }
  }

  allowBackground() {
    try {
      Native.allowBackground();
    } catch {
      this.setNotice("Update WinLink to change this from here (Android Settings › Apps › WinLink › Battery › Unrestricted).");
    }
  }

  /** " · 45 ms behind": how far the speaker is behind the computer right now. */
  private delayText(): string {
    if (!this.node?.playingFrom) return "";
    try {
      const d = Native.playerStatus().delayMs;
      return typeof d === "number" && d > 0 ? ` · ${Math.round(d / 5) * 5} ms behind` : "";
    } catch {
      return "";
    }
  }

  // ---- lifecycle
  async start() {
    if (this.node) return;
    try {
      this.settings = await loadSettings();
    } catch (e) {               // storage unreadable: start fresh rather than not at all
      platform.log("error", `couldn't load settings: ${(e as Error).message}`);
      this.settings = await loadSettings(true);
    }
    this.node = new Node(this.settings, platform, (e) => this.onEvent(e));
    this.node.latencyMs = LATENCY_MS[this.settings.latency];
    Native.playerVolume(this.settings.volume);
    if (platform.soundIn) {
      this.sender = new SoundSender(this.node, platform.soundIn);
      this.node.soundSending = this.sender;
    }
    this.node.start(PORT);
    this.startBonjour();
    this.anywhere = new Anywhere(this.node, () => this.changed(), (url) => void Linking.openURL(url));
    this.node.tailnet = this.anywhere;
    this.updates.start();
    if (this.settings.anywhere && this.anywhere.available) setTimeout(() => this.anywhere?.setOn(true), 500);   // after the port is open
    this.checkTailscale();
    setInterval(() => this.checkTailscale(), 4000);
    setOnScreen(AppState.currentState === "active");
    this.setTicking(AppState.currentState !== "active");
    AppState.addEventListener("change", (s) => this.onAppState(s));
    Native.addListener("onClipboardShare", (clip) => this.shareClip(clip));
    if (RN.OS === "android") Native.addListener("onPrintJob", (e) => void this.onPrintJob(e));
    Native.addListener("onNetwork", (e) => this.onNetwork(e.up, e.wifi));
    if (RN.OS === "android") Native.addListener("onBeacon", (e) => this.onBeacon(e.text, e.from));
    Native.addListener("onTick", () => runDue());
    Native.addListener("onAutoClip", () => {
      this.autoClipAt = 0;
      this.changed();
    });
    Native.addListener("onWake", () => this.onScreenOn());     // same: look for computers now
    if (RN.OS === "android") {
      this.node.onRemote = (msg) => {
        try {
          Native.remoteInput(msg);
        } catch {
          /* not on iPhone */
        }
      };
      Native.addListener("onRemoteStatus", () => {
        this.refreshRemote();
        this.changed();
      });
      this.refreshRemote();
    }
    Native.addListener("onScreen", (e) => {
      if (e.on) this.onScreenOn();
    });
    Native.addListener("onCapture", (e) => {
      if (e.state === "error") this.setNotice(e.error ?? "Couldn't capture the phone's sound");
    });
    const pending = Native.takePendingClip();
    if (pending) setTimeout(() => this.shareClip(pending), 3000);     // sent once a computer connects
    if (RN.OS === "android") {
      PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS).catch(() => undefined);
      Native.holdMulticast(true);
      this.beacons(AppState.currentState === "active");
    }
    this.changed();
  }

  /** Besides Bonjour, whose answers often get lost over Wi‑Fi: computers tell the whole network every 1.5 seconds that they're there. */
  private beacons(on: boolean) {
    const node = this.node;
    if (RN.OS !== "android" || !node) return;
    Native.beacons(on ? JSON.stringify({ app: "link", id: node.id, name: node.name.slice(0, 60), os: RN.OS, port: node.serverPort }) : null);
  }

  private onBeacon(text: string, from: string) {
    let b: any;
    try {
      b = JSON.parse(text);
    } catch {
      return;
    }
    if (b?.app !== "link" || typeof b.id !== "string" || typeof b.name !== "string") return;
    const port = Number(b.port);
    this.node?.seen({ id: b.id, name: b.name, os: String(b.os), port: Number.isInteger(port) && port > 0 && port < 65536 ? port : PORT }, [from]);
  }

  private onAppState(s: string) {
    setOnScreen(s === "active");
    this.setTicking(s !== "active");
    if (!this.node) return;
    this.beacons(s === "active");
    if (s === "active") {
      this.node.start(PORT);
      this.startBonjour();
      for (const p of this.node.peers.values()) {
        if (!p.control) p.retryAt = 0;             // back in front: try everyone straight away
      }
      this.anywhere?.nudge();
      this.updateKeepAlive();
      this.autoClipAt = 0;                         // e.g. back from allowing display over other apps
      this.refreshRemote();                        // e.g. back from turning it on in Accessibility
      this.changed();                              // e.g. back from allowing background use
    } else if (s === "background" && RN.OS === "ios") {
      // iOS suspends apps soon after they leave the screen; sound keeps us alive while it plays.
      if (!this.node.playingFrom) this.node.pauseAll();
    }
  }

  // ---- the phone's network changed: retry now instead of waiting out a backoff
  private netTimer: ReturnType<typeof setTimeout> | null = null;
  private onNetwork(up: boolean, wifi: boolean) {
    platform.log("info", up ? `network: ${wifi ? "Wi‑Fi" : "mobile data"}` : "network: offline");
    if (!up || !this.node) return;
    if (this.netTimer) clearTimeout(this.netTimer);
    this.netTimer = setTimeout(() => {         // let the new network settle (DHCP, DNS) first
      this.netTimer = null;
      this.node?.networkChanged();
      if (wifi) {
        this.rescan();
        this.announce(true);                     // a new network: announce on it afresh
      }
      this.anywhere?.nudge();
      this.checkTailscale();
    }, 1500);
  }

  // ---- Tailscale: the Tailscale app carries the traffic; we notice when it comes on and use it
  private checkTailscale() {
    let st: { installed?: boolean; ips: string[] };
    try {
      st = Native.tailscaleState();
    } catch {
      return;
    }
    const ips = Array.isArray(st.ips) ? st.ips : [];
    const next: TailscaleView = { installed: typeof st.installed === "boolean" ? st.installed : ips.length ? true : null,
      on: ips.length > 0, ips };
    const was = this.tailscale;
    if (next.on === was.on && next.installed === was.installed && next.ips.join() === was.ips.join()) return;
    this.tailscale = next;
    if (next.on !== was.on && this.node) {
      platform.log("info", next.on ? `Tailscale is on (${ips.join(", ")})` : "Tailscale is off");
      for (const p of this.node.peers.values()) {
        if (!p.control) p.retryAt = 0;          // a new route: try the computers that weren't reachable now
      }
    }
    this.changed();
  }

  openTailscale() {
    if (RN.OS === "ios") {
      void Linking.openURL("https://apps.apple.com/app/tailscale/id1470499037");
      return;
    }
    try {
      Native.openTailscale();             // opens the app, or its Play Store page
    } catch {                             // couldn't open it: the store page instead
      void Linking.openURL("https://play.google.com/store/apps/details?id=com.tailscale.ipn");
    }
  }


  // ---- Bonjour
  private startBonjour() {
    try {
      if (!this.zc) {
        this.zc = new Zeroconf();
        this.zc.on("resolved", (svc) => {
          const txt = svc.txt || {};
          if (!txt.id || txt.id === this.settings?.id) return;
          const addrs = [...(svc.ipv4 ?? []), ...(svc.ipv6 ?? []).filter((a) => !a.startsWith("fe80"))];
          this.bonjourNames.set(svc.name, txt.id);
          this.node?.seen({ id: txt.id, name: txt.name || svc.name, os: txt.os || "?", port: Number(txt.port) || svc.port || PORT }, addrs);
        });
        this.zc.on("remove", (name) => {
          const id = this.bonjourNames.get(name);
          if (id) this.node?.gone(id);
        });
        this.zc.on("error", (e) => platform.log("warn", `Bonjour: ${e.message} (${e.code})`));
      } else {
        this.zc.stop();
      }
      this.zc.scan({ type: "winlink", protocol: "tcp", domain: "local." });
      this.announce();
    } catch (e) {
      platform.log("warn", `Bonjour unavailable: ${(e as Error).message}`);
    }
  }

  /** Say "WinLink is here" with Bonjour too, so computers find this phone themselves (and a
   * paired one connects from its side when the phone can't get through to it: Windows Firewall
   * often keeps connections from coming in, but never going out). Again when the name or port
   * changes; the port is only known once the phone's server is listening. */
  private announce(again = false) {
    const node = this.node;
    if (!this.zc || !node || !this.settings) return;
    if (!node.listening) {
      setTimeout(() => this.announce(again), 1000);
      return;
    }
    const want = `${node.name}\n${node.serverPort}`;
    if (want === this.announced && !again) return;
    this.beacons(AppState.currentState === "active");
    const zc = this.zc;
    const old = this.announcedAs;
    this.announced = want;
    this.announcedAs = null;
    const label = (node.name.replace(/[^\p{L}\p{N} \-]/gu, "").slice(0, 40).trim() || "WinLink") + " " + node.id.slice(0, 6);
    (old ? zc.unpublishService(old).catch(() => null) : Promise.resolve(null))
      .then(() => zc.publishService({
        type: "winlink", protocol: "tcp", domain: "local.", name: label, port: node.serverPort,
        txt: { id: node.id, name: node.name.slice(0, 60), os: RN.OS, port: String(node.serverPort) },
      }))
      .then((svc) => {
        this.announcedAs = svc?.name ?? label;
      })
      .catch((e) => {
        this.announced = null;                                 // try again next time
        platform.log("warn", `Bonjour announce: ${(e as Error).message}`);
      });
  }

  rescan() {
    this.startBonjour();
  }

  // ---- events from the node
  private onEvent(e: NodeEvent) {
    switch (e.kind) {
      case "clip_in": {
        if (!this.settings?.clipboard) break;
        this.markOwnClip();
        if (e.clip.kind === "text") {
          Clipboard.setStringAsync(e.clip.text).catch((err) => platform.log("warn", `couldn't set the clipboard: ${err}`));
          this.remember("in", e.clip.text, e.peer.name);
        } else if (e.clip.png || e.clip.jpeg) {
          const kind = e.clip.jpeg ? "jpeg" : "png";
          const data = (e.clip.jpeg ?? e.clip.png)!;
          // Our own: keeps a photo as it is (expo-clipboard decodes it and saves it again, slowly)
          const put = async () => {
            try {
              await Native.setClipImage(data, kind);
            } catch {
              if (kind === "png") await Clipboard.setImageAsync(data);       // not on iPhone
              else throw new Error("this build can't put photos on the clipboard");
            }
          };
          put().catch((err) => platform.log("warn", `couldn't set the clipboard image: ${err}`));
          this.remember("in", kind === "jpeg" ? "Photo" : "Image", e.peer.name);
        }
        break;
      }
      case "received": {
        const s = this.settings!;
        s.received = [{ uri: e.path, name: e.name, from: e.from, size: e.size, at: Date.now() }, ...s.received].slice(0, 200);
        saveSettings(s);
        break;
      }
      case "removed": {
        const s = this.settings!;
        s.received = s.received.filter((r) => !e.paths.includes(r.uri));
        saveSettings(s);
        break;
      }
      case "notice":
        this.setNotice(e.text);
        break;
      case "sound_in":
        if (this.soundCheck) clearInterval(this.soundCheck);
        this.soundCheck = null;
        if (this.delayTick) clearInterval(this.delayTick);
        this.delayTick = e.info ? setInterval(() => this.changed(), 1000) : null;     // live delay on screen
        if (e.info && e.peer) {
          platform.log("info", `sound from ${e.peer.name}: ${e.info.rate} Hz ${e.info.format} ×${e.info.channels}, `
            + `${e.info.bufferMs} ms buffer${e.info.remote ? ", via Tailscale" : ""}`);
          const report = () => {
            const secs = (Date.now() - soundStats.startedAt) / 1000;
            const level = Native.playerLevel();
            const msg = `speaker: ${Math.round(soundStats.bytes / 1024)} KB played in ${secs.toFixed(0)} s as `
              + `${soundStats.playFormat}, loudness ${level.toFixed(2)}${soundStats.errors ? `, ${soundStats.errors} errors (${soundStats.lastError})` : ""}`;
            let native = "";
            try {
              const n = Native.playerStatus();
              native = ` · Android took ${Math.round(n.written / 1024)} KB${n.lowLatency ? " (low latency)" : ""}`
                + (n.errors ? `, ${n.errors} refused: ${n.lastError}` : "");
            } catch {
              /* this build doesn't report it */
            }
            platform.log(soundStats.bytes === 0 || soundStats.errors ? "warn" : "info", msg + native);
          };
          setTimeout(report, 3000);
          this.soundCheck = setInterval(report, 20000);
        }
        this.playingInfo = e.info
          ? `${e.info.rate / 1000} kHz ${e.info.format === "f32" ? "32-bit" : "16-bit"} · ${e.info.bufferMs} ms buffer${e.info.remote ? " · via Tailscale" : ""}`
          : "";
        if (e.peer && this.soundSharing) {
          this.soundSharing = false;          // its sound plays here now: stop sharing ours
          this.sender?.stop();
        }
        break;
      case "sound_out":
        if (e.state === "playing") {
          this.soundText = e.text;
          this.soundTone = "good";
        } else if (e.state === "retry" && this.soundSharing) {
          this.soundText = e.text;
          this.soundTone = "muted";
          if (!e.text.startsWith("Connecting")) setTimeout(() => this.maybeShareSound(), 3000);
        } else if (e.state === "off") {
          this.soundSharing = false;
          this.soundText = e.text;
          this.soundTone = "bad";
          this.setNotice(e.text);
        } else {
          this.soundText = "";
          this.soundTone = "muted";
        }
        break;
      case "kvm_screen":
        if (e.on) this.remoteFrom = e.peer.name;
        else if (this.remoteFrom === e.peer.name) this.remoteFrom = null;
        if (this.remote) this.remote = { ...this.remote, from: this.remoteFrom };
        break;
      case "peers":
        this.syncPrinters();
        this.updateKeepAlive();
        if (this.soundSharing) this.maybeShareSound();
        break;
    }
    this.changed();
  }

  private remember(dir: "in" | "out", text: string, peer: string) {
    this.clipHistory.unshift({ id: ++this.clipNext, dir, text: text.slice(0, 500), peer, at: Date.now() });
    this.clipHistory = this.clipHistory.slice(0, 50);
  }

  private setNotice(text: string) {
    this.notice = { text, at: Date.now() };
    this.changed();
  }

  /** Android: tell the native side whether a copy could go anywhere now (a computer connected and
   * clipboard sharing on), so the "Send to PC" button only shows when tapping it would send. */
  private clipTargets: boolean | null = null;
  private updateClipTargets() {
    if (RN.OS !== "android" || !this.node || !this.settings) return;
    const can = this.settings.clipboard && this.node.connected().length > 0;
    if (can === this.clipTargets) return;
    this.clipTargets = can;
    try {
      Native.setClipTargets(can);
    } catch {
      /* not on iPhone */
    }
  }

  /** Android: the background service runs whenever "Stay connected" is on, connected or not. Without
   * it Android freezes the app once you leave it, so no computer can reach the phone, and it can't be
   * started again from the background (Android refuses): it must already be running. */
  private updateKeepAlive() {
    if (RN.OS !== "android" || !this.node || !this.settings) return;
    const on = this.node.connected();
    this.updateClipTargets();
    const want = this.settings.keepAlive;
    if (want && !this.settings.backgroundHinted && on.length > 0) {
      const b = this.background();
      if (b && !b.unrestricted) {       // once: without this, many phones pause WinLink when you leave it
        this.settings.backgroundHinted = true;
        saveSettings(this.settings);
        this.setNotice("To stay connected when you leave WinLink, allow it in the background: Settings › In the background › Allow.");
      }
    }
    const waiting = want && on.length === 0;
    if (waiting !== this.waiting) {
      this.waiting = waiting;
      try {
        Native.setWaiting(waiting);
      } catch {
        /* not on iPhone */
      }
    }
    if (want) {
      const text = on.length ? `Connected to ${on.map((p) => p.name).join(", ")}` : "Waiting for your computers";
      if (this.keepAliveOn && text === this.keepAliveText) return;     // already showing that
      if (Native.startKeepAlive(text)) {
        this.keepAliveOn = true;
        this.keepAliveText = text;
      }
    } else if (this.keepAliveOn) {
      Native.stopKeepAlive();
      this.keepAliveOn = false;
      this.keepAliveText = "";
    }
  }

  // ---- subscriptions
  subscribe(f: () => void) {
    this.listeners.add(f);
    return () => this.listeners.delete(f);
  }

  private changed() {
    if (this.dirtyTimer) return;
    this.dirtyTimer = setTimeout(() => {
      this.dirtyTimer = null;
      this.syncBusy();
      this.listeners.forEach((f) => f());
    }, 50);
  }

  snapshot(): Snapshot {
    const node = this.node;
    const s = this.settings;
    if (!node || !s) {
      return { ready: false, me: { name: "", os: platform.os }, devices: [], transfers: [], received: [],
        clipboard: { enabled: true, history: [] }, sound: { canShare: false, sharing: false, shareText: "", shareTone: "muted",
          target: null, playingFrom: null, playingInfo: "", latency: "auto", volume: 1 }, keepAlive: true,
        background: null, autoClip: null, trackpad: null, remote: null, tailscale: this.tailscale, anywhere: null, notice: null, update: null, printers: [], screen: null, screenTouch: "pad", screenPads: true };
    }
    const devices: DeviceView[] = [...node.peers.values()].map((p) => ({
      id: p.id,
      name: p.name,
      os: p.os,
      state: p.control ? "on" : p.waitingCode ? "pairing" : p.connecting ? "connecting" : p.nearby ? "available" : "away",
      route: p.control?.route ?? null,
      trusted: node.isTrusted(p.id),
      anywhere: (s.trusted[p.id]?.tsAddrs?.length ?? 0) > 0,
      code: p.waitingCode,
      error: p.lastError,
      screen: p.control && p.screen && Moonlight?.available() ? p.screen : null,
    }));
    const order = { on: 0, pairing: 1, connecting: 2, available: 3, away: 4 };
    devices.sort((a, b) => order[a.state] - order[b.state] || a.name.localeCompare(b.name));
    const transfers: TransferView[] = [...node.batches.values()].sort((a, b) => b.started - a.started).map((b) => ({
      key: b.key, dir: b.dir, name: b.name, peer: b.peer.name, state: b.state,
      frac: b.size ? Math.min(1, b.done / b.size) : b.state === "done" ? 1 : 0,
      files: b.filesTotal > 1 ? `${b.filesDone} of ${b.filesTotal} files` : "",
      error: b.error,
    }));
    const targets = node.connected();
    const target = targets.find((p) => p.id === s.soundTarget) ?? targets[0] ?? null;
    return {
      ready: true,
      me: { name: s.name, os: platform.os },
      devices,
      transfers,
      received: s.received,
      clipboard: { enabled: s.clipboard, history: this.clipHistory },
      sound: {
        canShare: !!this.sender && Native.canCapture(),
        sharing: this.soundSharing,
        shareText: this.soundText,
        shareTone: this.soundTone,
        target: target?.id ?? null,
        playingFrom: node.playingFrom?.name ?? null,
        playingInfo: this.playingInfo + this.delayText(),
        latency: s.latency,
        volume: s.volume,
      },
      keepAlive: s.keepAlive,
      background: this.background(),
      autoClip: this.autoClip(),
      trackpad: this.trackpadFor ? { id: this.trackpadFor, name: node.peers.get(this.trackpadFor)?.name ?? "",
        on: !!node.peers.get(this.trackpadFor)?.control } : null,
      remote: this.remote,
      tailscale: this.tailscale,
      anywhere: this.anywhere?.view() ?? null,
      notice: this.notice,
      update: this.updates.view(),
      printers: this.printerList(),
      screen: this.screen && (this.screen.running || this.screen.text)
        ? { id: this.screen.peer.id, name: this.screen.peer.name, app: this.screen.app, stage: this.screen.stage, text: this.screen.text } : null,
      screenTouch: s.screenTouch,
      screenPads: s.screenPads,
    };
  }

  // ---- a computer's mouse and keyboard on this phone
  private remote: RemoteView | null = null;
  private remoteFrom: string | null = null;

  /** Ask the service how it is, and tell the computers (they place the phone only while it's on). */
  refreshRemote() {
    if (RN.OS !== "android" || !this.node) return;
    let st: { available?: boolean; on: boolean; enabled: boolean; w: number; h: number; keyboard: boolean };
    try {
      st = Native.remoteStatus();
    } catch {
      return;                               // not on iPhone
    }
    if (!st.on) this.remoteFrom = null;
    const available = st.available !== false;
    this.remote = { available, on: st.on, enabled: st.enabled, keyboard: st.keyboard, from: this.remoteFrom };
    const why = !available ? "This phone has WinLink Basic. Install WinLink-Full.apk to use the mouse and keyboard on it"
      : st.on ? "" : st.enabled
      ? "Turn WinLink mouse and keyboard off and on again in the phone's Settings › Accessibility"
      : "Turn on WinLink mouse and keyboard in the phone's Settings › Accessibility";
    this.node.setPhoneStatus({ ready: st.on, w: st.w, h: st.h, why });
  }

  openAccessibilitySettings() {
    try {
      Native.openAccessibilitySettings();
    } catch {
      /* not on iPhone */
    }
  }

  openAppDetails() {
    try {
      Native.openAppDetails();
    } catch {
      /* not on iPhone */
    }
  }

  // ---- actions
  connect(id: string) {
    const p = this.node?.peers.get(id);
    if (p) this.node!.connect(p, true);
  }

  disconnect(id: string) {
    const p = this.node?.peers.get(id);
    if (p) this.node!.disconnect(p);
  }

  forget(id: string) {
    const p = this.node?.peers.get(id);
    if (this.screen?.peer.id === id) this.closeScreen();
    if (this.settings) for (const [k, v] of Object.entries(this.settings.screens)) if (v.device === id) delete this.settings.screens[k];
    if (p) this.node!.forget(p);
  }

  // ---- a computer's screen on this phone (core/screen.ts; Moonlight shows it)
  openScreen(id: string, app: string) {
    const p = this.node?.peers.get(id), s = this.settings;
    if (!p || !s || !Moonlight?.available() || this.screen?.running) return;
    this.screenClosed ??= Moonlight.addListener("onClosed", () => this.screen?.closed());
    this.screen = new ScreenView(this.node!, p, app, { direct: s.screenTouch === "direct", keys: s.screenTouch !== "none", pads: s.screenPads }, Moonlight, s.screens, () => saveSettings(s), () => {
      if (this.screen?.stage === "failed") platform.log("warn", `screen: ${this.screen.text}`);
      this.changed();
    }, () => String(randomBytes(4).reduce((n, b) => n * 256 + b, 0) % 10000).padStart(4, "0"));
    this.changed();
  }

  /** Closes it, or takes what it said at the end away. */
  closeScreen() {
    if (this.screen?.running) this.screen.stop();
    else this.screen = null;
    this.changed();
  }

  setScreenTouch(v: AppSettings["screenTouch"]) {
    if (!this.settings) return;
    this.settings.screenTouch = v;
    saveSettings(this.settings);
    this.changed();
  }

  setScreenPads(on: boolean) {
    if (!this.settings) return;
    this.settings.screenPads = on;
    saveSettings(this.settings);
    this.changed();
  }

  async addByAddress(host: string) {
    if (!this.node) return;
    const [h, port] = host.trim().split(/:(?=\d+$)/);
    try {
      const peer = await this.node.probe(h, port ? Number(port) : PORT);
      this.node.connect(peer, true);
    } catch (e) {
      this.setNotice(`Couldn't find WinLink at ${host}: ${(e as Error).message}`);
    }
  }

  /** Send files (picked or shared) to one computer or all connected ones. */
  sendFiles(target: string, files: { uri: string; name?: string; size?: number | null }[]) {
    const node = this.node;
    if (!node) return 0;
    const peers = target === "all" ? node.connected() : [node.peers.get(target)].filter((p): p is Peer => !!p?.control);
    if (!peers.length) {
      this.setNotice("Connect to a computer first.");
      return 0;
    }
    // each computer gets its own readers (a file is read separately for each one)
    const bad: string[] = [];
    const open = (note: boolean) => files.flatMap((f) => {
      try {
        return [fileSource(f.uri, f.name, f.size)];
      } catch (e) {
        if (note) {
          bad.push(f.name || f.uri.split("/").pop() || "a file");
          platform.log("warn", `can't open ${f.uri}: ${(e as Error).message}`);
        }
        return [];
      }
    });
    let count = 0;
    peers.forEach((peer, i) => {
      const sources = open(i === 0);
      count = Math.max(count, sources.length);
      if (sources.length) node.sendFiles(peer, sources);
    });
    if (bad.length) this.setNotice(`Couldn't open ${bad.join(", ")}.${count ? " Sending the rest." : ""}`);
    return count;
  }

  cancel(key: string) {
    this.node?.cancel(key);
  }

  dismiss(key: string) {
    const b = this.node?.batches.get(key);
    if (b && b.state !== "active") {
      this.node!.batches.delete(key);
      this.changed();
    }
  }

  async deleteReceived(uri: string) {
    const s = this.settings!;
    await Native.deleteSaved(uri).catch(() => false);
    s.received = s.received.filter((r) => r.uri !== uri);
    saveSettings(s);
    this.changed();
  }

  // clipboard
  async sendClipboard() {
    if (!this.node?.connected().length) {
      this.setNotice("Connect to a computer first.");
      return;
    }
    let text = "";
    try {
      let pic: { kind: "image"; png?: string; jpeg?: string } | null | undefined;
      try {
        pic = Native.readClipImage();            // a photo as it was taken (JPEG), not a huge PNG
      } catch {
        pic = undefined;                         // not on iPhone
      }
      if (pic && (pic.png || pic.jpeg)) {
        this.shareClip(pic);
        return;
      }
      if (pic === undefined && await Clipboard.hasImageAsync()) {
        const img = await Clipboard.getImageAsync({ format: "png" });
        if (img?.data) {
          this.shareClip({ kind: "image", png: img.data.replace(/^data:image\/png;base64,/, "") });
          return;
        }
      }
      text = await Clipboard.getStringAsync();
    } catch (e) {
      this.setNotice(`Couldn't read the clipboard: ${(e as Error).message}`);
      return;
    }
    if (!text) {
      this.setNotice("The clipboard is empty.");
      return;
    }
    this.shareClip({ kind: "text", text });
  }

  /** auto: from "Send copies automatically", right after a copy: quiet, and never what a computer just sent. */
  shareClip(c: ({ kind: "text"; text: string } | { kind: "image"; png?: string; jpeg?: string }) & { auto?: boolean }) {
    if (!this.node) return;
    const auto = c.auto === true;
    const clip = c.kind === "text" ? { kind: "text" as const, text: c.text }
      : c.jpeg ? { kind: "image" as const, jpeg: c.jpeg } : { kind: "image" as const, png: c.png ?? "" };
    if (clip.kind === "image" && !clip.jpeg && !clip.png) return;
    const on = this.node.connected();
    if (auto) {
      if (!on.length || !this.settings?.clipboard) return;
      const last = this.clipHistory[0];
      if (clip.kind === "text" && last && last.text === clip.text.slice(0, 500) && Date.now() - last.at < 10000) return;
    }
    if (!on.length) {
      this.setNotice("Not connected to a computer yet.");
      return;
    }
    this.node.sendClip(clip);
    this.remember("out", clip.kind === "text" ? clip.text : "Image", on.map((p) => p.name).join(", "));
    if (auto) this.changed();
    else this.setNotice(`Clipboard sent to ${on.map((p) => p.name).join(", ")}.`);
  }

  async copyAgain(item: ClipItem) {
    try {
      this.markOwnClip();
      await Clipboard.setStringAsync(item.text);
    } catch (e) {
      this.setNotice(`Couldn't copy it: ${(e as Error).message}`);
      return;
    }
    if (this.settings?.clipboard) this.shareClip({ kind: "text", text: item.text });
  }

  clearClipHistory() {
    this.clipHistory = [];
    this.changed();
  }

  // sound
  setSharing(on: boolean) {
    this.soundSharing = on;
    if (on) {
      this.maybeShareSound();
    } else {
      this.sender?.stop();
      this.soundText = "";
      this.soundTone = "muted";
    }
    this.changed();
  }

  private maybeShareSound() {
    const node = this.node;
    if (!node || !this.sender || !this.soundSharing || this.sender.running) return;
    const targets = node.connected();
    const target = targets.find((p) => p.id === this.settings?.soundTarget) ?? targets[0];
    if (!target) {
      this.soundText = "Waiting for a computer to connect…";
      this.soundTone = "muted";
      return;
    }
    this.sender.start(target);
  }

  setSoundTarget(id: string) {
    const s = this.settings!;
    if (s.soundTarget === id) return;
    s.soundTarget = id;
    saveSettings(s);
    if (this.sender?.running) {
      this.sender.stop();
      setTimeout(() => this.maybeShareSound(), 800);
    }
    this.changed();
  }

  stopPlayingHere() {
    this.node?.stopSoundHere();
  }

  setLatency(v: AppSettings["latency"]) {
    const s = this.settings!;
    s.latency = v;
    saveSettings(s);
    if (this.node) this.node.latencyMs = LATENCY_MS[v];
    this.changed();
  }

  setVolume(v: number) {
    const s = this.settings!;
    s.volume = v;
    Native.playerVolume(v);
    saveSettings(s);
  }

  level(): number {
    try {
      return Native.playerLevel();
    } catch {
      return 0;
    }
  }

  // settings
  setName(name: string) {
    const s = this.settings!;
    s.name = name.trim().slice(0, 48) || s.name;
    saveSettings(s);
    for (const p of this.node?.connected() ?? []) p.control?.close();     // reconnect under the new name
    this.announce();
    this.changed();
  }

  setClipboard(on: boolean) {
    this.settings!.clipboard = on;
    saveSettings(this.settings!);
    this.updateClipTargets();
    this.changed();
  }

  // ---- Connect from anywhere
  setAnywhere(on: boolean) {
    if (!this.anywhere) return;
    this.settings!.anywhere = on;
    saveSettings(this.settings!);
    this.anywhere.setOn(on);
  }

  async anywhereSignIn() {
    if (!this.anywhere) return;
    if (!this.settings!.anywhere) this.setAnywhere(true);
    try {
      await this.anywhere.signIn();
    } catch (e) {
      this.setNotice(`Couldn't start Tailscale sign-in: ${(e as Error).message}`);
    }
  }

  async anywhereSignOut() {
    if (!this.anywhere) return;
    this.settings!.anywhere = false;
    saveSettings(this.settings!);
    await this.anywhere.signOut();
  }

  anywhereRetry() {
    this.anywhere?.nudge();
  }

  setKeepAlive(on: boolean) {
    this.settings!.keepAlive = on;
    saveSettings(this.settings!);
    this.updateKeepAlive();
    this.changed();
  }

  logs() {
    return logLines.slice(-200);
  }
}

export const controller = new Controller();
