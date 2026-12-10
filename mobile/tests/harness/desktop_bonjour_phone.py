"""A computer finds a phone that announces itself only with Bonjour (as WinLink on phones does), even
when the phone can't connect to the computer: a stand-in phone on this computer publishes
_winlink._tcp and answers "who are you?" like the app. Checks that the computer lists it, keeps it
while it's there, connects to it itself once paired, and lets it go when it leaves.

  python desktop_bonjour_phone.py <temp folder>"""
import json, os, socket, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src"))
T = sys.argv[1]
os.environ.update(LINK_NO_BEACON="1", LINK_HOME=T + "/A", LINK_PORT="52011", LINK_PROBE_PORT="52011",
                  LINK_NAME="ZZ Bonjour PC 7731", LINK_DOWNLOADS=T + "/A-dl")
import net
from zeroconf import ServiceInfo, Zeroconf
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name, info, flush=True)

def until(f, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if f(): return True
        time.sleep(0.1)
    return False

# ---- a stand-in phone: answers probes like the app; counts other connections (the computer dialing)
class Phone:
    def __init__(self, ident):
        self.id, self.answering, self.dials = ident, True, 0
        self.srv = socket.socket(); self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0)); self.srv.listen(8); self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()
    def serve(self):
        while True:
            c, _ = self.srv.accept()
            threading.Thread(target=self.one, args=(c,), daemon=True).start()
    def one(self, c):
        try:
            if not self.answering:
                return
            c.settimeout(5)
            hello = json.loads(c.makefile("rb").readline())
            if hello.get("type") == "probe":
                c.sendall((json.dumps({"app": "link", "id": self.id, "name": "ZZ Pixel 7731", "os": "android",
                                       "port": self.port}) + "\n").encode())
            else:
                self.dials += 1
        except (OSError, ValueError):
            pass
        finally:
            c.close()

A = net.Node(net.Settings(), lambda kind, *a: None)
A.start()
threading.Thread(target=A._bonjour, daemon=True).start()     # what start() runs outside tests
pid = net.secure.new_id() if hasattr(net.secure, "new_id") else "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
phone = Phone(pid)
zc = Zeroconf(interfaces=["127.0.0.1"])
svc = ServiceInfo("_winlink._tcp.local.", f"ZZ Pixel 7731 {pid[:6]}._winlink._tcp.local.",
                  addresses=[socket.inet_aton("127.0.0.1")], port=phone.port,
                  properties={"id": pid, "name": "ZZ Pixel 7731", "os": "android", "port": str(phone.port)})
zc.register_service(svc)

check("the computer lists the phone", until(lambda: pid in A.peers and A.peers[pid].nearby, 20),
      [(p.name, p.nearby) for p in A.peers.values()])
time.sleep(12)                                              # longer than a device counts as there (8 s)
check("and keeps it while it's there", pid in A.peers and A.peers[pid].nearby)

# a paired phone: the computer connects from its side
peer = A.peers[pid]
A.save_key(peer, os.urandom(32))
check("paired: the computer connects to the phone itself", until(lambda: phone.dials > 0, 20), phone.dials)

# something else announcing the phone's name but answering as another device isn't taken for it
phone.id = "f" * 32
A.peers[pid].addrs.clear()
time.sleep(10)
check("an answer from another device isn't taken for the phone", not A.peers[pid].nearby)
phone.id = pid

# the phone leaves (stops answering, Bonjour says goodbye): it isn't there any more
phone.answering = False
zc.unregister_service(svc)
check("phone gone: no longer shown as nearby", until(lambda: not A.peers[pid].nearby, 20))
zc.close()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
