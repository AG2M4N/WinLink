"""Windows: the one-time set-up (src/stream_setup.py) for real, and a stream from the screen that isn't there. For CI machines only:
it installs drivers, changes the firewall and the desktop, and takes it all away again.

  python win_screen.py <bin/stream> <folder for logs>"""
import json, logging, os, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
os.environ["WINLINK_STREAM"] = os.path.abspath(sys.argv[1]); OUT = os.path.abspath(sys.argv[2]); os.makedirs(OUT, exist_ok=True)
import sound, stream, stream_host, stream_pair, stream_setup as setup, stream_view
logging.basicConfig(level=logging.DEBUG, format="      %(message)s", stream=sys.stdout)
results = []
def check(name, ok, info=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, info, flush=True); return bool(ok)
def until(f, t):
    end = time.time() + t
    while time.time() < end:
        if f(): return True
        time.sleep(0.1)
    return False
extra = lambda: next((m for m in setup.monitors() if m["extra"]), None); own = lambda: next((m for m in setup.monitors() if not m["extra"] and m["on"]), None)
def stuck():                                    # (a window of Windows' that waits for somebody)
    from PIL import ImageGrab
    for seconds in (40, 30, 60):
        time.sleep(seconds)
        if going[0]: ImageGrab.grab().save(os.path.join(OUT, f"stuck{seconds}.png")); print(f"STUCK after {seconds} s more:\n", open(os.path.join(setup.folder(), "setup.log"), encoding="utf-8").read(), flush=True)
        else: return
    for d in (r"C:\Windows\INF\setupapi.dev.log",): print("".join(open(d, encoding="utf-8", errors="replace").readlines()[-60:]), flush=True)
    os._exit(1)
going = [True]; threading.Thread(target=stuck, daemon=True).start()
program = stream.program("sunshine")
# (stands in for WinLink.exe: somebody has clicked No when Windows asked about it)
setup.ITSELF = r"C:\Windows\System32\notepad.exe"; rule = lambda *a: subprocess.run(["netsh", "advfirewall", "firewall", *a], capture_output=True, text=True).stdout; rule("add", "rule", "name=Notepad", "dir=in", "action=block", f"program={setup.ITSELF}")
rule("add", "rule", "name=Only at home", "dir=in", "action=allow", "profile=private", r"program=C:\Windows\explorer.exe"); check("a No to Windows' question counts as closed, and so does a Yes for private networks only", not setup.firewall_open(setup.ITSELF) and not setup.firewall_open(r"C:\Windows\explorer.exe")); rule("delete", "rule", "name=Only at home")
known = setup._keys(r"SOFTWARE\Microsoft\SystemCertificates\TrustedPublisher\Certificates"); print("before:", setup.state(program), setup.monitors(), list(setup._sounds()), flush=True); before = own(); silent = not setup.has_sound(); print("this PC has", "no sound" if silent else "sound", flush=True)
began = time.time(); code = setup.main("install", setup.my_sid()); print(open(os.path.join(setup.folder(), "setup.log"), encoding="utf-8").read()); going[0] = False; check("one set-up for everything", code == 0, f"{code}, {time.time() - began:.1f} s")
now = setup.state(program); check("it's all there", all(now[k] for k in ("firewall", "screen", "pads", "sound")) and now["speaker"] is None, now); check("WinLink itself can be reached, from your own networks only", setup.firewall_open(setup.ITSELF) and "LocalSubnet" in rule("show", "rule", "name=WinLink"), rule("show", "rule", "name=WinLink")); check("and the extra screen is off", until(lambda: not extra(), 10), setup.monitors())
there = lambda: [s.name for s in setup._sounds()]; check("nobody looks: no new speaker to be seen", not silent or not there(), there())
# The silent speaker, which a PC without speakers and without Steam needs
began = time.time(); speaker = setup.Speaker(); check("it's there when somebody does", there() == ["WinLink"] and setup.silent_speaker(), f"{time.time() - began:.1f} s, {list(setup._sounds())}"); tape = os.path.join(OUT, "heard.raw")
com = setup._Com(); com.choose(setup.silent_speaker(), 1); check("the default speaker can be read and chosen", com.defaults().get((0, 1), "").lower() == setup.silent_speaker().lower(), com.defaults())
def through(what):                              # a tone through it, recorded on its way out
    t = sound.play(OUT, 8); time.sleep(1); said = sound.record(tape, 5); t.join(20); w = sound.whole(tape) if os.path.exists(tape) else {"seconds": 0, "jumps": None}; print(f"      {what}: {w}, {said}", flush=True); return w
