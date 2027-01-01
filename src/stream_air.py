"""
A Mac's Wi-Fi that doesn't pause while a screen is open.

A Mac has one Wi-Fi radio. To look for AirDrop, AirPlay and Handoff devices (Apple calls that AWDL) it leaves the network twice a second
for a tenth of a second. Nobody notices while reading; a moving picture jumps, and sound crackles. Measured on a MacBook Air: 12 pauses
in 6 seconds, the longest 99 ms; without that search none, and no answer took longer than 14 ms.

Only the administrator may switch it off (ifconfig awdl0 down), and macOS switches it on again whenever it likes. So the person is asked
once, and then there's a small service of the system for it. macOS starts that when WinLink connects to its socket, as it does with
ssh. It keeps the search off as long as WinLink sends a line every second, and no longer: when WinLink closes a screen, ends or crashes,
the search is back at once. It can do nothing else, whoever talks to it.
"""
import base64
import logging
import os
import plistlib
import re
import select
import shlex
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time

from stream_here import run

log = logging.getLogger("winlink")
IS_MAC = sys.platform == "darwin"
NAME = "local.winlink.wifi"
PLIST = f"/Library/LaunchDaemons/{NAME}.plist"
ROOM = "/Library/Application Support/WinLink"
TOOL = ROOM + "/winlink-wifi"
SOCKET = "/var/run/winlink-wifi.socket"
ASKS = "WinLink wants to keep this Mac's Wi-Fi from pausing while a screen is open."

TOOL_TEXT = """#!/bin/bash
# Part of WinLink, there since you clicked "Set up" under Screens. "Undo" there takes it away again.
# As long as WinLink sends a line every second, this Mac's Wi-Fi doesn't leave its network to look for AirDrop and AirPlay devices.
trap '' PIPE
trap 'exit 0' TERM HUP INT
trap '/sbin/ifconfig awdl0 up' EXIT
while read -r -t 5 line; do /sbin/ifconfig awdl0 down && echo off || echo none; done 2>/dev/null
"""


def _plist(uid):
    return plistlib.dumps({
        "Label": NAME, "ProgramArguments": [TOOL], "AssociatedBundleIdentifiers": ["local.winlink"],
        "inetdCompatibility": {"Wait": False},                                  # (macOS accepts each connection, and starts the tool for it)
        "Sockets": {"WinLink": {"SockPathName": SOCKET, "SockPathOwner": uid, "SockPathMode": 0o600}}})


def installed():
    """Is the service there, for this person, and as this WinLink would make it?"""
    if not IS_MAC:
        return False
    try:
        with open(PLIST, "rb") as f, open(TOOL, encoding="utf-8") as g:
            return f.read() == _plist(os.getuid()) and g.read() == TOOL_TEXT
    except OSError:
        return False


def _steps(what):
    """What the administrator does, as one line for a shell. The two files come with it: nobody can change them on the way."""
    put = lambda data, path, mode: (f"echo {base64.b64encode(data).decode()} | /usr/bin/base64 -D > {shlex.quote(path)}",
                                    f"chown root:wheel {shlex.quote(path)}", f"chmod {mode} {shlex.quote(path)}")
    away = [f"(launchctl bootout system/{NAME} 2>/dev/null || true)", f"rm -f {PLIST} {shlex.quote(TOOL)}"]
    if what == "remove":
        return " && ".join([*away, f"(rmdir {shlex.quote(ROOM)} 2>/dev/null || true)"])
    return " && ".join([*away, f"mkdir -p {shlex.quote(ROOM)}", f"chown root:wheel {shlex.quote(ROOM)}", f"chmod 755 {shlex.quote(ROOM)}",
                        *put(TOOL_TEXT.encode(), TOOL, 755), *put(_plist(os.getuid()), PLIST, 644),
                        f"launchctl enable system/{NAME}", f"(launchctl bootstrap system {PLIST} || (sleep 2; launchctl bootstrap system {PLIST}))"])


