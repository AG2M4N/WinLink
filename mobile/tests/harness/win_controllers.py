"""Controllers and the window on Windows, for real. Another program's virtual controller stands in for
the one somebody holds (XInput can't tell them apart): it must be listed, WinLink's own virtual one
must not, and the Controllers page must show it live and make it vibrate. Also: the title bar is black,
and with a contrast theme (it turns one on and off again) everything can still be read.

  python win_controllers.py <folder for pictures> [--controllers]

Needs ViGEmBus (without it only the window is checked, or it fails with --controllers) and a desktop,
and opens a window: for a CI machine or a spare PC, not one you're working on."""
import ctypes, json, math, os, random, struct, subprocess, sys, tempfile, threading, time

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


def front():                                    # the program in front: its window's title, class and file
    u, k = ctypes.windll.user32, ctypes.WinDLL("kernel32"); k.OpenProcess.restype = ctypes.c_void_p
    h, a, b, c, pid, n = u.GetForegroundWindow(), *(ctypes.create_unicode_buffer(300) for _ in range(3)), ctypes.c_ulong(), ctypes.c_ulong(300)
    u.GetWindowTextW(h, a, 300); u.GetClassNameW(h, b, 300); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    p = ctypes.c_void_p(k.OpenProcess(0x1000, False, pid.value)); k.QueryFullProcessImageNameW(p, 0, c, ctypes.byref(n)); k.CloseHandle(p)
    return a.value, b.value, os.path.basename(c.value)

def picture(name):
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(os.path.join(OUT, name))
    except Exception as e: print("no picture:", e, flush=True)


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
        while watching: lists.append(tuple(p["id"] for p in reader.list())); time.sleep(0.01)
    threading.Thread(target=watch, daemon=True).start()
    mine = gamepad.virtual_pad()
    check("games here get WinLink's virtual one as well", until(lambda: len(slots()) == 2), slots())
    slot = (slots() - {int(real[1:])} or {9}).pop()
    check("WinLink knows which one is its own", mine.slot == slot, (mine.slot, slot))
    state = {"b": gamepad.B, "a": [5, 6, 7, 8], "t": [9, 10]}
    mine.update(state)
    check("a game reads what WinLink passes on", until(lambda: reader.read(f"x{slot}") == state), reader.read(f"x{slot}"))
    mine.update(REST)
    check("and as good as nothing when it's let be", until(lambda: max(map(abs, (reader.read(f"x{slot}") or state)["a"])) < 100
          and reader.read(f"x{slot}")["b"] == 0), reader.read(f"x{slot}"))
    late = []                                   # several at once, as after a hiccup of the network: the last one counts
    for n in range(80):
        for k in range(4): mine.update({"b": gamepad.A if k % 2 else 0, "a": [n * 100 + k + 1] * 4, "t": [n, k]})
        began = time.time(); until(lambda: reader.read(f"x{slot}") == mine.sent, 0.3); late.append((time.time() - began) * 1000)
    print(f"INFO the last of four at once is there after (ms): {sorted(late)[40]:.0f}, at most {max(late):.0f}", flush=True)
    shaken = []
    mine.on_rumble(lambda low, high: shaken.append((low, high)))
    reader.rumble(f"x{slot}", 200, 30)          # the game's side: XInputSetState
    check("its vibration comes back", until(lambda: (200, 30) in shaken), shaken[:3])
    end = time.time() + 1.5                     # somebody plays: never the same for long
    while time.time() < end:
        mine.update({"b": random.choice([0, gamepad.A, gamepad.GUIDE]), "a": [random.choice([0, random.randint(-32768, 32767)]) for _ in range(4)],
                     "t": [random.randint(0, 255), 0]}); time.sleep(0.003)
    second = gamepad.virtual_pad(); print(f"INFO in front: {front()}; told {mine.sent} and {second.sent}; they show", reader.seen(), flush=True); picture("two.png")
    check("two of WinLink's at once", until(lambda: len(slots()) == 3) and second.slot not in (None, mine.slot), (slots(), mine.slot, second.slot))
    time.sleep(0.5); second.close(); mine.close()
    check("let go of: gone", slots() == {int(real[1:])}, slots())
    time.sleep(0.5); watching = False; time.sleep(0.05)
    odd = [x for x in lists if x != (real,)]
    check("all along, only the real one was listed", not odd, (len(odd), "of", len(lists), set(odd)))
    player.leave()
    check("the real one unplugged: none listed", until(lambda: reader.list() == [] and not slots()), slots())

    mine = gamepad.virtual_pad()                # the other way around: WinLink's own comes first
    player = Player()
    check("one plugged in after WinLink's own is listed, WinLink's isn't", until(lambda: len(slots()) == 2) and mine.slot is not None
          and [p["id"] for p in reader.list()] == [f"x{i}" for i in slots() - {mine.slot}], (reader.list(), mine.slot, slots()))
    mine.close()
elif "--controllers" in sys.argv:
    check("ViGEmBus works here", False)
