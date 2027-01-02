"""The Android app for real: installed on an emulator, paired with a WinLink running on this machine, every tab opened
and things made to change (pairing, files, the clipboard, a lost connection) while the screen is filmed. It has to show
what happens and not crash; the films and pictures are for looking at the motion.

  python android_app.py <app.apk> <folder for films and pictures>

Needs a booted emulator or phone that adb sees, with its animations on. An emulator reaches this machine as 10.0.2.2."""
import os, re, subprocess, sys, tempfile, threading, time
import xml.etree.ElementTree as ET

APK, OUT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
LINK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src", "link.py")
APP = "local.winlink"
os.makedirs(OUT, exist_ok=True)
T = tempfile.mkdtemp()
results = []

def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, info if not ok else "", flush=True)
    if not ok: picture("FAIL " + name)

# ---------------------------------------------------------------- the phone
def adb(*args, timeout=60):
    try:
        return subprocess.run(["adb", *args], capture_output=True, timeout=timeout).stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return ""

def sh(cmd, timeout=60): return adb("shell", cmd, timeout=timeout)

def picture(name):
    png = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True, timeout=60).stdout
    with open(os.path.join(OUT, re.sub(r"[^\w-]+", "-", name) + ".png"), "wb") as f: f.write(png)

class On:                                       # something on the screen
    def __init__(self, n):
        self.text, self.what, self.type = n.get("text") or "", n.get("content-desc") or "", n.get("class") or ""
        x0, y0, x1, y1 = map(int, re.findall(r"-?\d+", n.get("bounds")))
        self.x, self.y, self.top, self.bottom, self.width = (x0 + x1) // 2, (y0 + y1) // 2, y0, y1, x1 - x0

def screen():
    for _ in range(6):
        xml = adb("exec-out", "uiautomator", "dump", "/dev/tty", timeout=40)
        m = re.search(r"<\?xml.*</hierarchy>", xml, re.S)
        if m:
            there = [On(n) for n in ET.fromstring(m.group()).iter("node")]
            slow = next((n.text for n in there if "isn't responding" in n.text), None)
            if slow:                            # (a slow machine. The phone's own launcher: out of the way with it; WinLink itself: give it time)
                tap(next((n for n in there if n.text == ("Wait" if "WinLink" in slow else "Close app")), None)); time.sleep(1.5); continue
            return there
        time.sleep(0.6)
    return []

def find(text, lowest=False, kind=""):
    hits = [n for n in screen() if (text.lower() in n.text.lower() or text.lower() in n.what.lower()) and kind in n.type and n.bottom > n.top]
    exact = [n for n in hits if text.lower() in (n.text.lower(), n.what.lower())]
    hits = exact or hits
    return (max(hits, key=lambda n: n.y) if lowest else hits[0]) if hits else None

def wait(text, seconds=25, **kw):
    end = time.time() + seconds
    while time.time() < end:
        n = find(text, **kw)
        if n: return n
        time.sleep(0.4)
    return None

def tap(n): sh(f"input tap {n.x} {n.y}") if n else None

def scroll(by): sh(f"input swipe 540 {1500 if by > 0 else 800} 540 {1500 - by if by > 0 else 800 - by} 260"); time.sleep(0.7)

def tab(name):
    n = find(name, lowest=True)
    tap(n)
    return n

class Film:
    """What the screen shows while something happens."""
    def __init__(self, name): self.name = name
    def __enter__(self):
        self.p = subprocess.Popen(["adb", "shell", "screenrecord", "--bit-rate", "12000000", "--time-limit", "60", f"/sdcard/{self.name}.mp4"])
        time.sleep(1.2)
        return self
    def __exit__(self, *_):
        time.sleep(0.8)
        sh("pkill -INT screenrecord"); self.p.wait(20); time.sleep(0.6)
        adb("pull", f"/sdcard/{self.name}.mp4", os.path.join(OUT, self.name + ".mp4"), timeout=90)

# ---------------------------------------------------------------- the computer
env = {**os.environ, "LINK_HOME": os.path.join(T, "pc"), "LINK_NAME": "Studio PC", "LINK_DOWNLOADS": os.path.join(T, "downloads"), "WINLINK_HEADLESS": "1", "PYTHONUTF8": "1"}
os.makedirs(env["LINK_DOWNLOADS"])
pc_log = open(os.path.join(OUT, "computer.log"), "w")
subprocess.Popen([sys.executable, LINK, "daemon", "--verbose"], env=env, stdout=pc_log, stderr=pc_log)

def pc(*args, timeout=60):
    r = subprocess.run([sys.executable, LINK, *args], env=env, capture_output=True, text=True, timeout=timeout)
    return r.stdout + r.stderr

