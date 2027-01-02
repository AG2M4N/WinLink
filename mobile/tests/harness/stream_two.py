"""Two WinLinks on this computer open each other's screens: everything of src/stream.py, with stand-ins for Sunshine and Moonlight
(stream_fake.py, moonlight_fake.py), so it's quick and takes over nothing. Or, on CI machines, with the real ones:

  python stream_two.py <empty folder> [<bin/stream>]

Linux with the real ones: the screen in DISPLAY is sent, and shown on the one in VIEW_DISPLAY (see stream_real.py)."""
import importlib, json, logging, os, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
T = os.path.abspath(sys.argv[1]); shutil.rmtree(T, ignore_errors=True); os.makedirs(T)
os.environ["LINK_NO_BEACON"] = "1"
REAL = os.path.abspath(sys.argv[2]) if sys.argv[2:] else None
if REAL: os.environ["WINLINK_STREAM"] = REAL
import net, stream, stream_pair
results = []
def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, info, flush=True); return bool(ok)
def until(f, t=10):
    end = time.time() + t
    while time.time() < end:
        if f(): return True
        time.sleep(0.03)
    return False

def started_by(name):                           # a program that runs the stand-in with this Python
    path = os.path.join(T, name); open(path, "w").write(f'#!/bin/sh\nexec "{sys.executable}" "{os.path.join(HERE, name + ".py")}" "$@"\n'); os.chmod(path, 0o755); return path
if not REAL:
    SEND, SHOW = started_by("stream_fake"), started_by("moonlight_fake")
    stream.program = lambda name: {"sunshine": SEND, "moonlight": SHOW}[name]
    stream.here.locked = lambda: locked[0]
    stream.here.mac_may = lambda ask=False: dict(may)               # (the real one makes macOS ask whoever runs this)
stream.stream_air.installed = lambda: False; stream.stream_air.pauses = lambda *a: None           # (this Mac's own Wi-Fi: mac_air.py)
stream.stream_games.find = lambda: [{"name": "Hades", "detached": ["steam://rungameid/1145360"]}, {"name": "Öko™ & <Räuber>", "cmd": "x"}]
locked, may = [False], {"record": True, "control": True}
logging.basicConfig(filename=os.path.join(T, "log.txt"), level=logging.INFO, format="%(asctime)s %(threadName)s %(message)s")

class Side:
    def __init__(self, letter, port, other):
        home = os.path.join(T, letter)
        os.environ.update(LINK_HOME=home, LINK_PORT=str(port), LINK_PROBE_PORT=str(other), LINK_NAME=f"ZZ {letter} 7731", LINK_DOWNLOADS=os.path.join(home, "Downloads"))
        mod = importlib.reload(net); self.events, self.said, self.busy, self.slow = [], [], [], 0
        self.node = mod.Node(mod.Settings(), lambda kind, *a: self.events.append((kind, a))); self.node.start(); self.port = port
        self.screens = stream.Screens(self.node, self.node.settings, os.path.join(home, "stream"), self.changed, self.said.append, lambda p, on: (time.sleep(self.slow), self.busy.append((p.name, on))))
        self.node.on_screen = self.screens.serve; self.stages = []; self.screens.start()
    def changed(self):
        if hasattr(self, "screens"):
            self.node.set_shared([], [], self.screens.shared()); v = self.screens.view
            if v and (not self.stages or self.stages[-1] != (v.stage, v.text)): self.stages.append((v.stage, v.text))

