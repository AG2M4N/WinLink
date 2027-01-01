"""
Game controllers shared between computers.

A controller plugged into (or paired with) one computer can be used on another: the other
computer gets a virtual Xbox controller that games see as a real one, driven by the first.

Reading controllers (the computer they're connected to):
  Windows  XInput (Xbox controllers and anything that acts like one)
  Mac      Apple's GameController framework (Xbox, PlayStation, Switch Pro, MFi)
  Linux    the kernel's input devices (any gamepad; logged-in users may read them)

Making the virtual controller (the computer the game runs on):
  Windows  ViGEmBus, a signed driver installed once (WinLink offers its installer)
  Linux    /dev/uinput, as for the phone trackpad (WinLink's package allows it)
  Mac      not possible: macOS only lets apps signed by Apple's developer program make one

The state travels as XInput's layout, whatever the controller ("pad" connection, see net.py):
  user  -> {"pad": id}
  owner -> {"ok": true, "name": "...", "rumble": true, "battery": 70} or {"ok": false, "error": "why"}
           (the battery in %; null if it doesn't say or has power from a cable)
  owner -> {"b": buttons, "a": [lx, ly, rx, ry], "t": [lt, rt]} on every change (and every
           second), buttons as XInput's bits, sticks -32768..32767 (up is +), triggers 0..255
  user  -> {"rumble": [low, high]} (0..255: the big and the small motor) when the game changes the
           vibration, and every second; only if the owner said "rumble" (older versions don't, and
           never read). Played by Windows and Mac owners, reported by Windows' virtual controller.

The tester (the Controllers page) shows one controller live: this computer's own (Own), or another
computer's as it arrives here (Use, with or without a virtual controller).
"""

import ctypes
import glob
import json
import logging
import math
import os
import random
import struct
import sys
import threading
import time

log = logging.getLogger("winlink")

RATE = 250                  # state checks per second while a controller is in use
TEST_RATE = 60              # and while it's shown in the tester
KEEPALIVE = 1.0
NAME = "WinLink controller"  # our virtual controllers (never offered back)

# XInput's button bits
UP, DOWN, LEFT, RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
START, BACK, LTHUMB, RTHUMB = 0x0010, 0x0020, 0x0040, 0x0080
LB, RB, GUIDE = 0x0100, 0x0200, 0x0400
A, B, X, Y = 0x1000, 0x2000, 0x4000, 0x8000

RUMBLE_GAP = 0.015          # vibration changes are sent at most this often (the newest one wins)

NEUTRAL = {"b": 0, "a": [0, 0, 0, 0], "t": [0, 0]}


def _clamp16(v):
    return max(-32768, min(32767, int(v)))


# ================================================================ reading this computer's controllers
class _Windows:
    """XInput: four slots."""

    class GAMEPAD(ctypes.Structure):
        _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                    ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
                    ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]

    class STATE(ctypes.Structure):
        pass

    STATE._fields_ = [("dwPacketNumber", ctypes.c_ulong), ("Gamepad", GAMEPAD)]

    class VIBRATION(ctypes.Structure):
        _fields_ = [("wLeftMotorSpeed", ctypes.c_ushort), ("wRightMotorSpeed", ctypes.c_ushort)]

    def __init__(self):
        for dll in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                self.x = ctypes.WinDLL(dll)
                break
            except OSError:
                continue
        else:
            raise OSError("XInput isn't available")

    def seen(self):
        return {i: s for i in range(4) if (s := self.read(f"x{i}")) is not None}

    def list(self):
        with _ViGEm.lock:                      # not while one of ours is coming or going
            seen = self.seen()
            return [{"id": f"x{i}", "name": f"Xbox controller {i + 1}" if i else "Xbox controller"}
                    for i in sorted(set(seen) - _ViGEm.slots(seen))]

    def read(self, pid):
        s = self.STATE()
        if self.x.XInputGetState(int(pid[1:]), ctypes.byref(s)) != 0:
            return None
        g = s.Gamepad
        return {"b": g.wButtons, "a": [g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY],
                "t": [g.bLeftTrigger, g.bRightTrigger]}

    def rumbles(self, pid):
        return True

    def rumble(self, pid, low, high):
        v = self.VIBRATION(low * 257, high * 257)
        self.x.XInputSetState(int(pid[1:]), ctypes.byref(v))

    def acquire(self, pid):
        pass

    def release(self, pid):
        pass


