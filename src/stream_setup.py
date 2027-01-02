"""
Windows: what opening this PC's screen elsewhere needs that only an administrator may change. Done once, after one question of
Windows' own, and only when the person clicks "Set up":

  the firewall       lets other computers reach WinLink's Sunshine: from local networks and Tailscale, not from the internet.
  an extra screen    the Virtual Display Driver. With it the other computer gets a picture in its own size and refresh rate, whatever
                     this PC's monitor can do, and even without one. The screen is a device that's switched off; two scheduled tasks
                     switch it on and off, so that needs no administrator any more. All they do is run Windows' pnputil on that one device.
                     While it's on, this PC's own monitor is dark. So it also goes off by itself as soon as WinLink is gone, however that
                     happened, and whenever Windows starts.
  controllers        ViGEmBus, the driver for virtual controllers (the same that the Controllers page installs).
  sound              a speaker that plays into nothing. With it there's sound on the other computer even if this PC has no speakers, and
                     this PC stays quiet meanwhile. Where Steam is, its "Steam Streaming Speakers". Else one of WinLink's own, which is
                     only there while somebody looks (Speaker), with the driver of Synchronous Audio Router.

The elevated part is WinLink itself: `WinLink.exe --screen-setup install <the person's SID>` or `remove`. It works out everything else
by itself. What it does goes into setup.log, which WinLink then shows under Activity.
"""

import collections
import ctypes
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from xml.sax.saxutils import escape

log = logging.getLogger("winlink")
NO_WINDOW = 0x08000000

RULE, OWN_RULE = "WinLink screen", "WinLink"
FROM = "localsubnet,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,169.254.0.0/16,100.64.0.0/10"          # (the last one is Tailscale's)
DEVICE = r"Root\MttVDD"                          # what MttVDD.inf is for
MADE_BY = "MTT"                                  # the manufacturer in its monitor's data
FIREWALL_KEY = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
DRIVER_KEY = r"SOFTWARE\MikeTheTech\VirtualDisplayDriver"
TASK_ON, TASK_OFF = r"WinLink\Screen on", r"WinLink\Screen off"
DISPLAY_CLASS = uuid.UUID("4d36e968-e325-11ce-bfc1-08002be10318")
FIREWALL, SCREEN, PADS, SOUND = 1, 2, 4, 8       # the elevated part's exit code: what didn't work
SPEAKERS = "Steam Streaming Speakers"
SPEAKER, MEDIA_CLASS = r"SW\{0BCFFA5C-E754-48CF-A783-A64C0DC0BB2C}", uuid.UUID("4d36e96c-e325-11ce-bfc1-08002be10318")      # what SynchronousAudioRouter.inf is for
SPEAKER_ID, SPEAKER_NOTE = "winlink-silent", "{f4b15b6f-8c3f-48b6-a115-42fde19ef05b},0"                                       # the speaker that helper/speaker_windows.go makes with it, and where the driver notes that
OURS = "speaker"                                 # a file in folder(): that driver is there because WinLink has added it
REVISION = "3"                                   # of what _install_screen() does: with another one there, the set-up is offered again
ITSELF = sys.executable if getattr(sys, "frozen", False) else None             # WinLink.exe: whoever wants to open a screen asks it first


def folder():
    """The extra screen's settings. The driver reads them, and WinLink writes them as the person who uses it."""
    return os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "WinLink", "Screen")


# ================================================================ without administrator rights: what's there
def _reg():
    import winreg
    return winreg


def _value(path, name):
    winreg = _reg()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _values(path):
    winreg = _reg()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                yield winreg.EnumValue(k, i)[:2]
    except OSError:
        return


def _keys(path):
    winreg = _reg()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return []


def firewall_open(program):
    """Is there a rule that lets `program` be reached, and none against it (or no firewall)? One for private networks only doesn't count:
    to Windows most home networks are public ones."""
    if all(_value(rf"{FIREWALL_KEY}\{p}Profile", "EnableFirewall") == 0 for p in ("Domain", "Standard", "Public")):
        return True
    good = False
    for _, rule in _values(rf"{FIREWALL_KEY}\FirewallRules"):
        parts = dict(p.split("=", 1) for p in str(rule).split("|") if "=" in p)
        if os.path.normcase(os.path.expandvars(parts.get("App", ""))) != os.path.normcase(program) or parts.get("Dir") != "In" or parts.get("Active") != "TRUE":
            continue
        if parts.get("Action") == "Block":
            return False
        where = re.findall(r"\bProfile=(\w+)", str(rule))
        good = good or not where or "Public" in where
    return good


def device(what=DEVICE, kind="DISPLAY"):
    """The extra screen's device ("ROOT\\DISPLAY\\0000"), or None. device(SPEAKER, "MEDIA"): the one that makes speakers."""
    for number in range(16):
        where = rf"ROOT\{kind}\{number:04d}"
        ids = _value(rf"SYSTEM\CurrentControlSet\Enum\{where}", "HardwareID")
        if ids and what.lower() in [i.lower() for i in ids]:
            return where
    return None


def has_screen():
    """Did WinLink add one (and not somebody else, who wouldn't expect it to come and go)?"""
    try:
        with open(os.path.join(folder(), "ready"), encoding="ascii") as f:
            return f.read().strip() == REVISION and has_ours() and device() is not None
    except OSError:
        return False


def has_ours():
    path = _value(DRIVER_KEY, "VDDPATH")
    return bool(path) and os.path.normcase(path) == os.path.normcase(folder())


def has_pads():
    return _value(r"SYSTEM\CurrentControlSet\Services\ViGEmBus", "ImagePath") is not None


_Sound = collections.namedtuple("_Sound", "number maker name monitor note")     # note: what made it, if it's one of ours