def real():
    """With the real programs: the way a person would use it, twice."""
    print("this computer:", stream.here.screen(), stream.here.cards(), "| locked:", stream.here.locked(), "| games:", stream.stream_games.find(), flush=True)
    A, B = Side("A", 51995, 51996), Side("B", 51996, 51995); BatA, AatB = introduce(A, B); a, b = A.screens, B.screens; view = os.environ.get("VIEW_DISPLAY")
    if view:
        start = stream.stream_view.Moonlight.start; os.environ["QT_QPA_PLATFORM"] = "xcb"; stream.stream_view.Moonlight.start = lambda self, *x: start(self, *x, env={"DISPLAY": view, "SDL_VIDEODRIVER": "x11"})
    picture = subprocess.Popen([sys.executable, os.path.join(HERE, "stream_real.py"), REAL, T, "picture"], stdout=subprocess.PIPE, text=True); print("the picture:", picture.stdout.readline().strip(), flush=True)
    def colours():
        from PIL import ImageGrab
        im = (ImageGrab.grab(xdisplay=view) if view else ImageGrab.grab()).convert("RGB"); im.save(os.path.join(T, "shown2.png")); w, h = im.size
        near = lambda x, y, want: all(abs(p - q) < 60 for p, q in zip(im.getpixel((int(w * x), int(h * y))), want)); return near(.2, .2, (220, 30, 30)) and near(.8, .2, (30, 190, 60)) and near(.2, .8, (40, 60, 220)) and near(.8, .8, (240, 220, 40))
    try:
        b.set_share(True); check("switched on, it finds out what this computer can do", until(lambda: b.settings["screen_chip"] and not b.trying or b.problem, 60), (b.settings["screen_chip"], b.problem)); check("the other one hears of it", until(lambda: BatA.shared.get("screen")), BatA.shared)
        want = tuple(map(int, os.environ["WANT"].split("x"))) if os.environ.get("WANT") else None             # (win_screen.py: the one who looks has another screen)
        if want: true = stream.here.screen; stream.here.screen = lambda: dict(zip(("w", "h", "hz"), want)) if threading.current_thread().name == "screen" else true()
        if stream.IS_WIN and not want:
            a.open(B.node.id); check("Windows has to allow it first: said so", until(lambda: a.view.stage == "failed", 30) and "click Set up" in a.view.text, a.view.text)
            subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", "name=ZZ test", "dir=in", "action=allow", "program=" + b.host.program], capture_output=True); b._look_at_windows(); check("allowed", b.setup["firewall"] and until(lambda: BatA.shared["screen"]["ready"]), b.setup)
        began = time.time(); a.open(B.node.id); v = a.view; check("one click: measured, let in and open", until(lambda: v.stage in ("open", "failed", "closed"), 90) and v.stage == "open", (f"{time.time() - began:.1f} s", v.picture, A.stages)); print("the connection:", open(os.path.join(T, "A/stream/view/links.json")).read(), flush=True)
        if view: check("what arrives is the picture that was sent", until(colours, 20))
        else: time.sleep(4); colours()
        check("it stays open", v.stage == "open" and b.viewer and b.viewer["picture"], b.viewer and b.viewer["picture"])
        if want: m = stream.stream_setup.monitors(); p = v.picture; check("in the shape and rate of the one who looks (and as large as this processor can)", abs(p["w"] / p["h"] - want[0] / want[1]) < .01 and p["hz"] == want[2] and any(x["extra"] and x["on"] and (x["w"], x["h"], x["hz"]) == (p["w"], p["h"], p["hz"]) for x in m), (p, m))
        a.close(); check("closed here, it's closed there", until(lambda: v.stage == "closed" and b.viewer is None, 15), (v.stage, v.text))
        if want: check("the PC has its own screen back", until(lambda: [(x["on"], x["extra"]) for x in stream.stream_setup.monitors() if x["on"]] == [(True, False)] and b.extra is None, 20), stream.stream_setup.monitors())
        print(end=""); print("how it went:", v.moonlight.report(), flush=True)
        time.sleep(2); pid = b.host.child.proc.pid if b.host.running else None; print("its program is still there:", pid is not None, flush=True)
        began = time.time(); a.open(B.node.id); v = a.view; check("once more", until(lambda: v.stage in ("open", "failed", "closed"), 60) and v.stage == "open", (f"{time.time() - began:.1f} s", v.text)); time.sleep(3)
        b.stop_viewer(); check("the other side can end it", until(lambda: v.stage == "closed", 15) and "was closed on" in v.text, v.text); stop = time.time(); b.quit(); a.quit(); check("nothing is left running", until(lambda: not b.host.running and not v.moonlight.running, 10), f"{time.time() - stop:.1f} s")
    except Exception:                           # noqa: BLE001
        import traceback; traceback.print_exc(); results.append(False)
    finally: picture.kill(); a.quit(); b.quit()
    for f in ("B/stream/host/sunshine.log", "B/stream/host/output.log", "A/stream/view/moonlight/output.log", "log.txt"):
        if os.path.exists(os.path.join(T, f)):
            shutil.copy(os.path.join(T, f), os.path.join(T, "two-" + os.path.basename(f) if "view" not in f else os.path.join(T, "two-moonlight.log")))
            if not all(results): print("=====", f, "\n" + "\n".join(open(os.path.join(T, f), encoding="utf-8", errors="replace").read().splitlines()[-60:]), flush=True)
    shutil.rmtree(os.path.join(T, "A"), ignore_errors=True); shutil.rmtree(os.path.join(T, "B"), ignore_errors=True)          # (keys)
    print(f"{sum(results)}/{len(results)} passed", flush=True); os._exit(0 if all(results) else 1)