def _as_administrator(line):
    """macOS asks the person for the password. -> "" (done), "no" (they'd rather not), or what went wrong"""
    r = subprocess.run(["/usr/bin/osascript", "-e", "on run argv", "-e", "do shell script (item 1 of argv) with prompt (item 2 of argv) with administrator privileges",
                        "-e", "end run", line, ASKS], capture_output=True, text=True, errors="replace", timeout=600)
    if r.returncode == 0:
        return ""
    return "no" if "-128" in r.stderr else r.stderr.strip()[-300:] or "macOS said no"


def ask(what="install", run_it=_as_administrator):
    """After a click: puts the service there, or takes it away. -> as _as_administrator"""
    try:
        said = run_it(_steps(what))
    except (OSError, subprocess.SubprocessError) as e:
        said = str(e)
    log.info("Wi-Fi without pauses: %s: %s", what, said or "done")
    return said


# ---------------------------------------------------------------- does it pause at all?
def _router():
    """The router's address, if this Mac gets to it over Wi-Fi; else None."""
    text = run("/sbin/route", "-n", "get", "default")
    gate, card = (re.search(rf"{k}: (\S+)", text) for k in ("gateway", "interface"))
    wifi = re.search(r"Hardware Port: Wi-Fi\nDevice: (\S+)", run("/usr/sbin/networksetup", "-listallhardwareports"))
    return gate[1] if gate and card and wifi and card[1] == wifi[1] and re.fullmatch(r"[\d.]+", gate[1]) else None


def _knock(address, seconds, every=0.01):
    """Asks it a hundred times a second whether it's there (as ping does; macOS allows that to everybody). -> [(when, how long the answer
    took, or None)]"""
    def packet(n):
        body = struct.pack("!HH", os.getpid() & 0xffff, n) + b"WinLink."
        total = 0x0800 + sum(struct.unpack(f"!{len(body) // 2}H", body))
        total = (total >> 16) + (total & 0xffff)
        return struct.pack("!BBH", 8, 0, ~(total + (total >> 16)) & 0xffff) + body
    sent, back, n = {}, {}, 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP) as s:
        s.setblocking(False)
        start = following = time.monotonic()
        while (now := time.monotonic()) < start + seconds + 0.3:
            if following <= now < start + seconds:
                following += every
                n += 1
                sent[n] = now
                try:
                    s.sendto(packet(n), (address, 0))
                except OSError:                  # (no room at the moment, or no way there)
                    pass
            if select.select([s], [], [], 0.002)[0]:
                data, who = s.recvfrom(256)
                answer = data[(data[0] & 15) * 4:] if data[0] >> 4 == 4 else data            # (macOS leaves the IP header on)
                if who[0] == address and len(answer) >= 8 and answer[0] == 0 and answer[4:6] == struct.pack("!H", os.getpid() & 0xffff):
                    back.setdefault(struct.unpack("!H", answer[6:8])[0], time.monotonic())
    return [(t - start, back[k] - t if k in back else None) for k, t in sent.items()]


def _rhythm(asked, slow=0.04, apart=0.15, beat=0.524):
    """Is it away again and again, in Apple's rhythm (every 512 units of 1.024 ms)? A Wi-Fi that's just bad has none, and then this
    wouldn't help. None: hardly any answers."""
    took = [x for _, x in asked if x is not None]
    if len(took) < len(asked) / 2 or len(took) < 20:
        return None
    usual, away, last = statistics.median(took), [], None
    for when, x in asked:
        if x is None or x > usual + slow:
            if last is None or when - last > apart:
                away.append(when)
            last = when
    steps = [(b - a) / beat for a, b in zip(away, away[1:])]
    return len(steps) >= 2 and sum(round(x) in (1, 2) and abs(x - round(x)) < 0.14 for x in steps) >= 0.7 * len(steps)