def _sounds():
    """What can play sound here now."""
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
    for one in _keys(base):
        if _value(rf"{base}\{one}", "DeviceState") == 1:                     # (active: there, and plugged in)
            more = {k.lower(): v for k, v in _values(rf"{base}\{one}\Properties")}
            yield _Sound(one, str(more.get("{b3f8fa53-0004-438e-9003-51a46e139bfc},6", "")), str(more.get("{a45c254e-df1c-4efd-8020-67d146a850e0},2", "")),
                         more.get("{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},0") == 9, str(more.get(SPEAKER_NOTE, "")))             # (9: DigitalAudioDisplayDevice)


def _silent(sound):
    return SPEAKERS in sound.maker or sound.note == SPEAKER_ID


def has_sound():
    """Can anything play sound here? If not, Windows doesn't even let programs make any, and there's none to send."""
    return any(True for _ in _sounds())


def plays_aloud():
    """Is there an output that somebody at this PC could hear?"""
    return any(not _silent(s) for s in _sounds())


def sound_goes_dark():
    """Is the only sound here in a monitor? Then there's none while that is off."""
    found = list(_sounds())
    return bool(found) and all(s.monitor for s in found)


def can_be_silent():
    """Is there a silent speaker while somebody looks?"""
    return any(SPEAKERS in s.maker for s in _sounds()) or device(SPEAKER, "MEDIA") is not None


def silent_speaker():
    """The one that's there now, as Sunshine's "virtual_sink" wants it: "" for Steam's, which it finds by itself. None: there isn't one."""
    found = list(_sounds())
    if any(SPEAKERS in s.maker for s in found):
        return ""
    return next(("{0.0.0.00000000}." + s.number for s in found if s.note == SPEAKER_ID), None)


class Speaker:
    """A silent speaker called "WinLink", for as long as this is open: the helper holds it (helper/speaker_windows.go), and ends with WinLink.
    OSError: there's none."""
    def __init__(self, wait=8):
        from stream_child import _in_our_job
        from tsembed import helper_path
        self.proc = subprocess.Popen([helper_path(), "speaker", "WinLink"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                     creationflags=NO_WINDOW)
        _in_our_job(self.proc)
        said = self.proc.stdout.readline().strip()
        if said != "READY":
            self.close()
            raise OSError(said or "the helper ended")
        end = time.monotonic() + wait            # (Windows lists it a moment later)
        while silent_speaker() is None:
            if time.monotonic() > end or not self.there:
                self.close()
                raise OSError("Windows doesn't show it")
            time.sleep(0.05)

    @property
    def there(self):
        return self.proc.poll() is None

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


class _Com:
    """The two things of Windows' sound that can't be read in the registry: which device plays by default, and choosing that. (Windows has
    no official way to choose; this is the one its own Settings take, and Sunshine too.)"""
    def __init__(self):
        self.ole = o = ctypes.OleDLL("ole32")
        try:
            o.CoInitializeEx(None, 0)
        except OSError:                          # (it's been done, in the other way: just as good)
            pass
        self.devices, self.policy = self._new("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6"), \
            self._new("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9", "F8679F50-850A-41CF-9C72-430F290290C8")

    def _new(self, what, face):
        guid, out = [(ctypes.c_ubyte * 16)(*uuid.UUID(x).bytes_le) for x in (what, face)], ctypes.c_void_p()
        self.ole.CoCreateInstance(guid[0], None, 23, guid[1], ctypes.byref(out))
        return out

    @staticmethod
    def _call(thing, n, *args):
        kinds = [ctypes.c_wchar_p if isinstance(a, str) else ctypes.c_int if isinstance(a, int) else ctypes.c_void_p for a in args]
        table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds)(table[n])(thing, *args)

    def defaults(self):
        """{(0 plays | 1 records, 0 sounds | 1 music | 2 talking): the device's number}"""
        out = {}
        for flow in (0, 1):
            for role in (0, 1, 2):
                dev, text = ctypes.c_void_p(), ctypes.c_void_p()
                try:
                    self._call(self.devices, 4, flow, role, ctypes.byref(dev))                      # GetDefaultAudioEndpoint
                    self._call(dev, 5, ctypes.byref(text))                                           # GetId
                    out[flow, role] = ctypes.wstring_at(text.value)
                except OSError:                  # (there's none)
                    continue
        return out

    def choose(self, number, role):
        self._call(self.policy, 13, number, role)                                                    # SetDefaultEndpoint


def sound_before(path):
    """Before Sunshine starts. While somebody looks it makes the silent speaker this PC's default, and puts the old one back at the end. If it
    doesn't get to that (it hangs, or WinLink crashes and it ends with it), the PC would stay silent: so the old one is noted here."""
    try:
        quiet, now = _quiet(), {str(role): number for (flow, role), number in _Com().defaults().items() if flow == 0}
        if now and not any(_short(n) in quiet for n in now.values()):
            with open(path, "w", encoding="ascii") as f:
                json.dump(now, f)
    except OSError as e:
        log.info("screen: which speaker is the default: %s", e)


def sound_back(path):
    """After Sunshine has ended, or an earlier WinLink: is the silent speaker still the default? Then the one from before comes back."""
    try:
        with open(path, encoding="ascii") as f:
            before = json.load(f)
        os.remove(path)
        com, quiet, here = _Com(), _quiet(), {s.number.lower() for s in _sounds()}
        for (flow, role), number in com.defaults().items():
            old = before.get(str(role))
            if flow == 0 and _short(number) in quiet and isinstance(old, str) and _short(old) in here:
                com.choose(old, role)
                log.info("screen: this PC's own speaker is back (%s)", role)
    except (OSError, ValueError, AttributeError) as e:
        if not isinstance(e, FileNotFoundError):
            log.info("screen: putting this PC's own speaker back: %s", e)


def _short(number):
    """{0.0.0.00000000}.{1ed2eb2f-...} -> {1ed2eb2f-...}, as the registry has it"""
    return number[-38:].lower()


def _quiet():
    return {s.number.lower() for s in _sounds() if _silent(s)}


