"""What WinLink works out for a stream, without any network or screen: which picture to ask for, what it learns from the last
one, what it reads in Moonlight's report."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src"))
import stream_pick as P, stream_view as V
results = []
def check(name, ok, info=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, "" if ok else info, flush=True)
def pick(screen, sender, link, tune=None, mode="auto"): p = P.choose(screen, sender, link, tune, mode); return (p["w"], p["h"], p["hz"], p["kbit"] // 1000), p
S = lambda w, h, hz: {"w": w, "h": h, "hz": hz}
RTX = {"chip": "nvenc", "card": "NVIDIA GeForce RTX 5060 Ti", "cores": 16, "monitor": S(1920, 1080, 60), "virtual": True}
CABLE, WIFI = {"kind": "cable", "mbit": 900}, {"kind": "wifi", "mbit": 300}

a, p = pick(S(2560, 1440, 165), RTX, CABLE); check("a gaming PC to a 165 Hz laptop by cable: all of its screen", a[:3] == (2560, 1440, 165) and 90 <= a[3] <= 120 and not p["limits"], (a, p))
a, p = pick(S(2560, 1440, 165), {**RTX, "virtual": False}, CABLE); check("without a virtual screen: what its monitor shows", a[:3] == (1920, 1080, 60) and p["limits"] == ["monitor"], (a, p))
a, p = pick(S(3840, 2160, 120), RTX, CABLE); check("4K at 120 works with such a card", a[:3] == (3840, 2160, 120), (a, p))
a, p = pick(S(3840, 2160, 240), RTX, CABLE); check("4K at 240 is too much for it: fewer pictures, not a smaller one", a[:2] == (3840, 2160) and 100 < a[2] < 240 and "chip" in p["limits"], (a, p))
a, p = pick(S(2560, 1600, 60), RTX, {"kind": "wifi", "mbit": 80, "stalls": 9}); check("a MacBook on a weak Wi-Fi with pauses gets something that fits through it", a[2] == 60 and a[3] <= 80 * .46 and a[1] >= 1080, (a, p))
a, p = pick(S(2560, 1440, 165), RTX, {"kind": "wifi", "mbit": 400, "stalls": 12}); check("with pauses, more than 60 pictures a second are for nothing", a[2] == 60 and "pauses" in p["limits"], (a, p))
M4 = {"chip": "videotoolbox", "card": "Apple M4", "cores": 10, "monitor": S(2560, 1664, 60), "virtual": False}
a, p = pick(S(2560, 1440, 165), M4, WIFI); check("a MacBook Air as sender: its 60 Hz", a[2] == 60 and a[0] <= 2560 and p["codec"] == "auto", (a, p))
IGPU = {"chip": "quicksync", "card": "Intel UHD Graphics 730", "cores": 8, "monitor": None, "virtual": True}
a, p = pick(S(2560, 1440, 165), IGPU, CABLE); check("built-in graphics: 1440p, but not at 165", a[:2] == (2560, 1440) and 60 <= a[2] <= 90 and "chip" in p["limits"], (a, p))
a, p = pick(S(3840, 2160, 60), IGPU, CABLE); check("and no 4K", a[1] < 2160 and a[2] == 60, (a, p))
NONE = {"chip": "software", "cores": 4, "monitor": S(1920, 1080, 60), "virtual": False}
a, p = pick(S(2560, 1440, 165), NONE, CABLE); check("no video chip and few cores: small, with the old codec", a[1] <= 720 and a[2] >= 30 and p["codec"] == "h264", (a, p))
a, p = pick(S(1920, 1080, 60), {**NONE, "cores": 16}, CABLE); check("no video chip and a strong processor: 1080p at 60", a[:3] == (1920, 1080, 60), (a, p))
a, p = pick(S(2560, 1440, 165), RTX, {"kind": "far", "mbit": 20}); check("over the internet: what fits", a[3] <= 20 * .46 and a[2] >= 60, (a, p))
a, p = pick(S(2560, 1440, 165), RTX, CABLE, mode="sharp"); check("for reading: full colour, 60 Hz, the whole size", a[:3] == (2560, 1440, 60) and p["sharp"] and p["office"] and a[3] >= 80, (a, p))
a, p = pick(S(2560, 1440, 165), RTX, CABLE, mode="light"); check("little data", a[1] == 1080 and a[2] == 60 and a[3] <= 15, (a, p))
a, p = pick(S(1080, 2340, 120), RTX, WIFI); check("a phone held upright", a[:3] == (1080, 2340, 120), (a, p))
a, p = pick(S(1366, 768, 60), RTX, {"kind": "wifi", "mbit": None}); check("an odd size and an unknown network", a[:3] == (1366, 768, 60) and a[3] > 5, (a, p))
everything = [pick(S(w, h, hz), {"chip": c, "card": "", "cores": n, "monitor": m, "virtual": v}, {"kind": k, "mbit": b, "stalls": st}, {"net": tn, "chip": tc}, mode)[0]
              for w, h in ((1280, 720), (1921, 1081), (3840, 2160), (5120, 2880), (1080, 2400)) for hz in (30, 59.94, 120, 480) for c in ("nvenc", "quicksync", None) for n in (1, 64) for m in (None, S(1024, 768, 60))
              for v in (True, False) for k, b in (("cable", 900), ("wifi", 5), ("far", None)) for st in (0, 20) for tn, tc in ((1, 1), (.15, .1)) for mode in ("auto", "sharp", "light")]
check(f"{len(everything)} odd cases all give a picture that can be asked for", all(w % 2 == 0 and h % 2 == 0 and w >= 320 and 24 <= hz <= 480 and 1 <= mb <= 150 for w, h, hz, mb in everything), [x for x in everything if not (x[0] % 2 == 0 and x[3] <= 150)][:3])

at = {"hz": 120}
t = P.learn(None, at, {"lost": 6.0, "send_ms": 4, "decode_ms": 3}); check("lost pictures: less data next time", t["net"] < .8 and t["chip"] >= 1, t)
for _ in range(8): t = P.learn(t, at, {"lost": 0.0, "send_ms": 2, "decode_ms": 2})
check("and back up slowly when it goes well", t["net"] == 1.0, t)
t = P.learn(None, at, {"lost": 0, "send_ms": 14, "decode_ms": 3}); check("a chip that's too slow gets less to do", t["chip"] < .6, t)
slow, _ = pick(S(2560, 1440, 165), RTX, CABLE, t); check("which means fewer pictures", slow[2] < 165 and slow[:2] == (2560, 1440), slow)
check("no numbers, no change", P.learn({"net": .5, "chip": .7}, at, {}) == {"net": .5, "chip": .7})
t = P.learn(None, at, {"lost": 0, "send_ms": 14, "send_least": 11, "arrived": 70, "decode_ms": 3}); check("also when its report is complete", t["chip"] < .6, t)
t = P.learn(None, at, {"lost": 0, "send_ms": 9.4, "send_least": 5, "arrived": 33, "decode_ms": .5}); check("a still desktop says nothing about the chip", t["chip"] == 1, t)
t = P.learn(None, {**at, "hz": 60}, {"lost": 0, "send_ms": 221.7, "send_least": 2.1, "arrived": 21.4, "decode_ms": .5}); check("and neither does one odd moment", t["chip"] == 1, t)
t = {"net": 1.0, "chip": .32}
for _ in range(7): t = P.learn(t, {**at, "hz": 90}, {"lost": 0, "send_ms": 9.4, "send_least": 5, "arrived": 33, "decode_ms": .5})
again, _ = pick(S(2560, 1440, 165), RTX, CABLE, t); check("what it learned wrongly fades", again[2] == 165, (t, again))

LOG = """00:00:04 - SDL Info (0): Video stream is 2560x1440x165 (format 0x100)
00:00:04 - SDL Info (0): FFmpeg-based video decoder chosen
00:10:09 - SDL Info (0):
Global video stats
------------------
Video stream: 2560x1440 164.90 FPS (Codec: HEVC)
Incoming frame rate from network: 164.90 FPS
Decoding frame rate: 164.88 FPS
Rendering frame rate: 164.10 FPS
Host processing latency min/max/average: 2.1/9.7/3.4 ms
Frames dropped by your network connection: 0.03%
Frames dropped due to network jitter: 0.51%
Average network latency: 1 ms (variance: 0 ms)
Average decoding time: 1.92 ms
Average frame queue delay: 0.11 ms
Average rendering time (including monitor V-sync latency): 3.02 ms
"""
r = V.read_log(LOG); check("Moonlight's report is read", r["picture"] == "2560x1440x165" and r["numbers"] == {"arrived": 164.9, "decoded": 164.88, "drawn": 164.1, "send_ms": 3.4, "send_least": 2.1, "lost": .03, "jitter": .51, "network_ms": 1.0, "network_varies": 0.0, "decode_ms": 1.92, "draw_ms": 3.02}, r)
check("and its complaints", V.read_log("00:00:02 - SDL Error (0): Connection terminated: -100")["error"] == "-100")

# Windows: Sunshine makes the silent speaker the default while somebody looks. If it ends hard, WinLink puts the old one back
import json, tempfile, stream_setup as W
def sound(number, maker, name="Speakers", monitor=False, note=""): return W._Sound(number, maker, name, monitor, note)
real, steam, usb = sound("{aaaaaaaa-0000-0000-0000-000000000001}", "Realtek(R) Audio"), sound("{bbbbbbbb-0000-0000-0000-000000000002}", W.SPEAKERS), sound("{cccccccc-0000-0000-0000-000000000003}", "USB Audio", "Headset")
screen, own = sound("{dddddddd-0000-0000-0000-000000000004}", "NVIDIA High Definition Audio", "E2290", True), sound("{eeeeeeee-0000-0000-0000-000000000005}", "WinLink", "WinLink", False, W.SPEAKER_ID)
ends, now, chosen = [real, steam, usb], {}, []; W._sounds = lambda: list(ends); id_ = lambda s: "{0.0.0.00000000}." + s.number.upper()          # (Windows writes them large or small)
class Com:
    defaults = lambda self: dict(now)
    def choose(self, number, role): chosen.append((number, role)); now[0, role] = number
W._Com = Com
def looked(before, during, gone=None):
    """-> the default speaker after Sunshine has ended"""
    path = os.path.join(tempfile.mkdtemp(), "sound.json"); now.clear(); chosen.clear(); now.update({(0, r): id_(before) for r in (0, 1, 2)} if before else {}); now[1, 0] = "{0.0.1.00000000}.{ffffffff-0000-0000-0000-000000000006}"
    W.sound_before(path); now.update({(0, r): id_(during) for r in (0, 1, 2)} if during else {}); was = list(ends); ends[:] = [s for s in ends if s is not gone]; W.sound_back(path); ends[:] = was; return now.get((0, 1)), not os.path.exists(path)
check("it ends hard: the PC's own speaker is back", looked(real, steam) == (id_(real), True) and sorted(chosen) == [(id_(real), r) for r in (0, 1, 2)], (now, chosen))
check("Sunshine has done it itself: nothing to do", looked(real, real) == (id_(real), True) and not chosen, chosen); check("somebody chose another one meanwhile: that stays", looked(real, usb) == (id_(usb), True) and not chosen, chosen)
check("the silent one was the default before: that stays", looked(steam, steam) == (id_(steam), True) and not chosen, chosen); check("a speaker that's gone isn't chosen", looked(usb, steam, usb) == (id_(steam), True) and not chosen, chosen); check("a PC without any", looked(None, None) == (None, True) and not chosen)
# Which silent speaker: Steam's, else WinLink's own, which needs its driver
there = {"steam": None, "driver": None}; W._steams = lambda: there["steam"]; W._speakers = lambda program: "x.inf"; W.device = lambda *what: there["driver"]
def has(*sounds, steam=None, driver=None):
    """-> (what Sunshine is told, what the set-up would add, is there something to hear, does the monitor have to stay on)"""
    ends[:] = sounds; there.update(steam=steam, driver=driver); return W.silent_speaker(), W.speaker_to_add("x"), W.plays_aloud(), W.sound_goes_dark()
check("no sound at all: the set-up adds one, Steam's where Steam is", has() == (None, "own", False, False) and has(steam="x.inf") == (None, "steam", False, False)); check("the same with speakers", has(real, screen) == (None, "own", True, False))
check("Steam's: Sunshine knows that one", has(real, steam) == ("", None, True, False) and has(steam) == ("", None, False, False)); check("set up, and nobody looks: nothing of it to be seen", has(screen, driver="x") == (None, None, True, True) and has(driver="x") == (None, None, False, False))
check("somebody looks: WinLink's own, and the monitor may go dark", has(screen, own, driver="x") == ("{0.0.0.00000000}." + own.number, None, True, False))
# It comes with whoever looks, and goes with them; but where nothing else plays, only once something does
import threading, stream as M
made = []
class Speaker:
    def __init__(self): made.append(self); self.there = True; ends.append(own)
    def close(self): self.there = False; ends.remove(own)
W.Speaker, M.stream_setup, timers = Speaker, W, []
class Timer:
    daemon = False
    def __init__(self, after, call, args=()): self.go = lambda: call(*args)
    def start(self): timers.append(self)
was, M.threading = M.threading, types.SimpleNamespace(Timer=Timer) if "types" in globals() else __import__("types").SimpleNamespace(Timer=Timer); s = __import__("types").SimpleNamespace(speaker=None, ears=threading.Lock(), viewer=None, settings={"share_screen": True}); mind = lambda looking: M.Screens._mind_speaker(s, looking); s._mind_speaker = mind
has(real, driver="x"); s.viewer = {}; mind(True); mind(True); up = len(made) == 1 and own in ends; mind(False); still = own in ends; s.viewer = None; mind(False); check("a PC with speakers: it's there while somebody looks, once, and not after", up and still and own not in ends and s.speaker is None, (len(made), ends))
has(driver="x"); mind(True); mind(False); kept = own in ends and len(timers) == 1; ends.append(screen); timers.pop().go(); check("a PC without: it stays until the monitor is on again", kept and ends == [screen] and not timers, ends)
has(driver="x"); mind(True); s.settings["share_screen"] = False; mind(False); check("or until the screen isn't shared any more", not ends and s.speaker is None, ends); has(real, steam); made.clear(); mind(True); check("with Steam's, none of our own", not made); has(real); mind(True); check("without the driver, none either", not made)
M.threading = was

# A Mac that's too old for Sunshine: its header says so
import struct, stream_here as H
with open(__file__ + ".mach", "wb") as f: f.write(struct.pack("<8I", 0xFEEDFACF, 0x100000C, 0, 2, 2, 40, 0, 0) + struct.pack("<4I", 0x1B, 16, 0, 0) + struct.pack("<6I", 0x32, 24, 1, 14 << 16 | 2 << 8, 15 << 16, 0))
check("which macOS a program needs", H.mac_needs(f.name) == (14, 2) and H.mac_needs(__file__) == (0, 0), H.mac_needs(f.name)); os.remove(f.name)

# While a screen is open, this computer's keyboard and mouse aren't shared with the next one (kvm.Sharing.pause), and then they are again
import tempfile, types, kvm
sent, runs = [], []
other = types.SimpleNamespace(id="b", name="B", os="windows", control=types.SimpleNamespace(send=lambda m: sent.append(m["op"])), route="wifi")
node = types.SimpleNamespace(name="A", id="a", peers={"b": other}, embedded=None, key_for=lambda _: None)
class Set(dict):
    data = property(lambda self: self)
with tempfile.TemporaryDirectory() as t:
    k = kvm.Sharing(node, Set(), t, lambda: None); k.engine = types.SimpleNamespace(running=False, link=None, problem="", start=lambda mode: (runs.append(mode), setattr(k.engine, "running", True)), stop=lambda: (runs.append("stop"), setattr(k.engine, "running", False)))
    k.conf.update(share=True, grid={"b": [1, 0]}); k.refresh(); k.clients["b"].update(fp="ab" * 32, state="on"); k.refresh(); check("sharing its keyboard and mouse", k.role == "server" and runs == ["server"] and sent == ["join"], (k.role, runs, sent))
    k.pause(True); check("a screen opens: that pauses, and the other computer hears it", k.role is None and runs[-1] == "stop" and sent[-1] == "leave" and "Paused" in k.status, (k.role, runs, sent, k.status))
    k.pause(True); k.refresh(); k.set_share(True); check("nothing starts it meanwhile", k.role is None and runs.count("server") == 1 and sent == ["join", "leave"], (runs, sent))
    k.pause(False); check("it closes: the other computer is asked again", sent[-1] == "join", sent); k.clients["b"].update(fp="ab" * 32); k.refresh(); check("and it goes on", k.role == "server" and runs[-1] == "server", runs)
    k.set_share(False); n = len(sent); k.pause(True); k.pause(False); check("somebody who doesn't share it notices nothing", len(sent) == n and k.role is None and not k.status, (sent, k.status))
# ---- Windows' question about administrator rights for the shared keyboard: it may stay unanswered for hours
import kvm, kvm_elevated, tempfile as tf, threading, time, types
d = tf.mkdtemp(); core = os.path.join(d, "core"); open(core, "w").write("#!/bin/sh\nexec sleep 60\n"); os.chmod(core, 0o755)
class Asked:
    asked, started, answer, event = 0, [], None, threading.Event()
    def __init__(self, on_line): self.up = False
    def open(self):
        Asked.asked += 1; Asked.event.wait(20)
        if Asked.answer != "yes": raise kvm_elevated.Declined("you said No to Windows' administrator prompt")
        self.up = True
    def start(self, mode): Asked.started.append(mode); self.running = True
    def stop(self): self.running = False
    def close(self): self.up = False
was, kvm_elevated.Link = kvm_elevated.Link, Asked; waitfor = lambda f, t=5: next((True for _ in range(int(t / .05)) if f() or time.sleep(.05)), False)
def engine(): said = []; e = kvm.Engine(core, types.SimpleNamespace(settings="x", folder=d), said.append); e.elevated = True; return e, said
if sys.platform != "win32":                     # (the stand-in for Deskflow is a shell script)
    e, said = engine(); t = time.time(); e.start("client"); check("nobody has answered yet: the keyboard is shared all the same", time.time() - t < 2 and e.running and e.proc is not None and not Asked.started, time.time() - t)
    e.start("server"); check("started anew meanwhile, it doesn't ask twice", e.running and Asked.asked == 1, Asked.asked); Asked.answer = "yes"; Asked.event.set(); check("a Yes, whenever it comes, is passed on", waitfor(lambda: "__elevated__" in said), said)
    e.start("server"); check("then it runs with them, and only once", Asked.started == ["server"] and e.proc is None and e.running, (Asked.started, e.proc)); e.stop()
    Asked.asked, Asked.answer, Asked.event = 0, "no", threading.Event(); e, said = engine(); e.start("client"); mine = e.proc; Asked.event.set(); check("after a No it just goes on", waitfor(lambda: not e.elevated) and e.proc is mine and e.running and "you said No" in e.problem and not said, (e.problem, said)); e.start("client"); check("and doesn't ask again", Asked.asked == 1); e.stop()
kvm_elevated.Link = was
way = kvm.Sharing.__new__(kvm.Sharing); way.node, way.bad_paths = types.SimpleNamespace(embedded=None), {}
mac = lambda ip, route="wifi": types.SimpleNamespace(id="m", addresses=lambda: ["fe80::4ca:d838:c220:408d%20", "100.124.130.115", "192.168.29.206"], control=types.SimpleNamespace(route=route, chan=types.SimpleNamespace(getpeername=lambda: (ip, 50555, 0, 20))))
check("the two talk over an address that's only valid with a network card's name: Deskflow gets the ordinary one", [way._paths(mac(ip))[0] for ip in ("fe80::4ca:d838:c220:408d", "::ffff:192.168.29.206", "192.168.29.206", "fe80::1%en0")] == [("direct", "192.168.29.206")] * 4, way._paths(mac("fe80::1")))

# ---- a computer on two home networks (one passes its internet on over a cable) announces itself on both
import ifaddr, net, types
was, IP = ifaddr.get_adapters, lambda ip, n, v4=True: types.SimpleNamespace(ip=ip, network_prefix=n, is_IPv4=v4)
ifaddr.get_adapters = lambda *a: [types.SimpleNamespace(nice_name=n, ips=i) for n, i in (("Realtek PCIe GbE Family Controller", [IP("192.168.137.1", 24), IP(("fe80::1", 0, 7), 64, False)]), ("Intel(R) Wi-Fi 6E AX211", [IP("192.168.29.143", 24)]),
    ("Tailscale Tunnel", [IP("100.85.222.76", 32)]), ("HotspotShield Network Adapter", [IP("10.9.1.4", 24)]), ("Hyper-V Virtual Ethernet Adapter", [IP("172.20.1.1", 20)]), ("Software Loopback Interface 1", [IP("127.0.0.1", 8)]), ("en7", [IP("10.0.4.9", 22)]), ("utun4", [IP("10.15.1.0", 22)]), ("eth5", [IP("81.2.69.142", 24)]))]
check("it's heard on every home network, and on no other", net.lan_broadcasts() == {"192.168.137.255", "192.168.29.255", "10.0.7.255"}, net.lan_broadcasts()); ifaddr.get_adapters = was

# ---- macOS's permission to record the screen: an entry from before the lasting signature is cleared out, once
import stream_here as H
was, did, may = (H.IS_MAC, H.run, H.mac_may), [], {"record": False, "control": True}
H.IS_MAC, H.run, H.mac_may = True, lambda *c, **k: did.append(c[0].split("/")[-1]) or "", lambda ask=False: (did.append("ask") if ask else None, dict(may))[1]
st = {"mac_asked_afresh": False}; H.mac_ask(st); check("run from its source, it leaves macOS's list alone", did == ["ask"] and not st["mac_asked_afresh"], did)
sys.frozen, did[:] = True, []; H.mac_ask(st); H.mac_ask(st); check("the app clears its old entry out before it asks, and only once", did == ["tccutil", "ask", "ask"] and st["mac_asked_afresh"], did)
did[:] = []; may["record"] = True; st["mac_asked_afresh"] = False; H.mac_ask(st); check("never when it's allowed already", not did and not st["mac_asked_afresh"], did)
del sys.frozen; H.IS_MAC, H.run, H.mac_may = was

print(f"\n{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)
