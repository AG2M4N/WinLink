"""The notch panel for real on this Mac (on one without a notch, as the pill), with made-up events: a device that wants to
pair, files on the move, a drag, a message. It opens, shows the right thing, does what its buttons say and closes again.

  python mac_notch.py [pill] [calm]        (40 seconds; it shows at the top of the screen)
pill: as on a Mac without a notch. calm: as with reduced motion."""
import os, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src"))
import notch_mac
from AppKit import NSApplication, NSApplicationActivationPolicyAccessory, NSApplicationDidChangeScreenParametersNotification, NSMakePoint, NSNotificationCenter, NSURL
from PyObjCTools import AppHelper

NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
results, asks, moves, acts, dropped = [], [], [], [], []
devices = [("1", "Msi", "windows"), ("2", "Studio PC", "windows"), ("3", "Sam's MacBook Air", "mac"), ("4", "Pixel 9", "android"), ("all", "All devices", "all")]

def act(what, which):
    acts.append((what, which))
    if what in ("allow", "decline"): asks[:] = [a for a in asks if a["id"] != which]
    if what == "allow": threading.Timer(0.9, lambda: (devices.insert(1, (which, "Studio Laptop", "windows")), n.refresh())).start()

def drop(paths, target):
    dropped.append((paths, target))
    moves.append(dict(key="d", out=True, name="Holiday photos", peer="Studio PC", frac=0.0, state="active", detail="0 of 44 files", here=False))
    return True

if "pill" in sys.argv:
    from AppKit import NSMakeRect, NSScreen
    notch_mac.notch_geometry = lambda: (lambda s, f: (s, NSMakeRect(f.origin.x + f.size.width / 2 - 80, f.origin.y + f.size.height - 24, 160, 24), False))(NSScreen.mainScreen(), NSScreen.mainScreen().frame())

def begin():
    global n, v
    n = notch_mac.Notch(lambda: devices, drop, lambda page: acts.append(("click", page)), lambda: {"asks": list(asks), "moves": [dict(m) for m in moves]}, act)
    v = n.view; v.calm = v.calm or "calm" in sys.argv

begin()

def main(f):
    done = threading.Event(); AppHelper.callAfter(lambda: (f(), done.set())); done.wait(3)

def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, "" if ok else (v.mode, acts[-3:], info), flush=True)