def _steams():
    """Steam's driver for its speakers, if Steam is here."""
    path = os.path.join(os.environ.get("COMMONPROGRAMFILES(X86)", r"C:\Program Files (x86)\Common Files"), "Steam", "drivers", "Windows10", "x64", "SteamStreamingSpeakers.inf")
    return path if os.path.exists(path) else None


def _speakers(program):
    """The driver that came with WinLink. It's for Windows 10 2004 and newer, and not for ARM."""
    path = os.path.join(os.path.dirname(os.path.dirname(program)), "silent-speaker", "SynchronousAudioRouter.inf") if program else ""
    return path if os.path.exists(path) and sys.getwindowsversion().build >= 19041 and not _arm() else None


def _arm():
    """Is this PC's processor an ARM one? (WinLink itself wouldn't notice: Windows translates for it.)"""
    mine, pc = ctypes.c_ushort(), ctypes.c_ushort()
    k = ctypes.WinDLL("kernel32")
    return bool(k.IsWow64Process2(ctypes.c_void_p(-1), ctypes.byref(mine), ctypes.byref(pc))) and pc.value == 0xAA64


def speaker_to_add(program):
    """"steam" or "own": the silent speaker that the set-up would add. None: there is one, or there's none to be had."""
    return None if can_be_silent() else "steam" if _steams() else "own" if _speakers(program) else None


def state(program):
    """{"firewall", "screen", "pads", "sound"}: True where nothing is left to do. "speaker": which one would be added."""
    add = speaker_to_add(program)
    return {"firewall": firewall_open(program) and (ITSELF is None or firewall_open(ITSELF)), "screen": has_screen(), "pads": has_pads(), "sound": add is None, "speaker": add}


# ================================================================ the extra screen, on and off
def monitors():
    r"""Every monitor of this PC: {"name": "\\.\DISPLAY1", "extra": is it ours, "on": part of the desktop, "twin": another monitor shows the
    same picture (Windows' "Duplicate", which a laptop begins with for every new monitor), "w", "h", "hz"}"""
    from stream_here import _Mode
    u = ctypes.WinDLL("user32")

    class Dev(ctypes.Structure):                 # DISPLAY_DEVICEW
        _fields_ = [("size", ctypes.c_ulong), ("name", ctypes.c_wchar * 32), ("text", ctypes.c_wchar * 128), ("flags", ctypes.c_ulong),
                    ("id", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128)]
    out, i = [], 0
    while True:
        card = Dev(size=ctypes.sizeof(Dev))
        if not u.EnumDisplayDevicesW(None, i, ctypes.byref(card), 0):
            return out
        i += 1
        screens = []
        while u.EnumDisplayDevicesW(card.name, len(screens), ctypes.byref(screen := Dev(size=ctypes.sizeof(Dev))), 0):
            screens.append(screen)
        screens = [s for s in screens if s.flags & 1] or screens[:1]          # (the active ones)
        mode = _Mode()
        mode.size = ctypes.sizeof(_Mode)
        on = bool(card.flags & 1) and bool(u.EnumDisplaySettingsW(card.name, -1, ctypes.byref(mode)))
        out += [{"name": card.name, "extra": f"\\{MADE_BY}" in s.id.upper(), "on": on, "main": bool(card.flags & 4), "twin": len(screens) > 1,
                 **({"w": mode.w, "h": mode.h, "hz": mode.hz, "at": (mode.place[0], mode.place[1])} if on else {})} for s in screens]


def _run(*command, timeout=60, cwd=None):
    r = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, creationflags=NO_WINDOW, cwd=cwd)
    return r.returncode, (r.stdout + r.stderr).strip()


def write_settings(sizes, rates, template=None):
    """What the extra screen can show: every size at every rate. The rest stays as the driver's developers set it up."""
    path = os.path.join(folder(), "vdd_settings.xml")
    with open(template or path, encoding="utf-8-sig") as f:
        text = f.read()
    def part(name, inside):
        nonlocal text
        text, n = re.subn(rf"<{name}>.*?</{name}>", lambda _: f"<{name}>{inside}</{name}>", text, count=1, flags=re.S)
        if not n:
            raise OSError(f"the driver's settings have no <{name}>")
    part("global", "".join(f"<g_refresh_rate>{r}</g_refresh_rate>" for r in rates))
    part("resolutions", "".join(f"<resolution><width>{w}</width><height>{h}</height><refresh_rate>{rates[0]}</refresh_rate></resolution>" for w, h in sizes))
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)


_held = []                                      # the file that says WinLink is there (see LIFE)


def is_on():
    return bool(_held)


def _hold(path, wait=8):
    """Opens that file, which says "somebody needs the extra screen". The task has it while it's switching the last one off: then a little later."""
    end = time.monotonic() + wait
    while True:
        try:
            return open(path, "w")  # noqa: SIM115
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.05)


def screen_on(sizes, rates, wait=15):
    """Adds the extra screen, able to show those. True once Windows has it."""
    write_settings(sizes, rates)
    if any(m["extra"] for m in monitors()):      # (still on from before, with what it could show then)
        screen_off()
    if not _held:
        _held.append(_hold(os.path.join(folder(), "in-use")))                 # (open until it goes off)
    code, said = _run("schtasks", "/run", "/tn", TASK_ON)
    if code:
        log.warning("screen: the extra screen's task doesn't start: %s", said)
        return False
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if any(m["extra"] for m in monitors()):
            return True
        time.sleep(0.2)
    log.warning("screen: the extra screen didn't come")
    return False


def screen_off(wait=10):
    while _held:
        _held.pop().close()
    if not any(m["extra"] for m in monitors()):
        return
    code, said = _run("schtasks", "/run", "/tn", TASK_OFF)
    if code:
        log.warning("screen: the extra screen can't be switched off: %s", said)
        return
    end = time.monotonic() + wait
    while time.monotonic() < end and any(m["extra"] for m in monitors()):
        time.sleep(0.2)
    if not any(m["on"] for m in monitors()):     # (Windows turns this PC's own on again by itself; if not:)
        ctypes.WinDLL("user32").SetDisplayConfig(0, None, 0, None, 0x80 | 0xF)                            # APPLY, as it was the last time