class _MacMotor:
    """One of a controller's motors, through Core Haptics. An engine must never be stopped while its motor runs:
    macOS then keeps the motor running until the controller is switched off, or its battery is empty. close()
    sees to that; and in case something else goes wrong, a vibration ends by itself after LASTS seconds. To
    keep one going, set() it again every second (the other computer does)."""
    LASTS = 3.0

    def __init__(self, haptics, locality):
        import CoreHaptics as CH
        self.CH = CH
        self.engine = haptics.createEngineWithLocality_(locality)
        if self.engine is None:
            raise OSError("no haptic engine")
        self._ok(self.engine.startAndReturnError_(None))
        full = CH.CHHapticEventParameter.alloc().initWithParameterID_value_(
            CH.CHHapticEventParameterIDHapticIntensity, 1.0)
        event = CH.CHHapticEvent.alloc().initWithEventType_parameters_relativeTime_duration_(
            CH.CHHapticEventTypeHapticContinuous, [full], 0, self.LASTS)
        self.pattern = self._ok(CH.CHHapticPattern.alloc().initWithEvents_parameters_error_([event], [], None))
        self.player, self.since = None, 0.0

    @staticmethod
    def _ok(result):
        value, err = result
        if not value:
            raise OSError(str(err))
        return value

    def set(self, level):
        old = None
        if level <= 0 or time.monotonic() - self.since > self.LASTS / 4:
            old, self.player = self.player, None
        try:
            if level > 0:
                if self.player is None:
                    self.player = self._ok(self.engine.createPlayerWithPattern_error_(self.pattern, None))
                    self.since = time.monotonic()
                    self._ok(self.player.startAtTime_error_(0, None))
                # macOS squares it (half arrives as a quarter, and what's gentle not at all), so this is the root
                strength = self.CH.CHHapticDynamicParameter.alloc().initWithParameterID_value_relativeTime_(
                    self.CH.CHHapticDynamicParameterIDHapticIntensityControl, math.sqrt(min(level, 255) / 255), 0)
                self._ok(self.player.sendParameters_atTime_error_([strength], 0, None))
        finally:
            if old is not None:             # (only now: no gap when it goes on)
                self._ok(old.stopAtTime_error_(0, None))

    def close(self):
        try:
            if self.player is not None:
                self.set(0)
                time.sleep(0.05)            # the motor has to hear of it before its engine goes
        except OSError:
            pass
        self.engine.stopWithCompletionHandler_(None)


class _Mac:
    """GameController framework. Watching in the background must be asked for (macOS 11.3+)."""

    def __init__(self):
        import GameController
        import objc
        self.GC = GameController
        # Reading happens on threads of ours, hundreds of times a second for as long as a game lasts:
        # without a pool, the objects macOS hands back pile up until the thread ends (180 MB an hour).
        self.pool = objc.autorelease_pool
        self.motors = {}           # controller id -> its [big, small] _MacMotor (or one for both)
        self.motors_lock = threading.RLock()    # another computer's game and the tester may both ask
        try:
            GameController.GCController.setShouldMonitorBackgroundEvents_(True)
        except AttributeError:
            pass

    def _pads(self):
        return [c for c in (self.GC.GCController.controllers() or []) if c.extendedGamepad() is not None]

    @staticmethod
    def _name(c):
        """What it calls itself ("DualSense Wireless Controller"); an Xbox controller may not say, but
        macOS knows the kind ("Xbox One")."""
        kind = str(c.productCategory() or "").strip()
        return str(c.vendorName() or "").strip() or (f"{kind} controller" if kind else "Controller")

    def list(self):
        with self.pool():
            return [{"id": f"m{i}", "name": self._name(c)} for i, c in enumerate(self._pads())]

    def read(self, pid):
        with self.pool():
            return self._read(pid)

    def _read(self, pid):
        pads = self._pads()
        i = int(pid[1:])
        if i >= len(pads):
            return None
        g = pads[i].extendedGamepad()
        b = 0
        for bit, el in ((A, g.buttonA()), (B, g.buttonB()), (X, g.buttonX()), (Y, g.buttonY()),
                        (LB, g.leftShoulder()), (RB, g.rightShoulder()), (START, g.buttonMenu()),
                        (BACK, g.buttonOptions()), (GUIDE, g.buttonHome()),
                        (LTHUMB, g.leftThumbstickButton()), (RTHUMB, g.rightThumbstickButton()),
                        (UP, g.dpad().up()), (DOWN, g.dpad().down()), (LEFT, g.dpad().left()), (RIGHT, g.dpad().right())):
            if el is not None and el.isPressed():
                b |= bit
        ls, rs = g.leftThumbstick(), g.rightThumbstick()
        return {"b": b,
                "a": [_clamp16(ls.xAxis().value() * 32767), _clamp16(ls.yAxis().value() * 32767),
                      _clamp16(rs.xAxis().value() * 32767), _clamp16(rs.yAxis().value() * 32767)],
                "t": [int(g.leftTrigger().value() * 255), int(g.rightTrigger().value() * 255)]}

    def _open_motors(self, pid):
        pads = self._pads()
        haptics = pads[int(pid[1:])].haptics() if int(pid[1:]) < len(pads) else None
        if haptics is None:
            return []                                     # it can't vibrate
        there = haptics.supportedLocalities()
        sides = [self.GC.GCHapticsLocalityLeftHandle, self.GC.GCHapticsLocalityRightHandle]
        if not all(side in there for side in sides):
            sides = [self.GC.GCHapticsLocalityDefault]
        return [_MacMotor(haptics, side) for side in sides]

    def rumbles(self, pid):
        with self.pool():
            pads, i = self._pads(), int(pid[1:])
            return i < len(pads) and hasattr(pads[i], "haptics") and pads[i].haptics() is not None

    def battery(self, pid):
        """How full it is, 0..100; None if it doesn't say, or has power from a cable."""
        with self.pool():
            pads, i = self._pads(), int(pid[1:])
            b = pads[i].battery() if i < len(pads) and hasattr(pads[i], "battery") else None
            if b is None or b.batteryState() not in (self.GC.GCDeviceBatteryStateDischarging, self.GC.GCDeviceBatteryStateFull):
                return None
            return round(b.batteryLevel() * 100)

    def rumble(self, pid, low, high):
        with self.motors_lock, self.pool():
            self._rumble(pid, low, high)

    def _rumble(self, pid, low, high):
        for again in (True, False):
            try:
                if pid not in self.motors:
                    if not low and not high:
                        return
                    self.motors[pid] = self._open_motors(pid)
                motors = self.motors[pid]
                for motor, level in zip(motors, (low, high) if len(motors) == 2 else (max(low, high),)):
                    motor.set(level)
                return
            except OSError:                               # macOS stops engines (sleep, reconnected): start over once
                self._close_motors(pid)
                if not again:
                    raise

    def _close_motors(self, pid):
        with self.motors_lock:
            for motor in self.motors.pop(pid, []):
                motor.close()

    def acquire(self, pid):
        pass

    def release(self, pid):
        self._close_motors(pid)