else:
    print("SKIP the controllers: ViGEmBus doesn't work here", flush=True)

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
    """A picture of the window itself, title bar included, whatever covers it; and the title bar's colour."""
    from PIL import Image
    user32, gdi32, H = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.c_void_p
    for fn in (user32.GetDC, gdi32.CreateCompatibleDC, gdi32.CreateCompatibleBitmap, gdi32.SelectObject): fn.restype = H
    r = (ctypes.c_long * 4)()
    user32.GetWindowRect(H(hwnd), ctypes.byref(r)); w, h = r[2] - r[0], r[3] - r[1]
    screen = user32.GetDC(None); dc = gdi32.CreateCompatibleDC(H(screen)); bmp = gdi32.CreateCompatibleBitmap(H(screen), w, h)
    was = gdi32.SelectObject(H(dc), H(bmp))
    user32.PrintWindow(H(hwnd), H(dc), 2)                       # 2: as it's composed, the web page too
    gdi32.SelectObject(H(dc), H(was))
    head = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0) + bytes(16))
    bits = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(H(dc), H(bmp), 0, h, bits, head, 0)
    im = Image.frombuffer("RGB", (w, h), bits, "raw", "BGRX", 0, 1)
    im.save(os.path.join(OUT, name))
    strip = [im.getpixel((x, 12)) for x in range(w // 3, w * 2 // 3, 7)]        # between the title and its buttons
    return max(set(strip), key=strip.count)


class HighContrast(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint), ("flags", ctypes.c_uint), ("scheme", ctypes.c_wchar_p)]


def contrast(on=None):
    """Is one of Windows' contrast themes on? Or turns it on or off, and says whether that worked."""
    c = HighContrast(ctypes.sizeof(HighContrast), 0, None)
    ctypes.windll.user32.SystemParametersInfoW(0x42, c.size, ctypes.byref(c), 0)
    if on is None:
        return bool(c.flags & 1)
    if contrast() != on:
        c.flags = (c.flags & ~1) | int(on)
        ctypes.windll.user32.SystemParametersInfoW(0x43, c.size, ctypes.byref(c), 3)       # 3: for good, and every window hears of it
    return until(lambda: contrast() == on, 15)


def readable(name, bar):
    """How well the title stands out from its bar in a picture (WCAG's contrast: 4.5 and up is fine)."""
    from PIL import Image
    im = Image.open(os.path.join(OUT, name))
    def light(c): return sum(w * ((v / 3294.6) if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), c)) + .05
    return max(max(light(c), light(bar)) / min(light(c), light(bar)) for c in {im.getpixel((x, y)) for x in range(38, 82) for y in range(6, 25)})


# a switch, on and then off: the colour of its box and of its knob
SWITCH = """(() => { const still = document.head.appendChild(document.createElement('style')); still.textContent = '*, *::after { transition: none !important }';
  const i = document.querySelector('.page.on .switch input'), was = i.checked, c = (part) => getComputedStyle(i.nextElementSibling, part).backgroundColor, seen = [];
  for (const on of [true, false]) { i.checked = on; seen.push(c(), c('::after')); }
  i.checked = was; still.remove(); return seen; })()"""
MOVES = """(async () => {
  const look = () => new Map([...document.querySelectorAll('.page.on h2, .page.on .card, .page.on .row')].map((e) => [e, e.getBoundingClientRect().top]));
  const frame = () => new Promise(requestAnimationFrame), s = structuredClone(state);
  s.devices.push({id: 'zz', name: 'New laptop', os: 'windows', state: 'ask', code: '1234', trusted: false}, {id: 'zy', name: 'Studio PC', os: 'windows', state: 'on', route: 'wifi', status: '', trusted: true});
  let was = look(), then = performance.now(), worst = 0; const end = then + 1200;
  winlink.render(s);
  while (performance.now() < end) { await frame(); const now = look(), t = performance.now(), frames = Math.max(1, (t - then) / 16.7);
    for (const [e, y] of now) if (was.has(e)) worst = Math.max(worst, Math.abs(y - was.get(e)) / frames); was = now; then = t; }
  window.moved = Math.round(worst * 10) / 10;
})(); 1"""


def drive(app):
    theirs = contrast()                         # (GitHub's machines come up with one now and then)
    try:
        if theirs:
            print("a contrast theme was on; switched off:", contrast(False), flush=True)
        until(lambda: app.window is not None, 10)
        loaded = app.window.events.loaded.wait(120)             # (GitHub's Windows 11 takes up to 45 s, the first time)
        check("the window opens", loaded)
        js = lambda code: app.window.evaluate_js(code)
        frame = app.window.native
        hwnd = frame.Handle.ToInt32()
        ctypes.windll.user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0041)     # on top of what else this desktop shows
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
        js("winlink.go('devices')"); time.sleep(1)
        js(MOVES)                               # a device comes, and the whole page with it: how far anything moves in one frame
        until(lambda: js("window.moved !== undefined"), 6)
        check("nothing jumps when a device appears", 0 < (js("moved") or 999) <= 70, js("moved"))
        snap(hwnd, "motion.png")
        js("winlink.go('settings')"); time.sleep(1)
        if contrast(True) and until(lambda: js("matchMedia('(forced-colors: active)').matches"), 10):
            time.sleep(3)
            bar = snap(hwnd, "contrast.png"); n = readable("contrast.png", bar)
            check("with a contrast theme, the title can be read", n >= 4.5, f"{n:.1f} on {bar}")
            on, knob, off, knob_off = js(SWITCH)
            check("and whether a switch is on", on != off and on != knob and off != knob_off, (on, knob, off, knob_off))
            contrast(False); until(lambda: not js("matchMedia('(forced-colors: active)').matches"), 10); time.sleep(3)
            bar = snap(hwnd, "contrast-off.png")
            check("without it the title bar is black again", max(bar) < 60 and readable("contrast-off.png", bar) >= 4.5, bar)
        else:
            print("SKIP contrast themes: this machine doesn't switch to one", flush=True)
        check("no page errors", js("errs.length") == 0, js("errs.join('; ')"))
    except Exception:
        import traceback; traceback.print_exc(); results.append(False)
    if theirs:
        contrast(True)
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
t = threading.Timer(200, give_up); t.daemon = True; t.start()
app.run()