sound.record(tape, .1); w = through("quiet"); check("what's played into it is whole", w["seconds"] > 4 and w["jumps"] == 0, w)
busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(os.cpu_count())]; w = through("with a processor that has no time"); [b.kill() for b in busy]; check("also while something else takes the whole processor", w["seconds"] > 4 and w["jumps"] is not None and w["jumps"] <= 3, w)
speaker.proc.kill(); began = time.time(); check("its helper ends hard: it's gone, and nothing stays behind", until(lambda: not there(), 15), f"{time.time() - began:.1f} s, {there()}")
again = time.time(); check("doing it twice changes nothing", setup.main("install", setup.my_sid()) == 0 and setup.device() == r"ROOT\DISPLAY\0000", f"{setup.device()}, {time.time() - again:.1f} s"); until(lambda: not extra(), 10)
# (the first time after Windows has started, pnputil says "not connected" and the task's second step has to do it: only that one, here)
import html, re; steps = re.findall(r"<Command>(.*?)</Command>\s*<Arguments>(.*?)</Arguments>", subprocess.run(["schtasks", "/query", "/tn", setup.TASK_ON, "/xml"], capture_output=True, text=True).stdout, re.S); cmd, args = map(html.unescape, steps[-1])
held = open(os.path.join(setup.folder(), "in-use"), "w"); alone = subprocess.Popen(f'"{cmd}" {args}'); came = until(extra, 40); held.close(); check("the extra screen also comes right after Windows has started", came and len(steps) == 2, steps); check("and goes", until(lambda: not extra(), 15)); alone.wait(20)
trusted = setup._keys(r"SOFTWARE\Microsoft\SystemCertificates\TrustedPublisher\Certificates"); check("nobody is trusted more than before", trusted == known, (known, trusted))

