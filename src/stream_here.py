"""
What this computer has, as far as a stream needs to know: its screen, its graphics card, and how it's connected.
Every question has an answer on every system; where one can't be found out, it's None or a careful guess.
"""

import ctypes
import os
import re
import struct
import subprocess
import sys
import time

IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"


def run(*command, timeout=5):
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout,
                              creationflags=0x08000000 if IS_WIN else 0).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------- the screen
def screen():
    """The main screen: {"w", "h"} in real pixels, {"hz"} the most it can do at that size, and maybe {"scale"}: how large things
    are drawn on it, in percent. None without one."""
    try:
        return (_screen_win if IS_WIN else _screen_mac if IS_MAC else _screen_linux)()
    except Exception:  # noqa: BLE001  (no desktop, an odd driver)
        return None


class _Mode(ctypes.Structure):                   # DEVMODEW
    _fields_ = [("name", ctypes.c_wchar * 32), ("versions", ctypes.c_ushort * 2), ("size", ctypes.c_ushort), ("extra", ctypes.c_ushort),
                ("fields", ctypes.c_ulong), ("place", ctypes.c_long * 4), ("color", ctypes.c_short * 5), ("form", ctypes.c_wchar * 32),
                ("log_pixels", ctypes.c_ushort), ("bits", ctypes.c_ulong), ("w", ctypes.c_ulong), ("h", ctypes.c_ulong),
                ("flags", ctypes.c_ulong), ("hz", ctypes.c_ulong), ("rest", ctypes.c_ulong * 8)]


def _screen_win():
    u, mode = ctypes.WinDLL("user32"), _Mode()
    mode.size = ctypes.sizeof(_Mode)
    if not u.EnumDisplaySettingsW(None, -1, ctypes.byref(mode)):              # as it's set now
        return None
    w, h, hz, i = mode.w, mode.h, mode.hz, 0
    while u.EnumDisplaySettingsW(None, i, ctypes.byref(mode)):
        if (mode.w, mode.h) == (w, h):
            hz = max(hz, mode.hz)
        i += 1
    dpi = ctypes.c_uint(0)                       # how large things are drawn on it
    try:
        u.MonitorFromPoint.restype, u.MonitorFromPoint.argtypes = ctypes.c_void_p, [ctypes.c_longlong, ctypes.c_ulong]
        ctypes.WinDLL("shcore").GetDpiForMonitor(ctypes.c_void_p(u.MonitorFromPoint(0, 1)), 0, ctypes.byref(dpi), ctypes.byref(ctypes.c_uint()))
    except OSError:
        pass
    return {"w": w, "h": h, "hz": hz if hz > 1 else 60, "scale": round(dpi.value / 0.96) or 100}                     # (0 and 1 mean "whatever it is")


def _screen_mac():
    import Quartz
    which = Quartz.CGMainDisplayID()
    now = Quartz.CGDisplayCopyDisplayMode(which)
    w, h, hz = Quartz.CGDisplayModeGetPixelWidth(now), Quartz.CGDisplayModeGetPixelHeight(now), Quartz.CGDisplayModeGetRefreshRate(now)
    # The desktop may be drawn larger than the panel is and shrunk ("More Space"): the panel's own size is what counts
    for mode in Quartz.CGDisplayCopyAllDisplayModes(which, {Quartz.kCGDisplayShowDuplicateLowResolutionModes: True}) or []:
        if Quartz.CGDisplayModeGetIOFlags(mode) & 0x02000000:                 # kDisplayModeNativeFlag
            w, h = Quartz.CGDisplayModeGetPixelWidth(mode), Quartz.CGDisplayModeGetPixelHeight(mode)
            break
    try:
        from AppKit import NSScreen
        s = NSScreen.screens()[0]                # the one with the menu bar
        hz = max(hz, s.maximumFramesPerSecond())
        scale = round(w / s.frame().size.width * 100)          # how large things are drawn on it
        h -= round(h * s.safeAreaInsets().top / s.frame().size.height) & ~1       # a full-screen picture stays below the notch
    except (ImportError, AttributeError, IndexError, ZeroDivisionError):
        scale = 100
    return {"w": w, "h": h, "hz": round(hz) or 60, "scale": scale}


