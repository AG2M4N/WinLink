"""Printers and game controllers between two WinLink desktop nodes on this computer: A shares a
(stand-in) printer and controller; B sees them, prints to A, and uses A's controller through a
(stand-in) virtual controller. No real printer or controller is touched."""
import importlib, os, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src"))
T = sys.argv[1]
os.environ["LINK_NO_BEACON"] = "1"
import net, printing, gamepad
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name, info, flush=True)

def make(home, port, probe, name):
    os.environ.update(LINK_HOME=home, LINK_PORT=str(port), LINK_PROBE_PORT=str(probe), LINK_NAME=name,
                      LINK_DOWNLOADS=os.path.join(home, "Downloads"))
    mod = importlib.reload(net)
    events = []
    n = mod.Node(mod.Settings(), lambda kind, *a: events.append((kind, a)))
    n.start()
    time.sleep(0.8)
    return n, events

A, ea = make(T + "/A", 51995, 51996, "ZZ Dev A 7731")
B, eb = make(T + "/B", 51996, 51995, "ZZ Dev B 7731")
time.sleep(0.5)
info = A._probe("127.0.0.1", 51996); A._seen(info, "127.0.0.1")
pB = A.peers[info["id"]]; pB.port = 51996
A.connect(pB, manual=True)
for _ in range(100):
    q = B.peers.get(A.id)
    if q and q.incoming: B.answer(q, True); break
    time.sleep(0.05)
for _ in range(100):
    if pB.control and B.peers[A.id].control: break
    time.sleep(0.05)
pA = B.peers[A.id]; pA.port = 51995
check("paired", pB.control is not None and pA.control is not None)

def until(f, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if f(): return True
        time.sleep(0.05)
    return False

# ---- A tells B what it shares
A.set_shared([{"name": "Office Laser", "default": True}], [{"id": "x0", "name": "Xbox controller"}])
check("B sees A's printer and controller", until(lambda: pA.shared["printers"] and pA.shared["pads"]), pA.shared)
B.set_shared([{"name": "bad\x00" * 100, "default": 1}], [{"id": "../etc", "name": "x"}])
check("odd names and ids are dropped", until(lambda: pB.shared != {"printers": [], "pads": []}) is False
      or (pB.shared["printers"] == [] and pB.shared["pads"] == []), pB.shared)

# ---- printing: B prints on A's printer
printed = []
printing.print_file = lambda printer, path, title, copies=1: printed.append((printer, open(path, "rb").read(), title, copies))
toasts = []
A.on_print = lambda peer, hdr, chan: printing.serve(peer, hdr, chan, ["Office Laser"], True, toasts.append)
doc = os.path.join(T, "letter.pdf")
body = b"%PDF-1.4\n" + os.urandom(2_000_000) + b"\n%%EOF\n"
open(doc, "wb").write(body)
msg = printing.send(B, pA, "Office Laser", doc, copies=2)
check("the document prints on A's printer", printed and printed[-1][0] == "Office Laser" and printed[-1][1] == body
      and printed[-1][3] == 2 and printed[-1][2] == "letter.pdf", (msg, [(p, len(b), t, c) for p, b, t, c in printed]))
check("A says so", toasts and "letter.pdf" in toasts[-1] and B.name in toasts[-1], toasts)
try:
    printing.send(B, pA, "No Such Printer", doc); bad = None
except OSError as e:
    bad = str(e)
check("an unknown printer is refused", bad and "no printer called" in bad, bad)
txt = os.path.join(T, "notes.txt"); open(txt, "w").write("hello")
try:
    printing.send(B, pA, "Office Laser", txt); bad = None
except OSError as e:
    bad = str(e)
check("only PDFs and pictures", bad and "PDF" in bad, bad)
A.on_print = lambda peer, hdr, chan: printing.serve(peer, hdr, chan, ["Office Laser"], False, toasts.append)
try:
    printing.send(B, pA, "Office Laser", doc); bad = None
except OSError as e:
    bad = str(e)
check("not shared: refused", bad and "doesn't share" in bad, bad)

# ---- a controller: A's (stand-in) is used on B through a (stand-in) virtual controller
class FakePads:
    def __init__(self):
        self.state = {"b": 0, "a": [0, 0, 0, 0], "t": [0, 0]}; self.held = 0; self.gone = False
    def list(self): return [] if self.gone else [{"id": "x0", "name": "Xbox controller"}]
    def acquire(self, pid): self.held += 1
    def release(self, pid): self.held -= 1
    def rumbles(self, pid): return False
    def read(self, pid): return None if self.gone else {"b": self.state["b"], "a": list(self.state["a"]), "t": list(self.state["t"])}
pads = FakePads()
users = []
A.on_pad = lambda peer, hdr, chan: gamepad.serve(peer, hdr, chan, pads, True, lambda pid, who: users.append((pid, who)))
class FakeVirtual:
    made = []
    def __init__(self): self.got = []; self.closed = False; FakeVirtual.made.append(self)
    def update(self, s): self.got.append(s)
    def close(self): self.closed = True
gamepad.virtual_pad = FakeVirtual
states = []
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: states.append(u.status))
check("B uses it", until(lambda: "In use here" in use.status), use.status)
check("A knows who's using it", until(lambda: ("x0", B.name) in users and pads.held == 1), users)
pads.state = {"b": gamepad.A | gamepad.LB, "a": [12000, -32768, 0, 32767], "t": [255, 10]}
v = FakeVirtual.made[-1]
check("presses and sticks arrive", until(lambda: v.got and v.got[-1] == pads.state), v.got[-1:] if v.got else None)
t0 = time.time(); n0 = len(v.got)
for i in range(50):
    pads.state = {"b": 0, "a": [i * 100, 0, 0, 0], "t": [0, 0]}; time.sleep(0.004)
