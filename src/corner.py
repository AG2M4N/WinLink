"""
WinLink's pop-ups at the bottom right of the screen (Windows, and Linux under X11), like the notch on a Mac: devices that
want to pair, files on the move and WinLink's messages, while its window isn't in front.

They're drawn by WinLink's own page (index.html, "the corner") in a small window without a frame. It's always on top, has
no taskbar button, and never takes the focus from what the person is doing. The window has one size. The page's panel
stands at its bottom and says how high it is; only that much of the window exists for the eye and the mouse, and it grows
and shrinks along with the panel. (Windows: a window region. Linux: the rest is see-through, and lets clicks through.)
"""

import ctypes
import functools
import json
import os
import sys
import threading
import time

import net

IS_WIN = sys.platform == "win32"
WIDE, TALL = 384, 620           # the window, in the page's pixels (minimised, the panel is narrower)
MARGIN = 14                     # from the edges of the screen (and the taskbar)
MOVE_TIME = 0.4                 # the panel's way up or down: as in the page's styles
POLL = 0.15                     # how often progress is passed on while there's something to show


def available():
    """Can a program put a window where it wants here? (Not under Wayland.)"""
    if IS_WIN:
        return True
    return sys.platform.startswith("linux") and bool(os.environ.get("DISPLAY")) and not os.environ.get("WAYLAND_DISPLAY")


def glide(t):
    """The page's --glide, cubic-bezier(.2, .85, .25, 1): where it is after t (0..1) of its time."""
    lo, hi = 0.0, 1.0
    for _ in range(20):
        u = (lo + hi) / 2
        if 3 * u * (1 - u) ** 2 * .2 + 3 * u * u * (1 - u) * .25 + u ** 3 < t:
            lo = u
        else:
            hi = u
    return 3 * u * (1 - u) ** 2 * .85 + 3 * u * u * (1 - u) + u ** 3


class Api:
    """What the panel's page can call."""

    def __init__(self, corner):
        self._corner = corner

    def ready(self):
        self._corner.loaded.set()

    def pop_size(self, height, calm=False, width=WIDE):
        self._corner.goal(float(height), bool(calm), float(width))

    def pop_up(self):
        self._corner.risen.set()

    def pop_act(self, what, which):
        self._corner.act(str(what), str(which))
        self._corner.refresh()

    def pop_open(self, page):
        self._corner.open(str(page) or None)


