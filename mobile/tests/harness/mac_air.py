"""A Mac's Wi-Fi without pauses (src/stream_air.py): the tool, with a stand-in for ifconfig; what WinLink does with it, with a stand-in
for macOS's launchd; and how the pauses are recognised.

  python mac_air.py               anywhere with bash
  python mac_air.py --for-real    a Mac of GitHub's: the real service is put there with sudo, used and taken away"""
import os, random, shutil, signal, socket, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
import stream_air as air
results = []
def check(name, ok, info=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, "" if ok else info, flush=True)
def until(f, t=5):
    end = time.time() + t
    while time.time() < end:
        if f(): return True
        time.sleep(0.03)
    return False

if "--for-real" in sys.argv:
    def sudo(line): r = subprocess.run(["sudo", "/bin/sh", "-c", line], capture_output=True, text=True); return "" if r.returncode == 0 else r.stderr
    tool = lambda: subprocess.run(["ps", "-axo", "user,command"], capture_output=True, text=True).stdout.count("root             /bin/bash " + air.TOOL)
    there = lambda: subprocess.run(["launchctl", "print", "system/" + air.NAME], capture_output=True).returncode == 0
    check("not there at first", not air.installed() and not there()); said = air.ask("install", sudo); check("put there by the administrator", said == "" and air.installed() and there(), said)
    owners = [os.stat(p).st_uid for p in (air.PLIST, air.TOOL, air.ROOM)]; check("its files are root's, and nobody else can write them", owners == [0, 0, 0] and not any(os.stat(p).st_mode & 0o022 for p in (air.PLIST, air.TOOL, air.ROOM)), owners)
    check("its socket is mine alone", os.stat(air.SOCKET).st_uid == os.getuid() and os.stat(air.SOCKET).st_mode & 0o777 == 0o600, oct(os.stat(air.SOCKET).st_mode))
    said = air.ask("install", sudo); check("once more changes nothing", said == "" and air.installed() and there(), said)
    air._router = lambda: "127.0.0.1"; a = air.Air(); check("nothing runs while no screen is open", a.on and tool() == 0, tool())
    a.hold("x", True); check("a screen opens: macOS starts the tool, as root", until(lambda: tool() == 1), subprocess.run(["ps", "-axo", "user,command"], capture_output=True, text=True).stdout[-600:]); time.sleep(7); check("it stays", tool() == 1, tool())
    a.hold("x", False); check("the screen closes: it's gone", until(lambda: tool() == 0, 3), tool())
    p = subprocess.Popen([sys.executable, "-c", f"import sys, time; sys.path.insert(0, {os.path.dirname(air.__file__)!r}); import stream_air as s; s._router = lambda: '127.0.0.1'; a = s.Air(); a.hold(1, True); time.sleep(60)"])
    check("another WinLink opens one", until(lambda: tool() == 1, 8)); p.kill(); check("and crashes: the tool is gone all the same", until(lambda: tool() == 0, 3), tool())
    said = air.ask("remove", sudo); check("taken away again, without a trace", said == "" and not there() and not any(map(os.path.exists, (air.PLIST, air.TOOL, air.ROOM))), said)
    print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)

T = tempfile.mkdtemp(); LOG, CARD, TOOL = (os.path.join(T, n) for n in ("log", "ifconfig", "tool")); open(LOG, "w").close()
with open(CARD, "w") as f: f.write(f'#!/bin/bash\necho "$*" >> "{LOG}"\n')
with open(TOOL, "w") as f: f.write(air.TOOL_TEXT.replace("/sbin/ifconfig", CARD))
for p in (CARD, TOOL): os.chmod(p, 0o755)
def said(): return open(LOG).read().split("\n")[:-1]
def fresh(): open(LOG, "w").close()

# ---- the tool
t = subprocess.Popen([TOOL], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); t.stdin.write("\n"); t.stdin.flush()
check("a line: off, and it says so", t.stdout.readline() == "off\n" and said() == ["awdl0 down"], said()); t.stdin.close(); t.wait(5); check("the line is cut: on again at once", said() == ["awdl0 down", "awdl0 up"], said()); fresh()
t = subprocess.Popen([TOOL], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); t.stdin.write("\n"); t.stdin.flush(); t0 = time.time(); t.wait(9); check("silence for five seconds: on again", 4 < time.time() - t0 < 7 and said()[-1] == "awdl0 up", (time.time() - t0, said())); fresh()
t = subprocess.Popen([TOOL], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); t.stdin.write("\n"); t.stdin.flush(); t.stdout.readline(); t.send_signal(signal.SIGTERM); t.wait(7); check("ended by macOS: on again", said()[-1] == "awdl0 up", said()); fresh()