def until(f, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        r = f()
        if r: return r
        time.sleep(0.5)
    return None

# ---------------------------------------------------------------- go
until(lambda: "WinLink started" in open(os.path.join(OUT, "computer.log")).read(), 30); time.sleep(1.5)     # (a command sent before that starts a second one)
check("WinLink runs on the computer", until(lambda: "Devices" in pc("status") or "No devices" in pc("status")), pc("status"))
online = lambda: re.search(r"Active default network: \d+", sh("dumpsys connectivity"))                       # (now and then an emulator starts without its Wi-Fi)
if not until(online, 40): print("the emulated phone has no network: its Wi-Fi off and on again", flush=True); sh("svc wifi disable"); time.sleep(3); sh("svc wifi enable"); print("then:", until(online, 60), flush=True)
adb("uninstall", APP)
print(adb("install", "-g", APK, timeout=180).strip())
for s in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"): sh(f"settings put global {s} 1")
sh("logcat -c")
sh(f"monkey -p {APP} -c android.intent.category.LAUNCHER 1")
check("the app opens", wait("your computers", 60))
time.sleep(2); picture("1-start")

def connected(): return "connected (" in pc("status")
def accept():
    m = until(lambda: re.search(r'winlink accept "([^"]+)"', pc("status")), 30)
    if m: print(pc("accept", m.group(1)).strip())
    return m

there = wait("Pair  →", 20)                             # the computer shows up by itself, as at home
if not there:                                           # or by its address
    scroll(900); scroll(900)
    tap(wait("100.101.102.103")); time.sleep(0.8)
    sh("input text 10.0.2.2:50555"); time.sleep(0.5)
    sh("input keyevent 111"); time.sleep(1)             # (the keyboard away: it's over the button)
    there = find("Connect", lowest=True)
with Film("pairing"):
    tap(there)
    shown = wait("Pairing", 20); time.sleep(1.5); picture("2-pairing")
    m = accept()
    on = until(connected, 30); time.sleep(2.5)
check("it asks to pair, with a code", shown and m)
check("once allowed, it's connected", on and wait("Connected ·", 10), pc("status"))
picture("3-connected")

phone = re.search(r"● (.+?)\s{2,}", pc("status"))
phone = phone.group(1).strip() if phone else ""

with Film("tabs"):
    seen = []
    for name, title in (("files", "send anything"), ("clipboard", "one clipboard"), ("sound", "sound, anywhere"), ("settings", "This phone"), ("devices", "your computers")):
        tab(name); time.sleep(0.9); seen.append(bool(find(title))); picture("tab-" + name)
check("every tab opens its page", all(seen), seen)

for i, kb in enumerate((300, 2400, 1200)):               # (an emulator on a busy machine takes in about 100 KB a second)
    with open(os.path.join(T, f"Board files {i + 1}.zip"), "wb") as f: f.write(os.urandom(kb << 10))
# An emulator is behind a router of its own: to the computer, the phone has this machine's address, so files would go to
# the computer itself. For as long as they're sent, that address leads to the emulator.
def files_reach_the_phone(on):
    if not adb("get-serialno").startswith("emulator-"): return
    if on: adb("forward", "tcp:50999", "tcp:50555")
    for ip in subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split():
        if "." in ip: subprocess.run(["sudo", "-n", "iptables", "-t", "nat", "-A" if on else "-D", "OUTPUT", "-p", "tcp", "-d", ip, "--dport", "50555", "-j", "REDIRECT", "--to-ports", "50999"])

tab("files"); time.sleep(0.8)
files_reach_the_phone(True)
with Film("files"):
    for i in (1, 2, 3):
        pc("send", phone, os.path.join(T, f"Board files {i}.zip"), "--no-wait"); time.sleep(1.2)
    picture("4-files-coming")
    done = until(lambda: pc("transfers").count("done") >= 3, 150); time.sleep(1.5)
files_reach_the_phone(False)
check("files sent to it arrive", done, pc("transfers"))
check("and are listed", find("Board files 1.zip"))
picture("5-files")
with Film("remove"):
    for _ in range(3):
        n = find("✕"); tap(n); time.sleep(0.9)
check("finished transfers can be taken off the list", wait("No transfers yet", 8))

tab("clipboard"); time.sleep(0.8)
with Film("clipboard"):
    for t in ("Meeting moved to 4:30", "https://example.com/board", "The code for the door is 2240"):
        pc("clip", t); time.sleep(1.3)
    got = find("Meeting moved"); picture("6-clipboard")
    sw = next((n for n in screen() if "Switch" in n.type or n.what == "switch"), None)
    spot = sw or find("Share the clipboard")
    sh(f"input tap {sw.x if sw else 960} {spot.y}"); time.sleep(1.4); picture("7-clipboard-off")
    sh(f"input tap {sw.x if sw else 960} {spot.y}"); time.sleep(1.4)
    tap(find("Clear")); time.sleep(1.2)
check("what's copied on the computer shows up", got)
check("clearing empties the list", wait("Nothing yet", 8))

tab("sound"); time.sleep(0.8)
with Film("sound"):
    for v in ("Smooth", "Low", "75%"): tap(find(v)); time.sleep(0.8)
picture("8-sound")

tab("trackpad"); time.sleep(1.2)
with Film("trackpad"):
    sh("input swipe 300 900 800 1400 700"); sh("input tap 500 1100"); time.sleep(0.5); sh("input swipe 800 800 300 1300 500"); time.sleep(0.6)
picture("9-trackpad")

tab("devices"); time.sleep(0.9)
with Film("lost"):
    tap(find("Disconnect")); time.sleep(2); off = not connected(); picture("10-disconnected")
    tap(wait("Connect  →", 8)); back = until(connected, 20); time.sleep(2)
check("Disconnect and Connect work", off and back, (off, back))

tab("settings"); time.sleep(0.8)
with Film("settings"):
    scroll(1000); scroll(1000); tap(find("Show")); time.sleep(1.4); tap(find("Hide")); time.sleep(1.2)
picture("11-settings")

# Bonjour's answers often get lost over Wi-Fi: a computer is also found by what it tells the whole network all the time
tab("devices"); sh("echo '" + '{"app":"link","id":"' + "5e" * 16 + '","name":"Only Heard PC","os":"windows","port":50555}' + "' | nc -u -w 1 127.0.0.1 50556", timeout=15)
check("a computer that's only heard shows up, ready to pair", wait("Only Heard PC", 8) and wait("Pair", 3))

# ---------------------------------------------------------------- the computer's screen on the phone, with the real Sunshine and Moonlight
# (WINLINK_STREAM: where Sunshine is. DISPLAY: a screen with the four-coloured picture of stream_real.py)
if os.environ.get("WINLINK_STREAM"):
    from PIL import Image
    shown = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "stream_real.py"), os.environ["WINLINK_STREAM"], OUT, "picture"], stdout=subprocess.PIPE, text=True); print("the computer's screen:", shown.stdout.readline().strip(), flush=True)
    front = lambda: "com.limelight.Game" in sh("dumpsys activity activities | grep -E 'ResumedActivity'")
    def colours():
        picture("13-screen"); im = Image.open(os.path.join(OUT, "13-screen.png")).convert("RGB"); w, h = im.size
        near = lambda x, y, want: all(abs(p - q) < 70 for p, q in zip(im.getpixel((int(w * x), int(h * y))), want)); good = near(.3, .2, (220, 30, 30)) and near(.7, .2, (30, 190, 60)) and near(.3, .8, (40, 60, 220)) and near(.7, .8, (240, 220, 40))
        if not good: tap(find("Got it"))        # (Android explains full screen the first time, right across the picture)
        return good
    tab("devices"); time.sleep(0.9); check("no Screen button while nobody shares one", not find("Screen")); print(pc("screen", "share", "on", timeout=100).strip(), flush=True)
    there = wait("Screen", 15); check("the computer's card offers its screen", there)
    with Film("screen"):
        tap(there); desk = wait("Its desktop", 8); time.sleep(0.8); picture("12-screen-choice"); tap(desk)
        check("its screen opens on the phone", until(front, 60), (pc("screen"), [n.text for n in screen()][:20])); right = until(colours, 40)
    check("with the picture that's on the computer", right); check("the computer says who's looking", "is looking at it" in pc("screen"), pc("screen"))
    time.sleep(6); check("it stays", front() and "is looking at it" in pc("screen"), pc("screen"))
    for _ in range(6):                          # as a hand does it: in a full screen the first one only brings the bars back (and here everything is slow)
        if not front(): break
        sh("input swipe 2 500 620 500 120"); time.sleep(1)
    check("going back leaves it", until(lambda: not front(), 15) and wait("your computers", 15)); check("and the computer hears it", until(lambda: "is looking" not in pc("screen"), 20), pc("screen"))
    tap(wait("Screen", 10)); tap(wait("Its desktop", 8)); again = until(front, 60); time.sleep(4); pc("screen", "stop"); check("ended on the computer, it's gone here too, and says why", again and until(lambda: not front(), 15) and wait("closed on", 15)); picture("14-screen-ended")
    shown.kill()

frames = sh(f"dumpsys gfxinfo {APP}")
m = re.search(r"Total frames rendered: (\d+)\s+Janky frames: (\d+) \(([\d.]+)%\)", frames)
print("frames drawn:", m.group(0).replace("\n", ", ") if m else "unknown", "| 90% within", (re.search(r"90th percentile: (\d+ms)", frames) or ["", "?"])[1], flush=True)
log = sh("logcat -d -v brief")
with open(os.path.join(OUT, "phone.log"), "w") as f: f.write(log)
bad = [l for l in log.splitlines() if re.search(r"FATAL EXCEPTION|Fatal signal|E/ReactNativeJS|E/unknown:ReactNative|\[Reanimated\].*(rror|nvariant)", l)]
check("no crash and no errors in its log", not bad and sh(f"pidof {APP}").strip(), bad[:6])
pc("quit")
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