def _ioc(direction, nr, size, kind=ord("E")):
    return (direction << 30) | (size << 16) | (kind << 8) | nr


class _Linux:
    """evdev: /dev/input/event* devices with gamepad buttons. A thread per controller in use keeps
    its state from the kernel's events."""
    EV_KEY, EV_ABS = 1, 3
    BTN_GAMEPAD = 0x130
    KEYS = {0x130: A, 0x131: B, 0x133: Y, 0x134: X, 0x136: LB, 0x137: RB, 0x13A: BACK, 0x13B: START,
            0x13C: GUIDE, 0x13D: LTHUMB, 0x13E: RTHUMB, 0x220: UP, 0x221: DOWN, 0x222: LEFT, 0x223: RIGHT}
    STICKS = {0: (0, 1), 1: (1, -1), 3: (2, 1), 4: (3, -1)}     # ABS code -> (axis, sign): Y is down on Linux
    TRIGGERS = {2: 0, 5: 1, 0x0A: 0, 0x09: 1}                   # ABS_Z/RZ, or ABS_BRAKE/GAS
    EVENT = struct.Struct("llHHi")

    def __init__(self):
        self.users = {}            # path -> reader thread state

    @staticmethod
    def _bits(fd, ev, size):
        import fcntl
        buf = bytearray(size)
        fcntl.ioctl(fd, _ioc(2, 0x20 + ev, size), buf)
        return buf

    def _describe(self, path):
        import fcntl
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            return None
        try:
            keys = self._bits(fd, self.EV_KEY, 96)
            if not keys[self.BTN_GAMEPAD // 8] & (1 << (self.BTN_GAMEPAD % 8)):
                return None
            name = bytearray(256)
            fcntl.ioctl(fd, _ioc(2, 0x06, 256), name)
            name = name.split(b"\0", 1)[0].decode("utf-8", "replace") or "Controller"
            return None if name.startswith(NAME) else name
        except OSError:
            return None
        finally:
            os.close(fd)

    def list(self):
        out = []
        for path in sorted(glob.glob("/dev/input/event*"), key=lambda p: int(p.rsplit("event", 1)[1])):
            name = self._describe(path)
            if name:
                out.append({"id": "e" + path.rsplit("event", 1)[1], "name": name})
        return out

    def _ranges(self, fd):
        import fcntl
        out = {}
        for code in list(self.STICKS) + list(self.TRIGGERS) + [0x10, 0x11]:
            info = bytearray(24)
            try:
                fcntl.ioctl(fd, _ioc(2, 0x40 + code, 24), info)
            except OSError:
                continue
            _, lo, hi, _, _, _ = struct.unpack("6i", info)
            if hi > lo:
                out[code] = (lo, hi)
        return out

    def acquire(self, pid):
        path = "/dev/input/event" + pid[1:]
        u = self.users.get(path)
        if u is None or not u["alive"]:        # (or let go of, and its reader hasn't noticed yet)
            u = self.users[path] = {"state": {"b": 0, "a": [0, 0, 0, 0], "t": [0, 0]}, "alive": True, "count": 0}
            threading.Thread(target=self._pump, args=(path, u), daemon=True, name="controller").start()
        u["count"] += 1

    def read(self, pid):
        u = self.users.get("/dev/input/event" + pid[1:])
        if u is None or not u["alive"]:
            return None
        st = u["state"]
        return {"b": st["b"], "a": list(st["a"]), "t": list(st["t"])}

    def _pump(self, path, u):
        try:
            fd = os.open(path, os.O_RDONLY)
        except OSError as e:
            log.info("controller %s: %s", path, e)
            u["alive"] = False
            self._forget(path, u)
            return
        try:
            ranges = self._ranges(fd)
            st = u["state"]
            hat = [0, 0]
            while u["alive"]:
                data = os.read(fd, self.EVENT.size * 64)
                for i in range(0, len(data) - self.EVENT.size + 1, self.EVENT.size):
                    _, _, typ, code, value = self.EVENT.unpack_from(data, i)
                    if typ == self.EV_KEY and code in self.KEYS:
                        bit = self.KEYS[code]
                        st["b"] = (st["b"] | bit) if value else (st["b"] & ~bit)
                    elif typ == self.EV_ABS:
                        lo, hi = ranges.get(code, (-32768, 32767))
                        frac = (value - lo) / (hi - lo) if hi > lo else 0.5
                        if code in self.STICKS:
                            axis, sign = self.STICKS[code]
                            st["a"][axis] = _clamp16((frac * 2 - 1) * 32767 * sign)
                        elif code in self.TRIGGERS:
                            st["t"][self.TRIGGERS[code]] = max(0, min(255, int(frac * 255)))
                        elif code in (0x10, 0x11):                       # d-pad as a hat
                            hat[code - 0x10] = (value > 0) - (value < 0)
                            st["b"] &= ~(UP | DOWN | LEFT | RIGHT)
                            st["b"] |= (LEFT if hat[0] < 0 else RIGHT if hat[0] > 0 else 0)
                            st["b"] |= (UP if hat[1] < 0 else DOWN if hat[1] > 0 else 0)
        except OSError:
            pass
        finally:
            u["alive"] = False
            os.close(fd)
            self._forget(path, u)

    def _forget(self, path, u):
        if self.users.get(path) is u:          # not a newer reader's
            del self.users[path]

    def rumbles(self, pid):
        return False                           # not yet (needs the kernel's force feedback)

    def release(self, pid):
        u = self.users.get("/dev/input/event" + pid[1:])
        if u is not None:
            u["count"] -= 1
            if u["count"] <= 0:
                u["alive"] = False             # the reader ends on its next event


def reader():
    """This computer's controllers, or None if it can't read them."""
    try:
        if sys.platform == "win32":
            return _Windows()
        if sys.platform == "darwin":
            return _Mac()
        return _Linux()
    except Exception as e:  # noqa: BLE001
        log.info("controllers: can't read them here: %s", e)
        return None


# ================================================================ virtual controllers (the game's computer)
class _ViGEm:
    """Windows: a virtual Xbox 360 controller through ViGEmBus (ViGEmClient.dll, bundled)."""

    class REPORT(ctypes.Structure):
        _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                    ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
                    ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]

    # (client, target, large motor, small motor, LED, user data)
    NOTIFY = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte,
                              ctypes.c_ubyte, ctypes.c_void_p)

    lock = threading.RLock()        # held while one comes or goes, until XInput agrees
    _client = None
    _live = []                      # the virtual controllers in use now

    @classmethod
    def slots(cls, seen):
        """Which XInput slots (seen: slot -> its state) are our virtual controllers: sharing one back, or
        testing it as this computer's, would only confuse. XInput can't tell them from real ones, and the
        driver's own answer is wrong (slot 0 for the one in slot 1), so each is known by what it shows:
        what we sent it last, which is never plain zeros (see update). Looked at again every time, as
        slots can change when the computer wakes up."""
        for pad in cls._live:
            for i, s in seen.items():
                if s == pad.sent:
                    pad.slot = i
        return {pad.slot for pad in cls._live}

    @classmethod
    def _dll(cls):
        lib = ctypes.CDLL(vigem_file("client"))
        for name, res, args in (("vigem_alloc", ctypes.c_void_p, []),
                                ("vigem_connect", ctypes.c_uint, [ctypes.c_void_p]),
                                ("vigem_target_x360_alloc", ctypes.c_void_p, []),
                                ("vigem_target_add", ctypes.c_uint, [ctypes.c_void_p, ctypes.c_void_p]),
                                ("vigem_target_x360_update", ctypes.c_uint, [ctypes.c_void_p, ctypes.c_void_p, cls.REPORT]),
                                ("vigem_target_x360_register_notification", ctypes.c_uint,
                                 [ctypes.c_void_p, ctypes.c_void_p, cls.NOTIFY, ctypes.c_void_p]),
                                ("vigem_target_x360_unregister_notification", None, [ctypes.c_void_p]),
                                ("vigem_target_remove", ctypes.c_uint, [ctypes.c_void_p, ctypes.c_void_p]),
                                ("vigem_target_free", None, [ctypes.c_void_p])):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = res, args
        return lib

    def __init__(self):
        with self.lock:
            if _ViGEm._client is None:
                lib = self._dll()
                client = lib.vigem_alloc()
                err = lib.vigem_connect(client)
                if err != 0x20000000:                          # VIGEM_ERROR_NONE
                    raise NeedsDriver("the controller driver (ViGEmBus) isn't installed")
                _ViGEm._client = (lib, client)
            self.lib, self.client = _ViGEm._client
            self.pads = reader()
            before = self.pads.seen() if self.pads is not None else {}
            self.target = self.lib.vigem_target_x360_alloc()
            err = self.lib.vigem_target_add(self.client, self.target)
            if err != 0x20000000:
                self.lib.vigem_target_free(self.target)
                raise OSError(f"ViGEmBus couldn't add a controller ({err:#x})")
            self._notify = None
            self.rest = [random.choice((-1, 1)) * random.randint(3, 60) for _ in range(4)]   # of 32767: no game notices
            self.slot = self.sent = None
            self._live.append(self)
            self._until(self._found, 3)
            if self.slot is None and self.pads is not None:
                # Windows 11 has the controllers for itself while its on-screen keyboard for them is open: they show
                # others nothing. Then it's the one that's new.
                new = self.pads.seen().keys() - before.keys()
                if len(new) == 1:
                    self.slot = new.pop()

    def _found(self):
        """Has it got its slot? (Updated each time: the first can get lost while it's still arriving.)"""
        self.update(NEUTRAL)
        if self.pads is not None:
            self.pads.list()
        return self.slot is not None or self.pads is None

    @staticmethod
    def _until(there, seconds):
        end = time.monotonic() + seconds
        while not there() and time.monotonic() < end:
            time.sleep(0.02)

    def on_rumble(self, fn):
        """fn(low, high), 0..255, when a game changes the vibration (on ViGEm's own thread)."""
        self._notify = self.NOTIFY(lambda _c, _t, large, small, _led, _u: fn(large, small))     # kept: ViGEm calls it
        if self.lib.vigem_target_x360_register_notification(self.client, self.target, self._notify, None) != 0x20000000:
            self._notify = None
            log.info("controller: no vibration (ViGEm didn't accept the request)")

    def update(self, s):
        b, t = s["b"] & 0xFFFF, s["t"]
        a = [v or rest for v, rest in zip(s["a"], self.rest)]
        self.sent = {"b": b & ~GUIDE, "a": a, "t": list(t)}     # as XInput shows it (without the Guide button)
        self.lib.vigem_target_x360_update(self.client, self.target, self.REPORT(b, t[0], t[1], *a))

    def close(self):
        if self._notify is not None:
            self.lib.vigem_target_x360_unregister_notification(self.target)
        with self.lock:
            self.lib.vigem_target_remove(self.client, self.target)
            self.lib.vigem_target_free(self.target)
            self._until(lambda: self.slot is None or self.pads.read(f"x{self.slot}") is None, 1)
            self._live.remove(self)


