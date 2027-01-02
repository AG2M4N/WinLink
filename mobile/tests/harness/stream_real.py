"""A real stream with the real programs: Sunshine sends this computer's screen, WinLink pairs the two, Moonlight shows it,
and a photo of what it shows must have the right colours in the right places.

  python stream_real.py <bin/stream> <folder for pictures and logs>

Linux: Sunshine sees the X display in DISPLAY, Moonlight draws on the one in VIEW_DISPLAY (both Xvfb). Windows and Mac: both on
the one desktop, Moonlight in a window beside the picture. For CI machines: it takes over the screen."""
import glob, json, os, re, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
os.environ["WINLINK_STREAM"] = os.path.abspath(sys.argv[1])
import sound, stream, stream_host, stream_pair, stream_view
from PIL import Image, ImageGrab

IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"
PROGRAMS, OUT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]); os.makedirs(OUT, exist_ok=True)
VIEW = os.environ.get("VIEW_DISPLAY")
COLOURS = {"red": (220, 30, 30), "green": (30, 190, 60), "blue": (40, 60, 220), "yellow": (240, 220, 40)}
results = []
def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, info, flush=True); return bool(ok)
def until(f, t):
    end = time.time() + t
    while time.time() < end:
        try: r = f()
        except Exception: r = None                                            # noqa: BLE001  (not there yet)
        if r: return r
        time.sleep(0.1)

if sys.argv[3:4] == ["picture"]:                # four coloured fields, and a bar that moves (so there's always something to send)
    import tkinter
    t = tkinter.Tk(); w, h = t.winfo_screenwidth(), t.winfo_screenheight(); t.overrideredirect(True); t.geometry(f"{w}x{h}+0+0"); c = tkinter.Canvas(t, width=w, height=h, highlightthickness=0, bg="black"); c.pack()
    for i, rgb in enumerate(COLOURS.values()): x, y = i % 2 * w // 2, i // 2 * h // 2; c.create_rectangle(x, y, x + w // 2, y + h // 2, fill="#%02x%02x%02x" % rgb, width=0)
    bar = c.create_rectangle(0, h * .48, 40, h * .52, fill="white", width=0); print(f"{w}x{h}", flush=True)
    def move(x=0): c.coords(bar, x, h * .48, x + 40, h * .52); t.after(8, move, (x + 6) % w)
    move(); t.mainloop(); sys.exit()

program = {k: stream.program(k) for k in ("sunshine", "moonlight")}; print(program, flush=True)
print("inside:", open(os.path.join(PROGRAMS, "versions.json"), encoding="utf-8").read(), flush=True)
who = os.path.join(OUT, "Jörg Ωmega & Söhne"); home = os.path.join(who, "home"); shutil.rmtree(home, ignore_errors=True); os.makedirs(who, exist_ok=True)          # (people have such names, and so have their folders)
if IS_WIN:                                      # there, the programs are in that folder too
    import _winapi
    there = os.path.join(who, "stream")
    if not os.path.exists(there): _winapi.CreateJunction(PROGRAMS, there)
    program = {k: os.path.join(there, os.path.relpath(v, PROGRAMS)) for k, v in program.items()}; print(program, flush=True)
