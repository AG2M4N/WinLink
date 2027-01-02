"""
WinLink's window and the glue between it and the network.

The interface is webui/index.html shown in a native web view (WebKit on the
Mac, Edge WebView2 on Windows). Python sends it the whole state as JSON
(winlink.render) whenever something changes, plus new log lines
(winlink.logs); the page calls back through pywebview's js_api (Api below).
"""

import base64
import collections
import datetime
import functools
import hashlib
import json
import logging
import os
import queue
import shutil
import struct
import subprocess
import sys
import threading
import time
import webbrowser

try:
    import webview
    from webview.dom import DOMEventHandler
except ImportError:          # Linux servers: `winlink daemon` runs without a window
    webview = DOMEventHandler = None

import autostart
import corner
import kvm
import pointer
import net
from net import human
import sendto
import updater
import gamepad
import stream
import printing
from cleanup import Cleanup, move_to_trash

IS_MAC, IS_WIN = net.IS_MAC, net.IS_WIN
IS_LINUX = not IS_MAC and not IS_WIN
MAX_TEXT = 4 << 20
MAX_IMAGE = 40 << 20
SHOW_BATCHES = 12
CLIP_HISTORY = 50
CLIP_HISTORY_BYTES = 64 << 20       # images in history: memory cap
SEND_IDLE = "Play it on another computer."
RECV_IDLE = "Nothing playing here. Share sound from another device and choose this one to play it here."
QUALITY_LABELS = [("auto", "Auto"), ("lossless", "Lossless"), ("cd", "CD quality"), ("saver", "Data saver")]
LATENCY_LABELS = [("auto", "Auto"), ("lowest", "Lowest"), ("low", "Low"), ("balanced", "Balanced"), ("smooth", "Smooth")]


def resource(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def icon_path():
    """WinLink.png: next to the app in a build, in assets/ when run from the source folder, and where
    the Linux packages put it (the desktop's icon theme)."""
    for path in (resource("WinLink.png"),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "WinLink.png"),
                 "/usr/share/icons/hicolor/256x256/apps/winlink.png"):
        if os.path.exists(path):
            return path
    return None


def item_hash(item):
    if item["kind"] == "text":
        data = item["text"].replace("\r\n", "\n").encode("utf-8", "ignore")
    elif item["kind"] == "files":
        data = "\0".join(item.get("paths") or [item.get("id", "")]).encode("utf-8", "ignore")
    else:
        data = item.get("png") or item.get("bmp") or item.get("jpeg") or b""
    return hashlib.sha1(data).hexdigest()


def image_size(item):
    png, bmp = item.get("png"), item.get("bmp")
    if png and png[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", png[16:24])
    if bmp and bmp[:2] == b"BM":
        w, h = struct.unpack("<ii", bmp[18:26])
        return w, abs(h)
    return None


def clip_item(msg):
    """A clipboard item from a (cleaned) message."""
    kind = msg.get("kind", "text")
    if kind == "text":
        return {"kind": "text", "text": msg.get("text", "")}
    if kind == "files":
        return {k: msg[k] for k in ("kind", "id", "names", "count", "size")}
    item = {"kind": "image", **{k: base64.b64decode(msg[k]) for k in ("png", "bmp", "jpeg") if msg.get(k)}}
    if item.get("jpeg") and not item.get("png"):          # a phone's photo: the clipboards here take PNG
        png = net.image_to_png(item["jpeg"])
        if png:
            item["png"] = png
            del item["jpeg"]
    return item


def files_preview(item):
    names = item.get("names") or []
    first = names[0] if names else "Files"
    more = f" + {len(names) - 1} more" if len(names) > 1 else ""
    size = item.get("size", -1)
    return f"{first}{more}" + (f" · {human(size)}" if size >= 0 else "")


def reveal(path):
    if IS_MAC:
        subprocess.Popen(["open", "-R", path])
    elif IS_WIN:
        subprocess.Popen(f'explorer /select,"{path}"')
    else:
        _linux_reveal(path)


def open_path(path):
    if IS_MAC:
        subprocess.Popen(["open", path])
    elif IS_WIN:
        os.startfile(path)  # noqa: S606
    else:
        _linux_open(path)


def _linux_open(path):
    """xdg-open, without blocking or leaving zombies (it exits once the app has started)."""
    try:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        net.log.warning("can't open %s: xdg-open isn't installed", path)


def _linux_reveal(path):
    """Ask the file manager to show the file selected (Files, Dolphin, Nemo, Thunar... all answer this
    D-Bus call); otherwise just open its folder."""
    import urllib.parse
    uri = "file://" + urllib.parse.quote(os.path.abspath(path))
    for cmd in (["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                 "--object-path", "/org/freedesktop/FileManager1",
                 "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
                ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                 "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                 f"array:string:{uri}", "string:"]):
        try:
            if subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3).returncode == 0:
                return
        except (OSError, subprocess.SubprocessError):
            continue
    _linux_open(os.path.dirname(path) or ".")


def expiry_text(stamp):
    """("stays signed in" | "signed in until 30 Apr", days left or None)."""
    if not stamp:
        return "stays signed in", None
    try:
        when = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return "signed in", None
    days = (when - datetime.datetime.now(datetime.timezone.utc)).days
    local = when.astimezone()
    return f"signed in until {local.day} {local:%b}", days


# ---------------------------------------------------------------- live log for the Activity page
class LogFeed(logging.Handler):
    """Keeps the last 1000 log lines in memory so the window can show them as they happen."""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = collections.deque(maxlen=1000)
        self.seq = 0
        self.lines_lock = threading.Lock()   # (Handler already has .lock; reusing it deadlocks)

    def emit(self, record):
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += " | " + logging.Formatter().formatException(record.exc_info).splitlines()[-1]
        except Exception:  # noqa: BLE001
            return
        with self.lines_lock:
            self.seq += 1
            self.lines.append({"n": self.seq, "t": record.created, "level": record.levelname.lower(),
                               "where": record.threadName, "msg": msg[:2000]})

    def since(self, n):
        with self.lines_lock:
            return [line for line in self.lines if line["n"] > n]


def safe(method):
    """A button press should never be able to break the window: log it and say so."""
    @functools.wraps(method)
    def wrapper(self, *args):
        try:
            return method(self, *args)
        except Exception:  # noqa: BLE001
            net.log.exception("UI action %s", method.__name__)
            self._app.toast("Something went wrong. Details are on the Activity page.")
            return None
    return wrapper


class _SafeMethods(type):
    def __new__(mcs, name, bases, ns):
        for key, value in list(ns.items()):
            if callable(value) and not key.startswith("_"):
                ns[key] = safe(value)
        return super().__new__(mcs, name, bases, ns)


class Api(metaclass=_SafeMethods):
    """Everything the page can ask for. (pywebview calls these on worker threads.)"""

    def __init__(self, app):
        self._app = app

    def ready(self):
        self._app.log_sent = 0
        self._app.dirty.set()

    # devices
    def connect(self, pid):
        self._app.with_peer(pid, lambda p: self._app.node.connect(p, manual=True))

    def answer(self, pid, allow):
        self._app.with_peer(pid, lambda p: self._app.node.answer(p, bool(allow)))

    def disconnect(self, pid):
        self._app.with_peer(pid, self._app.node.disconnect)

    def forget(self, pid):
        self._app.with_peer(pid, self._app.forget)

    def set_anywhere(self, on):
        self._app.node.set_anywhere(bool(on))
        self._app.dirty.set()

    def sign_in(self):
        self._app.sign_in()

    def sign_out(self):
        self._app.toast("Signed out of Tailscale. The saved sign-in on this computer was erased."
                        if self._app.node.sign_out() else "Couldn't sign out. Try again in a moment.")

    # clipboard
    def set_clipboard(self, on):
        self._app.settings["clipboard"] = bool(on)
        self._app.clip_reset.set()
        self._app.dirty.set()

    def clip_copy(self, cid):
        self._app.clip_copy(int(cid))

    def clip_delete(self, cid):
        self._app.clip_delete(int(cid))

    def clip_save(self, cid):
        self._app.clip_save(int(cid))

    def clip_clear(self):
        self._app.clip_history.clear()
        self._app.dirty.set()

    # files
    def choose_files(self):
        paths = self._app.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True)
        if paths:
            self._app.send(list(paths))

    def choose_folder(self):
        paths = self._app.window.create_file_dialog(webview.FileDialog.FOLDER)
        if paths:
            self._app.send(list(paths))

    def open_downloads(self):
        open_path(self._app.node.downloads)

    def set_file_target(self, target):
        self._app.file_target = target
        self._app.dirty.set()

    def cancel(self, key):
        if not self._app.node.cancel(key):
            self._app.toast("That transfer has already finished.")
        self._app.dirty.set()

    def dismiss(self, key):
        batch = self._app.node.batches.get(key)
        if batch is not None and batch.state != "active":
            del self._app.node.batches[key]
        self._app.dirty.set()

    def file_open(self, path):
        if self._app.cleanup.knows(path) and os.path.exists(path):
            open_path(path)

    def file_reveal(self, path):
        if (self._app.cleanup.knows(path) or self._app.batch_path_ok(path)) and os.path.exists(path):
            reveal(path)

    def file_delete(self, path):
        self._app.delete_received(path)

    def set_cleanup(self, on):
        self._app.cleanup.configure(enabled=bool(on))
        self._app.dirty.set()

    def set_cleanup_days(self, days):
        self._app.cleanup.configure(days=int(float(days)))
        self._app.dirty.set()

    # sound
    def set_audio(self, on):
        self._app.toggle_audio(bool(on))

    def set_audio_target(self, pid):
        self._app.pick_audio_target(pid)

    def set_quality(self, value):
        self._app.set_quality(value)

    def set_latency(self, value):
        self._app.set_latency(value)

    def set_volume(self, value):
        if self._app.player is not None:
            self._app.player.volume = max(0.0, min(1.0, float(value)))
            self._app.settings.data["volume"] = self._app.player.volume

    # settings
    def set_notch(self, on):
        self._app.set_notch(bool(on))

    def stop_playing(self):
        self._app.stop_playing()

    def open_privacy(self):
        self._app.open_privacy()

    def set_sendto(self, on):
        self._app.set_sendto(bool(on))

    def set_popups(self, on):
        self._app.set_popups(bool(on))

    def set_autostart(self, on):
        self._app.set_autostart(bool(on))

    # keyboard and mouse (Deskflow)
    def kvm_share(self, on):
        self._app.kvm.set_share(bool(on))

    def kvm_side(self, pid, side):
        self._app.kvm.set_side(str(pid), str(side))

    def kvm_grid(self, grid_json):
        grid = json.loads(grid_json) if isinstance(grid_json, str) else grid_json
        if isinstance(grid, dict):
            self._app.kvm.set_grid(grid)

    def kvm_allow(self, on):
        self._app.kvm.set_allow(bool(on))

    def kvm_swap_keys(self, on):
        self._app.kvm.set_swap_keys(bool(on))

    def kvm_elevated(self, on):
        self._app.kvm.set_elevated(bool(on))

    def kvm_get(self):
        webbrowser.open(kvm.DOWNLOAD_URL)
        self._app.toast("Install Deskflow, then come back: WinLink finds it by itself.", 8)

    def kvm_recheck(self):
        self._app.kvm.recheck()
        if not self._app.kvm.core:
            k = self._app.kvm
            self._app.toast(f"Deskflow {k.outdated} is still too old." if k.outdated else "Deskflow isn't installed yet.")

    def kvm_accessibility(self):
        if IS_MAC:
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])

    def set_tray(self, on):
        self._app.set_tray(bool(on))

    def set_debug_log(self, on):
        self._app.settings["debug_log"] = bool(on)
        net.log.setLevel(logging.DEBUG if on else logging.INFO)
        self._app.dirty.set()

    def open_log_folder(self):
        open_path(net.config_dir())

    # printers and game controllers
    def print_choose(self, pid, printer):
        """Pick a PDF or picture and print it on another computer's printer (or the one waiting)."""
        path = self._app.print_pending
        if not path:
            paths = self._app.window.create_file_dialog(
                webview.FileDialog.OPEN, file_types=("Documents (*.pdf;*.jpg;*.jpeg;*.png)", "All files (*.*)"))
            if not paths:
                return
            path = paths[0]
        self._app.print_on(str(pid), str(printer), path)

    def print_cancel(self):
        self._app.print_pending = None
        self._app.dirty.set()

    def screen_open(self, pid, app="Desktop"):
        self._app.screens.open(str(pid), str(app))

    def screen_close(self):
        self._app.screens.close()

    def screen_dismiss(self):
        self._app.screens.dismiss()

    def screen_mode(self, mode):
        self._app.screens.set_mode(str(mode))

    def screen_use(self, what, here):
        self._app.screens.use(str(what), here in (True, "here"))

    def share_screen(self, on):
        self._app.screens.set_share(bool(on))

    def screen_control(self, on):
        self._app.screens.set_control(bool(on))

    def screen_setup(self):
        self._app.screens.set_up()

    def screen_setup_undo(self):
        self._app.screens.set_up("remove")

    def screen_stop_viewer(self):
        self._app.screens.stop_viewer()

    def pad_use(self, pid, pad_id):
        self._app.pad_use(str(pid), str(pad_id))

    def pad_stop(self, key):
        self._app.pad_stop(str(key))

    def pad_test(self, key):
        self._app.pad_test(str(key))

    def pad_test_stop(self):
        self._app.pad_test_stop()

    def pad_shake(self, low, high):
        """The tester's vibration buttons (returns when it's over)."""
        tester = self._app.tester
        if tester is not None:
            try:
                tester.shake(int(low), int(high))
            except OSError as e:
                net.log.info("controller vibration: %s", e)
                self._app.toast("This controller didn't vibrate. Details are on the Activity page.")

    def pad_driver(self):
        try:
            gamepad.install_driver()
            self._app.toast("Windows asks for permission to install the controller driver. Then press Use here again.", 8)
        except OSError as e:
            self._app.toast(f"Couldn't start the driver's installer: {e}")

    def set_share_printers(self, on):
        self._app.settings["share_printers"] = bool(on)
        self._app.dirty.set()

    def set_share_pads(self, on):
        self._app.settings["share_pads"] = bool(on)
        self._app.dirty.set()

    def set_share_printer(self, name, on):
        """Share one printer or not (the others stay as they are)."""
        self._app.share_one("unshared_printers", name, on)

    def set_share_pad(self, name, on):
        self._app.share_one("unshared_pads", name, on)

    # updates
    def check_update(self):
        self._app.updates.check_now()

    def install_update(self):
        self._app.updates.install_now()

    def set_auto_update(self, on):
        self._app.settings["auto_update"] = bool(on)
        self._app.dirty.set()

    def update_page(self):
        webbrowser.open(self._app.updates.notes_url)

    def copy_logs(self):
        self._app.clip_put_text("\n".join(
            f"{datetime.datetime.fromtimestamp(line['t']):%H:%M:%S} {line['level'].upper():7} {line['msg']}"
            for line in self._app.log_feed.since(0)))
        self._app.toast("Copied the log to the clipboard.")


