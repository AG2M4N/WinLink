"""
The sending side: Sunshine, run by WinLink while somebody has this computer's screen open.

This is the only file that knows Sunshine. It uses what its developers offer for that: the settings file, the web API on
this computer, and the log (see docs/streaming.md). It has a folder, ports and a login of its own, so it gets along with a
Sunshine or Apollo that's installed here, and its web page is never open to other computers.
"""

import base64
import http.client
import json
import logging
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time

import stream_child
from stream_pair import Server, StreamError

log = logging.getLogger("winlink")
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"

PORT = 46989                    # the GameStream port; the others lie around it (-5 ... +21), as Sunshine places them
AROUND_TCP, AROUND_UDP = (-5, 0, 1, 21), (9, 10, 11, 13)
START_WAIT = 60                 # it tries out every video chip first

# How Sunshine calls the chips in its log -> what the person knows them as
CHIPS = {"nvenc": "NVIDIA", "amdvce": "AMD", "quicksync": "Intel", "videotoolbox": "Apple", "vaapi": "AMD or Intel", "vulkan": "graphics chip",
         "mediafoundation": "Qualcomm", "software": "no video chip"}


def free_ports(port):
    """`port`, or the next place where nothing else uses what Sunshine needs."""
    for base in range(port, port + 1000, 100):
        try:
            for kind, around in ((socket.SOCK_STREAM, AROUND_TCP), (socket.SOCK_DGRAM, AROUND_UDP)):
                for d in around:
                    with socket.socket(socket.AF_INET, kind) as s:
                        if kind == socket.SOCK_STREAM and not IS_WIN:
                            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)     # (as Sunshine does: one that has just closed is free)
                        s.bind(("0.0.0.0", base + d))
            return base
        except OSError:
            continue
    raise StreamError("other programs use all the network ports this needs")


def _service(name):
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SYSTEM\\CurrentControlSet\\Services\\" + name))
        return True
    except OSError:
        return False


def vigembus():
    """Windows: is the driver for virtual controllers there (gamepad.py installs it)?"""
    return _service("ViGEmBus")


def _speaker():
    """Windows: the speaker that plays into nothing, if it's WinLink's own (Steam's it finds by itself)."""
    import stream_setup
    sink = stream_setup.silent_speaker()
    return {"virtual_sink": sink} if sink else {}


def _plain(folder):
    """Windows: Sunshine opens some of its files the old way, in which letters that aren't in this PC's alphabet are lost (C:\\Users\\Jörg, or
    worse). So its folder gets a path without them: Windows' short name for it, or else a folder of its own that only this person can open."""
    if not IS_WIN or folder.isascii():
        return folder
    import ctypes
    import hashlib
    os.makedirs(folder, mode=0o700, exist_ok=True)
    short = ctypes.create_unicode_buffer(1000)
    ctypes.WinDLL("kernel32").GetShortPathNameW(folder, short, 1000)
    if short.value and short.value.isascii():
        return short.value
    import stream_setup
    other = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "WinLink", "host-" + hashlib.sha256(folder.lower().encode()).hexdigest()[:16])
    os.makedirs(other, exist_ok=True)
    code, said = stream_setup._run("icacls", other, "/inheritance:r", "/grant:r", f"*{stream_setup.my_sid()}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F")
    if code:
        log.warning("screen: %s: %s", other, said)
    return other


class _Door:
    """Windows: Sunshine 2026.9 asks a program that comes with a paid controller driver three times whether it's there, and waits
    almost 8 seconds each time for the pipe it would answer on. With a pipe of that name (ours, and nobody behind it) it sees at
    once that it isn't. Open while Sunshine starts, and not where that program really is. If it's ever called something else,
    starting just takes longer."""
    PIPE, SERVICE = r"\\.\pipe\libvirtualhid-broker", "libvirtualhid_broker"

    def __init__(self):
        self.pipes = []
        if not IS_WIN or _service(self.SERVICE):
            return
        import ctypes
        self.k = k = ctypes.WinDLL("kernel32")
        k.CreateNamedPipeW.restype, k.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
        for _ in range(8):                       # (each can be opened once)
            pipe = k.CreateNamedPipeW(self.PIPE, 3, 0x04 | 0x02 | 0x08, 255, 512, 512, 0, None)       # two-way; messages; not from other computers
            if pipe and pipe != ctypes.c_void_p(-1).value:
                self.pipes.append(pipe)

    def close(self):
        while self.pipes:
            self.k.CloseHandle(self.pipes.pop())


