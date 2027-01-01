#!/usr/bin/env python3
"""A stand-in for Moonlight: started like it, it reads the settings file WinLink wrote, asks the sending program for its list with the
certificate from there (so a mistake in any of it shows), and then says what the real one says. It draws nothing.

FAKE_VIEW: "" (works), "crash" (dies drawing with Vulkan, works with Metal), "blind" (no picture ever comes), "refused" (says so), "no screen" (the other side can't capture), "short" (ends by itself)."""
import glob, os, re, signal, ssl, sys, tempfile, time, http.client, xml.etree.ElementTree as ET

if "--help" in sys.argv:
    print("Usage: moonlight stream [options] <host> \"<app>\"\n" + "\n".join("  --" + o for o in (
        "resolution <WIDTHxHEIGHT>", "fps <FPS>", "bitrate <KBPS>", "video-codec <codec>", "yuv444", "no-yuv444", "absolute-mouse", "no-absolute-mouse", "capture-system-keys <when>",
        "display-mode <mode>", "quit-after", "no-quit-after", "keep-awake", "no-audio-on-host", "game-optimization", "no-game-optimization", "no-mute-on-focus-loss", "packet-size <size>"))); sys.exit()
assert sys.argv[1] == "stream" and os.path.exists("portable.dat"), sys.argv
address, app, options = sys.argv[2], sys.argv[3], dict(zip(sys.argv, sys.argv[1:] + [""]))
t0, kind = time.time(), os.environ.get("FAKE_VIEW", "")
def say(text): print(f"00:00:{int(time.time() - t0):02d} - {text}", flush=True)
ini = open(max(glob.glob("*/Moonlight.ini"), key=os.path.getmtime), encoding="utf-8").read()
def value(key):
    v = re.search(rf"^{re.escape(key)}=(.*)$", ini, re.M)[1]; m = re.fullmatch(r'"?@ByteArray\((.*)\)"?', v, re.S); return m[1].replace("\\n", "\n").replace('\\"', '"') if m else v.strip('"')
with tempfile.TemporaryDirectory() as t:
    for n in ("certificate", "key"): open(os.path.join(t, n), "w").write(value(n))
    tls = ssl.create_default_context(cadata=value("1\\srvcert")); tls.check_hostname = False; tls.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0); tls.load_cert_chain(os.path.join(t, "certificate"), os.path.join(t, "key"))
host, port = address.rsplit(":", 1); assert value("1\\localaddress") == host and value("1\\localport") == port, (address, ini)
c = http.client.HTTPSConnection(host, int(port) - 5, context=tls, timeout=5); c.request("GET", f"/applist?uniqueid={value('uniqueid')}"); names = [a.text for a in ET.fromstring(c.getresponse().read()).iter("AppTitle")]
if app not in names: say(f"Qt Warning: Failed to find application: {app} (there are {names})"); sys.exit(1)
if kind == "crash" and "renderer=2" not in ini: say("SDL Info (0): Using Vulkan renderer"); os.kill(os.getpid(), signal.SIGSEGV if hasattr(signal, "SIGSEGV") else signal.SIGABRT)
going = [True]
signal.signal(signal.SIGTERM, lambda *_: going.clear())
if kind == "refused": say("Qt Critical: Failed to connect to " + address)
if kind == "no screen": say('Qt Info: Launch response: "<root status_code=\\"503\\">"'); say("Qt Critical: Host returned error: Failed to initialize video capture/encoding. Is a display connected and turned on? (Error 503)")
if kind in ("blind", "refused", "no screen"):
    while going: time.sleep(0.05)
    sys.exit()
say(f"SDL Info (0): Video stream is {options['--resolution']}x{options['--fps']} (format 0x100)"); say("SDL Info (0): Received first video packet after 100 ms")
open("seen.txt", "w", encoding="utf-8").write(" ".join(sys.argv[1:]))
while going and not (kind == "short" and time.time() - t0 > 1): time.sleep(0.05)
say("""SDL Info (0):
Global video stats
------------------
Incoming frame rate from network: 59.90 FPS
Decoding frame rate: 59.90 FPS
Rendering frame rate: 59.80 FPS
Host processing latency min/max/average: 2.1/9.0/3.5 ms
Frames dropped by your network connection: 0.10%
Frames dropped due to network jitter: 0.20%
Average network latency: 2 ms (variance: 1 ms)
Average decoding time: 4.10 ms
Average frame queue delay: 0.10 ms
Average rendering time (including monitor V-sync latency): 2.00 ms""")