# ---- WinLink's side. launchd: accepts each connection and starts the tool for it
air.SOCKET = os.path.join(T, "s"); air.installed = lambda: True; air._router = lambda: "127.0.0.1"
server = socket.socket(socket.AF_UNIX); server.bind(air.SOCKET); server.listen()
def launchd():
    while True:
        try: c, _ = server.accept()
        except OSError: return
        subprocess.Popen([TOOL], stdin=c, stdout=c); c.close()
threading.Thread(target=launchd, daemon=True).start()
a = air.Air(); a.hold("shown", True); check("a screen opens: off", until(lambda: a.off and "awdl0 down" in said()), said()); a.hold("view", True); a.hold("shown", False); time.sleep(1.5); check("another one is still open: it stays off", a.off and "awdl0 up" not in said(), said())
n = len(said()); time.sleep(2.2); check("and is kept off, whatever macOS does", len(said()) >= n + 2, said()); a.hold("view", False); check("the last one closes: on again at once", until(lambda: said()[-1] == "awdl0 up", 1.5) and until(lambda: a._thread is None, 2), said()); fresh()
p = subprocess.Popen([sys.executable, "-c", f"import sys, time; sys.path.insert(0, {os.path.dirname(air.__file__)!r}); import stream_air as s; s.SOCKET = {air.SOCKET!r}; s.installed = lambda: True; s._router = lambda: '127.0.0.1'; a = s.Air(); a.hold(1, True); time.sleep(60)"])
until(lambda: said(), 8); p.kill(); check("WinLink crashes: on again all the same", until(lambda: said()[-1:] == ["awdl0 up"], 3), said()); fresh()
air._router = lambda: None; a.hold("view", True); time.sleep(0.6); check("with a cable it leaves the Wi-Fi alone", not said()); a.hold("view", False); until(lambda: a._thread is None, 3); air._router = lambda: "127.0.0.1"
server.close(); os.unlink(air.SOCKET); told = []; a = air.Air(lambda: told.append(a.state())); a.hold("view", True); check("the service is gone: the page offers it again", until(lambda: told and not told[-1]["on"] and told[-1]["pauses"]), told); a.hold("view", False)

# ---- the one-time question
done = {"there": False, "answer": ""}; air.installed = lambda: done["there"]
def ask(what="install"): time.sleep(0.1); done["there"] = (what == "install") if not done["answer"] else done["there"]; return done["answer"]
air.ask = ask; a = air.Air(); a.set_up(); check("while macOS asks, the page says so", a.state()["asking"]); check("after a yes it's there", until(lambda: not a.asking) and a.on and not a.problem, a.state())
a.set_up("remove"); check("and gone after Undo", until(lambda: not a.asking) and not a.on and not a.problem, a.state()); done["answer"] = "no"; a.set_up(); check("a no is fine too", until(lambda: not a.asking) and not a.on and not a.problem, a.state())
done["answer"] = "something broke"; a.set_up(); check("a failure is said", until(lambda: not a.asking) and a.problem, a.state())
line = air._steps("install"); check("the administrator's line holds together", subprocess.run(["/bin/sh", "-n", "-c", line]).returncode == 0 and subprocess.run(["/bin/sh", "-n", "-c", air._steps("remove")]).returncode == 0 and '"' not in line and "\n" not in line)

# ---- recognising it
random.seed(7); asked = lambda late: [(i / 100, random.uniform(.003, .012) + late(i / 100)) for i in range(250)]
apple = lambda t: max(0, .1 - (t % .524)) if t % .524 < .1 else 0
check("Apple's rhythm is recognised, wherever it begins", all(air._rhythm(asked(lambda t: apple(t + s / 10))) for s in range(6)))
check("also when one pause in between is missed", air._rhythm(asked(lambda t: 0 if 1.0 < t < 1.3 else apple(t))))
check("a quiet Wi-Fi isn't taken for it", air._rhythm(asked(lambda t: 0)) is False)
odd = 0
for _ in range(300):
    at = sorted(random.uniform(0, 2.4) for _ in range(random.randint(3, 7))); odd += bool(air._rhythm(asked(lambda t: .09 if any(0 <= t - x < .06 for x in at) else 0)))
check("nor is one that's just bad (hardly ever)", odd <= 300 * .12, odd); print(f"  ({odd} of 300 bad ones)")
check("without answers there's no telling", air._rhythm([(i / 100, None) for i in range(250)]) is None)
shutil.rmtree(T, ignore_errors=True); print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)