class Sunshine:
    name = "sunshine"

    def __init__(self, program, folder, port=PORT):
        self.program, self.folder, self.port = program, _plain(folder), port
        self.child, self.lock = None, threading.RLock()
        self.login = self.told = None
        self.always = {}                         # settings that hold for every start (let_control)

    # ---- running it
    def _path(self, *parts):
        return os.path.join(self.folder, *parts)

    def _home(self):
        """It looks for its parts where it's started, so that's its own folder (everything of ours has a full path). On Linux the
        program lies in usr/bin of that folder. AppRun, next to it, is a script that would stay between us and the program: ending
        the script wouldn't end the program."""
        folder = os.path.dirname(self.program)
        return os.path.dirname(os.path.dirname(folder)) if folder.endswith(os.path.join("usr", "bin")) else folder

    def settings(self, name, more):
        """Its settings file. Only names from its documentation (docs/configuration.md there)."""
        return {"sunshine_name": name, "port": self.port, "address_family": "ipv4", "upnp": "disabled", "origin_web_ui_allowed": "pc",
                "system_tray": "disabled", "notify_pre_releases": "disabled", "min_log_level": "info",
                "lan_encryption_mode": 2, "wan_encryption_mode": 2,          # the picture is always encrypted
                # Controllers: with the driver WinLink has anyway. (Without this it looks for one that costs money, for a long time)
                **({"gamepad_driver": "vigembus" if vigembus() else "none"} if IS_WIN else {"gamepad_driver": "none"} if IS_MAC else {}),
                **(_speaker() if IS_WIN else {}),
                "log_path": self._path("sunshine.log"), "file_state": self._path("state.json"), "credentials_file": self._path("login.json"),
                "file_apps": self._path("apps.json"), "pkey": self._path("server.key"), "cert": self._path("server.crt"), **more}

    def let_control(self, keys, pads):
        """From the next start: may whoever looks use their keyboard and mouse here, and their controllers? (This computer's own always work.)"""
        self.always = {**({} if keys else {"keyboard": "disabled", "mouse": "disabled"}), **({} if pads else {"controller": "disabled"})}

    def start(self, name, apps=(), **more):
        """Runs it, and returns once it answers. name: what this computer is called; apps: what can be opened besides the
        desktop; more: further settings of Sunshine's."""
        with self.lock:
            more = {**self.always, **more}
            told = name, [{"name": "Desktop", "image-path": "desktop.png"}, *apps], more
            if self.running:
                if told == self.told:
                    try:
                        return self.info()
                    except (OSError, StreamError):
                        log.warning("screen: Sunshine runs but doesn't answer")
                self.stop()                      # (it reads what it's told only when it starts)
            os.makedirs(self.folder, mode=0o700, exist_ok=True)
            self.port, self.told = free_ports(self.port), told
            with open(self._path("apps.json"), "w", encoding="utf-8") as f:
                json.dump({"env": {}, "apps": told[1]}, f, indent=1)
            with open(self._path("sunshine.conf"), "w", encoding="utf-8") as f:
                f.writelines(f"{k} = {str(v).replace(chr(10), ' ')}\n" for k, v in self.settings(name, more).items())
            try:
                os.remove(self._path("sunshine.log"))
            except OSError:
                pass
            if IS_WIN:
                import stream_setup
                stream_setup.sound_before(self._path("sound.json"))
            door, began = _Door(), time.monotonic()
            with open(self._path("output.log"), "wb") as out:
                self.child = stream_child.Child([self.program, self._path("sunshine.conf")], self._home(), self._path("running"), output=out,
                                                # (Sunshine would announce itself to other Moonlights, and a Mac would ask the person about that. WinLink
                                                # tells the other side itself; with this, macOS's Bonjour library finds nobody to tell)
                                                env={"DNSSD_UDS_PATH": self._path("no-bonjour")} if IS_MAC else None,
                                                goodbye=lambda pid: stream_child.tell_windows(pid, 0x16, 1, "SunshineSessionMonitorClass"))
                # (WM_ENDSESSION: "Windows is closing", which it ends cleanly for, and puts the screens back as they were)
            try:
                while True:
                    try:
                        info = self.info()
                        self._sign_in()
                        log.info("screen: Sunshine started in %.1f s", time.monotonic() - began)
                        return info
                    except (OSError, StreamError, http.client.HTTPException):
                        if not self.running:
                            raise StreamError(self._why("Sunshine ended right away")) from None
                        if time.monotonic() > began + START_WAIT:
                            self.stop()
                            raise StreamError(self._why("Sunshine didn't start in time")) from None
                        time.sleep(0.2)
            finally:
                door.close()

    @property
    def running(self):
        return self.child is not None and self.child.running

    def tidy(self):
        """One that an earlier WinLink left behind when it crashed."""
        stream_child.clear(self._path("running"), self.program)
        self._sound_back()

    def stop(self):
        with self.lock:
            child, self.child = self.child, None
        if child is not None:
            child.stop()
            self._sound_back()
            log.info("screen: Sunshine stopped")

    def _sound_back(self):
        if IS_WIN:
            import stream_setup
            stream_setup.sound_back(self._path("sound.json"))

    def info(self):
        return Server("127.0.0.1", self.port, timeout=3).info()

    # ---- its log
    def _log(self):
        for name in ("sunshine.log", "output.log"):          # (the second: when it ends before it can write its own)
            try:
                with open(self._path(name), encoding="utf-8", errors="replace") as f:
                    text = f.read()
                if text.strip():
                    return text
            except OSError:
                pass
        return ""

    def log_text(self):
        return self._log()

    def blind(self):
        """Did it find no screen to send, or nothing that packs the pictures? (It runs on all the same, and refuses everybody.)"""
        return "Unable to find display or encoder" in self._log()

    def last_words(self, n=15):
        return "\n".join(self._log().splitlines()[-n:])

    def _why(self, what):
        """The last thing it complained about, for the person (and all of its last lines for WinLink's log)."""
        lines = self._log().splitlines()
        log.warning("screen: %s. Its last lines:\n%s", what, self.last_words())
        if missing := re.search(r"error while loading shared libraries: ([\w.+-]+)", self._log()):
            return f"this computer's system lacks a part that's needed ({missing[1]})"
        bad = [m[1].strip() for line in lines if (m := re.search(r"\b(?:Fatal|Error):\s*(.+)", line))]
        return f"{what}: {bad[-1][:160]}" if bad else what

    def chip(self):
        """Which video chip it found: {"id": "nvenc", "name": "NVIDIA", "codecs": ["h264", "hevc", "av1"]} or None."""
        found = re.findall(r"Found (H\.264|HEVC|AV1) encoder:\s*\S+\s*\[(\w+)\]", self._log())
        if not found:
            return None
        which = found[-1][1]
        return {"id": which, "name": CHIPS.get(which, which), "codecs": sorted({c.lower().replace(".", "") for c, w in found if w == which})}

    # ---- its web API, on this computer only
    def _login(self):
        """A login WinLink makes up for itself. Nobody has to know it."""
        if self.login is None:
            path = self._path("winlink-login")
            try:
                with open(path, encoding="ascii") as f:
                    user, _, password = f.read().strip().partition(":")
                if not password:
                    raise ValueError("empty")
            except (OSError, ValueError):
                user, password = "winlink", secrets.token_urlsafe(24)
                with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
                    f.write(f"{user}:{password}")
            self.login = user, password
        return self.login

    def _headers(self):
        return {"Authorization": "Basic " + base64.b64encode(":".join(self._login()).encode()).decode()}

    def api(self, method, path, body=None, headers=None, timeout=10):
        """-> (status, answer as JSON or None, response headers)"""
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE            # (on this computer, with a certificate of its own)
        c = http.client.HTTPSConnection("127.0.0.1", self.port + 1, timeout=timeout, context=tls)
        try:
            data = None if body is None else json.dumps(body).encode()
            c.request(method, path, data, {**(self._headers() if headers is None else headers), "Connection": "close",
                                           **({"Content-Type": "application/json"} if data is not None else {})})
            r = c.getresponse()
            text = r.read(4 << 20)
            try:
                return r.status, json.loads(text), r.headers
            except ValueError:
                return r.status, None, r.headers
        finally:
            c.close()

    def _sign_in(self):
        """The first time, it has no login yet and takes the one it's given."""
        user, password = self._login()
        status, _, _ = self.api("GET", "/api/clients/list")
        if status == 200:
            return
        self.api("POST", "/api/password", {"currentUsername": "", "currentPassword": "", "newUsername": user,
                                           "newPassword": password, "confirmNewPassword": password}, headers={})
        status, _, _ = self.api("GET", "/api/clients/list")
        if status != 200:
            raise StreamError(f"Sunshine doesn't let WinLink in ({status})")

    # ---- who may look
    def _waiting(self):
        """Devices that are pairing right now: their numbers. None: this version doesn't say (before 2026.906)."""
        status, answer, _ = self.api("GET", "/api/pin")
        if status != 200 or not isinstance(answer, dict) or "pairings" not in answer:
            return None
        return [p["id"] for p in answer["pairings"] if isinstance(p, dict) and isinstance(p.get("id"), str)]

    def let_in(self, digits, name, wait=15):
        """Hands in the code for the device that's pairing now. True once the two know each other."""
        end = time.monotonic() + wait
        while time.monotonic() < end and self.running:
            try:
                waiting = self._waiting()
                for which in [None] if waiting is None else waiting:
                    body = {"pin": digits, "name": name[:60]}
                    if which is not None:
                        body["pairing_id"] = which
                    status, answer, _ = self.api("POST", "/api/pin", body, timeout=20)
                    if status == 200 and isinstance(answer, dict) and answer.get("status") in (True, "true", 1):
                        return True
            except (OSError, http.client.HTTPException):                      # (it's being stopped)
                pass
            time.sleep(0.15)
        return False

    def devices(self):
        """[{"uuid", "name"}] it knows."""
        _, answer, _ = self.api("GET", "/api/clients/list")
        found = (answer or {}).get("named_certs") or []
        return [{"uuid": str(d.get("uuid", "")), "name": str(d.get("name", ""))} for d in found if isinstance(d, dict)]

    def forget(self, name):
        """A device that isn't paired with WinLink any more mustn't be known here either."""
        for d in self.devices():
            if d["name"] == name[:60]:
                self.api("POST", "/api/clients/unpair", {"uuid": d["uuid"]})

    def close_app(self):
        self.api("POST", "/api/apps/close", {})


class Apollo(Sunshine):
    """The variant with a virtual screen of its own. It wants a sign-in that it answers with a cookie, and doesn't say who's
    waiting to pair. (Not inside WinLink at the moment: docs/streaming.md says why.)"""
    name = "apollo"
    cookie = None

    def _headers(self):
        if self.cookie is None:
            user, password = self._login()
            status, _, headers = self.api("POST", "/api/login", {"username": user, "password": password}, headers={})
            self.cookie = (headers.get("Set-Cookie") or "").split(";")[0] if status == 200 else None
        return {"Cookie": self.cookie} if self.cookie else {}

    def _waiting(self):
        return None
