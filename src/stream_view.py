"""
The receiving side: Moonlight, started by WinLink to show another computer's screen.

This is the only file that knows Moonlight. It uses its command line, its settings file and its log (see docs/streaming.md).
It runs in a folder of its own, in its "portable" mode, so an installed Moonlight and this one never meet.
"""

import glob
import logging
import os
import re
import secrets
import subprocess
import sys

import stream_child

log = logging.getLogger("winlink")
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"

# Settings it only reads from its file. What belongs to one stream is said on the command line.
PREFERENCES = {"mdns": "false",                 # WinLink knows where the computers are
               "detectnetblocking": "false",    # (it would ask a server on the internet about our network)
               "richpresence": "false",         # (it would tell Discord)
               "confwarnings": "false", "connwarnings": "false",      # WinLink chooses the picture, and says so itself
               "startwindowed": "true"}
# "Leave" keys, as Moonlight has them
LEAVE = "Control-Option-Shift-Q" if IS_MAC else "Ctrl+Alt+Shift+Q"


class Moonlight:
    def __init__(self, program, folder, identity):
        self.program, self.folder, self.identity = program, folder, identity
        self.child = None
        self._options = None

    # ---- what this version can do
    @property
    def options(self):
        """The names of its options for a stream ("fps", "yuv444", ...)."""
        if self._options is None:
            self._ready()
            try:
                text = subprocess.run([self.program, "stream", "--help"], cwd=self.folder, capture_output=True, text=True, errors="replace",
                                      timeout=30, creationflags=0x08000000 if IS_WIN else 0).stdout
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("screen: Moonlight doesn't start: %s", e)
                text = ""
            found = set(re.findall(r"--([a-zA-Z0-9][a-zA-Z0-9-]*)", text))
            if not found:                        # (not kept: it may say more next time)
                return {"resolution", "fps", "bitrate", "video-codec", "quit-after"}
            self._options = found
        return self._options

    def command(self, address, app, picture):
        """picture: {"w", "h", "hz", "kbit"} and, if wanted, "codec", "sharp", "window", "office", "watch" (the keyboard and mouse here stay
        with this computer)."""
        watch = picture.get("watch")
        want = [("resolution", f"{picture['w']}x{picture['h']}"), ("fps", str(picture["hz"])), ("bitrate", str(picture["kbit"])),
                ("video-codec", {"hevc": "HEVC", "h264": "H.264", "av1": "AV1"}.get(picture.get("codec"), "auto")),
                ("yuv444" if picture.get("sharp") else "no-yuv444", None),
                ("absolute-mouse" if picture.get("office") or watch else "no-absolute-mouse", None),
                ("capture-system-keys", "never" if picture.get("window") or watch else "fullscreen"),
                ("game-optimization", None), ("no-audio-on-host", None), ("quit-after", None), ("keep-awake", None),
                ("no-mute-on-focus-loss", None)]
        if picture.get("window") or watch:
            want.append(("display-mode", "windowed" if picture.get("window") else "borderless"))
        if picture.get("far"):                   # what fits into one packet of Tailscale's
            want.append(("packet-size", "1024"))
        out = [self.program, "stream", address, app]
        for name, value in want:
            if name in self.options:
                out += ["--" + name] + ([value] if value is not None else [])
        return out

    # ---- its memory
    def _ready(self):
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        with open(os.path.join(self.folder, "portable.dat"), "w"):           # "keep everything in the folder you're started in"
            pass

    def remember(self, hosts, simple=False):
        """Writes its settings file: who this computer is, and the computers it may open:
        [{"id", "name", "address", "port", "cert"}]. simple: draw the plain way (Mac: Metal instead of Vulkan, which it likes
        better but which crashes on some graphics chips)."""
        self._ready()
        folder = os.path.join(self.folder, "moonlight-stream.com" if IS_MAC else "Moonlight Game Streaming Project")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        path = os.path.join(folder, "Moonlight.ini")
        number = os.path.join(self.folder, "number")
        try:
            with open(number, encoding="ascii") as f:
                unique = f.read().strip()
        except OSError:
            unique = secrets.token_hex(8)
            with open(number, "w", encoding="ascii") as f:
                f.write(unique)
        lines = ["[General]", f"certificate={_bytes(self.identity.cert)}", f"key={_bytes(self.identity.key)}", f"uniqueid={unique}",
                 *(f"{k}={v}" for k, v in PREFERENCES.items()), f"renderer={2 if simple and IS_MAC else 0}", "", "[hosts]"]
        for i, h in enumerate(hosts, 1):
            values = {"hostname": _text(h["name"]), "customname": "true", "uuid": _text(h["id"]), "mac": "@ByteArray()", "nvidiasw": "false",
                      "localaddress": _text(h["address"]), "localport": h["port"], "remoteaddress": "", "remoteport": 0, "ipv6address": "", "ipv6port": 0,
                      "manualaddress": _text(h["address"]), "manualport": h["port"], "srvcert": _bytes(h["cert"])}
            lines += [f"{i}\\{k}={v}" for k, v in sorted(values.items())]
        lines.append(f"size={len(hosts)}")
        new = path + ".new"
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(new, path)

    def apps(self, address):
        """What can be opened there, as Moonlight sees it ([] when it can't). Only for tests: it shows that the two agree."""
        r = subprocess.run([self.program, "list", address], cwd=self.folder, capture_output=True, text=True, errors="replace",
                           timeout=40, creationflags=0x08000000 if IS_WIN else 0)
        return [line.strip() for line in r.stdout.splitlines() if line.strip()] if r.returncode == 0 else []

    # ---- a stream
    def start(self, address, app, picture, env=None):
        self._ready()
        for old in glob.glob(os.path.join(self.folder, "Moonlight-*.log")):
            try:
                os.remove(old)
            except OSError:
                pass
        with open(os.path.join(self.folder, "output.log"), "wb") as out:
            self.child = stream_child.Child(self.command(address, app, picture), self.folder, os.path.join(self.folder, "running"),
                                            env=env, output=out, hidden=False,
                                            goodbye=lambda pid: stream_child.tell_windows(pid, 0x10))             # WM_CLOSE, as its X does
        log.info("screen: Moonlight started (%dx%d at %d, %d Mbit/s)", picture["w"], picture["h"], picture["hz"], picture["kbit"] // 1000)

    @property
    def running(self):
        return self.child is not None and self.child.running

    def stop(self):
        if self.child is not None:
            self.child.stop()

    def _text(self):
        text = ""
        for path in [os.path.join(self.folder, "output.log"), *sorted(glob.glob(os.path.join(self.folder, "Moonlight-*.log")))]:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text += f.read() + "\n"
            except OSError:
                pass
        return text

    def last_words(self, n=12):
        return "\n".join(self._text().strip().splitlines()[-n:])

    def report(self):
        """What its log says so far: {"picture": "2560x1440x165"} once there is one, "error" in its words, and after the end
        "numbers" (see numbers())."""
        return read_log(self._text())


def read_log(text):
    out = {}
    m = re.search(r"Video stream is (\d+x\d+x\d+)", text)
    if m:
        out["picture"] = m[1]
    m = re.search(r"(?:First|Received first) (?:video )?(?:packet|frame)|Received first video packet", text)
    if m or "Global video stats" in text:
        out["shown"] = True
    if "Qt Critical:" in text:                   # (it shows a box about it, and waits for somebody to close that)
        out["gave_up"] = True
    m = re.findall(r"Host returned error: ([^\n]+?)(?: \(Error -?\d+\))?\s*$", text, re.M)
    if m:
        out["host_said"] = m[-1][:200]
    if "Received first audio packet" in text:
        out["sound"] = True
    m = re.search(r"Using (?:FFmpeg )?(?:video )?decoder:? *([\w.+-]+)|FFmpeg-based video decoder chosen: *([\w .+-]+)", text)
    if m:
        out["decoder"] = (m[1] or m[2]).strip()
    bad = [m[1] or m[2] for m in re.finditer(r"(?:Connection terminated: (-?\d+)|Failed [^\n:]{0,60}: ([^\n]{1,160}))", text)]
    if bad:
        out["error"] = bad[-1].strip()
    if "Global video stats" in text:
        out["numbers"] = numbers(text[text.rindex("Global video stats"):])
    return out


def numbers(text):
    """Moonlight's summary of a stream: how long everything took, and what got lost."""
    def find(pattern):
        m = re.search(pattern, text)
        return float(m[1]) if m else None
    return {k: v for k, v in {
        "arrived": find(r"Incoming frame rate from network: ([\d.]+)"), "decoded": find(r"Decoding frame rate: ([\d.]+)"),
        "drawn": find(r"Rendering frame rate: ([\d.]+)"), "send_ms": find(r"Host processing latency min/max/average: [\d.]+/[\d.]+/([\d.]+)"),
        "send_least": find(r"Host processing latency min/max/average: ([\d.]+)"),
        "lost": find(r"Frames dropped by your network connection: ([\d.]+)"), "jitter": find(r"Frames dropped due to network jitter: ([\d.]+)"),
        "network_ms": find(r"Average network latency: (\d+) ms"), "network_varies": find(r"variance: (\d+) ms"),
        "decode_ms": find(r"Average decoding time: ([\d.]+)"), "draw_ms": find(r"Average rendering time[^:]*: ([\d.]+)"),
    }.items() if v is not None}


def _bytes(data):
    """A certificate or key, as Qt writes bytes into a settings file."""
    if isinstance(data, bytes):
        data = data.decode("ascii")
    return '"@ByteArray(' + data.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + ')"'


def _text(s):
    """A text, as Qt writes it into a settings file: anything but plain characters as \\x and its number, and a letter
    after that which could be read as part of the number the same way."""
    out, number_before = "", False
    units = str(s).encode("utf-16-be")
    for i in range(0, len(units), 2):
        n = units[i] << 8 | units[i + 1]
        plain = 0x20 <= n <= 0x7E and not (number_before and chr(n) in "0123456789abcdefABCDEF")
        out += ("\\" + chr(n) if chr(n) in '"\\' else chr(n)) if plain else f"\\x{n:x}"
        number_before = not plain
    return f'"{out}"'