class Corner:
    """page: WinLink's page. live() -> {"asks": [...], "moves": [...], "on": [ids of connected devices]} (see App._live).
    act(what, id), open(page or None): what the person does there. hush(): show nothing now (WinLink's window is in front,
    or a game or presentation fills the screen)."""

    def __init__(self, page, live, act, open_, hush):
        assert page.count("<body>") == 1
        self.page = page.replace("<body>", '<body class="corner">' if IS_WIN else '<body class="corner clear">')
        self.live, self.act, self.open, self.hush = live, act, open_, hush
        self.window = self.place = None
        self.loaded = threading.Event()         # its page is there
        self.risen = threading.Event()          # the panel is on its way up
        self.wake = threading.Event()
        self.turn = threading.Condition()       # the next four are its
        self.shown = self.to = 0.0              # how much of the window shows (from the bottom); how much should
        self.wide = self.to_wide = float(WIDE)  # the same for its width (from the right)
        self.calm = self.closed = False
        self.told = None                        # a message that waits until the page is there
        threading.Thread(target=self._news_loop, daemon=True, name="pop-ups").start()
        threading.Thread(target=self._move_loop, daemon=True, name="pop-ups window").start()

    # ---- from the app (any thread)
    def refresh(self):
        """Something happened: devices, requests, transfers."""
        self.wake.set()

    def tell(self, text, seconds=5):
        self.told = (text, seconds)
        self.wake.set()

    def close(self):
        self.closed = True
        self.wake.set()
        with self.turn:
            self.turn.notify_all()
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:  # noqa: BLE001  (it's going anyway)
                pass

    # ---- what there is to show goes to the page; it decides what of it shows, and for how long
    def _news_loop(self):
        busy = False
        while not self.closed:
            self.wake.wait(POLL if busy or self.to else None)
            self.wake.clear()
            try:
                busy = self._news()
            except Exception:  # noqa: BLE001  (a pop-up less, never WinLink itself)
                net.log.exception("pop-ups")
                time.sleep(2)

    def _news(self):
        live, told = self.live(), self.told
        something = bool(live["asks"] or live["moves"])
        if self.closed or not (something or told or self.window):
            return False
        hush = bool(self.hush())
        if self.window is None:
            if hush:
                self.told = None
                return something                # (look again: it may still be there when the game is over)
            self._make()
        if not self.loaded.wait(20):
            return something
        over = self.shown > 0 and self.place is not None and self.place.over(self.shown, self.wide)
        self._js(f"corner.live({json.dumps(live)}, {json.dumps(hush)}, {json.dumps(over)})")
        if told:
            self.told = None
            if not hush:
                self._js(f"corner.tell({json.dumps(told[0])}, {told[1]})")
        return something

    def _make(self):
        """The window, the first time there's something to show."""
        import webview
        self.window = webview.create_window(
            "WinLink pop-ups", html=self.page, js_api=Api(self), width=WIDE, height=TALL, frameless=True, easy_drag=False,
            shadow=False, focus=False, hidden=True, resizable=False, background_color="#0E0E0E", text_select=False, transparent=not IS_WIN)
        self.window.events.before_show += self._set_up
        if self.window.native is not None:      # (made and shown already: this ran on the window system's own thread)
            self._set_up()

    def _set_up(self):
        if self.place is None:
            self.place = (_Windows if IS_WIN else _X11)(self.window)

    def _js(self, code):
        try:
            self.window.evaluate_js(code)
        except Exception:  # noqa: BLE001  (closing)
            pass

    # ---- the window shows as much as the page says
    def goal(self, height, calm, width=WIDE):
        with self.turn:
            self.to, self.to_wide, self.calm = min(height, float(TALL)), min(width, float(WIDE)), calm
            self.turn.notify_all()

    def _move_loop(self):
        up = False
        while not self.closed:
            with self.turn:
                while (self.to, self.to_wide) == (self.shown, self.wide) and not self.closed:
                    self.turn.wait()
                start, end, calm = (self.shown, self.wide), (self.to, self.to_wide), self.calm
            if self.closed or self.place is None:
                return
            try:
                if not up:
                    start = self.shown, self.wide = 0.0, end[1]
                    self.place.show()           # where it belongs, with nothing of it to be seen yet
                    self.risen.clear()
                    self._js("corner.rise()")
                    self.risen.wait(1)          # (not before there's something to see in it: that'd be a black box)
                    up = True
                    time.sleep(0 if calm else 0.02)
                began = time.perf_counter()
                while True:
                    t = 1.0 if calm else min(1.0, (time.perf_counter() - began) / MOVE_TIME)
                    self.shown, self.wide = end if t == 1 else (a + (b - a) * glide(t) for a, b in zip(start, end))
                    self.place.clip(self.shown, self.wide)
                    if t == 1 or (self.to, self.to_wide) != end or self.closed:
                        break
                    time.sleep(1 / 90)
                if not self.shown and not self.to:
                    self.place.hide()
                    up = False
            except Exception:  # noqa: BLE001
                net.log.exception("pop-ups window")
                time.sleep(2)