class _UinputPad:
    """Linux: a virtual Xbox 360 controller through /dev/uinput."""
    EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
    UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_ABSBIT = 0x40045564, 0x40045565, 0x40045567
    UI_DEV_SETUP, UI_DEV_CREATE, UI_DEV_DESTROY, UI_ABS_SETUP = 0x405C5503, 0x5501, 0x5502, 0x401C5504
    KEYS = {A: 0x130, B: 0x131, X: 0x133, Y: 0x134, LB: 0x136, RB: 0x137, BACK: 0x13A, START: 0x13B,
            GUIDE: 0x13C, LTHUMB: 0x13D, RTHUMB: 0x13E}

    def __init__(self):
        import fcntl
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except FileNotFoundError:
            raise OSError("the uinput module isn't loaded (sudo modprobe uinput)") from None
        except PermissionError:
            raise OSError("WinLink can't use /dev/uinput yet: log out and back in once after installing "
                          "WinLink, or see 'winlink --check'") from None
        io = fcntl.ioctl
        try:
            io(self.fd, self.UI_SET_EVBIT, self.EV_KEY)
            for code in self.KEYS.values():
                io(self.fd, self.UI_SET_KEYBIT, code)
            io(self.fd, self.UI_SET_EVBIT, self.EV_ABS)
            for code, lo, hi, fuzz, flat in ((0, -32768, 32767, 16, 128), (1, -32768, 32767, 16, 128),
                                             (3, -32768, 32767, 16, 128), (4, -32768, 32767, 16, 128),
                                             (2, 0, 255, 0, 0), (5, 0, 255, 0, 0), (0x10, -1, 1, 0, 0), (0x11, -1, 1, 0, 0)):
                io(self.fd, self.UI_SET_ABSBIT, code)
                io(self.fd, self.UI_ABS_SETUP, struct.pack("<H2x6i", code, 0, lo, hi, fuzz, flat, 0))
            # Microsoft's Xbox 360 controller ids: games and SDL know its layout
            io(self.fd, self.UI_DEV_SETUP, struct.pack("<4H80sI", 0x03, 0x045E, 0x028E, 0x110, NAME.encode(), 0))
            io(self.fd, self.UI_DEV_CREATE)
        except OSError:
            os.close(self.fd)
            raise

    def update(self, s):
        ev = [(self.EV_KEY, code, 1 if s["b"] & bit else 0) for bit, code in self.KEYS.items()]   # the kernel drops repeats
        for i, code in enumerate((0, 1, 3, 4)):
            v = s["a"][i] if code in (0, 3) else -s["a"][i] - (1 if s["a"][i] == -32768 else 0)   # Y is down here
            ev.append((self.EV_ABS, code, max(-32768, min(32767, v))))
        ev.append((self.EV_ABS, 2, s["t"][0]))
        ev.append((self.EV_ABS, 5, s["t"][1]))
        b = s["b"]
        ev.append((self.EV_ABS, 0x10, -1 if b & LEFT else 1 if b & RIGHT else 0))
        ev.append((self.EV_ABS, 0x11, -1 if b & UP else 1 if b & DOWN else 0))
        data = b"".join(struct.pack("@llHHi", 0, 0, t, c, v) for t, c, v in ev)
        data += struct.pack("@llHHi", 0, 0, self.EV_SYN, 0, 0)
        try:
            os.write(self.fd, data)
        except BlockingIOError:
            pass

    def close(self):
        import fcntl
        try:
            fcntl.ioctl(self.fd, self.UI_DEV_DESTROY)
        except OSError:
            pass
        os.close(self.fd)