def _screen_linux():
    """Under X11 from xrandr; under Wayland from the kernel (the screen's own best mode)."""
    text = run("xrandr", "--current") if os.environ.get("DISPLAY") else ""
    now = None
    for line in text.splitlines():
        if " connected" in line:
            now = {"main": " primary " in line}
        elif now is not None and (m := re.match(r"\s+(\d+)x(\d+)\s+(.*)", line)) and "*" in m[3]:
            found = {"w": int(m[1]), "h": int(m[2]), "hz": round(max(float(x) for x in re.findall(r"\d+\.\d+", m[3])) or 60)}
            if now["main"] or "best" not in now:
                now["best"] = found
                best = found
                if now["main"]:
                    return best
    if now and "best" in now:
        return now["best"]
    import glob
    for card in sorted(glob.glob("/sys/class/drm/card*-*")):
        with open(os.path.join(card, "status"), encoding="ascii") as f:
            if f.read().strip() != "connected":
                continue
        with open(os.path.join(card, "modes"), encoding="ascii") as f:
            m = re.match(r"(\d+)x(\d+)", f.readline())
        if m:
            return {"w": int(m[1]), "h": int(m[2]), "hz": 60}
    return None


# ---------------------------------------------------------------- the graphics cards
MAKERS = {"nvenc": ("NVIDIA", "GEFORCE"), "amdvce": ("AMD", "RADEON"), "quicksync": ("INTEL",), "videotoolbox": ("APPLE",)}


def cards():
    """What the graphics chips are called: ["NVIDIA GeForce RTX 5060 Ti", "Intel(R) UHD Graphics 730"]."""
    if IS_MAC:
        return [run("sysctl", "-n", "machdep.cpu.brand_string").strip() or "Apple"]
    if IS_WIN:
        import winreg
        found, where = [], r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for i in range(12):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{where}\\{i:04d}") as k:
                    found.append(str(winreg.QueryValueEx(k, "DriverDesc")[0]))
            except OSError:
                continue
        return found
    return [m[1].strip() for m in re.finditer(r"(?:VGA compatible controller|3D controller|Display controller): (.+)", run("lspci"))]


def card_for(chip):
    """The card with that video chip ("nvenc" -> the NVIDIA one), or the first."""
    all_ = cards()
    return next((c for c in all_ if any(m in c.upper() for m in MAKERS.get(chip, ()))), all_[0] if all_ else "")


# ---------------------------------------------------------------- the connection
def over_wifi(address):
    """Is the network card with this address (this computer's end of a connection) a Wi-Fi one? None: can't tell."""
    try:
        if IS_WIN:
            return _wifi_win(address)
        if IS_MAC:
            name = _interface(run("ifconfig"), address)
            ports = run("networksetup", "-listallhardwareports")
            m = re.search(r"Hardware Port: (.+)\nDevice: " + re.escape(name) + r"\n", ports) if name else None
            return m[1] == "Wi-Fi" if m else None
        name = next((m[1] for m in re.finditer(r"^\d+: (\S+)\s+inet6? ([0-9a-f.:]+)/", run("ip", "-o", "addr"), re.M) if m[2] == address), None)
        return os.path.isdir(f"/sys/class/net/{name}/wireless") if name else None
    except (OSError, ValueError):
        return None


def _interface(text, address):
    """ifconfig's text -> the name of the one that has this address"""
    name = None
    for line in text.splitlines():
        if m := re.match(r"(\w+): flags", line):
            name = m[1]
        elif re.search(r"\binet6? " + re.escape(address) + r"(?:%\w+)?\b", line):
            return name
    return None