until(lambda: v.got[-1]["a"][0] == 4900)
check("quick changes keep up", v.got[-1]["a"][0] == 4900 and len(v.got) - n0 >= 25, len(v.got) - n0)
time.sleep(2.2)
check("stays connected while idle (keep-alive)", use.running and "In use here" in use.status, use.status)
use.stop()
check("Stop lets go and removes it", until(lambda: v.closed) and v.got[-1] == gamepad.NEUTRAL, v.got[-1])
check("A sees it's free again", until(lambda: users and users[-1] == ("x0", None) and pads.held == 0), users[-3:])
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
until(lambda: "In use here" in use.status)
pads.gone = True
check("unplugged on A: B stops and says why", until(lambda: not use.running) and "unplugged" in use.error, use.error)

# ---- sharing one controller and not another
pads.gone = False
unshared = {"Xbox controller"}
A.on_pad = lambda peer, hdr, chan: gamepad.serve(peer, hdr, chan, pads, True, lambda pid, who: None,
                                                 shared=lambda name: name not in unshared)
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
check("a controller that isn't shared is refused, and by whom", until(lambda: not use.running)
      and use.error == f"{A.name} doesn't share that controller", use.error)
unshared.clear()
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
check("shared again: it can be used", until(lambda: "In use here" in use.status), use.status)
unshared.add("Xbox controller")
check("unshared while in use: let go, and B says why", until(lambda: not use.running) and "stopped sharing" in use.error, use.error)

# ---- vibration: B's game asks for it, A's real controller plays it
class RumblePads(FakePads):
    def __init__(self): super().__init__(); self.felt = []; self.slow = 0
    def rumbles(self, pid): return True
    def battery(self, pid): return 5
    def rumble(self, pid, low, high): time.sleep(self.slow); self.felt.append((low, high))
class RumbleVirtual(FakeVirtual):
    fn = None
    def on_rumble(self, fn): self.fn = fn
gamepad.virtual_pad = RumbleVirtual
pads = RumblePads()
A.on_pad = lambda peer, hdr, chan: gamepad.serve(peer, hdr, chan, pads, True, lambda pid, who: None)
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
v = FakeVirtual.made[-1] if until(lambda: "In use here" in use.status and FakeVirtual.made[-1].fn) else None
v.fn(200, 40)
check("vibration comes back to A's controller", until(lambda: pads.felt[-1:] == [(200, 40)]), pads.felt)
time.sleep(1.5)
check("and is asked for again while it goes on (a motor stops by itself otherwise)", set(pads.felt) == {(200, 40)} and len(pads.felt) in (2, 3), pads.felt)
v.fn(0, 0); until(lambda: pads.felt[-1] == (0, 0)); n = len(pads.felt); time.sleep(1.5)
check("but not once it's over", len(pads.felt) == n and pads.felt[-1] == (0, 0), pads.felt)
pads.slow = 0.3; v.fn(10, 10); time.sleep(0.1)
pads.state = {"b": gamepad.B, "a": [0, 0, 0, 0], "t": [0, 0]}
check("a slow motor doesn't hold up the buttons", until(lambda: v.got[-1]["b"] == gamepad.B, 0.15), v.got[-1])
pads.slow = 0
for i in range(256): v.fn(i, 255 - i)
check("many quick changes end on the last one", until(lambda: pads.felt[-1] == (255, 0)) and len(pads.felt) < 60, len(pads.felt))
use.stop()
check("Stop stops the vibration too", until(lambda: pads.felt[-1] == (0, 0) and pads.held == 0), pads.felt[-2:])
# an older WinLink on either side: no vibration, everything else works
pads = FakePads()
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
until(lambda: "In use here" in use.status); time.sleep(0.2)
check("an owner that can't vibrate is never asked to", FakeVirtual.made[-1].fn is None and use.running, use.status)
use.stop()
gamepad.virtual_pad = FakeVirtual; pads = RumblePads()
send_rumble, gamepad.Use._send_rumble = gamepad.Use._send_rumble, lambda self, chan: None
use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
until(lambda: "In use here" in use.status); time.sleep(6)
pads.state = {"b": gamepad.X, "a": [0, 0, 0, 0], "t": [0, 0]}
check("a user that never sends vibration keeps the controller", until(lambda: FakeVirtual.made[-1].got[-1]["b"] == gamepad.X)
      and use.running and pads.felt == [], (use.status, pads.felt))
