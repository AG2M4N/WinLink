"""
Windows: what opening this PC's screen elsewhere needs that only an administrator may change. Done once, after one question of
Windows' own, and only when the person clicks "Set up":

  the firewall       lets other computers reach WinLink's Sunshine: from local networks and Tailscale, not from the internet.
  an extra screen    the Virtual Display Driver. With it the other computer gets a picture in its own size and refresh rate, whatever
                     this PC's monitor can do, and even without one. The screen is a device that's switched off; two scheduled tasks
                     switch it on and off, so that needs no administrator any more. All they do is run Windows' pnputil on that one device.
  controllers        ViGEmBus, the driver for virtual controllers (the same that the Controllers page installs).

The elevated part is WinLink itself: `WinLink.exe --screen-setup install <the person's SID>` or `remove`. It works out everything else
by itself. What it does goes into setup.log, which WinLink then shows under Activity.
"""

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

log = logging.getLogger("winlink")
NO_WINDOW = 0x08000000

RULE = "WinLink screen"
FROM = "localsubnet,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,169.254.0.0/16,100.64.0.0/10"          # (the last one is Tailscale's)
DEVICE = r"Root\MttVDD"                          # what MttVDD.inf is for
MADE_BY = "MTT"                                  # the manufacturer in its monitor's data
FIREWALL_KEY = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
DRIVER_KEY = r"SOFTWARE\MikeTheTech\VirtualDisplayDriver"
TASK_ON, TASK_OFF = r"WinLink\Screen on", r"WinLink\Screen off"
DISPLAY_CLASS = uuid.UUID("4d36e968-e325-11ce-bfc1-08002be10318")
FIREWALL, SCREEN, PADS = 1, 2, 4                 # the elevated part's exit code: what didn't work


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
    """Is there a rule that lets `program` be reached, and none against it (or no firewall)?"""
    if all(_value(rf"{FIREWALL_KEY}\{p}Profile", "EnableFirewall") == 0 for p in ("Domain", "Standard", "Public")):
        return True
    good = False
    for _, rule in _values(rf"{FIREWALL_KEY}\FirewallRules"):
        parts = dict(p.split("=", 1) for p in str(rule).split("|") if "=" in p)
        if os.path.normcase(os.path.expandvars(parts.get("App", ""))) != os.path.normcase(program) or parts.get("Dir") != "In" or parts.get("Active") != "TRUE":
            continue
        if parts.get("Action") == "Block":
            return False
        good = True
    return good


def device():
    """The extra screen's device ("ROOT\\DISPLAY\\0000"), or None."""
    for number in range(16):
        where = rf"ROOT\DISPLAY\{number:04d}"
        ids = _value(rf"SYSTEM\CurrentControlSet\Enum\{where}", "HardwareID")
        if ids and DEVICE.lower() in [i.lower() for i in ids]:
            return where
    return None


def has_screen():
    """Did WinLink add one (and not somebody else, who wouldn't expect it to come and go)?"""
    return has_ours() and device() is not None and os.path.exists(os.path.join(folder(), "ready"))


def has_ours():
    path = _value(DRIVER_KEY, "VDDPATH")
    return bool(path) and os.path.normcase(path) == os.path.normcase(folder())


def has_pads():
    return _value(r"SYSTEM\CurrentControlSet\Services\ViGEmBus", "ImagePath") is not None


def state(program):
    """{"firewall", "screen", "pads"}: True where nothing is left to do."""
    return {"firewall": firewall_open(program), "screen": has_screen(), "pads": has_pads()}


# ================================================================ the extra screen, on and off
def monitors():
    r"""Every monitor of this PC: {"name": "\\.\DISPLAY1", "extra": is it ours, "on": part of the desktop, "w", "h", "hz"}"""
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
        screen = Dev(size=ctypes.sizeof(Dev))
        if not u.EnumDisplayDevicesW(card.name, 0, ctypes.byref(screen), 0):
            continue
        mode = _Mode()
        mode.size = ctypes.sizeof(_Mode)
        on = bool(card.flags & 1) and bool(u.EnumDisplaySettingsW(card.name, -1, ctypes.byref(mode)))
        out.append({"name": card.name, "extra": f"\\{MADE_BY}" in screen.id.upper(), "on": on, "main": bool(card.flags & 4),
                    **({"w": mode.w, "h": mode.h, "hz": mode.hz} if on else {})})


def _run(*command, timeout=60):
    r = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout, creationflags=NO_WINDOW)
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


def screen_on(sizes, rates, wait=15):
    """Adds the extra screen, able to show those. True once Windows has it."""
    write_settings(sizes, rates)
    if any(m["extra"] for m in monitors()):      # (still on from before, with what it could show then)
        screen_off()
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
    if not any(m["extra"] for m in monitors()):
        return
    code, said = _run("schtasks", "/run", "/tn", TASK_OFF)
    if code:
        log.warning("screen: the extra screen can't be switched off: %s", said)
        return
    end = time.monotonic() + wait
    while time.monotonic() < end and any(m["extra"] for m in monitors()):
        time.sleep(0.2)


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
  <Principals><Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>Queue</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowStartOnDemand>true</AllowStartOnDemand><Enabled>true</Enabled><ExecutionTimeLimit>PT1M</ExecutionTimeLimit></Settings>
  <Actions Context="Author"><Exec><Command>{pnputil}</Command><Arguments>{does} "{device}"</Arguments></Exec></Actions>