sizes, rates = [(1600, 1000)], [75]
try:
    began = time.time(); check("it comes when it's needed", setup.screen_on(sizes, rates), f"{time.time() - began:.1f} s, {setup.monitors()}")
    host = stream_host.Sunshine(program, os.path.join(OUT, "home", "host")); host.start("ZZ Test PC"); which = setup.extra_id(host._log()); check("Sunshine sees it", which, which)
    speaker = setup.Speaker(); began = time.time(); ok = setup.arrange(sizes[0], rates[0], True); host.start("ZZ Test PC", [], output_name=which); check("and can be told to send it", ok and host.running, f"{time.time() - began:.1f} s")
    me = stream_pair.Identity(os.path.join(OUT, "home", "me")); server = stream_pair.Server("127.0.0.1", host.port, me); threading.Thread(target=lambda: host.let_in("1234", "ZZ Laptop"), daemon=True).start(); cert = server.pair("1234"); server = stream_pair.Server("127.0.0.1", host.port, me, cert)
    view = stream_view.Moonlight(stream.program("moonlight"), os.path.join(OUT, "home", "view"), me); view.remember([{"id": server.info()["id"], "name": "ZZ Test PC", "address": "127.0.0.1", "port": host.port, "cert": cert}])
    view.start(f"127.0.0.1:{host.port}", "Desktop", {"w": 1600, "h": 1000, "hz": 75, "kbit": 12000, "codec": "h264", "window": True}, sound.into(tape)); check("a stream of it", until(lambda: view.report().get("shown"), 30), view.report()); time.sleep(3)
    sound.play(OUT).join(20)
    e = extra(); check("in the other computer's size and rate", e and (e.get("w"), e.get("h"), e.get("hz")) == (1600, 1000, 75), setup.monitors()); check("the PC's own screen is dark meanwhile", own() is None, setup.monitors())
    was = setup.scale(e["name"]); now = setup.scale(e["name"], 175); check("what's on it can be as large as elsewhere", now and now >= 125 and setup.scale(e["name"]) == now, (was, now, setup.scale(e["name"]))); setup.scale(e["name"], 100)
    from PIL import ImageGrab
    ImageGrab.grab().save(os.path.join(OUT, "extra.png")); view.stop(); print("how it went:", view.report(), flush=True); h = sound.heard(tape); check("its sound comes along, though this PC has no speakers", h["seconds"] > 3 and abs(h["db"] + 20) < 3, h); os.remove(tape)
    import ctypes; ctypes.windll.user32.ChangeDisplaySettingsExW(None, None, None, 0, None); time.sleep(1.5); e = extra(); check("a game leaves full screen: it stays as it is", e and (e.get("w"), e.get("h"), e["main"]) == (1600, 1000, True) and own() is None, setup.monitors())
    began = time.time(); host.stop(); setup.screen_off(); check("afterwards its own screen is as it was", until(lambda: own() and (own()["w"], own()["h"]) == (before["w"], before["h"]), 15), f"{time.time() - began:.1f} s, {setup.monitors()}")
    check("and the extra one is gone", not extra() and own()["main"], setup.monitors())
    speaker.close(); check("nobody looks any more: the speaker goes too", until(lambda: not there(), 10), there())
    # The other way: its own screen stays on beside it, because its sound comes from there
    setup.screen_on(sizes, rates); ok = setup.arrange(sizes[0], rates[0], False); check("beside its own, touching at a corner", ok, setup.monitors()); host.start("ZZ Test PC", [], output_name=which); pad = subprocess.Popen(["notepad.exe"]); time.sleep(2)
    view.start(f"127.0.0.1:{host.port}", "Desktop", {"w": 1600, "h": 1000, "hz": 75, "kbit": 12000, "codec": "h264", "window": True}); until(lambda: view.report().get("shown") and extra().get("w") == 1600, 30); n = setup.gather(); time.sleep(1); print("gathered", n, setup.monitors(), view.report(), flush=True)
    import ctypes; r = (ctypes.c_long * 4)(); w = ctypes.windll.user32.FindWindowW("Notepad", None); ctypes.windll.user32.GetWindowRect(w, r); check("its own screen stays on, and its windows come over", own() and extra()["main"] and w and 0 <= (r[0] + r[2]) // 2 < 1600 and 0 <= (r[1] + r[3]) // 2 < 1000, (n, list(r), setup.monitors()))
    ctypes.windll.user32.SetCursorPos(1599, 500); [ctypes.windll.user32.mouse_event(1, 40, 0, 0, 0) for _ in range(20)]; pt = (ctypes.c_long * 2)(); ctypes.windll.user32.GetCursorPos(pt); check("the pointer can't slip off at the edge", pt[0] < 1600, list(pt))
    pad.kill(); subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True); view.stop(); host.stop(); setup.screen_off(); check("and everything is as before", until(lambda: own() and own()["main"] and not extra(), 15), setup.monitors())
    # What a program without administrator rights may do: start those two tasks, and nothing else with them
    plain = lambda *c: subprocess.run(["runas", "/trustlevel:0x20000", subprocess.list2cmdline(c)], capture_output=True, text=True)
    plain("schtasks", "/run", "/tn", setup.TASK_ON); check("no administrator needed to switch it on", until(extra, 15), setup.monitors()); plain("schtasks", "/run", "/tn", setup.TASK_OFF); check("or off", until(lambda: not extra(), 15), setup.monitors())
    # Closed and opened again in the same moment, several times: the last one's task must not switch the new one off
    gone = []
    for i in range(5):
        setup.screen_on(sizes, rates); time.sleep([2.5, .8, .4, 1.6, 0][i]); setup.screen_off(); began = time.time(); came = setup.screen_on(sizes, rates); time.sleep(3); gone.append((came, bool(extra()), f"{time.time() - began - 3:.1f} s")); setup.screen_off()
    check("closed, and opened again at once: it stays", all(a and b for a, b, _ in gone), gone); until(lambda: own() and not extra(), 15)
    # WinLink is gone in the middle of it, without a chance to tidy up
    crash = subprocess.Popen([sys.executable, "-c", f"import sys, os, time; sys.path.insert(0, {os.path.dirname(os.path.abspath(setup.__file__))!r}); import stream_setup as s; s.screen_on({sizes}, {rates}); s.arrange({sizes[0]}, {rates[0]}); print('on', flush=True); time.sleep(60)"], stdout=subprocess.PIPE, text=True); crash.stdout.readline(); time.sleep(2)
    dark = own() is None and extra(); crash.kill(); began = time.time(); check("WinLink crashes: the PC's own screen comes back by itself", dark and until(lambda: own() and own()["main"] and not extra(), 20), f"{time.time() - began:.1f} s, {setup.monitors()}")
    plain("schtasks", "/delete", "/f", "/tn", setup.TASK_ON); time.sleep(3); check("but the task itself can't be changed", subprocess.run(["schtasks", "/query", "/tn", setup.TASK_ON], capture_output=True).returncode == 0)