use.stop()
gamepad.Use._send_rumble = send_rumble
check("odd vibration values are cleaned or dropped", gamepad._clean_rumble({"rumble": [999, -5]}) == (255, 0)
      and all(gamepad._clean_rumble(m) is None for m in ({}, [], {"rumble": 5}, {"rumble": [1]}, {"rumble": ["x", 1]}, {"rumble": [1e999, 1]})))

# ---- Windows: WinLink's own virtual controller among the real ones, with the driver's own rules
class FakeBus:
    """ViGEmBus: it passes an unchanged report on only once (XusbPdo.cpp), and what comes while the new controller is
    still arriving can get lost after that."""
    def __init__(self, lost): self.lost, self.had, self.shows = lost, None, None
    def __getattr__(self, name): return lambda *_: 0x20000000
    def vigem_target_add(self, *_): self.shows = dict(gamepad.NEUTRAL); return 0x20000000
    def vigem_target_remove(self, *_): self.shows = None
    def vigem_target_x360_update(self, _client, _target, r):
        new = [getattr(r, f) for f, _ in r._fields_]
        if new != self.had:
            self.had = new
            if self.lost: self.lost -= 1
            else: self.shows = {"b": new[0], "a": new[3:], "t": new[1:3]}
class FakeXInput(gamepad._Windows):
    def __init__(self): pass
    def read(self, pid): return {"x0": {"b": 0, "a": [900, 0, 0, -4], "t": [0, 0]}, "x1": bus.shows}.get(pid)
reader, gamepad.reader = gamepad.reader, FakeXInput
gamepad._ViGEm._dll = classmethod(lambda cls: bus)
for lost in (0, 1, 3):
    bus = FakeBus(lost); gamepad._ViGEm._client = None; began = time.time()
    mine = gamepad._ViGEm(); took = time.time() - began; listed = [p["id"] for p in FakeXInput().list()]; mine.close()
    check(f"WinLink knows its own virtual controller ({lost} reports lost on arrival)", (mine.slot, listed) == (1, ["x0"]) and took < 2, (mine.slot, listed, round(took, 2)))
gamepad.reader = reader

# ---- the tester: one controller, live on the page
seen = []; changes = []
def show(key, state): seen.append((key, state))
pads = RumblePads()
t = gamepad.Tester("here/x0", gamepad.Own(pads, "x0"), show, lambda: changes.append(1))
check("the tester shows this computer's own controller", until(lambda: t.live and seen[-1:] == [("here/x0", pads.state)]) and pads.held == 1, seen[-1:])
pads.state = {"b": gamepad.Y, "a": [0, 0, 1, -1], "t": [7, 0]}
check("and every change", until(lambda: seen[-1][1] == pads.state), seen[-1])
t.shake(255, 0, seconds=0.05)
check("vibrates for a moment", pads.felt == [(255, 0), (0, 0)], pads.felt)
pads.gone = True
check("unplugged: it says so and waits", until(lambda: not t.live) and t.running and not t.error, t.error)
pads.gone = False
check("back: it carries on", until(lambda: t.live), t.live)
t.stop()
check("closed: it lets go", until(lambda: pads.held == 0), pads.held)
n = len(seen); time.sleep(0.3)
check("and stays quiet", len(seen) == n, len(seen) - n)

made = len(FakeVirtual.made)
watch = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None, virtual=False)
t = gamepad.Tester("A/x0", watch, show, lambda: None)
check("the tester looks at A's controller", until(lambda: t.live and seen[-1] == ("A/x0", pads.state)), seen[-1])
check("without one for games here", len(FakeVirtual.made) == made, len(FakeVirtual.made) - made)
check("and knows how full its battery is", t.battery == 5, t.battery)
t.shake(0, 200, seconds=0.2)
check("A's controller vibrates for it", until(lambda: pads.felt[-2:] == [(0, 200), (0, 0)]), pads.felt)
t.stop()
check("closed: A gets it back", until(lambda: pads.held == 0 and not watch.running), pads.held)

use = gamepad.Use(B, pA, "x0", "Xbox controller", lambda u: None)
until(lambda: "In use here" in use.status)
t = gamepad.Tester("A/x0", use, show, lambda: None, ours=False)
until(lambda: t.live); t.stop(); time.sleep(0.4)
check("testing one in use here doesn't stop it", use.running and pads.held == 1, use.status)
t = gamepad.Tester("A/x0", use, show, lambda: None, ours=False)
until(lambda: t.live); pads.gone = True
check("it ends: the tester says why", until(lambda: "unplugged" in t.error) and not t.live, t.error)
pads.gone = False

A.stop() if hasattr(A, "stop") else None
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
