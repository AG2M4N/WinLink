"""The pop-ups at the bottom right of the screen, for real (Windows, or Linux under X11): WinLink in its tray, another
program in front, and a second WinLink that asks to pair and sends files. What's on the screen is photographed, and the
buttons are pressed with the real mouse. The other program must never lose the focus.

  python corner_window.py <folder for pictures> [--scale 150]     (what the screen's scaling should be; see win_scale.py)

Takes over the mouse and opens windows: for a CI machine or a spare PC with a desktop, not one you're working on."""
import ctypes, json, os, re, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "..", "src")
sys.path.insert(0, SRC)
IS_WIN = sys.platform == "win32"

if sys.argv[1:2] == ["other"]:                  # the program somebody is working in; it says when it gets or loses the focus
    import tkinter
    top = tkinter.Tk()
    top.title("Another program")
    top.geometry("700x420+60+60")
    box = tkinter.Entry(top)
    box.pack(pady=40)
    for name in ("<FocusIn>", "<FocusOut>"):
        box.bind(name, lambda _e, name=name: print(name, flush=True))
    box.bind("<Key>", lambda e: print("key", e.char, flush=True))

    def orders():
        for line in sys.stdin:
            top.after(0, lambda on="full" in line: top.attributes("-fullscreen", on))
    threading.Thread(target=orders, daemon=True).start()
    top.after(200, lambda: (top.lift(), top.focus_force(), box.focus_force()))
    top.mainloop()
    sys.exit()

if "--round" not in sys.argv:                   # each round in a process of its own; once more if this machine got in the way (see strangers)
    for _ in range(3):
        code = subprocess.call([sys.executable, os.path.abspath(__file__), *(sys.argv[1:] or [tempfile.mkdtemp()]), "--round"])
        if code != 75: break
    sys.exit(code)

OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
os.makedirs(OUT, exist_ok=True)
home, other = tempfile.mkdtemp(), tempfile.mkdtemp()
for d in (home, other):
    os.makedirs(os.path.join(d, "in"))
os.environ.update(LINK_HOME=home, LINK_PORT="51995", LINK_PROBE_PORT="51996", LINK_NO_BEACON="1", LINK_NAME="ZZ Test PC", LINK_DOWNLOADS=os.path.join(home, "in"))
with open(os.path.join(home, "settings.json"), "w") as f:
    json.dump({"tray": False, "clipboard": False, "auto_update": False, "sendto_menu": False}, f)
import autostart, updater
autostart.refresh = lambda: None
updater.Updater.start = lambda self, ok: None
import app as A, corner
from PIL import ImageGrab

shown = []
A.reveal = shown.append
env = {**os.environ, "LINK_HOME": other, "LINK_PORT": "51997", "LINK_PROBE_PORT": "51998", "LINK_NAME": "ZZ Studio Laptop",
       "LINK_DOWNLOADS": os.path.join(other, "in"), "WINLINK_HEADLESS": "1", "PYTHONIOENCODING": "utf-8"}
def pc(*a):                                     # a command to the second WinLink
    r = subprocess.run([sys.executable, os.path.join(SRC, "link.py"), *a], env=env, capture_output=True, text=True, encoding="utf-8", timeout=40)
    return r.stdout + r.stderr

results = []
def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, "" if ok else info, flush=True)
def until(f, t=8.0):
    end = time.time() + t
    while time.time() < end:
        r = f()
        if r: return r
        time.sleep(0.04)