picture = subprocess.Popen([sys.executable, os.path.abspath(__file__), PROGRAMS, OUT, "picture"], stdout=subprocess.PIPE, text=True); size = picture.stdout.readline().strip(); print("the picture to send:", size, flush=True); time.sleep(1.5)
host = stream_host.Sunshine(program["sunshine"], os.path.join(home, "host")); ok = False
view = None
try:
    more = json.loads(os.environ.get("SUNSHINE_MORE", "{}"))
    began = time.time(); info = host.start("ZZ Test PC", [{"name": "Something else"}], **more)
    check("Sunshine starts and answers", info["name"] == "ZZ Test PC", f"{time.time() - began:.1f} s, {info}")
    if sys.platform == "darwin":
        other = subprocess.Popen(["dns-sd", "-R", "somebody else", "_nvstream._tcp", "local.", "45999"], stdout=subprocess.DEVNULL); time.sleep(1.5)       # (so that there's something to find)
        seen = subprocess.run(["perl", "-e", "alarm 4; exec @ARGV", "dns-sd", "-B", "_nvstream._tcp", "local."], capture_output=True, text=True).stdout; other.kill()
        found = [line for line in seen.splitlines() if " Add " in line]; check("it doesn't announce itself on the network (macOS would ask the person about that)", found and all("somebody else" in line for line in found), seen)
    host.let_control(False, False); host.start("ZZ Test PC", [{"name": "Something else"}], **more); said = host._log(); check("others may only watch: Sunshine has heard it", all(re.search(rf"{k}\W+=?\W*disabled", said) for k in ("keyboard", "mouse", "controller")), [line for line in said.splitlines() if "disabled" in line][:8]); host.let_control(True, True); info = host.start("ZZ Test PC", [{"name": "Something else"}], **more)
    chip = host.chip(); check("WinLink reads which video chip it uses", chip and chip["codecs"], chip)
    me = stream_pair.Identity(os.path.join(home, "me")); server = stream_pair.Server("127.0.0.1", host.port, me); done = []
    worker = threading.Thread(target=lambda: done.append(host.let_in("4821", "ZZ Laptop")), daemon=True); worker.start()
    began = time.time(); cert = server.pair("4821"); worker.join(15); check("paired without a window or a code to type", cert and done == [True], f"{time.time() - began:.1f} s")
    check("Sunshine knows the device by its name", [d["name"] for d in host.devices()] == ["ZZ Laptop"], host.devices())
    now = server.info(); apps = server.apps(); check("and tells it what there is to open", now["paired"] and {a["name"] for a in apps} >= {"Desktop", "Something else"}, (now, apps))
    stranger = stream_pair.Server("127.0.0.1", host.port, stream_pair.Identity(os.path.join(home, "stranger")), cert); check("a device that isn't paired gets nothing", not stranger.info()["paired"])

    view = stream_view.Moonlight(program["moonlight"], os.path.join(home, "view"), me); at = f"127.0.0.1:{host.port}"
    env = {"DISPLAY": VIEW, "SDL_VIDEODRIVER": "x11"} if VIEW else {}
    if VIEW: os.environ["QT_QPA_PLATFORM"] = "xcb"
    check("Moonlight says what it can do", {"resolution", "fps", "bitrate", "video-codec", "yuv444"} <= view.options, sorted(view.options)[:8])
    view.remember([{"id": info["id"], "name": "ZZ Test PC", "address": "127.0.0.1", "port": host.port, "cert": cert}], simple=IS_MAC)              # (GitHub's Macs only pretend to have a graphics chip)
    want = {"w": 1280, "h": 720, "hz": 60, "kbit": 12000, "window": not VIEW}; tape = os.path.join(OUT, "heard.raw")
    began = time.time(); view.start(at, "Desktop", want, {**env, **sound.into(tape)})
    check("the stream starts", until(lambda: view.report().get("picture"), 40), (f"{time.time() - began:.1f} s", view.report())); time.sleep(6)
    check("and goes on", view.running, view.report())
    if IS_WIN: import stream_setup
    plays = not IS_WIN or stream_setup.has_sound()                            # (GitHub's Windows has no sound at all: win_screen.py gives it some)
    if plays: tone = sound.play(OUT); tone.join(20)

    def shot():                                 # a photo of where Moonlight draws
        if VIEW: return ImageGrab.grab(xdisplay=VIEW).convert("RGB")
        if IS_MAC: f = os.path.join(OUT, "screen.png"); subprocess.run(["screencapture", "-x", f]); return Image.open(f).convert("RGB")
        return ImageGrab.grab().convert("RGB")
    near = lambda a, b: all(abs(x - y) < 60 for x, y in zip(a, b))
    def fields():                               # Linux: the whole display shows it. Else: in the window, smaller
        im = shot(); im.save(os.path.join(OUT, "shown.png"))
        if VIEW: return {n: near(im.getpixel((int(im.width * (.25 + .5 * (i % 2))), int(im.height * (.25 + .5 * (i // 2))))), rgb) for i, (n, rgb) in enumerate(COLOURS.items())}
        return {"window": True}
    if VIEW: f = until(lambda: (lambda x: x if all(x.values()) else None)(fields()), 15) or fields(); check("what arrives is the picture that was sent", all(f.values()), f)
    else: fields()
    time.sleep(3)
    began = time.time(); view.child.proc.terminate() if not IS_WIN else subprocess.run(["taskkill", "/PID", str(view.child.proc.pid)], capture_output=True); until(lambda: not view.running, 12)
    r = view.report(); check("closed, it says how it went", not view.running and r.get("numbers", {}).get("arrived", 0) > 5, (f"{time.time() - began:.1f} s", r))
    if plays:
        h = sound.heard(tape); print("the sound that came:", h, *[line for line in host._log().splitlines() if re.search(r"audio|opus| tap|sink", line, re.I)][-14:], sep="\n      ", flush=True)
        check("its sound comes along", h["seconds"] > 3 and abs(h["db"] + 20) < 3, h)
    if os.path.exists(tape): os.remove(tape)
    time.sleep(12 if IS_MAC else 1)             # (on a Mac, Sunshine 2026.914 ends itself 10 s after a stream: it waits for its sound in vain)
    if not host.running: print("NOTE Sunshine ended by itself after the stream", flush=True); host.start("ZZ Test PC", [], **more)
    check("the next time it still knows the device", server.info()["paired"])
    host.forget("ZZ Laptop"); check("a forgotten device is out", not server.info()["paired"], host.devices())
    host.stop(); check("Sunshine stops, and its ports are free", not host.running and stream_host.free_ports(host.port) == host.port); ok = True
except Exception:                                                             # noqa: BLE001
    import traceback; traceback.print_exc(); results.append(False)
finally:
    picture.kill()
    if view is not None: view.stop()
    host.stop()
    for f in glob.glob(os.path.join(home, "host", "*.log")) + glob.glob(os.path.join(home, "view", "*.log")): shutil.copy(f, OUT)
    shutil.rmtree(home, ignore_errors=True)     # (keys)
    if not all(results):
        for f in sorted(glob.glob(os.path.join(OUT, "*.log"))): print(f"===== {os.path.basename(f)}\n" + "\n".join(open(f, encoding="utf-8", errors="replace").read().splitlines()[-70:]), flush=True)
print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)
