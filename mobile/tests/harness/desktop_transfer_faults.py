"""File transfers that survive trouble, between two WinLink desktop nodes on this computer:
- the network drops for longer than the old retry budget (all connections cut, new ones refused):
  the transfer pauses ("waiting for ... to come back") and finishes intact once it's back;
- the receiver hasn't room for the whole batch: it says so up front (once), the sender pauses,
  and everything arrives once space is freed;
- the receiver's disk fills up mid-file: the sender pauses, and resumes from where it stopped.
The receiver's downloads are on a small disk (a RAM disk on Linux CI, a disk image on a Mac).

  python desktop_transfer_faults.py <temp folder> <small disk mount point (~80 MB, empty)>"""
import hashlib, importlib, os, socket, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src"))
T, SMALL = sys.argv[1], sys.argv[2]
os.environ["LINK_NO_BEACON"] = "1"
import net
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name, info, flush=True)

def until(f, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if f(): return True
        time.sleep(0.1)
    return False

# ---- a relay from A to B that can be cut, and slowed down
class Relay:
    def __init__(self, port, target, rate):
        self.target, self.rate, self.down, self.conns = target, rate, False, []
        self.srv = socket.socket(); self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port)); self.srv.listen(32)
        threading.Thread(target=self.accept, daemon=True).start()
    def accept(self):
        while True:
            c, _ = self.srv.accept()
            if self.down:
                c.close(); continue                          # "Wi-Fi is gone": nothing gets through
            try:
                u = socket.create_connection(("127.0.0.1", self.target))
            except OSError:
                c.close(); continue
            self.conns += [c, u]
            for a, b in ((c, u), (u, c)):
                threading.Thread(target=self.pump, args=(a, b), daemon=True).start()
    def pump(self, a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d or self.down: break
                b.sendall(d)
                time.sleep(len(d) / self.rate)
        except OSError:
            pass
        for s in (a, b):
            try: s.close()
            except OSError: pass
    def cut(self):
        self.down = True
        for s in self.conns:
            try: s.shutdown(socket.SHUT_RDWR); s.close()
            except OSError: pass
        self.conns = []
    def restore(self):
        self.down = False

def make(home, port, probe, name, downloads):
    os.environ.update(LINK_HOME=home, LINK_PORT=str(port), LINK_PROBE_PORT=str(probe), LINK_NAME=name,
                      LINK_DOWNLOADS=downloads)
    mod = importlib.reload(net)
    events = []
    n = mod.Node(mod.Settings(), lambda kind, *a: events.append((kind, a)))
    n.start()
    time.sleep(0.8)
    return n, events

A, ea = make(T + "/A", 52001, 52002, "ZZ Xfer A 7731", T + "/A-dl")
B, eb = make(T + "/B", 52003, 52004, "ZZ Xfer B 7731", SMALL)
net.SPACE_MARGIN = 1 << 20                    # this small disk: keep just 1 MB free
net.LINK_RETRY, net.SPACE_RETRY = 2, 2        # retry sooner than in real life, so the test is quick
relay = Relay(52005, 52003, rate=12 << 20)    # A reaches B only through the relay (12 MB/s)
info = A._probe("127.0.0.1", 52003); A._seen(info, "127.0.0.1")
pB = A.peers[info["id"]]; pB.port = 52005
A.connect(pB, manual=True)
for _ in range(100):
    q = B.peers.get(A.id)
    if q and q.incoming: B.answer(q, True); break
    time.sleep(0.05)
check("paired", until(lambda: pB.control and B.peers[A.id].control, 5))

def make_file(name, mb):
    p = os.path.join(T, name); data = os.urandom(mb << 20); open(p, "wb").write(data)
    return p, hashlib.sha256(data).hexdigest()

def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()

def batch_of(n):
    return next(b for b in list(A.batches.values()) if b.direction == "out" and b.name == n)

def received(name):
    return os.path.join(SMALL, name)

# ---- 1. the network drops for 100 s (longer than the old ~1 minute of retries), then comes back
src, digest = make_file("holiday.mov", 40)
A.send_paths(pB, [src])
until(lambda: any(t.done > (10 << 20) for b in A.batches.values() for t in b.transfers), 20)
relay.cut()
t0 = time.time()
paused = until(lambda: "come back" in (batch_of("holiday.mov").error or ""), 60)
check("Wi-Fi gone: the transfer pauses, not fails", paused and batch_of("holiday.mov").state == "active",
      batch_of("holiday.mov").error)
time.sleep(max(0, 100 - (time.time() - t0)))
check("still waiting after 100 s", batch_of("holiday.mov").state == "active", batch_of("holiday.mov").error)
relay.restore()
done = until(lambda: batch_of("holiday.mov").state != "active", 90)
check("back: it finishes", batch_of("holiday.mov").state == "done", batch_of("holiday.mov").error)
resumed = batch_of("holiday.mov").transfers[0].resumed_at
check("the file arrived intact", os.path.exists(received("holiday.mov")) and sha(received("holiday.mov")) == digest)
check("it resumed where it stopped (not from the start)", resumed > (5 << 20), f"resumed at {resumed >> 20} MB")   # less what was in flight
os.remove(received("holiday.mov"))

# ---- 2. not enough room for the whole batch: said up front, paused, continues once space is freed
free = net.shutil.disk_usage(SMALL).free
filler = os.path.join(SMALL, "filler.bin"); open(filler, "wb").write(b"\0" * (free - (30 << 20)))   # leave 30 MB
files = [make_file(f"scan{i}.pdf", 15) for i in range(3)]                                          # needs 45 MB
A.send_paths(pB, [p for p, _ in files])
name = next(b.name for b in A.batches.values() if b.direction == "out" and b.name != "holiday.mov")
ok = until(lambda: "room" in (batch_of(name).error or ""), 20)
check("not enough room for the batch: the sender pauses", ok and batch_of(name).state == "active", batch_of(name).error)
check("nothing half-sent first (the whole batch is checked)", not os.path.exists(received("scan0.pdf")))
warnings = [a[0] for k, a in eb if k == "notice" and "Free up" in a[0]]
check("the receiver is told what to free up", len(warnings) == 1, warnings)
time.sleep(5)
check("told once, not on every retry", len([1 for k, a in eb if k == "notice" and "Free up" in a[0]]) == 1)
os.remove(filler)
until(lambda: batch_of(name).state != "active", 60)
check("space freed: everything arrives", batch_of(name).state == "done"
      and all(sha(received(os.path.basename(p))) == d for p, d in files), batch_of(name).error)
for p, _ in files:
    os.remove(received(os.path.basename(p)))

# ---- 3. the disk fills up mid-file: paused, then resumes from where it stopped
src, digest = make_file("backup.zip", 40)
A.send_paths(pB, [src])
until(lambda: any(t.done > (8 << 20) and t.name == "backup.zip" for b in A.batches.values() for t in b.transfers), 20)
free = net.shutil.disk_usage(SMALL).free
open(filler, "wb").write(b"\0" * (free - (2 << 20)))                # something else takes the space
ok = until(lambda: "room" in (batch_of("backup.zip").error or ""), 30)
check("disk full mid-file: the sender pauses", ok and batch_of("backup.zip").state == "active", batch_of("backup.zip").error)
time.sleep(4)
os.remove(filler)
until(lambda: batch_of("backup.zip").state != "active", 60)
check("space freed: it finishes intact", batch_of("backup.zip").state == "done"
      and sha(received("backup.zip")) == digest, batch_of("backup.zip").error)
resumed = batch_of("backup.zip").transfers[0].resumed_at
check("it resumed where it stopped (not from the start)", resumed > (4 << 20), f"resumed at {resumed >> 20} MB")   # less what was in flight

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
