"""Controllers and the window on Windows, for real. Another program's virtual controller stands in for
the one somebody holds (XInput can't tell them apart): it must be listed, WinLink's own virtual one
must not, and the Controllers page must show it live and make it vibrate. Also: the title bar is black.

  python win_controllers.py <folder for pictures>

Needs ViGEmBus (without it, only the window is checked) and a desktop, and opens a window: for a CI
machine or a spare PC, not one you're working on."""
import ctypes, json, math, os, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
import gamepad

REST = {"b": 0, "a": [0, 0, 0, 0], "t": [0, 0]}

if sys.argv[1:2] == ["player"]:                 # the controller somebody holds: states in, vibration out
    pad = gamepad.virtual_pad()
    pad.on_rumble(lambda low, high: print(f"{low} {high}", flush=True))
    print("ready", flush=True)
    for line in sys.stdin:
        pad.update(json.loads(line))
    pad.close()
    sys.exit()

results = []
def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, info, flush=True)

def until(f, t=6.0):
    end = time.time() + t
    while time.time() < end:
        if f(): return True
        time.sleep(0.02)
    return False

OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
os.makedirs(OUT, exist_ok=True)


class Player:
    def __init__(self):
        self.felt = []
        self.p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "player"], text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.ok = self.p.stdout.readline().strip() == "ready"
        if self.ok:
            threading.Thread(target=self._read, daemon=True).start()
    def _read(self):
        for line in self.p.stdout:
            self.felt.append(tuple(int(x) for x in line.split()))
    def set(self, **s):
        self.p.stdin.write(json.dumps({**REST, **s}) + "\n"); self.p.stdin.flush()
    def leave(self):
        self.p.stdin.close(); self.p.wait(10)


# ---------------------------------------------------------------- the controllers, without the window
reader = gamepad.reader()
def slots():                                    # every one XInput sees, WinLink's own too
    return {i for i in range(4) if reader.read(f"x{i}") is not None}

check("no controller here to start with", reader.list() == [] and not slots(), reader.list())
player = Player()
if player.ok:
    check("a controller is plugged in: listed", until(lambda: len(reader.list()) == 1), (reader.list(), slots()))
    real = reader.list()[0]["id"] if reader.list() else "x0"
    player.set(b=gamepad.X, a=[1000, -2000, 30000, -32768], t=[10, 255])
    want = {"b": gamepad.X, "a": [1000, -2000, 30000, -32768], "t": [10, 255]}
    check("what it does is read", until(lambda: reader.read(real) == want), reader.read(real))

    lists, watching = [], True
    def watch():                                # what WinLink would share and show, all along
        while watching: lists.append(tuple(p["id"] for p in reader.list())); time.sleep(0.02)
    threading.Thread(target=watch, daemon=True).start()
    mine = gamepad.virtual_pad()
    check("games here get WinLink's virtual one as well", until(lambda: len(slots()) == 2), slots())
    slot = (slots() - {int(real[1:])} or {9}).pop()
    time.sleep(1)
    check("WinLink knows that one is its own", gamepad._ViGEm.slots() == {slot}, (gamepad._ViGEm.slots(), slot))
    check("and lists only the other", lists[-1] == (real,), lists[-1])
    mine.update({"b": gamepad.B, "a": [5, 6, 7, 8], "t": [9, 10]})
    check("a game reads what WinLink passes on", until(lambda: reader.read(f"x{slot}") == {"b": gamepad.B, "a": [5, 6, 7, 8], "t": [9, 10]}),
          reader.read(f"x{slot}"))
    shaken = []
    mine.on_rumble(lambda low, high: shaken.append((low, high)))
    reader.rumble(f"x{slot}", 200, 30)          # the game's side: XInputSetState
    check("and its vibration comes back", until(lambda: (200, 30) in shaken), shaken)
    mine.close()
    check("let go of: gone", until(lambda: slots() == {int(real[1:])}), slots())
    time.sleep(0.5); watching = False
    odd = [x for x in lists if x != (real,)]
    check("never listed meanwhile", len(odd) <= 2, f"{len(odd)} of {len(lists)} times")     # a blink while Windows adds it is fine
else:
    print("SKIP the controllers: no ViGEmBus here", flush=True)

# ---------------------------------------------------------------- the window
home = tempfile.mkdtemp()
os.environ.update(LINK_HOME=home, LINK_PORT="51995", LINK_PROBE_PORT="51996", LINK_NO_BEACON="1", LINK_NAME="Test PC", LINK_DOWNLOADS=home)
with open(os.path.join(home, "settings.json"), "w") as f:
    json.dump({"tray": False, "clipboard": False, "share_pads": True, "auto_update": False}, f)
import autostart, updater
autostart.refresh = lambda: None
updater.Updater.start = lambda self, ok: None
import app as winlink_app


class Pretend:
    """Without ViGEmBus: a controller read from nowhere, so the page has one to show."""
    def __init__(self): self.now = dict(REST); self.felt = []
    def list(self): return [{"id": "x0", "name": "Xbox controller"}]
    def acquire(self, pid): pass
    def release(self, pid): pass
    def rumbles(self, pid): return True
    def rumble(self, pid, low, high): self.felt.append((low, high))
    def read(self, pid): return {"b": self.now["b"], "a": list(self.now["a"]), "t": list(self.now["t"])}
    def set(self, **s): self.now = {**REST, **s}