class Screen:
    """Where the panel is, in the screen's pixels; the mouse; who's in front."""
    def __init__(self, c): self.c = c
    def work(self):
        if IS_WIN:
            r = (ctypes.c_long * 4)(); ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0); return tuple(r)
        from gi.repository import Gdk
        d = Gdk.Display.get_default(); w = (d.get_primary_monitor() or d.get_monitor(0)).get_workarea(); return w.x, w.y, w.x + w.width, w.y + w.height
    def rect(self):                             # of what there is to see
        p = self.c.place
        if IS_WIN:
            r = (ctypes.c_long * 4)(); ctypes.windll.user32.GetWindowRect(p.hwnd, ctypes.byref(r)); return r[2] - round(self.c.wide * p.scale), r[3] - round(self.c.shown * p.scale), r[2], r[3]
        x, y = p.win.get_position(); return x + corner.WIDE - round(self.c.wide), y + p.h - round(self.c.shown), x + corner.WIDE, y + p.h
    def scale(self): return self.c.place.scale if IS_WIN else 1.0
    def there(self):                            # in one of these, for the system
        if IS_WIN: return bool(ctypes.windll.user32.IsWindowVisible(self.c.place.hwnd))
        return self.c.place.win.get_visible()
    def front(self):
        if IS_WIN:
            u = ctypes.windll.user32; h = u.GetForegroundWindow(); b = ctypes.create_unicode_buffer(200); u.GetWindowTextW(h, b, 200); return b.value
        return subprocess.run(["xdotool", "getactivewindow", "getwindowname"], capture_output=True, text=True).stdout.strip()
    def move(self, x, y):
        if IS_WIN: ctypes.windll.user32.SetCursorPos(round(x), round(y))
        else: subprocess.run(["xdotool", "mousemove", str(round(x)), str(round(y))])
    def click(self):
        if IS_WIN:
            for what in (2, 4): ctypes.windll.user32.mouse_event(what, 0, 0, 0, 0); time.sleep(0.05)
        else: subprocess.run(["xdotool", "click", "1"])
    def key(self):                              # the person types on
        if IS_WIN:
            for what in (0, 2): ctypes.windll.user32.keybd_event(0x4B, 0, what, 0)
        else: subprocess.run(["xdotool", "key", "k"])