# ================================================================ the window itself
class _Windows:
    """Plain Win32: WinForms and the web view would take the focus."""

    def __init__(self, window):
        # (its own copies: what's said about the arguments here would count for the window library's calls as well)
        self.user32, self.gdi32, P = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.c_void_p
        self.hwnd = P(window.native.Handle.ToInt64())
        self.user32.SetWindowRgn.argtypes = [P, P, ctypes.c_bool]
        self.user32.SetWindowPos.argtypes = [P, P] + [ctypes.c_int] * 4 + [ctypes.c_uint]
        self.user32.GetWindowLongW.argtypes = [P, ctypes.c_int]
        self.user32.SetWindowLongW.argtypes = [P, ctypes.c_int, ctypes.c_long]
        self.user32.ShowWindow.argtypes = [P, ctypes.c_int]
        self.gdi32.CreateRectRgn.restype = P
        # never the active window; not in the taskbar or Alt-Tab
        style = self.user32.GetWindowLongW(self.hwnd, -20)
        self.user32.SetWindowLongW(self.hwnd, -20, style & ~0x40000 | 0x08000000 | 0x80)
        self.scale, self.w, self.h = 1.0, WIDE, TALL
        self.clip(0)

    def show(self):
        """At the bottom right of the main screen, above the taskbar."""
        work = (ctypes.c_long * 4)()
        self.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(work), 0)
        try:
            self.scale = self.user32.GetDpiForWindow(self.hwnd) / 96 or 1.0
        except AttributeError:                  # before Windows 10 1607
            self.scale = 1.0
        gap = round(MARGIN * self.scale)
        self.w, self.h = round(WIDE * self.scale), min(round(TALL * self.scale), work[3] - work[1] - 2 * gap)
        self.clip(0)
        # Topmost, and without activating it. Shown by ShowWindow (SW_SHOWNA): it tells the window, and so the web view,
        # which would go on sleeping otherwise; SetWindowPos' own flag for that doesn't.
        self.user32.SetWindowPos(self.hwnd, ctypes.c_void_p(-1), work[2] - self.w - gap, work[3] - self.h - gap, self.w, self.h, 0x0010)
        self.user32.ShowWindow(self.hwnd, 8)

    def clip(self, height, width=WIDE):
        self.user32.SetWindowRgn(self.hwnd, self.gdi32.CreateRectRgn(
            self.w - round(width * self.scale), self.h - round(height * self.scale), self.w, self.h), True)

    def over(self, height, width):
        """Is the mouse on what shows?"""
        at, box = (ctypes.c_long * 2)(), (ctypes.c_long * 4)()
        self.user32.GetCursorPos(ctypes.byref(at))
        self.user32.GetWindowRect(self.hwnd, ctypes.byref(box))
        return box[2] - width * self.scale <= at[0] < box[2] and box[3] - height * self.scale <= at[1] < box[3]

    def hide(self):
        self.user32.ShowWindow(self.hwnd, 0)


def full_screen():
    """A game, a film or a presentation has the whole screen."""
    if not IS_WIN:
        try:
            return _front_x11().full_screen()
        except (OSError, AttributeError):       # no Xlib
            return False
    P, state = ctypes.c_void_p, ctypes.c_int(0)
    try:
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    except (AttributeError, OSError):
        pass
    if state.value in (2, 3, 4):
        return True
    # (in the first hours of a new account Windows only says "quiet time", so look at the program in front as well)
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = u.MonitorFromWindow.restype = P
    u.GetWindowLongW.argtypes, u.GetClassNameW.argtypes = [P, ctypes.c_int], [P, ctypes.c_wchar_p, ctypes.c_int]
    u.GetWindowRect.argtypes = u.GetMonitorInfoW.argtypes = [P, P]
    u.MonitorFromWindow.argtypes = [P, ctypes.c_uint]
    front, kind = u.GetForegroundWindow(), ctypes.create_unicode_buffer(40)
    if not front or u.GetWindowLongW(front, -16) & 0xC00000 == 0xC00000:          # (one with a title bar is only maximised)
        return False
    u.GetClassNameW(front, kind, 40)
    rect, info = (ctypes.c_long * 4)(), (ctypes.c_long * 10)(40)                  # MONITORINFO: size, the whole screen, ...
    if kind.value in ("WorkerW", "Progman") or not u.GetWindowRect(front, rect) or not u.GetMonitorInfoW(u.MonitorFromWindow(front, 2), info):
        return False
    return rect[0] <= info[1] and rect[1] <= info[2] and rect[2] >= info[3] and rect[3] >= info[4]