</Task>"""


class _DevInfo(ctypes.Structure):                # SP_DEVINFO_DATA
    _fields_ = [("size", ctypes.c_ulong), ("guid", ctypes.c_ubyte * 16), ("inst", ctypes.c_ulong), ("more", ctypes.c_void_p)]


def _pnputil():
    return os.path.join(os.environ["SYSTEMROOT"], "System32", "pnputil.exe")


def _add_device(inf, say):
    """A device that exists only on paper, for the driver in `inf` (what Microsoft's devcon does for "install")."""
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
    guid = (ctypes.c_ubyte * 16)(*DISPLAY_CLASS.bytes_le)
    devices, dev = s.SetupDiCreateDeviceInfoList(guid, None), _DevInfo(size=ctypes.sizeof(_DevInfo))
    try:
        must(s.SetupDiCreateDeviceInfoW(devices, "DISPLAY", guid, None, None, 1, ctypes.byref(dev)), "a new device")                     # DICD_GENERATE_ID
        ids = ctypes.create_unicode_buffer(DEVICE + "\0")                                                                               # (a list, ended by an empty one)
        must(s.SetupDiSetDeviceRegistryPropertyW(devices, ctypes.byref(dev), 1, ids, ctypes.sizeof(ids)), "its name")                    # SPDRP_HARDWAREID
        must(s.SetupDiCallClassInstaller(0x19, devices, ctypes.byref(dev)), "registering it")                                           # DIF_REGISTERDEVICE
        name = ctypes.create_unicode_buffer(300)
        must(s.SetupDiGetDeviceInstanceIdW(devices, ctypes.byref(dev), name, 300, None), "its number")
        say(f"new device {name.value}")
        again = ctypes.c_int()
        must(n.UpdateDriverForPlugAndPlayDevicesW(None, DEVICE, inf, 1, ctypes.byref(again)), "its driver")                              # INSTALLFLAG_FORCE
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


def _task(name, text, does, where, sid, say):
    with tempfile.TemporaryDirectory(dir=os.path.join(os.environ["SYSTEMROOT"], "Temp")) as t:            # (where only an administrator can change it)
        path = os.path.join(t, "task.xml")
        with open(path, "w", encoding="utf-16") as f:
            f.write(TASK.format(text=text, sid=sid, pnputil=_pnputil(), does=does, device=where))
        code, said = _run("schtasks", "/create", "/tn", name, "/xml", path, "/f")
    if code:
        raise OSError(f"the task {name}: {said}")
    say(f"task {name}: {does} {where}")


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
    _task(TASK_ON, "Adds the extra screen that another computer sees when it opens this PC in WinLink.", "/enable-device", where, sid, say)
    _task(TASK_OFF, "Takes that extra screen away again.", "/disable-device", where, sid, say)
    code, said = _run(_pnputil(), "/disable-device", where)
    say(f"switched off: {code} {said}")
    with open(os.path.join(folder(), "ready"), "w"):
        pass


def _remove_screen(say):
    for name in (TASK_ON, TASK_OFF):
        say(f"task {name}: {_run('schtasks', '/delete', '/tn', name, '/f')}")
    if not has_ours():
        return
    where = device()
    if where:
        say(f"device {where}: {_run(_pnputil(), '/remove-device', where)}")
    _, listed = _run(_pnputil(), "/enum-drivers", "/class", "Display")
    for block in re.split(r"\n\s*\n", listed):
        if "mttvdd.inf" in block.lower() and (m := re.search(r"oem\d+\.inf", block, re.I)):
            say(f"driver {m[0]}: {_run(_pnputil(), '/delete-driver', m[0], '/uninstall', '/force')}")
    winreg = _reg()
    try:
        winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, DRIVER_KEY, winreg.KEY_WOW64_64KEY, 0)
    except OSError as e:
        say(f"its settings: {e}")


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

        def pads():
            import gamepad
            if not has_pads():
                code, said = _run("msiexec", "/i", gamepad.vigem_file("installer"), "/qn", "/norestart", timeout=240)
                say(f"controllers: {code} {said}")
                if code not in (0, 3010):        # (3010: after a restart)
                    raise OSError(f"its installer ended with {code}")
        if program:
            step(FIREWALL, firewall)
        if what == "install":
            if files and os.path.exists(os.path.join(files, "MttVDD.inf")):
                step(SCREEN, lambda: _install_screen(files, sid, say))
            step(PADS, pads)
        else:
            step(SCREEN, lambda: _remove_screen(say))
        say(f"done ({failed})")
    if what == "remove":
        import shutil
        shutil.rmtree(folder(), ignore_errors=True)
    return failed


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