# ---- how things are on it
class _Head(ctypes.Structure):                   # DISPLAYCONFIG_DEVICE_INFO_HEADER
    _fields_ = [("kind", ctypes.c_int32), ("size", ctypes.c_uint32), ("adapter", ctypes.c_uint32 * 2), ("id", ctypes.c_uint32)]


SCALES = (100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500)


def _source(name):
    """The screen called "\\\\.\\DISPLAY3", as Windows' newer functions number it: (adapter, id), or None."""
    u = ctypes.WinDLL("user32")
    paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
    u.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes))                            # QDC_ONLY_ACTIVE_PATHS
    p, m = (ctypes.c_ubyte * (72 * paths.value))(), (ctypes.c_ubyte * (64 * modes.value))()
    if u.QueryDisplayConfig(2, ctypes.byref(paths), p, ctypes.byref(modes), m, None):
        return None

    class Name(ctypes.Structure):                # DISPLAYCONFIG_SOURCE_DEVICE_NAME
        _fields_ = [("head", _Head), ("name", ctypes.c_wchar * 32)]
    for i in range(paths.value):
        adapter, number = (ctypes.c_uint32 * 2).from_buffer_copy(p, 72 * i), ctypes.c_uint32.from_buffer_copy(p, 72 * i + 8).value
        n = Name(head=_Head(kind=1, size=ctypes.sizeof(Name), adapter=adapter, id=number))
        if not u.DisplayConfigGetDeviceInfo(ctypes.byref(n)) and n.name == name:
            return adapter, number
    return None


def scale(name, percent=None):
    """How large Windows draws everything on this screen, in percent. With `percent`, sets it to the nearest there is. (As the
    Settings app does it; Windows has no documented way.)"""
    at = _source(name)
    if at is None:
        return None

    class Get(ctypes.Structure):
        _fields_ = [("head", _Head), ("least", ctypes.c_int32), ("now", ctypes.c_int32), ("most", ctypes.c_int32)]

    class Set(ctypes.Structure):
        _fields_ = [("head", _Head), ("to", ctypes.c_int32)]
    u, g = ctypes.WinDLL("user32"), Get(head=_Head(kind=-3, size=ctypes.sizeof(Get), adapter=at[0], id=at[1]))
    if u.DisplayConfigGetDeviceInfo(ctypes.byref(g)):
        return None
    usual, last = -g.least, min(len(SCALES) - 1, g.most - g.least)            # (it counts from what it recommends for this screen)
    now = SCALES[max(0, min(last, usual + g.now))]
    if percent is None:
        return now
    want = min(range(last + 1), key=lambda i: abs(SCALES[i] - percent))
    if SCALES[want] != now:
        s = Set(head=_Head(kind=-4, size=ctypes.sizeof(Set), adapter=at[0], id=at[1]), to=want - usual)
        if u.DisplayConfigSetDeviceInfo(ctypes.byref(s)):
            return now
    return SCALES[want]


def _in_place():
    """-> (the extra screen, the others), where both are on."""
    there = monitors()
    return next((m for m in there if m["extra"] and m["on"]), None), [m for m in there if not m["extra"] and m["on"]]


def _config(size, hz, alone):
    """Everything in one step, with Windows' newer functions."""
    u, full = ctypes.WinDLL("user32"), ctypes.c_uint32
    paths, modes = full(), full()
    u.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes))                            # QDC_ONLY_ACTIVE_PATHS
    p, m = (ctypes.c_ubyte * (72 * paths.value))(), (ctypes.c_ubyte * (64 * modes.value))()               # DISPLAYCONFIG_PATH_INFO, _MODE_INFO
    if u.QueryDisplayConfig(2, ctypes.byref(paths), p, ctypes.byref(modes), m, None):
        return "no answer"
    extra = _source(next((x["name"] for x in monitors() if x["extra"]), ""))
    if extra is None:
        return "not on"
    keep, x = [], size[0]
    for i in range(paths.value):
        at, words = 72 * i, (full * 18).from_buffer(p, 72 * i)
        mine = (words[0], words[1], words[2]) == (extra[0][0], extra[0][1], extra[1])
        if words[3] == 0xFFFFFFFF or alone and not mine:
            continue
        source = (full * 16).from_buffer(m, 64 * words[3])                    # [4] width, [5] height, [7] x, [8] y
        if mine:
            source[4], source[5], source[7], source[8] = *size, 0, 0
            words[8], words[12], words[13] = 0xFFFFFFFF, hz, 1                # Windows finds the signal for it: only how often
        else:
            source[7], source[8] = x, size[1]
            x += source[4]
        keep.append(bytes(p[at:at + 72]))
    use = (ctypes.c_ubyte * (72 * len(keep)))(*b"".join(keep))
    # SUPPLIED | APPLY | ALLOW_CHANGES | SAVE_TO_DATABASE. (Kept for the time these screens are together: a game that leaves full screen
    # makes Windows go back to what's kept)
    return u.SetDisplayConfig(len(keep), use, modes.value, m, 0x20 | 0x80 | 0x400 | 0x200)


def _settings(size, hz):
    """The same with the older functions, screen by screen (and the others stay on)."""
    from stream_here import _Mode
    u, P = ctypes.WinDLL("user32"), ctypes.c_void_p
    u.ChangeDisplaySettingsExW.argtypes = [ctypes.c_wchar_p, P, P, ctypes.c_ulong, P]
    x, codes = size[0], []
    for one in sorted((s for s in monitors() if s["on"]), key=lambda s: not s["extra"]):
        mode = _Mode()
        mode.size = ctypes.sizeof(_Mode)
        u.EnumDisplaySettingsW(one["name"], -1, ctypes.byref(mode))
        if one["extra"]:
            (mode.w, mode.h), mode.hz, mode.place[0], mode.place[1] = size, hz, 0, 0
        else:
            mode.place[0], mode.place[1] = x, size[1]
            x += one["w"]
        mode.fields |= 0x20 | 0x80000 | 0x100000 | 0x400000                   # its place, size and rate
        codes.append(u.ChangeDisplaySettingsExW(one["name"], ctypes.byref(mode), None, 0x10000001 | (0x10 if one["extra"] else 0), None))      # NORESET | UPDATEREGISTRY, SET_PRIMARY
    return [*codes, u.ChangeDisplaySettingsExW(None, None, None, 0, None)]