def drive(app):
    daemon = subprocess.Popen([sys.executable, os.path.join(SRC, "link.py"), "daemon"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    user = said = None
    try:
        until(lambda: app.window is not None and app.corner is not None, 20); app.window.events.loaded.wait(120)
        c, s = app.corner, Screen(app.corner)
        js = lambda code: c.window.evaluate_js(code)
        hush = lambda: (app._in_front(), corner.full_screen(), s.front())
        text = lambda: re.sub(r"\s+", " ", js("document.getElementById('corner').innerText") or "") if c.window and c.loaded.is_set() else ""
        def press(what):                        # with the real mouse, on the real button
            r = js(f"(() => {{ const r = document.querySelector('{what if what[0] == '.' else f'[data-pop={what}]'}').getBoundingClientRect(); return [innerWidth - r.left - r.width / 2, innerHeight - r.top - r.height / 2]; }})()")
            _, _, x, b = s.rect(); k = s.scale(); s.move(x - 60, b - 20); time.sleep(0.2); s.move(x - r[0] * k, b - r[1] * k); time.sleep(0.35); s.click()
        def film(name, seconds=1.0):            # the corner of the screen, as fast as it goes
            w = s.work(); box = (w[2] - 420, w[3] - 360, w[2], w[3]); frames, t0 = [], time.time()
            while time.time() - t0 < seconds: frames.append((time.time() - t0, ImageGrab.grab(box)))
            return frames
        def sheet(frames, name, n=12):
            from PIL import Image, ImageDraw
            pick = frames[::max(1, len(frames) // n)][:n]; W, H = pick[0][1].size; out = Image.new("RGB", (6 * W, -(-len(pick) // 6) * (H + 14)))
            for i, (t, im) in enumerate(pick): x, y = i % 6 * W, i // 6 * (H + 14); out.paste(im, (x, y + 14)); ImageDraw.Draw(out).text((x + 3, y + 1), f"{t:.3f}")
            out.save(os.path.join(OUT, name))

        app.hide_to_tray()
        user = subprocess.Popen([sys.executable, os.path.abspath(__file__), "other"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        said = []
        threading.Thread(target=lambda: [said.append(x.strip()) for x in user.stdout], daemon=True).start()
        check("another program is in front", until(lambda: s.front() == "Another program" and "<FocusIn>" in said, 15), (s.front(), said))
        s.move(300, 300); time.sleep(1.5); del said[:]; before = ImageGrab.grab()
        check("nothing to show: no window for it either", c.window is None)
        until(lambda: "evices" in pc("status"), 15)

        pc("add", "127.0.0.1:51995")
        asker = subprocess.Popen([sys.executable, os.path.join(SRC, "link.py"), "pair", "ZZ Test PC"], env=env, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        check("a WinLink asks to pair: the panel comes up", until(lambda: c.shown > 120 and c.shown == c.to, 20), (c.shown, text())); time.sleep(0.9)
        ask = next((p.incoming for p in app.node.peers.values() if p.incoming), {})
        if "--scale" in sys.argv: check("the screen's scaling counts", s.scale() * 100 == int(sys.argv[sys.argv.index("--scale") + 1]), s.scale())
        check("with its name and its code", "ZZ Studio Laptop" in text() and ask.get("code", "-") in text().replace(" ", ""), text())
        now = ImageGrab.grab(); now.save(os.path.join(OUT, "corner-ask.png")); r, w, m = s.rect(), s.work(), round(corner.MARGIN * s.scale())
        check("at the bottom right, clear of the taskbar", r[2] == w[2] - m and r[3] == w[3] - m and r[2] - r[0] == round(corner.WIDE * s.scale()), (r, w))
        yellow = now.getpixel((r[0] + 30, r[3] - 30)); check("it's really on the screen", yellow[0] > 220 and yellow[1] > 200 and yellow[2] < 140, yellow)
        above = (r[0], r[1] - 90, r[2], r[1] - 2); check("nothing of its window covers what's above it", now.crop(above).tobytes() == before.crop(above).tobytes())
        check("the other program keeps the focus", s.front() == "Another program" and "<FocusOut>" not in said, (s.front(), said))
        s.key(); check("and what's typed goes there", until(lambda: "key k" in said, 3), said)
        if IS_WIN:
            style = ctypes.windll.user32.GetWindowLongW(c.place.hwnd, -20); check("not in the taskbar or Alt-Tab", style & 0x80 and not style & 0x40000, hex(style & 0xFFFFFFFF))

        press("mini"); check("a real click minimises it to a small bar", until(lambda: (c.shown, c.wide) == (38, 236), 4), (c.shown, c.wide)); time.sleep(0.3)
        small_bar = ImageGrab.grab(); small_bar.save(os.path.join(OUT, "corner-small.png")); box = (r[0], r[1], r[0] + 120, r[3]); check("the rest of the screen is free again", small_bar.crop(box).tobytes() == before.crop(box).tobytes())
        time.sleep(0.5); press(".pop-head .say"); check("and another one opens it", until(lambda: c.shown > 120 and c.wide == corner.WIDE, 4), (c.shown, c.wide)); time.sleep(0.6)
        press("allow")
        check("a real click on Allow pairs them", until(lambda: any(p.control for p in app.node.peers.values()), 12), text())
        check("it says so", until(lambda: "PAIRED" in text().upper(), 4), text()); ImageGrab.grab().save(os.path.join(OUT, "corner-paired.png"))
        check("the click didn't take the focus either", s.front() == "Another program", (s.front(), said)); s.move(300, 300)
        check("and it goes", until(lambda: not c.shown and not s.there(), 8), (c.shown, text())); time.sleep(0.3)
        same = ImageGrab.grab(); box = (r[0], r[1], r[2], r[3]); check("leaving nothing behind", same.crop(box).tobytes() == before.crop(box).tobytes())
        try: asker.wait(10)
        except subprocess.TimeoutExpired: asker.kill()

        with open(os.path.join(other, "Board files.zip"), "wb") as f: f.write(os.urandom(120 << 20))
        threading.Thread(target=pc, args=("send", "ZZ Test PC", os.path.join(other, "Board files.zip"), "--no-wait"), daemon=True).start()
        until(lambda: c.to, 15); frames = film("open", 1.2); sheet(frames, "corner-opening.png")
        check("a file comes in: it shows", c.shown > 80 and "BOARD FILES.ZIP" in text().upper(), (c.shown, text()))
        check("and when it's there, Show", until(lambda: "SHOW" in text().upper().split(), 40), text()); time.sleep(0.7); ImageGrab.grab().save(os.path.join(OUT, "corner-arrived.png"))
        press("show"); check("a real click on Show shows the file", until(lambda: shown, 4) and shown[0].endswith("Board files.zip") and os.path.exists(shown[0]), shown); s.move(300, 300)
        check("and the panel goes", until(lambda: not c.shown and not s.there(), 8), (c.shown, text()))

        def small(n):
            with open(os.path.join(other, n), "wb") as f: f.write(os.urandom(2 << 20))
            pc("send", "ZZ Test PC", os.path.join(other, n), "--no-wait")
        user.stdin.write("full\n"); user.stdin.flush()
        check("a program fills the screen: noticed", until(corner.full_screen, 6)); ImageGrab.grab().save(os.path.join(OUT, "corner-full.png"))
        small("quiet.bin"); until(lambda: os.path.exists(os.path.join(home, "in", "quiet.bin")), 10); time.sleep(1.2); check("files don't disturb it", not c.shown, text())
        user.stdin.write("window\n"); user.stdin.flush(); check("and when it doesn't any more", until(lambda: not corner.full_screen(), 6)); time.sleep(6.5)
        app._show_window(); until(lambda: app._in_front(), 6)
        if app._in_front():
            small("infront.bin"); until(lambda: os.path.exists(os.path.join(home, "in", "infront.bin")), 10); time.sleep(1.2); check("WinLink's own window is in front: no pop-up", not c.shown, text()); time.sleep(6)
        else: print("SKIP WinLink in front: this desktop doesn't let it come to the front", flush=True)
        app.hide_to_tray(); s.move(r[2] - 90 * s.scale(), r[3] - 30 * s.scale()); time.sleep(0.5); app.toast("Something WinLink has to say.", 2)
        check("its messages show there when its window is away", until(lambda: c.shown > 60 and "has to say" in text(), 6), text()); check("for a while, also with the mouse resting right there", until(lambda: not c.shown, 8), (c.shown, c.to, text(), js("JSON.stringify(corner.state)"), hush()))
        app.toast("Something else WinLink has to say.", 2); until(lambda: c.shown > 60, 6); time.sleep(0.6)
        for n in range(8): s.move(r[2] - (90 + 9 * n) * s.scale(), r[3] - 30 * s.scale()); time.sleep(0.04)
        time.sleep(4.5); check("it stays while the mouse is on it", c.shown > 60, (c.shown, js("JSON.stringify(corner.state)")))
        s.move(300, 300); check("and goes once that has left", until(lambda: not c.shown, 5), (c.shown, js("JSON.stringify(corner.state)")))
        app.set_popups(False); small("off.bin"); time.sleep(1.5); check("switched off: nothing", app.corner is None and c.closed)
        log = open(os.path.join(home, "winlink.log"), encoding="utf-8", errors="replace").read(); check("nothing went wrong on the way", "Traceback" not in log, log[-1500:])
    except Exception:
        import traceback; traceback.print_exc(); results.append(False)
        try: ImageGrab.grab().save(os.path.join(OUT, "corner-failed.png"))
        except Exception: pass
    pc("quit"); daemon.kill()
    if user: user.kill()
    print(f"\n{sum(results)}/{len(results)} passed", flush=True)
    if not all(results) and STRANGERS:          # (nobody's fault but this machine's)
        print(f"A window of this machine's own came in front {len(STRANGERS)} times: {STRANGERS[0]}. Once more.", flush=True); os._exit(75)
    os._exit(0 if all(results) else 1)


STRANGERS = []


def strangers():
    """GitHub's Windows 11 now and then opens a window of its own (wsl.exe, which updates itself) and puts it in front of everything."""
    u = ctypes.windll.user32
    while True:
        b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(u.GetForegroundWindow(), b, 300)
        if b.value.lower().endswith("wsl.exe"):
            STRANGERS.append(b.value); subprocess.run(["taskkill", "/f", "/im", "wsl.exe"], capture_output=True)
        time.sleep(0.3)


app = A.App()
if IS_WIN: threading.Thread(target=strangers, daemon=True).start()
threading.Thread(target=drive, args=(app,), daemon=True).start()
late = threading.Timer(250, lambda: (print("FAIL it took too long", flush=True), os._exit(3))); late.daemon = True; late.start()
app.run()
