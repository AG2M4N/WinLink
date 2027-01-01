"""
WinLink's pop-ups at the bottom right of the screen (Windows, and Linux under X11), like the notch on a Mac: devices that
want to pair, files on the move and WinLink's messages, while its window isn't in front.

They're drawn by WinLink's own page (index.html, "the corner") in a small window without a frame. It's always on top, has
no taskbar button, and never takes the focus from what the person is doing. The window has one size. The page's panel
stands at its bottom and says how high it is; only that much of the window exists for the eye and the mouse (a window
region), and it grows and shrinks along with the panel.
"""

import ctypes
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

    def pop_act(self, what, which):
        self._corner.act(str(what), str(which))
        self._corner.refresh()

    def pop_open(self, page):
        self._corner.open(str(page) or None)


class Corner:
    """page: WinLink's page. live() -> {"asks": [...], "moves": [...], "on": [ids of connected devices]} (see App._live).
    act(what, id), open(page or None): what the person does there. hush() -> "" (show everything), "files" (only devices
    that want to pair) or "all" (nothing: WinLink's window is in front, or a game or presentation fills the screen)."""

    def __init__(self, page, live, act, open_, hush):
        assert page.count("<body>") == 1
        self.page = page.replace("<body>", '<body class="corner">')
        self.live, self.act, self.open, self.hush = live, act, open_, hush
        self.window = self.place = None
        self.loaded = threading.Event()         # its page is there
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
        hush = self.hush()
        if self.window is None:
            if hush == "all" or (hush and not live["asks"]):
                self.told = None
                return something                # (look again: it may still be there when the game is over)
            self._make()
        if not self.loaded.wait(20):
            return something
        self._js(f"corner.live({json.dumps(live)}, {json.dumps(hush)})")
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
            shadow=False, focus=False, hidden=True, resizable=False, background_color="#0E0E0E", text_select=False)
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
                    self._js("corner.rise()")
                    up = True
                    time.sleep(0 if calm else 0.03)         # (not ahead of what's in it: that'd be a black strip on top)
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
        self.user32, self.gdi32, P = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.c_void_p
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

    def hide(self):
        self.user32.ShowWindow(self.hwnd, 0)


def busy_screen():
    """"all" while a game or a presentation has the whole screen, "files" while another program does, else ""."""
    if not IS_WIN:
        return ""
    state = ctypes.c_int(5)
    try:
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    except (AttributeError, OSError):
        return ""
    return {2: "files", 3: "all", 4: "all"}.get(state.value, "")


class _X11:
    """GTK. Everything happens on its own thread."""

    def __init__(self, window):
        from gi.repository import Gdk, GLib
        self.Gdk, self.GLib, self.win, self.h = Gdk, GLib, window.native, TALL

        def set_up():
            self.win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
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
            screen = self.Gdk.Display.get_default()
            monitor = screen.get_primary_monitor() or screen.get_monitor(0)
            work = monitor.get_workarea()
            self.h = min(TALL, work.height - 2 * MARGIN)
            self.win.resize(WIDE, self.h)
            self.win.move(work.x + work.width - WIDE - MARGIN, work.y + work.height - self.h - MARGIN)
            self.win.show_all()
            self._shape(0)
        self._do(go)

    def _shape(self, height, width=WIDE):
        import cairo
        region = cairo.Region(cairo.RectangleInt(WIDE - round(width), self.h - round(height), round(width), max(1, round(height))))
        surface = self.win.get_window()
        if surface is not None:
            surface.shape_combine_region(region, 0, 0)
            surface.input_shape_combine_region(region, 0, 0)
            self.win.queue_draw()               # (what has just been uncovered stays black otherwise)

    def clip(self, height, width=WIDE):
        self._do(lambda: self._shape(height, width))

    def hide(self):
        self._do(self.win.hide)