def arrange(size, hz, alone=True, tries=8):
    """The extra screen becomes the main one, in this size and rate. The PC's own goes dark (alone), or stays on and only touches
    it at a corner, so that the pointer doesn't get lost on a screen that nobody sees over there. True once it's so."""
    def right():
        extra, others = _in_place()
        return bool(extra and (extra["w"], extra["h"]) == tuple(size) and abs(extra["hz"] - hz) <= 1 and extra["main"] \
            and (not others if alone else others and all(o["at"][0] >= extra["w"] and o["at"][1] >= extra["h"] for o in others)))
    for n in range(tries):
        if right():
            return True
        extra, others = _in_place()
        if extra and extra["twin"] or not alone and not others:               # (Windows remembers the last time, when the PC's own was dark)
            ctypes.WinDLL("user32").SetDisplayConfig(0, None, 0, None, 0x80 | 0x4)                        # APPLY, TOPOLOGY_EXTEND
            time.sleep(0.5)
        said = _config(size, hz, alone) if n % 2 == 0 or alone and n < tries // 2 else _settings(size, hz)
        time.sleep(0.4)
        if not right():                          # (right after a change Windows may say no, and a moment later yes)
            log.info("screen: Windows didn't put the screens in place yet: %s", said)
            time.sleep(0.5)
    return right()


def gather():
    """Where this PC's own screen stays on beside the extra one: the windows on it come over. Windows itself puts them back at the
    end, when the extra screen goes. -> how many came"""
    u, P = ctypes.WinDLL("user32"), ctypes.c_void_p
    extra, others = _in_place()
    if not extra or not others:
        return 0

    class Rect(ctypes.Structure):
        _fields_ = [(k, ctypes.c_long) for k in ("left", "top", "right", "bottom")]
    each = ctypes.WINFUNCTYPE(ctypes.c_int, P, P)
    u.EnumWindows.argtypes, u.IsWindowVisible.argtypes, u.IsIconic.argtypes, u.IsZoomed.argtypes = [each, P], [P], [P], [P]
    u.GetWindowRect.argtypes, u.ShowWindow.argtypes, u.GetWindowTextLengthW.argtypes = [P, ctypes.POINTER(Rect)], [P, ctypes.c_int], [P]
    u.SetWindowPos.argtypes = [P, P, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    moved, (left, top) = [], extra["at"]

    def look(w, _):
        r = Rect()
        if not u.IsWindowVisible(w) or u.IsIconic(w) or not u.GetWindowTextLengthW(w) or not u.GetWindowRect(w, ctypes.byref(r)):
            return 1
        middle = (r.left + r.right) // 2 - left, (r.top + r.bottom) // 2 - top
        if 0 <= middle[0] < extra["w"] and 0 <= middle[1] < extra["h"] or r.right - r.left < 60 or r.bottom - r.top < 30:
            return 1
        full = u.IsZoomed(w)
        if full:
            u.ShowWindow(w, 4)                   # SW_SHOWNOACTIVATE: as it was before it was maximised
            u.GetWindowRect(w, ctypes.byref(r))
        wide, high = min(r.right - r.left, extra["w"] * 9 // 10), min(r.bottom - r.top, extra["h"] * 8 // 10)
        u.SetWindowPos(w, None, left + (extra["w"] - wide) // 2, top + (extra["h"] - high) // 3, wide, high, 0x4 | 0x10 | 0x4000)     # not above others, not in front, don't wait for it
        if full:
            u.ShowWindow(w, 3)
        moved.append(w)
        return 1
    u.EnumWindows(each(look), None)
    return len(moved)


def extra_id(sunshine_log):
    """Sunshine's name for the extra screen, from the list it writes into its log: "{...}" or None."""
    at = sunshine_log.rfind("Currently available display devices:")
    if at < 0:
        return None
    try:
        devices, _ = json.JSONDecoder().raw_decode(sunshine_log[sunshine_log.index("[", at):].replace("\r", ""))
        return next((d["device_id"] for d in devices if (d.get("edid") or {}).get("manufacturer_id") == MADE_BY), None)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


class WayBack:
    """While only the extra screen is on, this PC's own is dark: whoever sits at it ends that with the keys that end it on the other
    side too (Ctrl+Alt+Shift+Q, as in Moonlight)."""

    def __init__(self, pressed):
        self.thread = None
        threading.Thread(target=self._wait, args=(pressed,), daemon=True, name="screen way back").start()

    def _wait(self, pressed):
        u, message = ctypes.WinDLL("user32"), ctypes.create_string_buffer(64)
        u.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        self.thread = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        if not u.RegisterHotKey(None, 1, 0x1 | 0x2 | 0x4 | 0x4000, 0x51):       # Alt, Ctrl, Shift; once per press; Q
            log.info("screen: another program has Ctrl+Alt+Shift+Q")
            return
        while u.GetMessageW(message, None, 0, 0) > 0:
            if int.from_bytes(message[8:12], "little") == 0x0312:               # WM_HOTKEY
                pressed()
        u.UnregisterHotKey(None, 1)

    def end(self):
        if self.thread:
            ctypes.WinDLL("user32").PostThreadMessageW(self.thread, 0x12, 0, 0)     # WM_QUIT


# ================================================================ asking for administrator rights
class Declined(OSError):
    """The person said No to Windows' question."""


def my_sid():
    """Who's using this PC, as Windows numbers them: only they may switch the extra screen."""
    a, k, P = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32"), ctypes.c_void_p
    k.GetCurrentProcess.restype = P
    a.OpenProcessToken.argtypes = [P, ctypes.c_ulong, ctypes.POINTER(P)]
    a.GetTokenInformation.argtypes = [P, ctypes.c_int, P, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
    a.ConvertSidToStringSidW.argtypes = [P, ctypes.POINTER(ctypes.c_wchar_p)]
    token, size, text = P(), ctypes.c_ulong(), ctypes.c_wchar_p()
    a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token))                                     # TOKEN_QUERY
    a.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))                                          # TokenUser
    buf = ctypes.create_string_buffer(size.value)
    a.GetTokenInformation(token, 1, buf, size, ctypes.byref(size))
    a.ConvertSidToStringSidW(ctypes.cast(buf, ctypes.POINTER(P))[0], ctypes.byref(text))
    k.CloseHandle.argtypes = [P]
    k.CloseHandle(token)
    return text.value


