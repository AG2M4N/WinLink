"""A computer that shares its screen, for tests/screen.ts: a WinLink node with src/stream.py and a stand-in for Sunshine. Lines of
JSON on stdin tell it what to do, and it says on stdout what happens. Also what Moonlight does on the phone, for the stand-in there:

  python stream_desk.py look <folder> <host> <port> [<certificate>]      python stream_desk.py pair <folder> <host> <port> <digits>"""
import json, os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
import base64
say = lambda **m: print(json.dumps(m), flush=True)
if sys.argv[1] in ("look", "pair"):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding
    import stream_pair
    me = stream_pair.Identity(sys.argv[2]); host, port = sys.argv[3], int(sys.argv[4])
    if sys.argv[1] == "look":
        cert = x509.load_der_x509_certificate(base64.b64decode(sys.argv[5])).public_bytes(Encoding.PEM).decode() if sys.argv[5:] else None
        i = stream_pair.Server(host, port, me, cert).info(); say(id=i["id"], paired=i["paired"])
    else:
        pem = stream_pair.Server(host, port, me).pair(sys.argv[5]); pem = pem if isinstance(pem, bytes) else pem.encode()
        say(cert=base64.b64encode(x509.load_pem_x509_certificate(pem).public_bytes(Encoding.DER)).decode())
    sys.exit()

T = sys.argv[1]; os.makedirs(T, exist_ok=True)
import net, stream
fake = os.path.join(T, "sunshine"); open(fake, "w").write(f'#!/bin/sh\nexec "{sys.executable}" "{os.path.join(HERE, "stream_fake.py")}" "$@"\n'); os.chmod(fake, 0o755)
stream.program = lambda name: fake if name == "sunshine" else None
stream.stream_air.installed = lambda: False; stream.stream_air.pauses = lambda *a: None           # (this Mac's own Wi-Fi: mac_air.py)
stream.stream_games.find = lambda: [{"name": "Hades", "cmd": "x"}]
stream.here.screen = lambda: {"w": 2560, "h": 1440, "hz": 60}; stream.here.locked = lambda: False; stream.here.mac_may = lambda ask=False: {"record": True, "control": True}; stream.REST = 1
def event(kind, *a):
    if kind == "peers":
        for p in list(node.peers.values()):
            if p.incoming: node.answer(p, True)
node = net.Node(net.Settings(), event)
def changed(): node.set_shared([], [], screens.shared()); say(ev="state", on=screens.settings["share_screen"], viewer=(screens.viewer or {}).get("picture"), input=(screens.viewer or {}).get("input"))
screens = stream.Screens(node, node.settings, os.path.join(T, "stream"), changed); node.on_screen = screens.serve; node.start(); say(ev="ready", id=node.id)
for line in sys.stdin:
    what = json.loads(line)["do"]
    if what == "share": screens.set_share(True)
    elif what == "unshare": screens.set_share(False)
    elif what == "stop": screens.stop_viewer()
    elif what == "kill": screens.host.child.proc.kill()
    elif what in ("watch", "control"): screens.set_control(what == "control")
    elif what == "mute": screens._no_sound = lambda: "There's no sound, because it has no speakers."
    elif what == "sound": del screens._no_sound
    elif what == "quit": break
screens.quit(); os._exit(0)