except Exception:                               # noqa: BLE001
    import traceback; traceback.print_exc(); results.append(False)
finally:
    try: view.stop()
    except NameError: pass
    host.stop()
two = subprocess.run([sys.executable, os.path.join(HERE, "stream_two.py"), os.path.join(OUT, "two"), sys.argv[1]], env={**os.environ, "WANT": "1600x1000x75"}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240); print("\n".join(l for l in two.stdout.splitlines() if l.startswith(("PASS", "FAIL", "the ", "this "))), "\n.....\n", two.stdout[-9000:] if two.returncode else "", two.stderr[-1500:]); check("one click: the whole way, in the other computer's size", two.returncode == 0)
code = setup.main("remove", setup.my_sid()); left = setup.state(program); check("all of it can be taken away again", code == 0 and not left["firewall"] and not left["screen"] and setup.device() is None and not os.path.exists(setup.folder()), (code, left, setup.device())); check("the speaker's driver too", setup.device(setup.SPEAKER, "MEDIA") is None and "synchronousaudiorouter" not in subprocess.run(["pnputil", "/enum-drivers", "/class", "MEDIA"], capture_output=True, text=True).stdout.lower(), setup.device(setup.SPEAKER, "MEDIA")); check("and its rules", "No rules match" in rule("show", "rule", "name=WinLink"), rule("show", "rule", "name=WinLink"))
rule("add", "rule", "name=Yes", "dir=in", "action=allow", f"program={setup.ITSELF}"); setup.main("install", setup.my_sid()); setup.main("remove", setup.my_sid()); check("what somebody allowed it before stays", setup.firewall_open(setup.ITSELF)); rule("delete", "rule", "name=Yes")
drivers = subprocess.run(["pnputil", "/enum-drivers", "/class", "Display"], capture_output=True, text=True).stdout; check("with its driver", "mttvdd" not in drivers.lower(), drivers[-400:] if "mttvdd" in drivers.lower() else "")
import shutil
for f in ("sunshine.log", "output.log"):
    p = os.path.join(OUT, "home", "host", f)
    if os.path.exists(p): shutil.copy(p, os.path.join(OUT, "extra-" + f))
shutil.rmtree(os.path.join(OUT, "home"), ignore_errors=True)
print(f"{sum(results)}/{len(results)} passed", flush=True); os._exit(0 if all(results) else 1)