def introduce(x, y):
    got = []; until(lambda: got.append(x.node._probe("127.0.0.1", y.port)) or got[-1], 20); info = got[-1]; x.node._seen(info, "127.0.0.1"); p = x.node.peers[info["id"]]; p.port = y.port; x.node.connect(p, manual=True)
    until(lambda: y.node.peers.get(x.node.id) and y.node.peers[x.node.id].incoming); q = y.node.peers[x.node.id]; y.node.answer(q, True); until(lambda: p.control and q.control); q.port = x.port; return p, q

if REAL: real()
A, B, C = Side("A", 51995, 51996), Side("B", 51996, 51995), Side("C", 51997, 51996)
try:
    BatA, AatB = introduce(A, B); BatC, CatB = introduce(C, B); check("three WinLinks are paired", BatA.control and AatB.control and BatC.control)
    a, b, c = A.screens, B.screens, C.screens
    there = lambda s=A: next((x for x in s.screens.state()["computers"] if x["id"] == B.node.id), None)
    B.changed(); check("nobody's screen is shared at first", not b.shared() and until(lambda: there()) and not there()["shares"], there())
    a.open(B.node.id); check("and can't be opened", until(lambda: a.view.stage == "failed") and "doesn't share" in a.view.text, a.view.text)
    check("nothing was started for that", not b.host.running)

    b.set_share(True); check("switched on, it tries itself once", until(lambda: b.settings["screen_chip"] and not b.trying, 20) and not b.host.running, b.settings["screen_chip"])
    check("the others hear of it, with its games", until(lambda: there() and there()["shares"] and there()["chip"] == "software") and there()["games"] == ["Hades", "Öko™ & <Räuber>"], there())

    began = time.time(); a.open(B.node.id); ok = until(lambda: a.view.stage in ("open", "failed"), 30); v = a.view
    check("the first time: measured, let in and open, without a word from anybody", ok and v.stage == "open", (f"{time.time() - began:.1f} s", A.stages))
    links = json.load(open(os.path.join(T, "A/stream/view/links.json"))); check("the connection was measured", 50 < links[B.node.id]["mbit"] < 1e6 and links[B.node.id]["ms"] < 20, links)
    seen = open(os.path.join(T, "A/stream/view/moonlight/seen.txt"), encoding="utf-8").read(); check("Moonlight was told the picture", "--resolution" in seen and "Desktop" in seen, seen)
    check("the other side knows who's looking", b.state()["share"]["viewer"]["name"] == A.node.name and b.state()["share"]["viewer"]["picture"], b.state()["share"]["viewer"])
    check("and says so", any("has opened this screen" in t for t in B.said), B.said); check("both keep out of its way", until(lambda: A.busy[-1:] == [(B.node.name, True)] and B.busy[-1:] == [(A.node.name, True)], 3), (A.busy, B.busy))
    c.open(B.node.id); check("a third one is told that it's taken", until(lambda: c.view.stage == "failed", 20) and "open already" in c.view.text, c.view.text)
    time.sleep(stream.STILL + 1); check("it stays open", v.stage == "open" and b.viewer)
    a.close(); check("closed here, it's closed there", until(lambda: v.stage == "closed" and b.viewer is None) and not v.text, (v.stage, v.text)); check("nobody has to keep out of the way any more", until(lambda: A.busy[-1][1] is False and B.busy[-1][1] is False, 3) and B.busy[-1][1] is False)

    stream.REST = 1.5; began = time.time(); a.open(B.node.id, "Hades"); check("the second time it's quick", until(lambda: a.view.stage == "open", 20) and time.time() - began < 6, (f"{time.time() - began:.1f} s", A.stages[-4:]))
    check("a game", "Hades" in open(os.path.join(T, "A/stream/view/moonlight/seen.txt"), encoding="utf-8").read())
    b.stop_viewer(); check("the other side can end it", until(lambda: a.view.stage == "closed") and "was closed on" in a.view.text, a.view.text); check("and its program stops a little later", until(lambda: not b.host.running, 6))
    a.open(B.node.id, "Öko™ & <Räuber>"); check("a game with a difficult name", until(lambda: a.view.stage in ("open", "failed"), 20) and a.view.stage == "open", a.view.text)
    a.open(B.node.id, "Desktop"); check("clicking again changes nothing", a.view.app == "Öko™ & <Räuber>"); a.close(); until(lambda: a.view.stage == "closed")
    b._no_sound = lambda: "There's no sound, because ZZ B 7731 has no speakers or headphones."; a.open(B.node.id); until(lambda: a.view.stage == "open", 20); check("a PC without speakers: the one who looks can read why it's silent", "no speakers" in a.state()["view"]["note"], a.state()["view"])
    a.close(); check("and still can afterwards", until(lambda: a.view.stage == "closed") and "no speakers" in a.view.text, a.view.text); del b._no_sound; a.open(B.node.id); until(lambda: a.view.stage == "open", 20); a.close(); check("with sound, nothing is said", until(lambda: a.view.stage == "closed") and not a.view.text, a.view.text)
    # Whose keyboard, mouse and controllers
    told = lambda: {k: v for k, v in (line.strip().split(" = ", 1) for line in open(os.path.join(T, "B/stream/host/sunshine.conf"), encoding="utf-8")) if k in ("keyboard", "mouse", "controller")}; shown = lambda: open(os.path.join(T, "A/stream/view/moonlight/seen.txt"), encoding="utf-8").read(); off = "disabled"
    def once(): a.open(B.node.id); ok = until(lambda: a.view.stage in ("open", "failed"), 20) and a.view.stage == "open"; out = ok, told(), a.view.may, shown(); return out
    r = once(); check("everything here controls it, if nobody says otherwise", r[0] and r[1] == {} and r[2] == {"keys": True, "pads": True} and "--no-absolute-mouse" in r[3] and "borderless" not in r[3], r); a.close(); until(lambda: a.view.stage == "closed")
    a.use("pads", False); r = once(); check("only its own controllers", r[0] and r[1] == {"controller": off} and r[2] == {"keys": True, "pads": False}, r); a.close(); until(lambda: a.view.stage == "closed"); a.use("pads", True)
    a.use("keys", False); r = once(); check("only its own keyboard and mouse: these here stay with this computer", r[0] and r[1] == {"keyboard": off, "mouse": off} and "--capture-system-keys never" in r[3] and " --absolute-mouse" in r[3] and "borderless" in r[3], r); a.close(); until(lambda: a.view.stage == "closed"); a.use("keys", True)
    b.set_control(False); r = once(); check("the other one only lets others watch: that counts, whatever is wanted here", r[0] and r[1] == {"keyboard": off, "mouse": off, "controller": off} and r[2] == {"keys": False, "pads": False}, r); a.close(); until(lambda: a.view.stage == "closed"); b.set_control(True)
    r = once(); b.set_control(False); check("taken back while somebody controls it: it closes, and says why", r[0] and r[1] == {} and until(lambda: a.view.stage == "closed", 12) and "only lets others watch" in a.view.text, (r, a.view.text)); b.set_control(True)
    a.open(B.node.id, "Something that isn't there"); check("something unknown opens the desktop", until(lambda: a.view.stage == "open", 20) and " Desktop " in open(os.path.join(T, "A/stream/view/moonlight/seen.txt"), encoding="utf-8").read())

    b.host.child.proc.kill(); check("its program dies: both notice", until(lambda: a.view.stage == "closed" and b.viewer is None, 12) and "stopped sending" in a.view.text, a.view.text)
    a.open(B.node.id); check("and it can be opened again", until(lambda: a.view.stage == "open", 20), a.view.text)
    for s in (a.view.chan.sock,): s.shutdown(2)
    check("the connection breaks: both notice", until(lambda: a.view.stage == "closed" and b.viewer is None, 12), a.view.text); print("    ", a.view.text, flush=True)
    a.open(B.node.id); a.close(); check("closed while it's still opening", until(lambda: a.view.stage == "closed" and b.viewer is None) and not a.view.text, (a.view.stage, a.view.text))

    os.environ["FAKE_VIEW"] = "crash"; mac = stream.IS_MAC; stream.IS_MAC = stream.stream_view.IS_MAC = True
    a.open(B.node.id); check("its drawing crashes: it goes on another way", until(lambda: a.view.stage in ("open", "failed"), 20) and a.view.stage == "open", a.view.text); a.close(); until(lambda: a.view.stage == "closed")
    began = len(A.stages); a.open(B.node.id); check("and that's remembered", until(lambda: a.view.stage == "open", 20) and sum(t == "Opening…" for _, t in A.stages[began:]) == 1 and os.path.exists(os.path.join(T, "A/stream/view/draw-plainly")), A.stages[began:]); a.close(); until(lambda: a.view.stage == "closed"); stream.IS_MAC = stream.stream_view.IS_MAC = mac
    os.environ["FAKE_VIEW"] = "refused"; began = time.time(); a.open(B.node.id); check("Moonlight can't connect: said at once", until(lambda: a.view.stage == "failed", 15) and time.time() - began < 6 and "no picture" in a.view.text, (f"{time.time() - began:.1f} s", a.view.text)); os.environ["FAKE_VIEW"] = ""
    stream.REST = 30; a.open(B.node.id); until(lambda: a.view.stage == "open", 20); pid = b.host.child.proc.pid; a.close(); until(lambda: b.viewer is None); time.sleep(1.5); check("its program stays for a while, whoever started it", b.host.running and b.host.child.proc.pid == pid)
    a.open(B.node.id); until(lambda: a.view.stage == "open", 20); check("and is there at once for the next time", b.host.child.proc.pid == pid); a.close(); until(lambda: a.view.stage == "closed"); stream.REST = 1.5
    os.environ["FAKE_VIEW"] = "no screen"; a.open(B.node.id); check("the other side says why there's no picture: that's passed on", until(lambda: a.view.stage == "failed", 15) and "Is a display connected and turned on?" in a.view.text and "firewall" not in a.view.text, a.view.text)
    os.environ["FAKE_KIND"] = "blind"; b._stop_host(); a.open(B.node.id); check("its Sunshine finds no screen: said before anything is opened", until(lambda: a.view.stage == "failed", 20) and "can't capture its screen" in a.view.text, a.view.text); del os.environ["FAKE_KIND"]; until(lambda: b.viewer is None); b._stop_host()
    os.environ["FAKE_VIEW"] = "short"; a.open(B.node.id); check("Moonlight is closed by its own keys", until(lambda: "open" in [s for s, _ in A.stages[-2:]] and a.view.stage == "closed", 20) and not a.view.text, A.stages[-3:]); os.environ["FAKE_VIEW"] = ""

    locked[0] = True; a.open(B.node.id); check("a locked computer says so", until(lambda: a.view.stage == "failed") and "is locked" in a.view.text, a.view.text)
    b.set_share(False); b.settings["screen_chip"] = None; b.set_share(True); time.sleep(2); check("switched on while it's locked (or Windows asks something): it waits with trying itself out", not b.host.running and not b.settings["screen_chip"] and not b.problem, b.problem)
    locked[0] = False; check("and does it as soon as the screen is there", until(lambda: b.settings["screen_chip"] and not b.trying, 20), b.problem)
    may["record"] = False; B.changed(); check("macOS doesn't allow it yet: the others see that", until(lambda: there()["ready"] is False)); a.open(B.node.id); check("and are told", until(lambda: a.view.stage == "failed") and "allow it first" in a.view.text, a.view.text)
    import types, commands; line = types.SimpleNamespace(screens=B.screens); said = commands.screen(line, [])[1]
    try: commands.screen(line, ["share", "on"]); told = ""
    except LookupError as e: told = str(e)
    check("the command line says so too", "macOS has to allow it first" in said and "macOS has to allow it first" in told, (said, told)); may["record"] = True; B.changed(); check("and no more once it's allowed", "allow" not in commands.screen(line, [])[1])
    # a Mac's Wi-Fi without pauses: already while the connection is measured, and measured anew when that changes (the real thing: mac_air.py)
    class Air:
        on, held = True, []
        def hold(self, why, on): self.held.append(on)
        def settle(self, longest=8): self.held.append("settled")
        look = lambda *_: None; state = lambda self: {"on": self.on, "pauses": False, "asking": False, "problem": ""}
    def opens(): A.stages.clear(); a.open(B.node.id); ok = until(lambda: a.view.stage == "open", 20); held = list(Air.held); a.close(); until(lambda: b.viewer is None and not a.view.running); return ok and any(t.startswith("Testing") for _, t in A.stages), held
    was, b.air = b.air, Air(); B.changed(); until(lambda: there() and A.node.peers[B.node.id].shared["screen"]["calm"]); new, held = opens(); check("the other one's Wi-Fi is calm now: measured anew, and calmed for that first", new and held[:2] == [True, "settled"], (new, held))
    check("and not again the next time", not opens()[0]); check("after the screen is closed it's let go", until(lambda: Air.held[-1] is False, 12), Air.held); b.air = was; B.changed()
    gone, still, (stream.GONE, stream.STILL) = stream.GONE, stream.STILL, (3, 1); A.slow = B.slow = 6; t = time.time(); a.open(B.node.id); ok = until(lambda: a.view.stage == "open", 20); quick = time.time() - t; time.sleep(4.5)
    check("the shared keyboard takes ages to get out of the way: the screen doesn't wait for it, and stays", ok and quick < 4 and a.view.stage == "open" and b.viewer, (quick, a.view.stage, a.view.text)); a.close(); until(lambda: b.viewer is None and not a.view.running); A.slow = B.slow = 0; stream.GONE, stream.STILL = gone, still
    a.open(B.node.id); until(lambda: a.view.stage == "open", 20); b.set_share(False); check("switched off there, it closes", until(lambda: a.view.stage == "closed" and not b.host.running) and "doesn't share" in a.view.text, a.view.text); check("and nobody is offered it any more", until(lambda: not there()["shares"]))
    b.set_share(True); until(lambda: there()["shares"] and not b.trying, 20)

    good = SEND; b.host.program = os.path.join(T, "nothing"); open(b.host.program, "w").write("#!/bin/sh\necho '[x]: Fatal: no screen was found'\nexit 1\n"); os.chmod(b.host.program, 0o755); b._stop_host()
    a.open(B.node.id); check("a program that won't start: why, in words", until(lambda: a.view.stage == "failed", 20) and "no screen was found" in a.view.text, a.view.text); check("there too", "no screen was found" in b.state()["share"]["problem"], b.state()["share"]["problem"]); b.host.program = good

    a.open(B.node.id); until(lambda: a.view.stage == "open", 20); known = lambda: [d["name"] for d in json.load(open(os.path.join(T, "B/stream/host/state.json")))["devices"]]; check("it's known there under its name and number", known() == [stream._name_for(AatB)], known())
    a.close(); until(lambda: a.view.stage == "closed"); b.forget(AatB); check("forgotten in WinLink, it's forgotten there", until(lambda: not known(), 20)); a.forget(BatA); check("and here", until(lambda: not json.load(open(os.path.join(T, "A/stream/view/known.json"))) and not json.load(open(os.path.join(T, "A/stream/view/links.json")))))
    b.forget(CatB); time.sleep(1); check("forgetting one that was never here is no trouble", not known())
    time.sleep(.5); a.open(B.node.id); check("after that it's let in anew", until(lambda: a.view.stage in ("open", "failed"), 30) and a.view.stage == "open", A.stages[-6:])
    # Over the built-in Tailscale: its helper carries what the two programs send each other, for as long as the screen is open (helper/screen_tailnet_test.go: the helper)
    until(lambda: a.view.stage == "open"); a.close(); until(lambda: a.view.stage == "closed" and b.viewer is None); held = []
    class Helper:
        running = True; held_open = property(lambda self: [n for n, h in held if not h.over])
        def status(self): return {"ips": ["fd7a::1", "100.64.0.1"]}
        def _hold(self, name): h = type("H", (), {"over": False, "close": lambda h: setattr(h, "over", True)})(); held.append((name, h)); return h
        def screen_host(self, port, who): return self._hold(("host", port, who))
        def screen_view(self, host, port): return self._hold(("view", port, host))
    A.node.embedded = B.node.embedded = helper = Helper(); dial, BatA.addresses = A.node.dial, lambda: ["ts:fd7a::2", "ts:100.64.0.2"]
    def far(*x, **y): chan = dial(*x, **y); chan.route = "tailscale"; A.node.ts_socks.add(chan.sock); return chan
    def farther(peer, hdr, chan): chan.route = "tailscale"; B.node.ts_socks.add(chan.sock); return b.serve(peer, hdr, chan)
    real_addresses = type(BatA).addresses; A.node.dial, B.node.on_screen = far, farther; BatA.addresses = lambda: real_addresses(BatA); far_ts = lambda: [*real_addresses(BatA), "ts:fd7a::2", "ts:100.64.0.2"]
    a.open(B.node.id); BatA.addresses = far_ts; check("from another network: through the helpers on both sides", until(lambda: a.view.stage in ("open", "failed"), 30) and a.view.stage == "open" and sorted(x[0] for x in helper.held_open) == ["host", "view"] and ("host", b.host.port, "100.64.0.1") in helper.held_open and ("view", b.host.port, "100.64.0.2") in helper.held_open, (a.view.text, held))
    seen = open(os.path.join(T, "A/stream/view/moonlight/seen.txt"), encoding="utf-8").read(); check("with packets that fit, and less data", "--packet-size 1024" in seen and "127.0.0.1:" in seen, seen); a.close(); check("and that's over when it's closed", until(lambda: not helper.held_open and b.viewer is None), held)
    A.node.embedded = B.node.embedded = None; A.node.dial, B.node.on_screen = dial, b.serve; a.open(B.node.id); until(lambda: a.view.stage == "open", 20)
    a.quit(); b.quit(); check("WinLink ends: nothing is left running", until(lambda: not b.host.running and not a.view.moonlight.running))
    bad = [l for l in open(os.path.join(T, "log.txt"), encoding="utf-8") if "Traceback" in l]; check("no errors in the log", not bad, bad[:3])
except Exception:                               # noqa: BLE001
    import traceback; traceback.print_exc(); results.append(False)
finally:
    for s in (A, B, C): s.screens.quit()
if not all(results): print("".join(open(os.path.join(T, "log.txt"), encoding="utf-8").readlines()[-60:]))
print(f"{sum(results)}/{len(results)} passed", flush=True); os._exit(0 if all(results) else 1)