def _wifi_win(address):
    """GetAdaptersAddresses: every network card with its kind (71: Wi-Fi) and addresses."""
    import ipaddress
    want = ipaddress.ip_address(address)
    if want.version != 4:
        return None
    get, size = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses, ctypes.c_ulong(64 << 10)
    data = ctypes.create_string_buffer(size.value)
    if get(2, 0x0E, None, data, ctypes.byref(size)):                         # AF_INET; without the addresses nobody needs
        return None
    at = ctypes.addressof(data)
    while at:                                    # IP_ADAPTER_ADDRESSES, 64 bit: next at 8, first address at 24, kind at 100
        unicast = ctypes.c_void_p.from_address(at + 24).value
        while unicast:                           # its next at 8, its sockaddr at 16
            where = ctypes.c_void_p.from_address(unicast + 16).value
            if ctypes.string_at(where + 4, 4) == want.packed:
                return ctypes.c_ulong.from_address(at + 100).value == 71
            unicast = ctypes.c_void_p.from_address(unicast + 8).value
        at = ctypes.c_void_p.from_address(at + 8).value
    return None


_may = [None, 0.0]


def mac_may(ask=False):
    """A Mac: what macOS lets WinLink do: {"record": see this screen, "control": use its mouse and keyboard}. (Sunshine runs as a part
    of WinLink, so for macOS it's WinLink that does both.) ask: have macOS ask the person, which it does once. Elsewhere: all of it."""
    if not IS_MAC:
        return {"record": True, "control": True}
    if _may[0] is None or time.monotonic() - _may[1] > 4 or ask:
        import kvm
        try:
            import Quartz
            record = bool(Quartz.CGPreflightScreenCaptureAccess())
            if ask and not record:
                record = bool(Quartz.CGRequestScreenCaptureAccess())
        except (ImportError, AttributeError):
            record = True                        # (can't tell: then Sunshine will)
        _may[:] = {"record": record, "control": kvm.mac_accessibility_ok() is not False}, time.monotonic()
    return _may[0]


def mac_needs(program):
    """The macOS a program says it needs, (14, 2): its header has that (Mach-O, LC_BUILD_VERSION). (0, 0): it doesn't say."""
    try:
        with open(program, "rb") as f:
            head = f.read(32)
            magic, *_, count, size, _, _ = struct.unpack("<8I", head)
            commands = f.read(size) if magic == 0xFEEDFACF else b""
    except (OSError, struct.error):
        return 0, 0
    at = 0
    for _ in range(count if commands else 0):
        kind, length = struct.unpack_from("<2I", commands, at)
        if kind == 0x32:
            least = struct.unpack_from("<I", commands, at + 12)[0]
            return least >> 16, least >> 8 & 255
        at += max(8, length)
    return 0, 0


def mac_ask(settings):
    """Has macOS ask whether WinLink may record the screen and its sound, after a click. An entry from a WinLink with another signature (until
    2027.1.5 every version had its own) never counts for this one, and macOS doesn't even ask while it's there. So it's cleared out, once."""
    if not IS_MAC or mac_may()["record"]:
        return mac_may()
    if getattr(sys, "frozen", False) and not settings["mac_asked_afresh"]:
        settings["mac_asked_afresh"] = True
        run("/usr/bin/tccutil", "reset", "ScreenCapture", "local.winlink")
    return mac_may(ask=True)


def locked():
    """Windows: nobody is signed in, or the screen is locked. Then there's nothing to see for a program of the person's."""
    if not IS_WIN:
        return False
    u = ctypes.WinDLL("user32")
    u.OpenInputDesktop.restype = ctypes.c_void_p
    desk = u.OpenInputDesktop(0, False, 0x0100)                               # (the lock screen's desktop isn't ours to open)
    if not desk:
        return True
    u.CloseDesktop(ctypes.c_void_p(desk))
    return False