def dwm(hwnd, attr):
    v = ctypes.c_int(-1)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
    return v.value


def snap(hwnd, name):
    """The window as it is on the screen, title bar included; and the title bar's colour."""
    from PIL import ImageGrab
    r = (ctypes.c_long * 4)()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), 16)           # its visible frame
    im = ImageGrab.grab(bbox=tuple(r), all_screens=True).convert("RGB")
    im.save(os.path.join(OUT, name))
    strip = [im.getpixel((x, 12)) for x in range(im.width // 3, im.width * 2 // 3, 7)]  # between the title and its buttons
    return max(set(strip), key=strip.count)


def drive(app):
    try:
        until(lambda: app.window is not None, 10)
        loaded = app.window.events.loaded.wait(40)
        check("the window opens", loaded)
        js = lambda code: app.window.evaluate_js(code)
        frame = app.window.native
        hwnd = frame.Handle.ToInt32()
        user32 = ctypes.windll.user32
        user32.SetWindowPos(hwnd, -1, 40, 20, 0, 0, 0x0041)     # on top of whatever else this desktop shows
        time.sleep(1.5)
        js("window.errs=[]; window.addEventListener('error',e=>errs.push(e.message)); window.seen=0;"
           "const was=winlink.pad; winlink.pad=(k,s)=>{seen++; was(k,s)}; 1")
        build = sys.getwindowsversion().build
        bar = snap(hwnd, "devices.png")
        check("the title bar is black", max(bar) < 60 and dwm(hwnd, 20) == 1, (bar, f"dark={dwm(hwnd, 20)}", f"Windows {build}"))
        frame.Invoke(winlink_app_action(lambda: frame.on_system_theme_changed(None, None)))   # the person changes Windows' theme
        time.sleep(0.5)
        bar = snap(hwnd, "theme.png")
        check("and stays black when Windows' theme changes", max(bar) < 60 and dwm(hwnd, 20) == 1, (bar, f"dark={dwm(hwnd, 20)}"))

        js("winlink.go('controllers')")
        check("the Controllers page shows the controller by itself", until(lambda: app.tester is not None and app.tester.live, 8),
              (app.tester and app.tester.key, app.pads_here))
        src = player if player.ok else app.pads
        moving = True
        def play():
            t0 = time.time()
            while moving:
                t = time.time() - t0
                src.set(a=[int(32000 * math.cos(t * 5)), int(32000 * math.sin(t * 5)), int(9000 * math.sin(t * 3)), 0], t=[int(127 + 127 * math.sin(t * 4)), 0],
                        b=[gamepad.A, gamepad.B, 0, gamepad.X, gamepad.UP][int(t * 4) % 5])
                time.sleep(0.008)
        mover = threading.Thread(target=play, daemon=True); mover.start(); time.sleep(0.5)
        js("seen=0"); t = time.time(); time.sleep(3); n = js("seen"); rate = n / (time.time() - t)
        check("live: 25 or more updates a second", rate >= 25, f"{rate:.0f}/s")
        snap(hwnd, "controllers.png")
        moving = False; mover.join(); src.set(); time.sleep(0.4)
        js("window.hit=0; new MutationObserver(()=>{ if(!hit && document.querySelector('[data-cell=Y]').classList.contains('on')) hit=Date.now(); })"
           ".observe(document.getElementById('tester'),{subtree:true,attributes:true,attributeFilter:['class']}); 1")
        lag = []
        for _ in range(8):
            js("hit=0"); at = time.time() * 1000; src.set(b=gamepad.Y)
            until(lambda: js("hit") > 0, 1); lag.append(js("hit") - at); src.set(); time.sleep(0.15)
        lag.sort()
        check("a press shows within 100 ms", 0 < lag[4] < 100, "ms: " + " ".join(f"{x:.0f}" for x in lag))
        del src.felt[:]
        js("document.querySelector('[data-act=pad_shake]').click()")
        check("Strong makes it vibrate, and stop", until(lambda: len(src.felt) >= 2, 4) and src.felt[0] == (255, 0) and src.felt[-1] == (0, 0), src.felt)
        js("winlink.go('files')")
        check("leaving the page stops reading it", until(lambda: app.tester is None, 4))
        if player.ok:
            js("winlink.go('controllers')"); until(lambda: app.tester is not None and app.tester.live, 6)
            player.leave()
            check("unplugged: the page says so", until(lambda: js("document.getElementById('tester')?.innerText || ''").find("gone") >= 0 or not app.pads_here, 8),
                  repr(js("document.getElementById('tester')?.innerText"))[:120])
        check("no page errors", js("errs.length") == 0, js("errs.join('; ')"))
    except Exception:
        import traceback; traceback.print_exc(); results.append(False)
    print(f"\n{sum(results)}/{len(results)} passed", flush=True)
    os._exit(0 if all(results) else 1)


def winlink_app_action(fn):
    from System import Action
    return Action(fn)


app = winlink_app.App()
if not player.ok:
    app.pads = Pretend()
threading.Thread(target=drive, args=(app,), daemon=True).start()
def give_up():
    print("FAIL it took too long", flush=True); os._exit(3)
t = threading.Timer(110, give_up); t.daemon = True; t.start()
app.run()
