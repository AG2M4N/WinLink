// New versions of WinLink for this phone, from its GitHub releases (the APKs from GitHub; the Google
// Play build is updated by Play itself; the desktop app does the same in src/updater.py). Checks now
// and then; when a newer release is out, the app offers it. "Update now" downloads the APK this phone
// uses (Basic or Full), the native side checks it against the SHA-256 the release publishes and opens
// Android's installer, which asks to confirm.
import Constants from "expo-constants";
import { Platform as RN } from "react-native";
import Native from "../modules/winlink-native";

const REPO = "AG2M4N/WinLink";
const API = `https://api.github.com/repos/${REPO}/releases/latest`;
const PAGE = `https://github.com/${REPO}/releases/latest`;
const DOWNLOAD = `https://github.com/${REPO}/releases/download`;
const FIRST_CHECK_MS = 20_000;
const EVERY_MS = 6 * 3600_000;

export interface UpdateView {
  current: string;
  latest: string | null;
  available: boolean;
  canInstall: boolean;            // a verified download is possible (the release lists its SHA-256)
  state: "idle" | "checking" | "downloading" | "installing" | "failed";
  progress: number;
  error: string;
  url: string;                    // the release page
}

interface Asset { name: string; url: string; sha256: string | null }

function parse(v: string): number[] | null {
  const parts = v.replace(/^v/i, "").split(".").map(Number);
  return parts.length && parts.every((n) => Number.isInteger(n) && n >= 0) ? parts : null;
}

export function newer(latest: string, current: string): boolean {
  const a = parse(latest), b = parse(current);
  if (!a || !b) return false;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const x = a[i] ?? 0, y = b[i] ?? 0;
    if (x !== y) return x > y;
  }
  return false;
}

export class PhoneUpdates {
  readonly current: string;
  private latest: string | null = null;
  private asset: Asset | null = null;
  private url = PAGE;
  private state: UpdateView["state"] = "idle";
  private progress = 0;
  private error = "";

  constructor(private changed: () => void) {
    // Release builds carry WinLink's version (2026.11.16); a development build says 1.0.0: no updates.
    // The Google Play build updates through Play only (Play doesn't allow apps to update themselves).
    const v = Constants.expoConfig?.version ?? "";
    const fromPlay = (Constants.expoConfig?.extra as { store?: string } | undefined)?.store === "play";
    this.current = !fromPlay && (parse(v)?.[0] ?? 0) >= 2000 ? v : "";
  }

  get supported() {
    return RN.OS === "android" && !!this.current;
  }

  view(): UpdateView | null {
    if (!this.supported) return null;
    const available = !!this.latest && newer(this.latest, this.current);
    return { current: this.current, latest: this.latest, available, canInstall: available && !!this.asset?.sha256,
      state: this.state, progress: this.progress, error: this.error, url: this.url };
  }

  start() {
    if (!this.supported) return;
    Native.addListener("onUpdateProgress", (e) => {
      if (this.state === "downloading") {
        this.progress = e.frac;
        this.changed();
      }
    });
    const loop = async () => {
      await this.check();
      setTimeout(loop, EVERY_MS);
    };
    setTimeout(loop, FIRST_CHECK_MS);
  }

  private set(patch: { state?: UpdateView["state"]; progress?: number; error?: string }) {
    Object.assign(this, patch);
    this.changed();
  }

  async check() {
    if (!this.supported || this.state === "checking" || this.state === "downloading") return;
    this.set({ state: "checking", error: "" });
    try {
      const name = `WinLink-${Native.updateInfo().flavor}.apk`;
      let found: { version: string; asset: Asset | null; url: string };
      const r = await fetch(API, { headers: { Accept: "application/vnd.github+json" } });
      if (r.status === 403 || r.status === 429) found = await this.fromPage(name);   // GitHub's hourly limit
      else if (!r.ok) throw new Error(`GitHub answered ${r.status}`);
      else {
        const rel = await r.json();
        const version = String(rel.tag_name ?? "").replace(/^v/i, "");
        if (!parse(version)) throw new Error("unexpected release name");
        const a = (rel.assets ?? []).find((x: { name?: string }) => x.name === name);
        found = { version, url: rel.html_url ?? PAGE,
          asset: a ? { name, url: a.browser_download_url, sha256: String(a.digest ?? "").replace(/^sha256:/, "") || null } : null };
      }
      this.latest = found.version;
      this.asset = found.asset;
      this.url = found.url;
      this.set({ state: "idle" });
    } catch {
      this.set({ state: "failed", error: "Couldn't reach GitHub to check for updates." });
    }
  }

  /** Without GitHub's API: the release page's address names the version, SHA256SUMS the file's hash. */
  private async fromPage(name: string) {
    const page = await fetch(PAGE);
    const tag = page.url.replace(/\/$/, "").split("/").pop() ?? "";
    const version = tag.replace(/^v/i, "");
    if (!parse(version)) throw new Error("unexpected release page");
    let sha256: string | null = null;
    const sums = await fetch(`${DOWNLOAD}/${tag}/SHA256SUMS`);
    if (sums.ok) {
      for (const line of (await sums.text()).split("\n")) {
        const [hash, file] = line.trim().split(/\s+/);
        if (file?.replace(/^\*/, "") === name) sha256 = hash.toLowerCase();
      }
    }
    return { version, asset: { name, url: `${DOWNLOAD}/${tag}/${name}`, sha256 }, url: `https://github.com/${REPO}/releases/tag/${tag}` };
  }

  async install() {
    const a = this.asset;
    if (!a?.sha256 || this.state === "downloading" || this.state === "installing") return;
    this.set({ state: "downloading", progress: 0, error: "" });
    try {
      const path = await Native.downloadUpdate(a.url, a.name, a.sha256);
      this.set({ state: "installing", progress: 1 });
      Native.installUpdate(path);       // Android's installer takes over; it asks to confirm
      setTimeout(() => this.set({ state: "idle" }), 3000);
    } catch (e) {
      this.set({ state: "failed", error: `Couldn't update: ${(e as Error).message}` });
    }
  }
}