class _FrontX11:
    """The window in front under X11. On a connection of its own: on GTK's, asking about a window that has just gone would
    end WinLink."""

    def __init__(self):
        self.lock = threading.Lock()            # (Xlib wants one at a time)
        P, N = ctypes.c_void_p, ctypes.c_ulong
        x = self.x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = P, [ctypes.c_char_p]
        x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = N, [P]
        x.XInternAtom.restype, x.XInternAtom.argtypes = N, [P, ctypes.c_char_p, ctypes.c_int]
        x.XGetWindowProperty.argtypes = [P, N, N, ctypes.c_long, ctypes.c_long, ctypes.c_int, N, P, P, P, P, P]
        x.XFree.argtypes = [P]
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise OSError("no X11 display")
        self.root = x.XDefaultRootWindow(self.display)

    def _get(self, window, name):
        """A list of windows or names that's kept with a window."""
        kind, count, rest = (ctypes.c_ulong() for _ in range(3))
        size, data = ctypes.c_int(), ctypes.c_void_p()
        if self.x.XGetWindowProperty(self.display, window, self.x.XInternAtom(self.display, name, 0), 0, 64, 0, 0, *map(
                ctypes.byref, (kind, size, count, rest, data))) or not data:
            return []
        try:
            return list((ctypes.c_ulong * count.value).from_address(data.value)) if size.value == 32 else []
        finally:
            self.x.XFree(data)

    def full_screen(self):
        with self.lock:
            front = next(iter(self._get(self.root, b"_NET_ACTIVE_WINDOW")), 0)
            return bool(front) and self.x.XInternAtom(self.display, b"_NET_WM_STATE_FULLSCREEN", 0) in self._get(front, b"_NET_WM_STATE")


@functools.lru_cache(1)
def _front_x11():
    return _FrontX11()


class _X11:
    """GTK. Everything happens on its own thread. The window is see-through (so this needs a desktop with effects, as
    nearly all have); the page moves the panel, and here only the mouse is told where it is."""

    def __init__(self, window):
        from gi.repository import Gdk, GLib, Gtk
        self.Gdk, self.GLib, self.win, self.h = Gdk, GLib, window.native, TALL

        def set_up():
            self.win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
            self.win.set_position(Gtk.WindowPosition.NONE)
            self.win.set_skip_taskbar_hint(True)
            self.win.set_skip_pager_hint(True)
            self.win.set_keep_above(True)
            self.win.set_accept_focus(False)
            self.win.set_focus_on_map(False)
        self._do(set_up)

    def _do(self, what):
        if self.GLib.MainContext.default().is_owner():
            return what()
        done = threading.Event()

        def run():
            try:
                what()
            finally:
                done.set()
            return False
        self.GLib.idle_add(run)
        done.wait(2)

    def show(self):
        def go():
            if not self.win.get_screen().is_composited():
                net.log.info("no pop-ups: this desktop has no effects")
                return
            screen = self.Gdk.Display.get_default()
            work = (screen.get_primary_monitor() or screen.get_monitor(0)).get_workarea()
            self.h = min(TALL, work.height - 2 * MARGIN)
            at = work.x + work.width - WIDE - MARGIN, work.y + work.height - self.h - MARGIN
            self.win.resize(WIDE, self.h)
            self.win.move(*at)
            self.win.show_all()
            self.win.move(*at)                  # (some window managers only listen now)
            self._mouse(0, WIDE)
        self._do(go)

    def _mouse(self, height, width):
        import cairo
        surface = self.win.get_window()
        if surface is not None:
            surface.input_shape_combine_region(cairo.Region(cairo.RectangleInt(
                WIDE - round(width), self.h - round(height), round(width), round(height))), 0, 0)

    def clip(self, height, width=WIDE):
        self._do(lambda: self._mouse(height, width))

    def over(self, height, width):
        """Is the mouse on what shows?"""
        answer = []

        def ask():
            _, x, y = self.Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
            left, top = self.win.get_position()
            answer.append(0 <= left + WIDE - x - 1 < width and 0 <= top + self.h - y - 1 < height)
        self._do(ask)
        return answer == [True]

    def hide(self):
        self._do(self.win.hide)