def pauses(seconds=2.5):
    """Does this Mac's Wi-Fi keep leaving its network? True, False; None: no Wi-Fi, or no telling."""
    try:
        router = _router()
        return _rhythm(_knock(router, seconds)) if router and "<UP" in run("/sbin/ifconfig", "awdl0")[:60] else None
    except OSError as e:
        log.info("Wi-Fi without pauses: couldn't look: %s", e)
        return None


# ---------------------------------------------------------------- for stream.py
class Air:
    """What the Screens page says about it, and the connection to the service while a screen is open."""

    def __init__(self, on_change=lambda: None):
        self.on_change = on_change
        self.on, self.pauses, self.asking, self.problem = installed(), None, False, ""
        self.off = False                         # the search is off now, the service says
        self._why, self._lock, self._wake, self._looked = set(), threading.Lock(), threading.Event(), 0.0
        self._thread = None

    def state(self):
        return {"on": self.on, "pauses": bool(self.pauses), "asking": self.asking, "problem": self.problem}

    def look(self, after=0.0):
        """Finds out whether there's anything to do, at most every ten minutes, and not while a screen is open."""
        def work():
            time.sleep(after)
            if self._why or self.on or time.monotonic() - self._looked < 600 and self._looked:
                return
            self._looked = time.monotonic()
            was, self.pauses = self.pauses, pauses()
            if self.pauses:
                log.info("Wi-Fi without pauses: this Mac's Wi-Fi keeps leaving its network")
            if was != self.pauses:
                self.on_change()
        threading.Thread(target=work, daemon=True, name="wifi look").start()

    def set_up(self, what="install"):
        """After a click."""
        if self.asking:
            return
        self.asking, self.problem = True, ""
        self.on_change()

        def work():
            said = ask(what)
            self.on, self.asking = installed(), False
            self.problem = "" if said == "no" or self.on == (what == "install") else "That didn't work. Activity says why"
            with self._lock:
                self._go()
            self.on_change()
        threading.Thread(target=work, daemon=True, name="wifi set-up").start()

    def hold(self, why, on):
        """A screen is open, or isn't any more. why: which one (this Mac's on another device, or another computer's here)"""
        with self._lock:
            (self._why.add if on else self._why.discard)(why)
            self._wake.set()
            self._go()

    def settle(self, longest=8.0):
        """Once it's off, the radio needs some seconds to come to rest: waits for that, before something is measured."""
        end = time.monotonic() + longest
        router = _router() if self.on and self._why else None
        while router and time.monotonic() < end:
            took = [x for _, x in _knock(router, 0.4, 0.02) if x is not None]
            if self.off and len(took) > 10 and max(took) < 0.04:
                return
            time.sleep(0.2)

    def _go(self):
        if self._why and self.on and self._thread is None:
            self._thread = threading.Thread(target=self._keep, daemon=True, name="wifi")
            self._thread.start()

    def _keep(self):
        said = ""
        while True:
            with self._lock:
                if not (self._why and self.on):
                    self._thread, self.off = None, False
                    return
            if _router() is None:                # a cable: nothing to gain
                self._wake.clear()
                self._wake.wait(20)
                continue
            try:
                with socket.socket(socket.AF_UNIX) as s:
                    s.settimeout(6)
                    s.connect(SOCKET)
                    while self._why and self.on:
                        self._wake.clear()
                        s.sendall(b"\n")
                        answer = s.recv(64)
                        if not answer:
                            raise ConnectionError("it hung up")
                        if b"off" in answer and not self.off:
                            log.info("Wi-Fi without pauses: a screen is open, AirDrop and AirPlay rest")
                        self.off = b"off" in answer
                        self._wake.wait(1)
            except OSError as e:
                self.off = False
                if said != str(e):
                    said = str(e)
                    log.warning("Wi-Fi without pauses: %s", e)
                if isinstance(e, (FileNotFoundError, ConnectionRefusedError)):         # (switched off under Login Items & Extensions, say)
                    self.on, self.pauses = False, True
                    self.on_change()
                self._wake.wait(3)