class NeedsDriver(OSError):
    """Windows: ViGEmBus isn't installed (install_driver() runs its installer)."""


def can_receive():
    """(possible here, why not)."""
    if sys.platform == "darwin":
        return False, "This Mac can share its own controllers, but it can't use one plugged into another computer. To do that WinLink would have to act as a controller itself, and macOS only allows that for apps Apple has approved and signed."
    if sys.platform == "win32":
        try:
            vigem_file("client")
        except OSError:
            return False, "This copy of WinLink doesn't include the controller driver."
    return True, ""


def virtual_pad():
    if sys.platform == "win32":
        return _ViGEm()
    if sys.platform.startswith("linux"):
        return _UinputPad()
    raise OSError(can_receive()[1])


def vigem_file(kind):
    """Windows: ViGEm's client library ("client") or the driver's installer ("installer"), bundled."""
    import importlib.util
    arch = "x64" if struct.calcsize("P") == 8 else "x86"
    roots = [os.path.join(getattr(sys, "_MEIPASS", ""), "vgamepad")]
    spec = importlib.util.find_spec("vgamepad")      # found, not imported (importing it needs the driver)
    if spec and spec.origin:
        roots.append(os.path.dirname(spec.origin))
    rel = (os.path.join("win", "vigem", "client", arch, "ViGEmClient.dll") if kind == "client"
           else os.path.join("win", "vigem", "install", arch, f"ViGEmBusSetup_{arch}.msi"))
    for root in roots:
        path = os.path.join(root, rel)
        if os.path.exists(path):
            return path
    raise OSError("ViGEm's files aren't included")