def until(f, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if f(): return True
        time.sleep(0.03)
    return False

def gone(device):
    devices[:] = [d for d in devices if d[0] != device]

def buttons():
    got = []; main(lambda: got.extend(b[1] for b in v.buttons() if b[1][0] != "mini")); return got

def point(on, down=5):                           # the pointer comes onto the shape (so far down), or leaves it
    at = NSMakePoint(n.notch.origin.x + n.notch.size.width / 2, n.notch.origin.y + n.notch.size.height - down) if on else NSMakePoint(0, 0)
    main(lambda: (setattr(n, "pointer", lambda: at), setattr(v, "pointer_in", on), setattr(v, "left_at", 0 if on else time.monotonic()), n.decide()))

class Click:                                     # a press and release in the middle of a button
    def __init__(self, r): self.at = v.convertPoint_toView_((r.origin.x + r.size.width / 2, r.origin.y + r.size.height / 2), None)
    def locationInWindow(self): return self.at

def click(what, r=None):
    """Returns where it was, to click there again."""
    got = [r]
    def go():
        got[0] = got[0] or next(b[0] for b in v.buttons() if b[1][0] == what)
        e = Click(got[0]); v.mouseDown_(e); v.mouseUp_(e)
    main(go); return got[0]

class Drag:                                      # what AppKit says about one, without a real clipboard
    def __init__(self, paths): self.urls, self.at = [NSURL.fileURLWithPath_(p) for p in paths], (0, 0)
    def draggingPasteboard(self): return self
    def pasteboardItems(self): return self.urls
    def readObjectsForClasses_options_(self, *_): return self.urls
    def draggingLocation(self): return self.at

closed = lambda: v.mode is None and v.timer is None and n.panel.frame().size.width == n.notch.size.width

def script():
    time.sleep(0.5)
    check("nothing to show: only the notch", until(closed))
    asks.append({"id": "9", "name": "Studio Laptop", "os": "windows", "code": "4821", "repair": False}); n.refresh()
    check("a device that wants to pair opens it, with Allow and Decline", until(lambda: v.mode == "ask") and buttons() == [("allow", "9"), ("decline", "9")])
    time.sleep(0.8); main(lambda: n.act("allow", "9")); time.sleep(0.4)
    check("Allow reaches WinLink; it doesn't say connected before it is", acts[-1] == ("allow", "9") and v.mode == "ask" and not n.yes_at)
    check("then it does", until(lambda: n.yes_at and v.mode == "ask", 2))
    check("and closes", until(closed)); gone("9")
    asks.append({"id": "8", "name": "Somebody", "os": "mac", "code": "1111", "repair": False}); n.refresh(); until(lambda: v.mode == "ask"); main(lambda: n.act("decline", "8"))
    check("Decline does too, straight away", acts[-1] == ("decline", "8") and until(closed, 2))

    acts.clear(); pair = [{"id": i, "name": name, "os": "mac", "code": code, "repair": False} for i, name, code in (("5", "First", "1111"), ("6", "Second", "2222"))]
    asks.extend(pair); n.refresh(); until(lambda: v.mode == "ask"); allow = click("allow")
    check("a click meant for what was there before doesn't count", not acts)
    time.sleep(0.6); click("allow", allow); click("allow", allow); time.sleep(0.2); click("allow", allow)
    check("two devices at once: a double click allows only the first", acts == [("allow", "5")], acts)
    check("the second waits until that one is connected", v.mode == "ask" and n.ask is None)
    check("then it comes", until(lambda: n.ask and n.ask["id"] == "6", 5)); click("allow", allow); time.sleep(0.6); click("decline")
    check("and is answered by itself", acts == [("allow", "5"), ("decline", "6")] and until(closed, 2), acts); gone("5")

    moves.append(dict(key="a", out=False, name="Board files.zip", peer="Studio PC", frac=0.1, state="active", detail="5 MB of 48 MB", here=False)); n.refresh()
    check("a file on its way opens it", until(lambda: v.mode == "moves", 1))
    check("and becomes two ears beside the notch", until(lambda: v.mode == "peek", 5) and until(lambda: abs(v.w - n.notch.size.width - 2 * notch_mac.EAR) < 1, 2), v.w)
    moves[0]["frac"] = 0.6
    check("they follow how far it is", until(lambda: n.overall() > 0.58, 3), n.overall())
    point(True); check("the pointer opens it, with a way to stop it", until(lambda: v.mode == "moves", 1) and buttons() == [("cancel", "a")])
    point(False); check("without it: the ears again", until(lambda: v.mode == "peek", 2))
    moves.extend(dict(moves[0], key=k, name=k) for k in "xyz"); n.refresh(); until(lambda: v.mode == "moves", 1); time.sleep(0.7); tall = v.h; point(True, down=tall - 20)
    asks.append({"id": "7", "name": "Third", "os": "linux", "code": "3333", "repair": False}); n.refresh(); until(lambda: v.mode == "ask", 1)
    check("when it shrinks away from under the pointer, it knows", until(lambda: v.h < tall - 50 and not v.pointer_in, 2), (v.h, tall, v.pointer_in))
    asks.clear(); del moves[1:]; n.refresh(); until(lambda: v.mode == "peek", 5)
    moves.append(dict(moves[0], key="c", name="Third")); n.refresh(); until(lambda: v.mode == "moves", 1); time.sleep(0.6); point(True); acts.clear(); cross = click("cancel"); moves[0]["state"] = "cancelled"; n.refresh(); click("cancel", cross); time.sleep(0.6); click("cancel", cross)
    check("a double click stops one transfer, and the next doesn't come under the pointer", acts == [("cancel", "a")] or acts == [("cancel", "a"), ("click", "files")], acts)
    point(False); at = [m["at"] for m in n.moves.values()]; until(lambda: n.moves and n.moves["c"]["at"] == 0, 2); check("without the pointer they change places, sliding", (at == [0, 1] or v.calm) and (n.moves["c"]["at"], n.moves["a"]["at"]) == (0, 1), (at, [m["at"] for m in n.moves.values()]))
    moves.pop(0); until(lambda: v.mode == "peek", 6); moves[0].update(key="c", state="done", frac=1.0, here=True); n.refresh()
    check("arrived: it says so, with Show", until(lambda: v.mode == "moves" and buttons() == [("show", "c")], 2)); check("and closes", until(closed, 7))
    n.refresh(); time.sleep(0.3); check("what has been shown doesn't come back", closed()); moves.clear()

    # minimised: two ears, whatever the pointer does, until a click or somebody new
    moves.append(dict(key="m", out=False, name="Long.zip", peer="Studio PC", frac=0.2, state="active", detail="", here=False)); n.refresh(); until(lambda: v.mode == "moves", 1); time.sleep(0.7); acts.clear(); click("mini")
    check("minimised: the ears", v.mode == "peek" and not acts, v.mode); point(True); time.sleep(1); check("and it stays so under the pointer", v.mode == "peek" and n.mini); time.sleep(0.3)
    def press(): e = Click(n.notch); e.at = v.convertPoint_toView_((v.bounds().size.width / 2, 8), None); v.mouseDown_(e); v.mouseUp_(e)
    main(press); check("a click opens it again, not WinLink", until(lambda: v.mode == "moves", 1) and not acts and not n.mini, (acts, n.mini)); point(False); time.sleep(0.7); click("mini")
    asks.append({"id": "4", "name": "Fourth", "os": "mac", "code": "4444", "repair": False}); n.refresh(); check("a device that wants to pair opens it", until(lambda: v.mode == "ask", 1)); time.sleep(0.7); click("mini")
    n.refresh(); time.sleep(0.6); check("minimised as well, it waits in the ears", v.mode == "peek" and n.ask); asks.clear(); moves[0].update(state="done", frac=1.0, here=True); n.refresh(); time.sleep(0.5)
    check("a file that arrives meanwhile says so there", v.mode == "peek" and v.ears and v.ears[3] == "done", v.ears); check("and then it's over", until(closed, 7) and not n.mini); moves.clear(); n.refresh()

    drag = Drag(["/tmp/a", "/tmp/b", "/tmp/c"]); main(lambda: v.draggingEntered_(drag))
    check("a drag opens the cards to drop on", until(lambda: v.mode == "tray" and len(v.cards()) == 5, 1)); time.sleep(0.5)
    def over(i):
        r = v.cards()[i][0].origin, v.cards()[i][0].size; p = v.convertPoint_toView_((r[0].x + r[1].width / 2, r[0].y + r[1].height / 2), None); drag.at = (p.x, p.y); v.draggingUpdated_(drag)
    main(lambda: over(1)); check("the card under it lights up", v.hover == "2")
    main(lambda: v.performDragOperation_(drag)); check("dropped there, it's sent there, and shows", dropped and dropped[0] == (["/tmp/a", "/tmp/b", "/tmp/c"], "2") and until(lambda: v.mode == "moves", 2))
    moves.clear(); n.refresh(); until(closed, 4)
    main(lambda: v.draggingEntered_(drag)); main(lambda: v.draggingExited_(drag)); check("a drag that goes away closes it", until(closed, 3))
    main(lambda: NSNotificationCenter.defaultCenter().postNotificationName_object_(NSApplicationDidChangeScreenParametersNotification, None)); check("another screen: back over the notch", until(closed, 3))
    n.tell("Something WinLink has to say.", 1); check("a message", until(lambda: v.mode == "note", 1)); check("at the end: only the notch, and nothing running", until(closed, 5))
    old = n; main(old.close); moves.append(dict(key="e", out=True, name="Last", peer="Msi", frac=0.5, state="active", detail="", here=False)); old.refresh(); time.sleep(0.3)
    check("switched off it stays away", old.view.timer is None and not old.panel.isVisible())
    main(begin); n.refresh(); check("and on again it's back", until(lambda: v.mode == "moves" and n.panel.isVisible(), 2))
    print(f"\n{sum(results)}/{len(results)} passed", flush=True); os._exit(0 if all(results) else 1)

threading.Thread(target=script, daemon=True).start()
t = threading.Timer(95, lambda: (print("FAIL it took too long", flush=True), os._exit(3))); t.daemon = True; t.start()
AppHelper.runEventLoop()