def ask(what="install"):
    """Runs the elevated part and waits for it. -> what didn't work (0: everything did). Raises Declined or OSError."""
    import kvm_elevated
    exe, pre = kvm_elevated._helper_command()
    info = kvm_elevated._SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000400 | 0x00000040         # SEE_MASK_FLAG_NO_UI | SEE_MASK_NOCLOSEPROCESS
    info.lpVerb, info.lpFile, info.nShow = "runas", exe, 0
    info.lpParameters = subprocess.list2cmdline([*pre, "--screen-setup", what, my_sid()])
    shell32, k = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32")
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(kvm_elevated._SHELLEXECUTEINFOW)]
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.get_last_error()
        if err == 1223:                          # ERROR_CANCELLED
            raise Declined("you said No to Windows' administrator question")
        raise OSError(f"couldn't ask for administrator rights (error {err})")
    k.WaitForSingleObject.argtypes, k.GetExitCodeProcess.argtypes, k.CloseHandle.argtypes = \
        [ctypes.c_void_p, ctypes.c_ulong], [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)], [ctypes.c_void_p]
    code = ctypes.c_ulong(99)
    k.WaitForSingleObject(info.hProcess, 300_000)
    k.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    k.CloseHandle(info.hProcess)
    try:
        with open(os.path.join(folder(), "setup.log"), encoding="utf-8") as f:
            for line in f.read().splitlines()[-60:]:
                log.info("screen set-up: %s", line)
    except OSError:
        pass
    return code.value


def ask_to_remove():
    """The uninstaller: takes away what's there, if there is anything."""
    import stream
    program = stream.program("sunshine")
    if has_ours() or (program and any(os.path.normcase(program) in os.path.normcase(str(r)) for _, r in _values(rf"{FIREWALL_KEY}\FirewallRules"))):
        try:
            return ask("remove")
        except OSError as e:
            log.info("screen set-up: %s", e)
    return 0


# ================================================================ the elevated part
TASK = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{text}</Description><SecurityDescriptor>D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;GRGX;;;{sid})</SecurityDescriptor></RegistrationInfo>
  <Triggers>{when}</Triggers>
  <Principals><Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>StopExisting</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowStartOnDemand>true</AllowStartOnDemand><Enabled>true</Enabled><ExecutionTimeLimit>PT0S</ExecutionTimeLimit></Settings>
  <Actions Context="Author">{does}</Actions>
</Task>"""
RUN = "<Exec><Command>{}</Command><Arguments>{}</Arguments></Exec>"
# After switching it on: waits until nobody holds that file open any more, then switches it off. (It only looks at the file: what's in
# that folder belongs to the person, and this runs as Windows itself.) Meanwhile it holds the file itself: whoever wants the screen again
# in just that moment waits for it (_hold), or the new one would be switched off with the old one.
# First: the first time after Windows has started, pnputil says that the device isn't connected. PowerShell's own way works then too.
LIFE = ("if ((Get-PnpDevice -InstanceId '{device}').Status -ne 'OK') {{ Enable-PnpDevice -InstanceId '{device}' -Confirm:$false }}; while ($true) {{ try {{ $f = [IO.File]::Open('{file}', 'Open', 'Read', 'None'); break }} "
        "catch {{ if (-not (Test-Path -LiteralPath '{file}')) {{ break }}; Start-Sleep -Milliseconds 800 }} }}; & '{pnputil}' /disable-device '{device}'; if ($f) {{ $f.Close() }}")


class _DevInfo(ctypes.Structure):                # SP_DEVINFO_DATA
    _fields_ = [("size", ctypes.c_ulong), ("guid", ctypes.c_ubyte * 16), ("inst", ctypes.c_ulong), ("more", ctypes.c_void_p)]


def _pnputil():
    return os.path.join(os.environ["SYSTEMROOT"], "System32", "pnputil.exe")


def _add_device(inf, say, what=DEVICE, kind="DISPLAY", class_id=DISPLAY_CLASS, who=""):
    """A device that exists only on paper, for the driver in `inf` (what Microsoft's devcon does for "install"). who may open it, in Windows'
    own shorthand (SDDL); else it's as usual for such a device."""
    s, n, P = ctypes.WinDLL("setupapi", use_last_error=True), ctypes.WinDLL("newdev", use_last_error=True), ctypes.c_void_p
    s.SetupDiCreateDeviceInfoList.restype, s.SetupDiCreateDeviceInfoList.argtypes = P, [P, P]
    s.SetupDiCreateDeviceInfoW.argtypes = [P, ctypes.c_wchar_p, P, P, P, ctypes.c_ulong, P]
    s.SetupDiSetDeviceRegistryPropertyW.argtypes = [P, P, ctypes.c_ulong, P, ctypes.c_ulong]
    s.SetupDiCallClassInstaller.argtypes = [ctypes.c_ulong, P, P]
    s.SetupDiGetDeviceInstanceIdW.argtypes = [P, P, ctypes.c_wchar_p, ctypes.c_ulong, P]
    s.SetupDiDestroyDeviceInfoList.argtypes = [P]
    n.UpdateDriverForPlugAndPlayDevicesW.argtypes = [P, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_int)]

    def must(ok, what):
        if not ok:
            raise OSError(f"{what}: error {ctypes.get_last_error() & 0xFFFFFFFF:#x}")
    guid = (ctypes.c_ubyte * 16)(*class_id.bytes_le)
    devices, dev = s.SetupDiCreateDeviceInfoList(guid, None), _DevInfo(size=ctypes.sizeof(_DevInfo))
    try:
        must(s.SetupDiCreateDeviceInfoW(devices, kind, guid, None, None, 1, ctypes.byref(dev)), "a new device")                     # DICD_GENERATE_ID
        ids = ctypes.create_unicode_buffer(what + "\0")                                                                               # (a list, ended by an empty one)
        must(s.SetupDiSetDeviceRegistryPropertyW(devices, ctypes.byref(dev), 1, ids, ctypes.sizeof(ids)), "its name")                    # SPDRP_HARDWAREID
        if who:
            text = ctypes.create_unicode_buffer(who)
            must(s.SetupDiSetDeviceRegistryPropertyW(devices, ctypes.byref(dev), 0x18, text, ctypes.sizeof(text)), "who may open it")       # SPDRP_SECURITY_SDS
        must(s.SetupDiCallClassInstaller(0x19, devices, ctypes.byref(dev)), "registering it")                                           # DIF_REGISTERDEVICE
        name = ctypes.create_unicode_buffer(300)
        must(s.SetupDiGetDeviceInstanceIdW(devices, ctypes.byref(dev), name, 300, None), "its number")
        say(f"new device {name.value}")
        again = ctypes.c_int()
        must(n.UpdateDriverForPlugAndPlayDevicesW(None, what, inf, 1, ctypes.byref(again)), "its driver")                              # INSTALLFLAG_FORCE
        say("its driver is installed" + (" (Windows wants to restart)" if again.value else ""))
        return name.value
    finally:
        s.SetupDiDestroyDeviceInfoList(devices)