def install_driver():
    """Windows: run ViGEmBus's installer (it asks for administrator permission)."""
    import subprocess
    subprocess.Popen(["msiexec", "/i", vigem_file("installer")])


def battery_of(pads, pid):
    """In %, or None (only the Mac's reader knows it so far)."""
    try:
        return pads.battery(pid) if hasattr(pads, "battery") else None
    except Exception as e:  # noqa: BLE001  (only shown)
        log.debug("controller battery: %s", e)
        return None


# ================================================================ the owner's side: streaming a controller
class _RumbleIn:
    """The owner's side of vibration: plays what the other computer's game asks for, on its own thread
    (starting a motor can take a moment, and presses mustn't wait for it)."""

    def __init__(self, chan, pads, pid):
        self.chan, self.pads, self.pid = chan, pads, pid
        self.lock = threading.Lock()
        self.over = False
        self.now = (0, 0)
        threading.Thread(target=self._run, daemon=True, name="controller rumble").start()

    def _play(self, level):
        with self.lock:
            if self.over or level == self.now == (0, 0):       # (one that goes on is asked for again: see _MacMotor)
                return
            self.now = level
            try:
                self.pads.rumble(self.pid, *level)
            except Exception as e:  # noqa: BLE001  (vibration is an extra: never end the controller for it)
                log.info("controller vibration: %s", e)

    def _run(self):
        try:
            while not self.over:
                line = self.chan.readline(4096)
                if not line:
                    break
                level = _clean_rumble(json.loads(line))
                if level is not None:
                    self._play(level)
        except (OSError, ValueError, ConnectionError):
            pass                            # gone, or quiet for 5 s (an older WinLink never sends any)
        self._play((0, 0))

    def stop(self):
        self._play((0, 0))
        with self.lock:
            self.over = True