class App:
    def __init__(self, pending=None, hidden=False, headless=False):
        self.pending = pending                   # (device id, paths) from "Send to", when WinLink wasn't running
        self.hidden = hidden                     # opened at login: start in the tray, no window
        self.headless = headless                 # Linux servers: no window at all (see cli.py)
        self.settings = net.Settings()
        for key, value in (("notch", False), ("popups", True), ("audio_quality", "auto"), ("audio_latency", "auto"),
                           ("debug_log", False), ("sendto_menu", True), ("tray", True), ("auto_update", False),
                           ("share_printers", True), ("share_pads", True),
                           ("unshared_printers", []), ("unshared_pads", [])):
            self.settings.data.setdefault(key, value)
        net.setup_logging()                      # log file first, then the live feed for the window
        self.log_feed = LogFeed()
        net.log.addHandler(self.log_feed)
        self.events = queue.Queue()
        self.node = net.Node(self.settings, lambda *a: self.events.put(a))
        if self.settings["debug_log"]:
            net.log.setLevel(logging.DEBUG)
        self.cleanup = Cleanup(net.config_dir(), self.settings, lambda text: self.toast(text, 8))
        self.dirty = threading.Event()
        self.clip_reset = threading.Event()
        self.clip_jobs = queue.Queue()              # work for the clipboard thread
        self.clip_history = collections.deque(maxlen=CLIP_HISTORY)
        self.clip_remote = {}                       # offer id -> another computer's copied files (names, from)
        self.pasting = set()                        # offer ids being fetched right now
        self.clip = None
        self.paste_monitor = None
        self.clip_next = 0
        self.file_target = None
        self.sign_in_busy = False
        self.window = None
        self.notch = None              # Mac: what's going on, in the notch
        self.corner = None             # Windows and Linux: the same, as pop-ups at the bottom right
        if IS_LINUX:
            from filemenu_linux import FileManagerMenu
            self.sendto_menu = FileManagerMenu()
        else:
            self.sendto_menu = sendto.SendToMenu()
        self.log_sent = 0
        self.told = set()
        self.tray = None
        self.in_tray = False           # hidden in the tray / menu bar (window and Dock icon gone)
        self.tray_note = ""            # why there's no tray icon on this desktop
        self.login_error = ""

        self.player = self.sender = None
        self.receiving = None          # name of the device whose sound plays here
        self.recv_info = None
        self.send_text, self.send_tone = SEND_IDLE, "muted"
        try:
            from audio import Player
            self.player = Player()
            self.player.volume = float(self.settings.data.get("volume", 1.0))
            self._apply_latency()
            self.node.on_audio = self._audio_in
        except Exception:  # noqa: BLE001  (no audio output library: just can't receive sound)
            pass
        try:
            import audio
            backend = audio.capture_backend()          # Windows: WASAPI; Mac: ScreenCaptureKit
        except Exception:  # noqa: BLE001
            backend = None
        if backend is not None:
            self.sender = audio.SoundSender(self.node, backend,
                                            lambda text, st: self.events.put(("audio_out", text, st)),
                                            quality=lambda: self.settings["audio_quality"])
        self.clip_problem = ""         # Linux: why the clipboard can't be shared (a tool is missing)
        self.kvm = kvm.Sharing(self.node, self.settings, os.path.join(net.config_dir(), "kvm"), self.dirty.set)
        self.node.on_kvm = self.kvm.tunnel_in
        self.pointer = pointer.Pointer(lambda: self.kvm.conf.get("allow", True))
        self.node.on_pointer = self.pointer.handle
        self.send_fix = None           # "privacy" when macOS needs the person to allow capturing sound
        self.updates = updater.Updater(net.VERSION, os.path.join(net.config_dir(), "updates"), self.dirty.set,
                                       can_ask=not headless)
        self.updates.quit = self._quit
        # Printers and game controllers: this computer's, shared; and other computers', used here
        self.printers_here = []            # [{"name", "default"}]
        self.pads = gamepad.reader()       # this computer's controllers (None: can't read them here)
        self.pads_here = []                # [{"id", "name"}]
        self.pad_users = {}                # our controller id -> names of the devices using it
        self.pad_uses = {}                 # "peer id/pad id" -> gamepad.Use (another computer's, used here)
        self.tester = None                 # gamepad.Tester: the controller shown live on the Controllers page
        self.tester_lock = threading.Lock()
        self.print_pending = None          # a document waiting for a printer to be picked ("Print with WinLink")
        self.print_status = ""
        self.node.on_print = self._print_in
        self.node.on_pad = self._pad_in
        self.receiving_id = None           # the device whose sound plays here
        self.screens = stream.Screens(self.node, self.settings, os.path.join(net.config_dir(), "stream"), self._screens_changed, self.toast, self._screen_busy)
        self.node.on_screen = self.screens.serve

    # ------------------------------------------------------------ run
    def run(self):
        # Pass the page itself, not a URL: the web view can't serve a stale cached copy.
        with open(resource("webui", "index.html"), encoding="utf-8") as f:
            page = self.page = f.read()
        self.window = webview.create_window(
            "WinLink", html=page, js_api=Api(self), width=940, height=660, min_size=(780, 540),
            background_color="#0E0E0E", text_select=False, hidden=self.hidden)
        self.window.events.before_show += self._black_frame
        self.window.events.loaded += self._on_loaded
        self.window.events.minimized += self._minimized
        # Quit as soon as the window is asked to close. Waiting for the web view to tear itself down
        # took 2-3 s on Windows; nothing needs it: settings are saved as they change, the Tailscale
        # helper exits when our end of its pipe closes, and other computers see the connection drop.
        self.window.events.closing += self._quit
        self.window.events.closed += lambda: os._exit(0)
        icon = icon_path()
        if IS_LINUX and icon:                        # the window's icon in the dock and Alt-Tab (GTK)
            webview.start(self._started, private_mode=False, icon=icon)
        else:
            webview.start(self._started, private_mode=False)

    def run_headless(self):
        """No window: for servers and SSH sessions. Controlled with `winlink <command>` (cli.py)."""
        import signal
        signal.signal(signal.SIGTERM, lambda *_: self._quit())
        signal.signal(signal.SIGINT, lambda *_: self._quit())
        self._started()
        net.log.info("running without a window; control it with 'winlink help'")
        while True:
            time.sleep(3600)

    def _started(self):
        net.log.info("WinLink started on %s (%s)", self.node.name, net.OS_NAME)
        self.node.start()
        if self.settings["anywhere"]:
            self.node.set_anywhere(True)
        loops = [self._event_loop, self._clipboard_loop, self.cleanup.loop, self._awake_loop, self._devices_loop]
        if not self.headless:
            loops.append(self._push_loop)
        for target in loops:
            threading.Thread(target=target, daemon=True, name=target.__name__.strip("_")).start()
        self.updates.start(self._can_update_now)
        self.screens.start()
        if not self.headless:
            autostart.refresh()                  # WinLink moved since the entry was made: follow it
            if self.settings["tray"]:
                self._start_tray()
            if self.hidden:                      # opened at login
                if self.tray is not None:
                    self.in_tray = True
                    if IS_MAC:
                        self._mac_dock(False)
                else:                            # nowhere to open it from: show the window after all
                    self._show_window()
        if IS_MAC and self.settings.data.get("notch"):
            self.set_notch(True)
        if not IS_MAC and not self.headless and self.settings["popups"]:
            self.set_popups(True)
        if IS_MAC and not self.headless:
            self._watch_mac_paste()
        try:
            sendto.HandoffServer(net.config_dir(), self._handoff)
        except OSError:
            net.log.exception("hand-off listener")
        self._sync_sendto()
        if self.pending:
            target, paths = self.pending
            self.pending = None
            threading.Thread(target=self._send_when_ready, args=(target, paths, 45), daemon=True).start()

    def _awake_loop(self):
        """Hidden in the tray, WinLink must not be slowed down (App Nap, efficiency mode); and the
        computer shouldn't fall asleep in the middle of sound or a transfer."""
        import keepawake
        try:
            awake = keepawake.KeepAwake()
        except Exception:  # noqa: BLE001
            net.log.exception("keep awake")
            return
        while True:
            sending = self.sender is not None and self.sender.running
            moving = [b for b in list(self.node.batches.values()) if b.state == "active"]
            why = ("sharing this computer's sound" if sending else
                   f"playing sound from {self.receiving}" if self.receiving else
                   "a screen is open" if self.screens.in_use else
                   f"transferring {moving[0].name}" if moving else "")
            awake.set_busy(bool(why), why)
            time.sleep(3)

    def _quit(self):
        net.log.info("WinLink quitting")
        try:
            self.kvm.stop_all()                  # Deskflow's engine is our child: don't leave it running
        except Exception:  # noqa: BLE001
            pass
        try:
            self.screens.quit()                  # so are Sunshine and Moonlight
        except Exception:  # noqa: BLE001
            pass
        logging.shutdown()                       # flush the log file
        os._exit(0)

    def _black_frame(self):
        """The page is black whatever theme the computer uses, so the title bar is too. (Called on the
        window system's own thread, before the window shows.)"""
        frame = self.window.native
        try:
            if IS_MAC:
                from AppKit import NSAppearance, NSColor
                frame.setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))
                frame.setTitlebarAppearsTransparent_(True)
                frame.contentView().superview().subviews().lastObject().setBackgroundColor_(NSColor.clearColor())
            elif IS_WIN:
                import ctypes
                from System.Windows.Forms import SystemInformation

                def dark():
                    # Dark buttons; Windows 11: colours. Not with a contrast theme: it has its own bar, often a
                    # light one, and our white title couldn't be read on that (-1: as Windows would draw it)
                    theirs = SystemInformation.HighContrast
                    for attr, value in ((20, 1), (35, -1 if theirs else 0x0E0E0E), (36, -1 if theirs else 0xFFFFFF)):
                        ctypes.windll.dwmapi.DwmSetWindowAttribute(
                            frame.Handle.ToInt32(), attr, ctypes.byref(ctypes.c_int(value)), 4)
                    return True
                dark()
                frame.is_dark_theme = dark       # pywebview asks again when the computer's theme changes
            else:
                from gi.repository import Gtk
                Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        except Exception as e:  # noqa: BLE001  (only its colour)
            net.log.debug("title bar: %s", e)

    def _on_loaded(self):
        try:
            self.window.dom.document.events.drop += DOMEventHandler(self._dropped, True, True)
        except Exception:  # noqa: BLE001
            pass
        self.dirty.set()

    def _dropped(self, event):
        files = (event.get("dataTransfer") or {}).get("files") or []
        paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        if paths:
            self.send(paths)

    def js(self, code):
        if self.window is None:
            return
        try:
            self.window.evaluate_js(code)
        except Exception:  # noqa: BLE001  (window closing)
            pass

    def toast(self, text, seconds=5, notch=True):
        """notch: say it there (or in the corner) too, when the window isn't in front (False: it's shown there in its own way)."""
        if self.headless:
            net.log.info("%s", text)                 # shows in `winlink log`
            return
        self.js(f"winlink.toast({json.dumps(text)}, {seconds})")
        if notch and not self._in_front():
            for place in (self.notch, self.corner):
                if place is not None:
                    place.tell(text, seconds)

    def _in_front(self):
        """The person is looking at the window."""
        if self.in_tray or self.window is None or self.window.native is None:
            return False
        if IS_MAC:
            from AppKit import NSApplication
            return bool(NSApplication.sharedApplication().isActive())
        if IS_WIN:
            import ctypes
            return ctypes.windll.user32.GetForegroundWindow() & 0xFFFFFFFF == self.window.native.Handle.ToInt64() & 0xFFFFFFFF
        return bool(self.window.native.is_active())

    # ------------------------------------------------------------ start at login, tray / menu bar
    def set_autostart(self, on):
        self.login_error = autostart.set_enabled(on)
        if self.login_error:
            self.toast(f"Couldn't change that: {self.login_error}")
        self.dirty.set()

    def set_tray(self, on):
        self.settings["tray"] = on
        if on and self.tray is None:
            self._start_tray()
        elif not on and self.tray is not None:
            self.tray.stop()
            self.tray = None
            if self.in_tray:                     # the icon was the only way back: show the window
                self._show_window()
        self.dirty.set()

    def _start_tray(self):
        import tray
        self.tray, self.tray_note = tray.create(self, icon_path())
        if self.tray is None:
            net.log.info("no tray icon: %s", self.tray_note)

    def _minimized(self):
        """Minimising hides WinLink completely: no taskbar button (Windows), no dock or taskbar entry
        (Linux), no Dock icon (Mac). The tray / menu bar icon brings it back. Without that icon there'd
        be no way back, so then it minimises as usual."""
        if self.tray is not None:
            self.hide_to_tray()

    def hide_to_tray(self):
        self.in_tray = True
        self.pad_test_stop()
        try:
            self.window.hide()
        except Exception:  # noqa: BLE001
            pass
        if IS_MAC:
            self._mac_dock(False)

    def _mac_dock(self, show):
        """Mac: the Dock icon comes and goes with the window (an "accessory" app has none)."""
        try:
            from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory,
                                NSApplicationActivationPolicyRegular)
            from PyObjCTools import AppHelper
        except ImportError:
            return

        def apply():
            nsapp = NSApplication.sharedApplication()
            nsapp.setActivationPolicy_(NSApplicationActivationPolicyRegular if show
                                       else NSApplicationActivationPolicyAccessory)
            if show:
                nsapp.activateIgnoringOtherApps_(True)       # come to the front, above other apps
        AppHelper.callAfter(apply)

    def menu(self):
        """The tray / menu bar menu: [(label, action or None, checked or None)]."""
        on = self.node.connected()
        items = [("Open WinLink", self._show_window, None),
                 (f"Connected: {', '.join(p.name for p in on)}" if on else "No devices connected", None, None)]
        if self.receiving:
            items.append((f"Playing sound from {self.receiving}", None, None))
        if self.screens.viewer:
            items.append((f"{self.screens.viewer['name']} is looking at this screen: stop", self.screens.stop_viewer, None))
        if self.sender is not None:
            items.append((f"Share this {self._kind()}'s sound", lambda: self.toggle_audio(not self.settings["audio"]),
                          bool(self.settings["audio"])))
        items.append(("Connect from anywhere", lambda: (self.node.set_anywhere(not self.settings["anywhere"]),
                                                        self.dirty.set()), bool(self.settings["anywhere"])))
        return items

    def quit(self):
        self._quit()

    # ------------------------------------------------------------ printers and game controllers
    def _devices_loop(self):
        """Keep the lists of this computer's printers and controllers, and tell the other devices."""
        printers_at = 0.0
        pdf_service = False
        while True:
            now = time.time()
            # Mac: "Print with WinLink" in print dialogs, once another computer shares a printer
            if IS_MAC and not self.headless and not pdf_service and any(p.shared["printers"] for p in self.node.connected()):
                pdf_service = True
                exe = sys.executable if getattr(sys, "frozen", False) else \
                    f'{sys.executable}" "{os.path.join(os.path.dirname(os.path.abspath(__file__)), "link.py")}'
                printing.install_pdf_service(exe)
            if now - printers_at > 30:
                printers_at = now
                self.printers_here = printing.list_printers()
            pads = self.pads.list() if self.pads is not None else []
            changed = pads != self.pads_here
            self.pads_here = pads
            self._tell_shared()
            if changed:
                self.dirty.set()
            time.sleep(2)

    # ---- which printers and controllers are shared: all, unless the person turned one off
    # (by name: controllers' ids change when they're plugged in again; a new one is shared)
    def share_one(self, key, name, on):
        off = [n for n in self.settings[key] if n != name]
        if not on:
            off.append(str(name)[:200])
        self.settings[key] = off[-50:]
        if self.node is not None:
            self._tell_shared()
        self.dirty.set()

    def _tell_shared(self):
        self.node.set_shared(self._shared_printers(), self._shared_pads(), self.screens.shared())

    def _shared_printers(self):
        if not self.settings["share_printers"]:
            return []
        return [p for p in self.printers_here if p["name"] not in self.settings["unshared_printers"]]

    def _shared_pads(self):
        if not self.settings["share_pads"]:
            return []
        return [p for p in self.pads_here if p["name"] not in self.settings["unshared_pads"]]

    def _print_in(self, peer, hdr, chan):
        printing.serve(peer, hdr, chan, [p["name"] for p in self._shared_printers()],
                       bool(self.settings["share_printers"]), self.toast)

    def _pad_in(self, peer, hdr, chan):
        def changed(pid, who):
            users = self.pad_users.setdefault(pid, [])
            if who:
                users.append(who)
            elif peer.name in users:
                users.remove(peer.name)
            self.dirty.set()
        gamepad.serve(peer, hdr, chan, self.pads, bool(self.settings["share_pads"]), changed,
                      shared=lambda name: self.settings["share_pads"] and name not in self.settings["unshared_pads"])

    def print_on(self, pid, printer, path, copies=1):
        """Print a file on another computer's printer (on a worker thread)."""
        peer = self.node.peers.get(pid)
        if peer is None or peer.control is None:
            self.toast("That computer isn't connected.")
            return
        self.print_status = f"Sending {os.path.basename(path)} to {printer}…"
        self.dirty.set()

        def work():
            try:
                msg = printing.send(self.node, peer, printer, path, copies)
                self.toast(f"{msg} ({peer.name}).")
            except Exception as e:  # noqa: BLE001
                self.toast(f"Couldn't print: {e}", 8)
            finally:
                self.print_status = ""
                if self.print_pending == path:
                    self.print_pending = None
                self.dirty.set()
        threading.Thread(target=work, daemon=True, name="print").start()

    def pad_use(self, pid, pad_id):
        peer = self.node.peers.get(pid)
        pad = next((p for p in (peer.shared["pads"] if peer else []) if p["id"] == pad_id), None)
        if peer is None or pad is None:
            return
        key = f"{pid}/{pad_id}"
        old = self.pad_uses.get(key)
        if old is not None and old.running:
            return
        self.pad_uses[key] = gamepad.Use(self.node, peer, pad_id, pad["name"], lambda _u: self.dirty.set())
        if self.tester is not None and self.tester.key == key:
            self.pad_test(key)                   # show what games here get from now on
        self.dirty.set()

    def pad_stop(self, key):
        use = self.pad_uses.pop(key, None)
        if self.tester is not None and self.tester.key == key and self.tester.source is use:
            self.pad_test_stop()
        if use is not None:
            use.stop()
        self.dirty.set()

    # ---- the tester: one controller shown live on the Controllers page
    def pad_test(self, key):
        """Show a controller: this computer's own ("here/<id>"), or another computer's ("<device>/<id>"), as
        it arrives here if it's in use, else only looked at (games here don't see it, no driver needed)."""
        owner, _, pad_id = key.rpartition("/")
        with self.tester_lock:
            self._end_test()
            if self.in_tray:                     # nobody would see it
                return
            if owner == "here":
                if self.pads is None or not any(p["id"] == pad_id for p in self.pads_here):
                    return
                source, ours = gamepad.Own(self.pads, pad_id), True
            else:
                use = self.pad_uses.get(key)
                peer = self.node.peers.get(owner)
                pad = next((p for p in (peer.shared["pads"] if peer else []) if p["id"] == pad_id), None)
                if use is not None and use.running:
                    source, ours = use, False
                elif pad is not None:
                    source, ours = gamepad.Use(self.node, peer, pad_id, pad["name"],
                                               lambda _u: self.dirty.set(), virtual=False), True
                else:
                    return
            self.tester = gamepad.Tester(key, source, self._show_pad, self.dirty.set, ours)
        self.dirty.set()

    def pad_test_stop(self):
        with self.tester_lock:
            self._end_test()
        self.dirty.set()

    def _end_test(self):
        if self.tester is not None:
            self.tester.stop()
            self.tester = None

    def _show_pad(self, key, state):
        self.js(f"winlink.pad({json.dumps(key)}, {json.dumps(state)})")

    def _devices_state(self):
        can_use, why_not = gamepad.can_receive()
        printers, pads = [], []
        for p in self.node.connected():
            for pr in p.shared["printers"]:
                printers.append({"peer": p.id, "peer_name": p.name, "name": pr["name"], "default": pr["default"]})
            for pad in p.shared["pads"]:
                key = f"{p.id}/{pad['id']}"
                use = self.pad_uses.get(key)
                pads.append({"peer": p.id, "peer_name": p.name, "id": pad["id"], "name": pad["name"], "key": key,
                             "using": bool(use and use.running), "status": use.status if use else "",
                             "error": use.error if use else "",
                             "driver": bool(use and not use.running and use.status.startswith("Needs"))})
        for key, use in list(self.pad_uses.items()):          # used, but its computer has gone
            if not use.running and not any(x["key"] == key for x in pads):
                self.pad_uses.pop(key, None)
        t = self.tester
        return {
            "test": None if t is None else {"key": t.key, "live": t.live, "error": t.error,
                                            "rumble": t.source.can_rumble, "battery": t.battery},
            "printers": printers, "pads": pads,
            "can_use_pads": can_use, "pads_why_not": why_not,
            "here": {"printers": [{**p, "shared": p["name"] not in self.settings["unshared_printers"]}
                                  for p in self.printers_here],
                     "pads": [{**p, "key": f"here/{p['id']}", "used_by": ", ".join(self.pad_users.get(p["id"], [])),
                               "shared": p["name"] not in self.settings["unshared_pads"]} for p in self.pads_here],
                     "can_read_pads": self.pads is not None},
            "share_printers": bool(self.settings["share_printers"]), "share_pads": bool(self.settings["share_pads"]),
            "print_pending": os.path.basename(self.print_pending) if self.print_pending else None,
            "print_status": self.print_status,
        }

    # ------------------------------------------------------------ screens
    def _screens_changed(self):
        self._tell_shared()
        self._mind_sound()
        self._news()
        self.dirty.set()

    def _screen_busy(self, _peer, _on):
        """A screen was opened or closed, here or there: what WinLink does with that computer itself keeps out of its way."""
        self.kvm.pause(self.screens.in_use)
        if self.sender is not None and self.sender.running and self._same_screen(self._audio_target()):
            self.sender.stop()                   # this computer's sound, with theirs in it, would go back to them
        threading.Timer(0.8, self._maybe_start_audio).start()
        self._mind_sound()
        self.dirty.set()

    def _same_screen(self, peer):
        viewed = self.screens.viewed
        return peer is not None and viewed is not None and viewed.peer is peer

    def _mind_sound(self):
        """That computer's sound comes with its screen: not a second time from WinLink."""
        if self.player is not None:
            viewed = self.screens.viewed
            self.player.quiet = bool(viewed and viewed.sound and viewed.peer.id == self.receiving_id)

    def _can_update_now(self):
        """Automatic updates: on, and nothing would be cut off by WinLink restarting."""
        if not self.settings["auto_update"]:
            return False
        sending = self.sender is not None and self.sender.running
        moving = any(b.state == "active" for b in list(self.node.batches.values()))
        return not (sending or self.receiving or moving or self.screens.in_use)

    def with_peer(self, pid, fn):
        peer = self.node.peers.get(pid)
        if peer is not None:
            fn(peer)
            self.dirty.set()

    def forget(self, peer):
        self.screens.forget(peer)
        self.node.forget(peer)
        with self.node.lock:
            self.node.peers.pop(peer.id, None)

    # ------------------------------------------------------------ events from the network
    def _event_loop(self):
        while True:
            ev = self.events.get()
            handler = getattr(self, "_on_" + ev[0], None)
            if handler:
                try:
                    handler(*ev[1:])
                except Exception:  # noqa: BLE001  (one bad event shouldn't stop the app)
                    net.log.exception("handling %s", ev[0])
            self.dirty.set()

    def _on_kvm_msg(self, peer, msg):
        self.kvm.on_message(peer, msg)

    def _on_peers(self):
        self._maybe_start_audio()
        self.kvm.refresh()
        self._sync_sendto()
        self._news()

    def _news(self):
        """Devices, requests or transfers changed: the notch or the corner may have something to show."""
        for place in (self.notch, self.corner):
            if place is not None:
                place.refresh()

    def _on_batch(self, batch):
        self._news()
        if batch.state == "active" or batch.key in self.told:
            return
        self.told.add(batch.key)
        what = batch.name if batch.files_total == 1 else f"{batch.name} ({batch.files_total} files)"
        if batch.state == "done":
            self.toast(f"{'Sent' if batch.direction == 'out' else 'Received'} {what}.", notch=False)
        elif batch.state == "failed":
            why = f": {batch.error}" if batch.error and len(batch.error) < 90 else "."
            self.toast(f"Couldn't transfer {what}{why}", 8, notch=False)
        elif batch.state == "cancelled" and "on " in (batch.error or ""):
            self.toast(f"{batch.peer.name} cancelled {what}.", notch=False)

    def _on_received(self, path, created, peer_name):
        self.cleanup.record(path, created, peer_name)

    def _on_files_removed(self, paths):
        self.cleanup.forget(paths)

    def _on_notice(self, text):
        self.toast(text)

    def _on_clip_in(self, peer, msg):
        if self.settings["clipboard"]:
            self.clip_jobs.put(("in", peer, msg))

    def _on_audio_in(self, peer, info):
        self.recv_info = info
        self.receiving = peer.name if info else None
        self.receiving_id = peer.id if info else None
        self._mind_sound()
        if not info:
            self._maybe_start_audio()

    def _on_audio_out(self, text, st):
        """The sender's state: playing | retry (network trouble: try again) | off (the other side said
        no or stop, or no permission: wait for the person) | idle (stopped here)."""
        self.send_fix = None
        if st == "playing":
            self.send_text, self.send_tone = text, "good"
        elif st == "retry" and self.settings["audio"]:
            self.send_text, self.send_tone = text or "Reconnecting…", "muted"
            if not text.startswith("Connecting"):
                threading.Timer(3, self._maybe_start_audio).start()
        elif st == "off":
            self.settings["audio"] = False             # don't fight: the person decides what's next
            self.send_text, self.send_tone = text, "bad"
            if "allowed WinLink" in text:
                self.send_fix = "privacy"
                self.send_text = ("macOS hasn't allowed WinLink to capture sound. Turn WinLink on under "
                                  "Screen & System Audio Recording, then turn sharing on again.")
            net.log.info("sound sharing stopped: %s", text)
            self.toast(self.send_text, 8)
        else:
            self.send_text, self.send_tone = SEND_IDLE, "muted"

    def _on_anywhere(self):
        self.sign_in_busy = False

    # ------------------------------------------------------------ pushing state to the page
    def _push_loop(self):
        last = None
        while True:
            self.dirty.wait(1.0)          # at least once a second, for timers and expiry text
            self.dirty.clear()
            try:
                state = json.dumps(self.state())
            except Exception:  # noqa: BLE001
                net.log.exception("building window state")
                time.sleep(1)
                continue
            if state != last:
                last = state
                self.js(f"winlink.render({state})")
                if self.tray is not None:
                    self.tray.refresh()              # the tray menu shows who's connected
            new = self.log_feed.since(self.log_sent)
            if new:
                self.log_sent = new[-1]["n"]
                self.js(f"winlink.logs({json.dumps(new)})")
            if self.player is not None and self.player.stream:
                self.js(f"winlink.level({min(1.0, self.player.peak * 1.4):.3f})")
                time.sleep(0.1)
                self.dirty.set()
            else:
                time.sleep(0.05)

    def state(self):
        node = self.node
        peers = node.snapshot()
        connected = node.connected()
        devices = []
        for p in peers:
            trusted = node.is_trusted(p.id)
            d = {"id": p.id, "name": p.name, "os": p.os, "trusted": trusted, "code": "", "route": None,
                 "status": ""}
            if p.incoming:
                d.update(state="ask", code=p.incoming["code"], repair=p.incoming.get("repair", False))
            elif p.waiting_code:
                d.update(state="wait", code=p.waiting_code)
            elif p.control is not None:
                d.update(state="on", route=p.control.route, status="Connected")
            elif p.connecting:
                d.update(state="busy", status="Connecting…")
            elif not p.nearby:
                d.update(state="away", status="Offline")
            elif trusted and not p.paused and not p.remote_paused:
                d.update(state="busy", status="Reconnecting…")
            else:
                d.update(state="free", status="Disconnected" if trusted else "Available")
            devices.append(d)

        targets = [{"id": p.id, "name": p.name} for p in connected]
        if len(targets) > 1:
            targets.append({"id": "all", "name": "All devices"})
        if self.file_target not in {t["id"] for t in targets}:
            self.file_target = targets[0]["id"] if targets else None

        sound = {"can_send": self.sender is not None, "can_receive": self.player is not None,
                 "send_hint": "" if self.sender is not None or IS_MAC or IS_WIN else
                 "To share it, install parec (pulseaudio-utils on Debian, Ubuntu and Fedora; libpulse on Arch) "
                 "and restart WinLink.",
                 "qualities": QUALITY_LABELS, "latencies": LATENCY_LABELS,
                 "quality": self.settings["audio_quality"], "latency": self.settings["audio_latency"]}
        if self.sender is not None:
            target = self._audio_target()
            sound["send"] = {"enabled": bool(self.settings["audio"]), "text": self.send_text,
                             "tone": self.send_tone, "targets": [{"id": p.id, "name": p.name} for p in connected],
                             "target": target.id if target else None, "fix": self.send_fix}
        if self.player is not None:
            info = self.recv_info
            if info and self.receiving:
                quality = f"{info['bits']}{' mono' if info.get('channels') == 1 else ''}"
                text = (f"Playing from {self.receiving} · {info['rate'] / 1000:g} kHz {quality} · "
                        f"{self.player.delay_ms} ms behind{' · via Tailscale' if info.get('remote') else ''}")
                if self.player.quiet:
                    text = f"{self.receiving}'s sound comes with its screen at the moment."
            else:
                text = RECV_IDLE
            sound["recv"] = {"playing": bool(info), "text": text, "volume": self.player.volume,
                             "from": self.receiving if info else None}

        extra = {"on": " · Tailscale app on"}.get(node.tailscale, "")
        return {
            "me": {"name": node.name, "kind": "mac" if IS_MAC else "pc", "os": net.OS_NAME, "extra": extra},
            "devices": devices,
            "anywhere": self._anywhere_state(),
            "clipboard": {"enabled": bool(self.settings["clipboard"]), "problem": self.clip_problem, "history": [
                {k: v for k, v in e.items() if k in ("id", "dir", "kind", "preview", "peer", "at", "save")}
                for e in reversed(self.clip_history)]},
            "files": {"targets": targets, "target": self.file_target, "batches": self._batches_state(),
                      "received": self._received_state(), "downloads": node.downloads},
            "cleanup": self._cleanup_state(),
            "sound": sound,
            "notch": {"available": IS_MAC, "enabled": bool(self.settings.data.get("notch"))},
            "popups": {"available": corner.available(), "enabled": bool(self.settings["popups"])},
            "sendto": {"available": IS_WIN or IS_LINUX, "enabled": bool(self.settings["sendto_menu"]),
                       "status": self.sendto_menu.status},
            "debug_log": bool(self.settings["debug_log"]),
            "kvm": self.kvm.state(node.connected()),
            "update": self.updates.view(self.settings["auto_update"]),
            "shared": self._devices_state(),
            "screens": self.screens.state(),
            "about": {"version": net.VERSION, "id": node.id, "port": net.PORT,
                      "paired": sorted(self.settings["trusted"].values(), key=str.lower)},
            "startup": {"login": autostart.enabled(), "login_error": self.login_error,
                        "tray": bool(self.settings["tray"]), "tray_ok": self.tray is not None,
                        "tray_kind": "menubar" if IS_MAC else "tray",
                        "tray_note": f"No tray icon: {self.tray_note}." if self.settings["tray"] and self.tray_note else ""},
        }

    def _batches_state(self):
        out = []
        for b in sorted(self.node.batches.values(), key=lambda b: (b.state != "active", -b.started))[:SHOW_BATCHES]:
            done, size = b.done, max(b.size, 1)
            frac = min(1.0, done / size)
            if b.state == "active":
                status = f"{int(frac * 100)}%"
                if b.error:
                    status += f" · {b.error}"
            elif b.state == "done":
                status = f"{'Sent' if b.direction == 'out' else 'Saved'} · {human(b.size)}"
            elif b.state == "cancelled":
                status = "Cancelled" + (f" on {b.peer.name}" if "on " in (b.error or "") else "")
                if b.direction == "in":
                    status += " · removed"
            else:
                status = f"Failed · {b.error}" if b.error else "Failed"
            out.append({"key": b.key, "dir": b.direction, "name": b.name, "peer": b.peer.name,
                        "state": b.state, "frac": frac, "status": status, "path": self._batch_path(b),
                        "files": f"{b.files_done} of {b.files_total} files" if b.files_total > 1 else "",
                        "size": human(b.size)})
        return out

    def batch_path_ok(self, path):
        return any(path in b.paths or (len(b.paths) > 1 and os.path.commonpath(b.paths) == path)
                   for b in self.node.batches.values() if b.direction == "in" and b.paths)

    def _received_state(self):
        out = []
        for e in reversed(self.cleanup.entries()[-100:]):
            out.append({"path": e["path"], "name": os.path.basename(e["path"]), "size": human(e["size"]),
                        "at": e["at"], "from": e.get("from", ""),
                        "folder": os.path.relpath(os.path.dirname(e["path"]), self.node.downloads)
                        if e["path"].startswith(self.node.downloads) else ""})
        return out

    def delete_received(self, path):
        if not self.cleanup.knows(path):
            return
        if not os.path.exists(path):
            self.cleanup.forget([path])
        elif move_to_trash(path):
            self.cleanup.forget([path])
            self.cleanup.remove_empty_dirs()
            self.toast(f"Moved {os.path.basename(path)} to the {'Recycle Bin' if IS_WIN else 'Trash'}.")
        else:
            self.toast(f"Couldn't delete {os.path.basename(path)}. Is it open somewhere?")
        self.dirty.set()

    def _cleanup_state(self):
        c = self.cleanup
        bin_name = "Recycle Bin" if IS_WIN else "Trash"
        if not c.enabled:
            text = f"Move files WinLink received to the {bin_name} after a number of days you choose."
        else:
            count, size, soonest = c.summary()
            if not count:
                text = "On · nothing to clean up yet. Files you edit or move are always kept."
            else:
                when = ("any moment" if soonest <= 60 else f"{int(soonest // 60)} min" if soonest < 3600
                        else f"{int(soonest // 3600)} h" if soonest < 86400 else f"{int(soonest // 86400)} days")
                what = "file" if count == 1 else "files"
                text = f"On · {count} received {what} ({human(size)}) · next goes to the {bin_name} in {when}"
        return {"enabled": c.enabled, "days": c.days, "text": text}

    def _anywhere_state(self):
        st = self.node.anywhere
        state = st.get("state", "Off")
        out = {"enabled": bool(self.settings["anywhere"]), "sign_in": False, "sign_out": False,
               "busy": self.sign_in_busy, "tone": "", "text": ""}
        if not self.settings["anywhere"] or state == "Off":
            out.update(text="Reach your computers on any network, using Tailscale.")
        elif state == "NeedsLogin":
            out.update(text="Sign in to Tailscale to finish. Use the same account everywhere.",
                       tone="strong", sign_in=True)
        elif state == "NeedsMachineAuth":
            out.update(text="Waiting for approval in your Tailscale admin console.", tone="strong")
        elif state == "Running":
            until, days = expiry_text(st.get("key_expiry"))
            out.update(text=f"On · {until}", tone="good", sign_out=True)
            if days is not None and days < 14:
                out.update(text=f"On · sign-in expires in {max(days, 0)} days. Turn off key expiry "
                                f"in Tailscale's admin page to stay signed in.", tone="warn")
        elif state == "Error":
            out.update(text=f"Couldn't start Tailscale: {st.get('error', 'unknown error')}", tone="bad")
        else:
            out.update(text="Connecting to Tailscale…")
        return out

    # ------------------------------------------------------------ Tailscale sign-in
    def sign_in(self):
        self.sign_in_busy = True
        self.dirty.set()
        url = self.node.sign_in_url()
        self.sign_in_busy = False
        self.dirty.set()
        if url:
            webbrowser.open(url)
            self.toast("Finish signing in to Tailscale in your browser.", 10)
        else:
            self.toast("Couldn't get a sign-in link from Tailscale. Try again in a moment.")

    # ------------------------------------------------------------ clipboard
    def _clipboard_loop(self):
        """All clipboard work happens on this one thread."""
        if os.environ.get("LINK_NO_CLIPBOARD"):        # leave this computer's clipboard alone
            self._clipboard_history_only()
            return
        try:
            if IS_MAC:
                from clip_mac import Clipboard
            elif IS_WIN:
                from clip_win import Clipboard
            else:
                from clip_linux import Clipboard
            clip = Clipboard(None)
        except Exception as e:  # noqa: BLE001
            if self.headless and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                net.log.info("no desktop: received clipboard items are kept for 'winlink clip' only")
            else:
                net.log.exception("clipboard unavailable")
                if not IS_MAC and not IS_WIN:
                    self.clip_problem = (f"Clipboard sharing is off: {e}. Install xclip (X11) or wl-clipboard "
                                         "(Wayland), then restart WinLink.")
                    self.toast(self.clip_problem, 12)
                    self.dirty.set()
            self._clipboard_history_only()
            return
        self.clip = clip
        pump = getattr(clip, "pump", None)            # Windows: answers "paste these files now" (on_render)
        if pump is not None:
            clip.on_render = self._paste_here
        last_seq, last_hash = clip.seq(), None
        while True:
            try:
                job = self.clip_jobs.get(timeout=0.05 if pump else 0.35)
            except queue.Empty:
                job = None
            try:
                if pump is not None:
                    pump()
                if job and job[0] == "in":                 # from another computer
                    _, peer, msg = job
                    item = clip_item(msg)
                    h = item_hash(item)
                    if h == last_hash:                    # already have it (it came round another way)
                        continue
                    last_hash = h
                    if item["kind"] == "files":
                        self._remote_files(peer, item)
                    last_seq = clip.write(item)
                    self._remember_clip("in", item, peer.name)
                    if item["kind"] == "files":
                        self._files_arrived(peer, item)
                    # pass it on, so every connected computer has the same clipboard, not just this one
                    # (not files: only the computer they're on can send them)
                    elif self.settings["clipboard"] and any(p.id != peer.id for p in self.node.connected()):
                        self.node.send_clip(item, exclude=peer.id)
                    continue
                if job and job[0] == "put":               # copied again from history (or the log)
                    _, item, share = job
                    if item["kind"] == "files" and item.get("paths"):     # (offers expire: a fresh one)
                        item = self.node.offer_files(item["paths"])
                    last_hash = item_hash(item)
                    last_seq = clip.write(item)
                    if share and self.settings["clipboard"] and self.node.connected() and \
                            (item["kind"] != "files" or item.get("paths")):
                        self.node.send_clip(item)
                    continue
                if self.clip_reset.is_set():            # just switched on: don't send old stuff
                    self.clip_reset.clear()
                    last_seq = clip.seq()
                seq = clip.seq()
                if seq == last_seq:
                    continue
                last_seq = seq
                if not self.settings["clipboard"] or not self.node.connected():
                    continue
                item = clip.read()
                if not item:
                    continue
                if item["kind"] == "files":               # only their names go now; the files, when pasted
                    h = item_hash(item)
                    if h != last_hash:
                        last_hash = h
                        paths = item["paths"]
                        phones = [p for p in self.node.connected() if p.os in ("android", "ios")]
                        computers = [p for p in self.node.connected() if p not in phones]
                        item = self.node.offer_files(paths)
                        if computers:
                            self.node.send_clip(item, only=computers)
                        # Phones can't paste files (and can't say when they paste): a copied photo goes
                        # to them as a picture right away, the way a copied image does.
                        pic = net.phone_picture(paths) if phones else None
                        if pic:
                            self.node.send_clip(pic, only=phones)
                        self._remember_clip("out", item, ", ".join(p.name for p in self.node.connected()))
                    continue
                size = len(item.get("text", "")) if item["kind"] == "text" else \
                    len(item.get("png") or b"") + len(item.get("bmp") or b"")
                if size > (MAX_TEXT if item["kind"] == "text" else MAX_IMAGE):
                    self.toast("That's too big for the clipboard. Send it as a file instead.")
                    continue
                h = item_hash(item)
                if h != last_hash:
                    last_hash = h
                    self.node.send_clip(item)
                    self._remember_clip("out", item, ", ".join(p.name for p in self.node.connected()))
            except Exception:  # noqa: BLE001  (a busy clipboard is retried next time)
                net.log.debug("clipboard: %s", sys.exc_info()[1])

    def _clipboard_history_only(self):
        """No clipboard here (a server): keep what arrives, so `winlink clip` can print it."""
        while True:
            job = self.clip_jobs.get()
            try:
                if job[0] == "in":
                    _, peer, msg = job
                    item = clip_item(msg)
                    if item["kind"] == "files":
                        self._remote_files(peer, item)
                    self._remember_clip("in", item, peer.name)
                elif job[0] == "put" and job[2] and self.node.connected():
                    self.node.send_clip(job[1])
            except Exception:  # noqa: BLE001
                net.log.debug("clipboard: %s", sys.exc_info()[1])

    def _remember_clip(self, direction, item, peer):
        if item["kind"] == "text":
            preview = " ".join(item["text"].split())[:200]
        elif item["kind"] == "files":
            preview = files_preview(item)
        else:
            dims = image_size(item)
            preview = f"Image · {dims[0]} × {dims[1]}" if dims else "Image"
        self.clip_next += 1
        self.clip_history.append({"id": self.clip_next, "dir": direction, "kind": item["kind"], "preview": preview,
                                  "peer": peer, "at": time.time(), "item": item,
                                  "save": direction == "in" and item["kind"] == "files"})
        # keep images from eating memory: drop the oldest image data beyond the cap
        total = 0
        for e in reversed(self.clip_history):
            if e["kind"] == "image":
                total += len(e["item"].get("png") or b"") + len(e["item"].get("bmp") or b"")
                if total > CLIP_HISTORY_BYTES:
                    e["item"] = None
        self.dirty.set()

    def clip_copy(self, cid):
        entry = next((e for e in self.clip_history if e["id"] == cid), None)
        if entry is None or entry["item"] is None:
            self.toast("That item isn't available any more.")
            return
        self.clip_jobs.put(("put", entry["item"], True))
        self.toast("Copied. It's on the clipboard here" + (" and on your other computers." if
                   self.settings["clipboard"] and self.node.connected() else "."))

    # ---- copied files: they travel when pasted
    def _remote_files(self, peer, item):
        item["from"] = peer.id
        self.clip_remote[item["id"]] = item
        while len(self.clip_remote) > CLIP_HISTORY:
            self.clip_remote.pop(next(iter(self.clip_remote)))

    def _files_arrived(self, peer, item):
        """Another computer copied files: they're on this clipboard now, to be fetched when pasted."""
        what = "them" if len(item["names"]) > 1 else "it"
        if IS_MAC:
            if kvm.mac_accessibility_ok() is False:
                self.toast(f"{peer.name} copied {files_preview(item)}. To paste {what} with ⌘V in Finder, allow "
                           "WinLink under Privacy & Security › Accessibility. Or use Save on the Clipboard page.", 10)
        elif not IS_WIN:
            self.toast(f"{peer.name} copied {files_preview(item)}. Save {what} here from WinLink's Clipboard page.", 8)

    def _fetch(self, oid, folder):
        """Fetch an offer's files into folder (blocks). Returns their paths, or None (and says why)."""
        item = self.clip_remote.get(oid)
        peer = self.node.peers.get(item["from"]) if item else None
        if peer is None or peer.control is None:
            self.toast(f"Can't paste: {peer.name if peer else 'the other computer'} isn't connected.")
            return None
        if oid in self.pasting:
            return None
        self.pasting.add(oid)
        n = item.get("count", 0)
        self.toast(f"Pasting {files_preview(item)} from {peer.name}…", 4)
        gone = [None]

        def alive():                                      # a short drop-out is fine: transfers resume
            if peer.control is not None:
                gone[0] = None
            elif gone[0] is None:
                gone[0] = time.time()
            return gone[0] is None or time.time() - gone[0] < 30
        try:
            os.makedirs(folder, exist_ok=True)
            paths = self.node.fetch_files(peer, oid, folder).wait(alive=alive)
            net.log.info("pasted %d file(s) from %s into %s", n, peer.name, folder)
            return paths
        except (OSError, ConnectionError) as e:
            self.toast(f"Couldn't paste the files from {peer.name}: {e}.", 8)
            return None
        finally:
            self.node.clip_wanted.pop(oid, None)
            self.pasting.discard(oid)

    def _paste_here(self, oid):
        """Windows: an app is pasting another computer's files. Fetch them into a holding folder
        (the app copies them on from there); the paste waits meanwhile."""
        folder = os.path.join(net.config_dir(), "pasted", oid)
        done = os.path.join(folder, ".complete")
        if os.path.exists(done):                         # pasted before: they're here already
            return [os.path.join(folder, n) for n in os.listdir(folder) if n != ".complete"]
        self._prune_pasted()
        paths = self._fetch(oid, folder)
        if paths:
            open(done, "w").close()
        return paths

    def _prune_pasted(self):
        root = os.path.join(net.config_dir(), "pasted")
        try:
            for name in os.listdir(root):
                path = os.path.join(root, name)
                if time.time() - os.path.getmtime(path) > 6 * 3600:
                    shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass

    def _watch_mac_paste(self):
        from PyObjCTools import AppHelper
        import clip_mac

        def on_paste(oid):                               # ⌘V in Finder: the files come into its folder
            def work():
                try:
                    folder = clip_mac.finder_folder()
                except (OSError, subprocess.SubprocessError) as e:
                    net.log.info("paste: no Finder folder: %s", e)
                    self.toast("Couldn't tell which Finder folder to paste into. Use Save on the Clipboard page.", 8)
                    return
                self._fetch(oid, folder)
            threading.Thread(target=work, daemon=True, name="paste").start()

        def apply():
            self.paste_monitor = clip_mac.watch_paste(on_paste)
        AppHelper.callAfter(apply)

    def clip_save(self, cid):
        """Save another computer's copied files in Downloads (where pasting isn't possible)."""
        entry = next((e for e in self.clip_history if e["id"] == cid), None)
        item = entry and entry["item"]
        peer = self.node.peers.get(item.get("from")) if item else None
        if peer is None or peer.control is None:
            self.toast("The computer they're on isn't connected.")
            return
        self.node.fetch_files(peer, item["id"], None, save=True)
        self.toast(f"Saving {files_preview(item)} in Downloads…", 4)

    def clip_put_text(self, text):
        self.clip_jobs.put(("put", {"kind": "text", "text": text}, False))

    def clip_delete(self, cid):
        for e in list(self.clip_history):
            if e["id"] == cid:
                self.clip_history.remove(e)
        self.dirty.set()

    # ------------------------------------------------------------ files
    def send(self, paths, target=None):
        peers = self.node.connected()
        if not peers:
            self.toast("Connect to another computer first.")
            return False
        target = target or self.file_target
        if target != "all":
            peers = [p for p in peers if p.id == target] if target else peers[:1]
            if not peers:
                self.toast("That device isn't connected any more.")
                return False
        count = 0
        for peer in peers:
            count = self.node.send_paths(peer, paths)
        if count == 0:
            self.toast("Nothing to send there.")
        return count > 0

    # ------------------------------------------------------------ sound
    def _apply_latency(self):
        import audio
        if self.player is not None:
            self.player.set_latency(audio.LATENCY.get(self.settings["audio_latency"]))

    def set_latency(self, value):
        if value not in dict(LATENCY_LABELS):
            return
        self.settings["audio_latency"] = value
        self._apply_latency()
        net.log.info("sound latency set to %s", value)
        self.dirty.set()

    def set_quality(self, value):
        if value not in dict(QUALITY_LABELS):
            return
        self.settings["audio_quality"] = value
        net.log.info("sound quality set to %s", value)
        if self.sender is not None and self.sender.running:
            self.sender.stop()
            threading.Timer(0.8, self._maybe_start_audio).start()    # restart with the new quality
        self.dirty.set()

    def _audio_in(self, peer, hdr, sock):        # network thread
        refuse = None
        if self.sender is not None and self.sender.running:
            # Never send and receive at once: that's how sound loops (A -> B -> A) start.
            refuse = f"{self.node.name} is sharing its own sound"
            self.toast(f"{peer.name} tried to play sound here, but this {self._kind()} is sharing its own.")
        self.player.receive(hdr, sock, peer.name, lambda info: self.events.put(("audio_in", peer, info)),
                            refuse=refuse, peer_id=peer.id)

    def _kind(self):
        return "Mac" if IS_MAC else "PC"

    def stop_playing(self):
        """Stop the sound playing here; its sender stops sharing (it's told why)."""
        if self.player is not None and self.receiving:
            self.player.stop_current(f"stopped on {self.node.name}")

    def open_privacy(self):
        if IS_MAC:
            stream.here.mac_ask(self.settings)       # (so that WinLink is in that list)
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])

    def _audio_target(self):
        peers = self.node.connected()
        saved = self.settings.data.get("audio_target")
        if saved:
            return next((p for p in peers if p.id == saved), None)
        return peers[0] if peers else None

    def pick_audio_target(self, pid):
        if pid == self.settings.data.get("audio_target"):
            return
        self.settings["audio_target"] = pid
        if self.sender is not None and self.sender.running:
            self.sender.stop()
            threading.Timer(0.8, self._maybe_start_audio).start()   # let the old stream close
        self.dirty.set()

    def toggle_audio(self, on):
        if self.sender is None:
            return
        self.settings["audio"] = on
        if on and self.receiving:
            # Sharing wins: stop what's playing here (its sender is told), then start.
            self.player.stop_current(f"{self.node.name} started sharing its own sound")
            threading.Timer(0.8, self._maybe_start_audio).start()
            self.dirty.set()
            return
        if on:
            self._maybe_start_audio()
        else:
            self.sender.stop()
            self.send_text, self.send_tone = SEND_IDLE, "muted"
        self.dirty.set()

    def _maybe_start_audio(self):
        if self.sender is None or not self.settings["audio"] or self.sender.running:
            return
        if self.receiving:
            self.send_text, self.send_tone = f"Paused while {self.receiving}'s sound plays here.", "muted"
            return
        target = self._audio_target()
        if target is None:
            saved = self.settings["trusted"].get(self.settings.data.get("audio_target", ""), "")
            self.send_text = f"Waiting for {saved or 'another computer'} to connect…"
            self.send_tone = "muted"
            return
        if self._same_screen(target):
            self.send_text, self.send_tone = f"Paused while {target.name}'s screen is open here.", "muted"
            return
        self.sender.start(target)

    # ------------------------------------------------------------ "Send to" menu (Windows) and hand-off
    def _sync_sendto(self):
        if not IS_WIN and not IS_LINUX:
            return
        # paired devices, under the name they use now (a renamed PC gets a renamed entry)
        devices = [(pid, getattr(self.node.peers.get(pid), "name", None) or name)
                   for pid, name in self.settings["trusted"].items()]
        enabled = bool(self.settings["sendto_menu"])

        def run():
            if self.sendto_menu.sync(devices, enabled):
                self.dirty.set()
        threading.Thread(target=run, daemon=True, name="sendto").start()

    def set_sendto(self, on):
        self.settings["sendto_menu"] = bool(on)
        self._sync_sendto()
        self.dirty.set()

    def _handoff(self, req):
        """Another copy of WinLink was started: by a Send to shortcut, `winlink <command>` (cli.py),
        or just opened again."""
        if isinstance(req.get("cmd"), str):
            import commands
            return commands.run(self, req["cmd"], req.get("args") or [])
        if isinstance(req.get("print"), str):           # "Print with WinLink" in a Mac print dialog
            if not os.path.exists(req["print"]):
                return False, "The document couldn't be found."
            self.print_pending = printing.keep_copy(req["print"])     # macOS deletes its copy when we return
            self._show_window()
            self.js("winlink.go && winlink.go('devices')")
            self.dirty.set()
            return True, ""
        if req.get("send") is not None:
            paths = req.get("paths")
            if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
                return False, "Nothing to send."
            return self._send_when_ready(str(req["send"]), paths)
        self._show_window()
        return True, ""

    def _send_when_ready(self, target, paths, wait=25):
        """Send once the device is connected, connecting to it if needed. (ok, message)"""
        paths = [p for p in paths[:10000] if os.path.exists(p)]
        if not paths:
            return False, "Those files couldn't be found."
        trusted = self.settings["trusted"]
        if target != "all" and target not in trusted:
            return False, "That device isn't paired with WinLink any more."
        name = "your devices" if target == "all" else trusted[target]
        start, asked = time.time(), set()
        while True:
            connected = {p.id for p in self.node.connected()}
            waited = time.time() - start
            if target == "all":
                ready = connected and (set(trusted) <= connected or waited > 6)
            else:
                ready = target in connected
            if ready:
                break
            if waited > wait:
                return False, f"Couldn't reach {name}. Check that WinLink is open on it."
            for pid in (trusted if target == "all" else [target]):
                peer = self.node.peers.get(pid)
                if peer is not None and pid not in connected and pid not in asked and not peer.connecting:
                    asked.add(pid)
                    self.node.connect(peer, manual=True)
            time.sleep(0.4)
        if not self.send(paths, target):
            return False, f"Couldn't send to {name}."
        count = f"{len(paths)} item{'s' if len(paths) != 1 else ''}"
        self.toast(f"Sending {count} to {name}.", notch=False)
        return True, ""

    # ------------------------------------------------------------ pop-ups at the bottom right (Windows, Linux)
    def set_popups(self, on):
        self.settings["popups"] = on
        if on and self.corner is None and corner.available() and not self.headless:
            self.corner = corner.Corner(
                self.page, lambda: {**self._notch_live(), "on": [p.id for p in self.node.connected()]}, self._notch_act, self._notch_click,
                lambda: self._in_front() or corner.full_screen())
            self.corner.refresh()
        elif not on and self.corner is not None:
            self.corner.close()
            self.corner = None
        self.dirty.set()

    # ------------------------------------------------------------ notch (Mac)
    def set_notch(self, on):
        if not IS_MAC:
            return
        self.settings["notch"] = on
        from PyObjCTools import AppHelper

        def apply():
            if on and self.notch is None:
                import notch_mac
                self.notch = notch_mac.Notch(self._notch_targets, self._notch_drop, self._notch_click, self._notch_live, self._notch_act)
            elif not on and self.notch is not None:
                self.notch.close()
                self.notch = None
        AppHelper.callAfter(apply)
        self.dirty.set()

    def _notch_targets(self):
        peers = self.node.connected()
        # one card per device (a drop goes only to the device it lands on), plus "All devices"
        targets = [(p.id, p.name, p.os) for p in peers]
        if len(peers) > 1:
            targets.append(("all", "All devices", "all"))
        return targets

    def _notch_drop(self, paths, target):
        return self.send(paths, target)

    def _notch_click(self, page):
        self._show_window()
        if page:
            self.js(f"winlink.go({json.dumps(page)})")

    def _notch_live(self):
        """What the notch and the corner show by themselves: devices that want to pair, and files on the move (or just there)."""
        now, moves = time.time(), []
        for b in list(self.node.batches.values()):
            if b.state != "active" and now - b.updated > 6:
                continue
            done, size = b.done, max(b.size, 1)
            if b.state == "active":
                detail = b.error or " · ".join(([f"{b.files_done} of {b.files_total} files"] if b.files_total > 1 else []) + [f"{human(done)} of {human(b.size)}"])
            elif b.state == "done":
                detail = f"{human(b.size)} · " + (f"{b.files_total} files" if b.files_total > 1 else "in Downloads" if b.direction == "in" else "it's there")
            else:
                detail = b.error or "It stopped."
            moves.append({"key": b.key, "out": b.direction == "out", "name": b.name, "peer": b.peer.name, "frac": min(1.0, done / size), "state": b.state,
                          "detail": detail[:1].upper() + detail[1:], "here": b.direction == "in" and bool(b.paths)})
        asks = [{"id": p.id, "name": p.name, "os": p.os, "code": p.incoming["code"], "repair": p.incoming["repair"]}
                for p in list(self.node.peers.values()) if p.incoming]
        return {"asks": asks, "moves": moves}

    def _notch_act(self, what, which):
        if what in ("allow", "decline"):
            self.with_peer(which, lambda p: self.node.answer(p, what == "allow"))
        elif what == "cancel":
            self.node.cancel(which)
        elif what == "show":
            path = self._batch_path(self.node.batches.get(which))
            if path and os.path.exists(path):
                reveal(path)
        self.dirty.set()

    @staticmethod
    def _batch_path(b):
        """What a finished transfer brought here: its file, or the folder its files are in."""
        if b is None or b.direction != "in" or b.state != "done" or not b.paths:
            return None
        try:
            return b.paths[0] if len(b.paths) == 1 else os.path.commonpath(b.paths)
        except ValueError:
            return b.paths[0]

    def _show_window(self):
        if self.window is None:
            return
        self.in_tray = False
        if IS_MAC:
            self._mac_dock(True)
        try:
            self.window.show()
            self.window.restore()
        except Exception:  # noqa: BLE001
            pass