def _publisher(catalog, say):
    """Trusts the driver's publisher, so that Windows doesn't ask a second question in the middle of it. (Whether the signature is real,
    Windows checks either way.) -> undo(), which takes that trust away again, unless it was there before."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs7
    from cryptography.x509 import BasicConstraints, ExtendedKeyUsage, ExtensionNotFound
    from cryptography.x509.oid import ExtendedKeyUsageOID

    def signs(c):                                # the one that signed it: made for signing programs, and not one that makes others
        try:
            if ExtendedKeyUsageOID.CODE_SIGNING not in c.extensions.get_extension_for_class(ExtendedKeyUsage).value:
                return False
        except ExtensionNotFound:
            return False
        try:
            return not c.extensions.get_extension_for_class(BasicConstraints).value.ca
        except ExtensionNotFound:
            return True
    with open(catalog, "rb") as f:
        found = [c for c in pkcs7.load_der_pkcs7_certificates(f.read()) if signs(c)]
    if len(found) != 1:
        raise OSError(f"the driver's signature has {len(found)} publishers")
    cert, number = found[0], found[0].fingerprint(hashes.SHA1()).hex().upper()
    say(f"publisher: {cert.subject.rfc4514_string()}")
    if any(number in str(k).upper() for k in _keys(r"SOFTWARE\Microsoft\SystemCertificates\TrustedPublisher\Certificates")):
        return lambda: None
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, "publisher.cer")
        with open(path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.DER))
        code, said = _run("certutil", "-f", "-addstore", "TrustedPublisher", path)
    if code:
        raise OSError(f"its publisher: {said[-200:]}")
    return lambda: say(f"publisher forgotten: {_run('certutil', '-delstore', 'TrustedPublisher', number)[0]}")


def _task(name, text, does, sid, say, when=""):
    with tempfile.TemporaryDirectory(dir=os.path.join(os.environ["SYSTEMROOT"], "Temp")) as t:            # (where only an administrator can change it)
        path = os.path.join(t, "task.xml")
        with open(path, "w", encoding="utf-16") as f:
            f.write(TASK.format(text=text, sid=sid, when=when, does="".join(RUN.format(escape(c), escape(a)) for c, a in does)))
        code, said = _run("schtasks", "/create", "/tn", name, "/xml", path, "/f")
    if code:
        raise OSError(f"the task {name}: {said}")
    say(f"task {name}: {does}")


def _install_screen(files, sid, say):
    if not has_ours() and (device() or _value(DRIVER_KEY, "VDDPATH")):
        raise OSError("this PC already has this driver, set up by somebody else; it stays as it is")
    winreg, where = _reg(), device()
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, DRIVER_KEY, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, "VDDPATH", 0, winreg.REG_SZ, folder())
    write_settings([(1920, 1080)], [60], os.path.join(files, "vdd_settings.xml"))
    if where is None:
        undo = _publisher(os.path.join(files, "MttVDD.cat"), say)
        try:
            where = _add_device(os.path.join(files, "MttVDD.inf"), say)
        finally:
            undo()
    shell = os.path.join(os.environ["SYSTEMROOT"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    life = LIFE.format(file=os.path.join(folder(), "in-use").replace("'", "''"), pnputil=_pnputil(), device=where)
    _task(TASK_ON, "Adds the extra screen that another computer sees when it opens this PC in WinLink, for as long as WinLink wants it.",
          [(_pnputil(), f'/enable-device "{where}"'), (shell, f'-NoProfile -NonInteractive -WindowStyle Hidden -Command "{life}"')], sid, say)
    _task(TASK_OFF, "Takes that extra screen away again. Also whenever Windows starts.", [(_pnputil(), f'/disable-device "{where}"')], sid, say,
          "<BootTrigger><Enabled>true</Enabled></BootTrigger>")
    code, said = _run(_pnputil(), "/disable-device", where)
    say(f"switched off: {code} {said}")
    with open(os.path.join(folder(), "ready"), "w", encoding="ascii") as f:
        f.write(REVISION)


def _forget_driver(inf, kind, say):
    _, listed = _run(_pnputil(), "/enum-drivers", "/class", kind)
    for block in re.split(r"\n\s*\n", listed):
        if inf in block.lower() and (m := re.search(r"oem\d+\.inf", block, re.I)):
            say(f"driver {m[0]}: {_run(_pnputil(), '/delete-driver', m[0], '/uninstall', '/force')}")


def _remove_screen(say):
    _run("schtasks", "/end", "/tn", TASK_ON)
    for name in (TASK_ON, TASK_OFF):
        say(f"task {name}: {_run('schtasks', '/delete', '/tn', name, '/f')}")
    if not has_ours():
        return
    where = device()
    if where:
        say(f"device {where}: {_run(_pnputil(), '/remove-device', where)}")
    _forget_driver("mttvdd.inf", "Display", say)
    winreg = _reg()
    try:
        winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, DRIVER_KEY, winreg.KEY_WOW64_64KEY, 0)
    except OSError as e:
        say(f"its settings: {e}")


def _install_speaker(inf, sid, say):
    """The driver that makes speakers. Whoever may use it can make one: Windows' own sound, and this person (not everybody here, as usual)."""
    who = "".join(f"(A;;{may};;;{one})" for may, one in (("GA", "SY"), ("GA", "BA"), ("GA", "LS"), ("GA", sid), ("GR", "WD")))
    _add_device(inf, say, SPEAKER, "MEDIA", MEDIA_CLASS, "D:P" + who)
    with open(os.path.join(folder(), OURS), "w", encoding="ascii"):                                  # (ours to take away again)
        pass