def serve(peer, hdr, chan, pads, enabled, on_change, shared=lambda name: True):
    """One "pad" connection: stream one of this computer's controllers to the device that asked.
    shared(name): whether that controller is shared (the person can share some and not others);
    asked again while it's in use, so unsharing it lets go of it straight away."""
    pid = str(hdr.get("pad") or "")
    if not enabled or pads is None:
        chan.send_json({"ok": False, "error": "this computer doesn't share its controllers"})
        return
    known = {p["id"]: p["name"] for p in pads.list()}
    if pid not in known:
        chan.send_json({"ok": False, "error": "that controller isn't connected any more"})
        return
    if not shared(known[pid]):
        chan.send_json({"ok": False, "error": "this computer doesn't share that controller"})
        return
    can_rumble = pads.rumbles(pid)
    chan.send_json({"ok": True, "name": known[pid], "rumble": can_rumble, "battery": battery_of(pads, pid)})
    pads.acquire(pid)
    log.info("controller %s now used on %s", known[pid], peer.name)
    on_change(pid, peer.name)
    chan.settimeout(5)
    rumble = _RumbleIn(chan, pads, pid) if can_rumble else None
    last, sent_at = None, 0.0
    try:
        while True:
            s = pads.read(pid)
            if s is None:
                chan.send_json({"type": "gone"})
                break
            if not shared(known[pid]):
                chan.send_json({"type": "gone", "why": "unshared"})
                break
            now = time.monotonic()
            if s != last or now - sent_at > KEEPALIVE:
                chan.send_json(s)
                last, sent_at = s, now
            time.sleep(1 / RATE)
    except (OSError, ValueError, ConnectionError):
        pass
    finally:
        if rumble is not None:
            rumble.stop()
        pads.release(pid)
        on_change(pid, None)
        log.info("controller %s no longer used on %s", known[pid], peer.name)


# ================================================================ the user's side: a controller from another computer
class Use:
    """Use another computer's controller here, through a virtual one, until stop(). The tester can
    also just look at it (virtual=False): games here don't see it then, and no driver is needed."""

    def __init__(self, node, peer, pid, name, on_state, virtual=True):
        self.node, self.peer, self.pid, self.name = node, peer, pid, name
        self.virtual = virtual
        self.state = None                   # the latest that arrived
        self.can_rumble = False             # the owner can make it vibrate
        self.level = None                   # its battery when it was taken, in %
        self.on_state = on_state            # on_state(self) when the status changes
        self.status = "Connecting…"
        self.error = ""
        self.running = True
        self.chan = None
        self.rumble = (0, 0)
        self.rumble_new = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="controller in").start()

    @property
    def key(self):
        return f"{self.peer.id}/{self.pid}"

    def stop(self):
        self.running = False
        if self.chan is not None:
            try:
                self.chan.close()
            except OSError:
                pass

    def _set(self, status, error=""):
        self.status, self.error = status, error
        self.on_state(self)

    def read(self):
        return self.state

    def battery(self):
        return self.level

    def play(self, low, high):
        """Make the real controller vibrate (0..255: the big and the small motor)."""
        self.rumble = (low, high)
        self.rumble_new.set()

    def _send_rumble(self, chan):
        """Tell the owner how the game wants it to vibrate: on every change, and every second."""
        try:
            while self.running:
                self.rumble_new.wait(KEEPALIVE)
                self.rumble_new.clear()
                chan.send_json({"rumble": list(self.rumble)})
                time.sleep(RUMBLE_GAP)
        except (OSError, ValueError, ConnectionError):
            pass                                    # _run notices and says why

    def _run(self):
        pad = None
        try:
            if self.virtual:
                pad = virtual_pad()
            chan = self.chan = self.node.dial(self.peer, "pad")
            chan.settimeout(10)
            chan.send_json({"pad": self.pid})
            reply = chan.recv_json()
            if not reply.get("ok"):
                raise OSError(str(reply.get("error") or "this computer said no")[:200]
                              .replace("this computer", self.peer.name, 1))
            self.can_rumble = reply.get("rumble") is True
            if type(reply.get("battery")) is int and 0 <= reply["battery"] <= 100:
                self.level = reply["battery"]
            if self.can_rumble:
                if hasattr(pad, "on_rumble"):
                    pad.on_rumble(self.play)
                threading.Thread(target=self._send_rumble, args=(chan,), daemon=True, name="controller rumble").start()
            self._set(f"In use here, from {self.peer.name}")
            chan.settimeout(5)                      # the owner sends at least every second
            while self.running:
                line = chan.readline(4096)
                if not line:
                    raise ConnectionError(f"{self.peer.name} stopped sending")
                msg = json.loads(line)
                if msg.get("type") == "gone":
                    raise OSError(f"{self.peer.name} stopped sharing it" if msg.get("why") == "unshared"
                                  else f"it was unplugged from {self.peer.name}")
                s = _clean_state(msg)
                if s is not None:
                    self.state = s
                    if pad is not None:
                        pad.update(s)
            self._set("Stopped")
        except NeedsDriver as e:
            self._set("Needs the controller driver", str(e))
        except Exception as e:  # noqa: BLE001
            if self.running:
                log.info("controller from %s: %s", self.peer.name, e)
                self._set("Stopped", f"{self.peer.name} stopped answering" if isinstance(e, TimeoutError) else str(e))
            else:
                self._set("Stopped")
        finally:
            self.running = False
            if pad is not None:
                try:
                    pad.update(NEUTRAL)             # let go of everything before it disappears
                    pad.close()
                except Exception:  # noqa: BLE001
                    pass
            if self.chan is not None:
                try:
                    self.chan.close()
                except OSError:
                    pass