def _remove_speaker(say):
    where = device(SPEAKER, "MEDIA")
    if where and os.path.exists(os.path.join(folder(), OURS)):
        say(f"device {where}: {_run(_pnputil(), '/remove-device', where)}")
        _forget_driver("synchronousaudiorouter.inf", "MEDIA", say)


def main(what, sid):
    """`--screen-setup install|remove <SID>`, elevated."""
    import stream
    if what not in ("install", "remove") or not re.fullmatch(r"S-1-[0-9-]{3,180}", sid):
        return 99
    os.makedirs(folder(), exist_ok=True)
    if os.path.normcase(os.path.realpath(folder())) != os.path.normcase(folder()):
        return 99                                # (a link to somewhere else, put there by somebody)
    # Only this person, Windows, and the account that drivers of this kind run as (LocalService)
    _run("icacls", folder(), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-19:(OI)(CI)M", f"*{sid}:(OI)(CI)M")
    failed = 0
    with open(os.path.join(folder(), "setup.log"), "w", encoding="utf-8") as out:
        def say(text):
            out.write(text + "\n")
            out.flush()
            log.info("set-up: %s", text)         # (for the test: in the elevated part nobody listens)

        def step(bit, work):
            nonlocal failed
            try:
                work()
            except Exception as e:  # noqa: BLE001  (the other steps are still worth it)
                say(f"didn't work: {type(e).__name__}: {e}")
                failed |= bit
        program = stream.program("sunshine")
        files = os.path.join(os.path.dirname(os.path.dirname(program)), "virtual-screen") if program else ""

        def firewall():
            # (also a rule against it, which a No to Windows' own question leaves behind)
            say(f"old rules: {_run('netsh', 'advfirewall', 'firewall', 'delete', 'rule', 'name=all', 'dir=in', 'program=' + program)}")
            if what == "install":
                code, said = _run("netsh", "advfirewall", "firewall", "add", "rule", f"name={RULE}", "dir=in", "action=allow", "program=" + program, "enable=yes",
                                  "profile=any", "remoteip=" + FROM, "description=Lets your own computers open this PC's screen in WinLink.")
                say(f"firewall: {code} {said}")
                if code:
                    raise OSError(said)
            # WinLink itself. What the person has allowed it before stays; taken away is only what was added here
            if ITSELF and (what != "install" or not firewall_open(ITSELF)):
                say(f"WinLink's own: {_run('netsh', 'advfirewall', 'firewall', 'delete', 'rule', 'name=' + ('all' if what == 'install' else OWN_RULE), 'dir=in', 'program=' + ITSELF)}")
                if what == "install":
                    code, said = _run("netsh", "advfirewall", "firewall", "add", "rule", f"name={OWN_RULE}", "dir=in", "action=allow", "program=" + ITSELF, "enable=yes",
                                      "profile=any", "remoteip=" + FROM, "description=Lets your own computers and phones reach WinLink on this PC.")
                    say(f"WinLink's own: {code} {said}")
                    if code:
                        raise OSError(said)

        def pads():
            import gamepad
            if not has_pads():
                code, said = _run("msiexec", "/i", gamepad.vigem_file("installer"), "/qn", "/norestart", timeout=240)
                say(f"controllers: {code} {said}")
                if code not in (0, 3010):        # (3010: after a restart)
                    raise OSError(f"its installer ended with {code}")

        def sound():
            add = speaker_to_add(program)
            if add == "steam":
                n, again = ctypes.WinDLL("newdev", use_last_error=True), ctypes.c_int()
                n.DiInstallDriverW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_int)]
                if not n.DiInstallDriverW(None, _steams(), 0, ctypes.byref(again)):
                    raise OSError(f"{SPEAKERS}: error {ctypes.get_last_error() & 0xFFFFFFFF:#x}")
                say(f"sound: {SPEAKERS} installed")
            elif add == "own":
                _install_speaker(_speakers(program), sid, say)
        if program:
            step(FIREWALL, firewall)
        if what == "install":
            if files and os.path.exists(os.path.join(files, "MttVDD.inf")):
                step(SCREEN, lambda: _install_screen(files, sid, say))
            step(PADS, pads)
            step(SOUND, sound)
        else:
            step(SCREEN, lambda: _remove_screen(say))
            step(SOUND, lambda: _remove_speaker(say))
        say(f"done ({failed})")
    if what == "remove":
        import shutil
        shutil.rmtree(folder(), ignore_errors=True)
    return failed


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