# ================================================================ the tester: one controller, live on the page
class Own:
    """One of this computer's controllers, for the tester (another computer's is a Use)."""
    error = ""

    def __init__(self, pads, pid):
        self.pads, self.pid = pads, pid
        self.running = True
        self.can_rumble = pads.rumbles(pid)
        pads.acquire(pid)

    def read(self):
        return self.pads.read(self.pid)

    def battery(self):
        return battery_of(self.pads, self.pid)

    def again(self):
        """It was unplugged or switched off: take it again once it's back."""
        if any(p["id"] == self.pid for p in self.pads.list()):
            self.pads.release(self.pid)
            self.pads.acquire(self.pid)
            self.can_rumble = self.pads.rumbles(self.pid)

    def play(self, low, high):
        self.pads.rumble(self.pid, low, high)

    def stop(self):
        self.running = False
        self.pads.release(self.pid)


class Tester:
    """Gives show(key, state) what a controller does, as it changes, until stop(). source: an Own or a
    Use; ours: stop it too when done (False: it's in use here, and stays so)."""

    def __init__(self, key, source, show, on_change, ours=True):
        self.key, self.source, self.ours = key, source, ours
        self.show, self.on_change = show, on_change
        self.running = True
        self.live = False                   # it's there and sending
        self.error = ""                     # why it ended by itself
        self.battery = None                 # in %, if it says
        self.shakes = 0
        threading.Thread(target=self._run, daemon=True, name="controller tester").start()

    def _run(self):
        last, sent_at, asked_at = None, 0.0, 0.0
        try:
            while self.running and self.source.running:
                s = self.source.read()
                now = time.monotonic()
                if s is not None and (not self.live or now - asked_at > 10):
                    level, asked_at = self.source.battery(), now
                    if level != self.battery:
                        self.battery = level
                        self.on_change()
                if (s is not None) != self.live:
                    self.live, last = s is not None, None
                    self.on_change()
                if s is None:
                    time.sleep(0.5)                    # still connecting, or unplugged: it may come back
                    if hasattr(self.source, "again") and self.running:
                        self.source.again()
                    continue
                if s != last or now - sent_at > KEEPALIVE:
                    self.show(self.key, s)
                    last, sent_at = s, now
                time.sleep(1 / TEST_RATE)
        except Exception as e:  # noqa: BLE001  (say why instead of freezing on the last picture)
            log.info("controller tester: %s", e)
            self.error = str(e) or type(e).__name__
        if self.running:                               # it ended by itself
            self.error = self.error or self.source.error or "It stopped."
        self.live = False
        self.on_change()
        if self.ours:
            self.source.stop()

    def shake(self, low, high, seconds=0.6):
        """Vibrate for a moment (blocks that long; a newer shake takes over)."""
        self.shakes += 1
        mine = self.shakes
        self.source.play(low, high)
        time.sleep(seconds)
        if mine == self.shakes:
            self.source.play(0, 0)

    def stop(self):
        self.running = False


def _clean_state(msg):
    try:
        a, t = msg["a"], msg["t"]
        return {"b": int(msg["b"]) & 0xFFFF, "a": [_clamp16(v) for v in a[:4]],
                "t": [max(0, min(255, int(v))) for v in t[:2]]} if len(a) == 4 and len(t) == 2 else None
    except (KeyError, TypeError, ValueError):
        return None


def _clean_rumble(msg):
    try:
        low, high = msg["rumble"]
        return max(0, min(255, int(low))), max(0, min(255, int(high)))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
