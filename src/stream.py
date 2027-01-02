"""
Another computer's screen, opened here, and this one's for others. docs/streaming.md says how it all fits together.

Two paired WinLinks talk about it over a connection of its own (kind "screen"), one JSON line at a time:

  who looks                                         whose screen it is
  {"want": "open", "app": "Desktop",
   "screen": {"w", "h", "hz", "scale"}, "mode",
   "link": {"mbit", "stalls", "wifi"}, "tunes",
   "input": {"keys", "pads"},
   "ts": its address on the tailnet}
                                                    {"wait": "..."}                       (what takes a moment)
                                                    {"ok": true, "port", "id", "addresses", "app", "picture", "kind",
                                                     "input": what of it is used,
                                                     "note": what the person should know, like "no speakers"}
  {"pair": "4821"}        (the first time)          {"paired": true}
  {"go": true}            (Moonlight starts)        {"ready": true}
  {"still": 1}            (every few seconds)       {"still": 1}
                                                    {"bye": "..."}                        (it was ended over there)

While it's open, so is the screen. When it closes, for whatever reason, the sending program stops soon after.
"""

import ipaddress
import json
import logging
import os
import platform
import queue
import re
import secrets
import statistics
import sys
import threading
import time

import stream_air
import stream_child
import stream_games
import stream_here as here
import stream_host
import stream_pick
import stream_view
from stream_pair import Identity, Server, StreamError
from tailnet import is_tailscale

if sys.platform == "win32":
    import stream_setup

log = logging.getLogger("winlink")
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"

STILL = 4                       # seconds between signs of life
GONE = 15                       # without one for so long, the other side is gone
REST = 0 if IS_MAC else 25      # the sending program stays a little: whoever closes a screen often opens it again. (Not on a Mac:
                                # there Sunshine 2026.914 waits for its sound when a stream ends, and gives up on itself 10 s later)
LINK_LASTS = 12 * 3600          # a connection that was measured isn't measured again for so long
PAUSE = 25                      # ms longer than usual: a pause one would see


def program(name):
    """The bundled Sunshine or Moonlight, or None where WinLink comes without it (an unusual system, or started from its source
    without packaging/stream/fetch.py)."""
    inside = {"sunshine": {"win": ("sunshine", "sunshine.exe"), "mac": ("Sunshine.app", "Contents", "MacOS", "Sunshine"),
                           "linux": ("sunshine", "usr", "bin", "sunshine")},
              "moonlight": {"win": ("moonlight", "Moonlight.exe"), "mac": ("Moonlight.app", "Contents", "MacOS", "Moonlight"), "linux": ("moonlight", "AppRun")}}
    path = inside[name]["win" if IS_WIN else "mac" if IS_MAC else "linux"]
    exe, mine = os.path.dirname(os.path.abspath(sys.executable)), os.path.dirname(os.path.abspath(__file__))
    for folder in (os.environ.get("WINLINK_STREAM"), os.path.join(exe, "stream"), os.path.join(exe, "..", "Library") if IS_MAC else None,
                   os.path.join(mine, "..", "stream"), os.path.join(mine, "..", "bin", "stream")):
        if folder and os.path.exists(os.path.join(folder, *path)):
            return os.path.normpath(os.path.join(folder, *path))
    return None


def _keep(path, data):
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(path + ".new", path)


def _kept(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def clean_size(m):
    return {k: int(m[k]) for k in ("w", "h", "hz")} if isinstance(m, dict) and all(isinstance(m.get(k), (int, float)) and 0 < m[k] < 20000 for k in ("w", "h", "hz")) else None


def clean_picture(p):
    """What the other computer chose (stream_pick.choose), checked."""
    size = clean_size(p)
    if size is None or not isinstance(p.get("kbit"), int) or not 500 <= p["kbit"] <= 200_000:
        raise ValueError("no picture")
    return {**size, "kbit": p["kbit"], "codec": p["codec"] if p.get("codec") in ("h264", "hevc", "av1") else "auto", "sharp": bool(p.get("sharp")),
            "office": bool(p.get("office")), "limits": [x for x in p.get("limits") or [] if isinstance(x, str)][:9]}


def clean_sender(d):
    """What another computer says about its screen (net.clean_shared), checked. None: it doesn't share it."""
    if not isinstance(d, dict):
        return None
    return {"chip": str(d["chip"])[:20] if d.get("chip") else None, "card": str(d.get("card") or "")[:80],
            "cores": max(1, min(512, int(d["cores"]))) if isinstance(d.get("cores"), int) else 4, "monitor": clean_size(d.get("monitor")),
            "virtual": bool(d.get("virtual")), "calm": d.get("calm") is True, "ready": d.get("ready") is not False, "games": [g[:80] for g in d["games"] if isinstance(g, str) and g][:300] if isinstance(d.get("games"), list) else []}


class Screens:
    """Both sides, for the app.

    on_change(): the window should look again. tell(text): a short message for the person. busy(peer, on): a screen of that
    device is open here, or this one there; the app keeps other things out of its way (sound that would be heard twice)."""

    def __init__(self, node, settings, folder, on_change, tell=lambda text: None, busy=lambda peer, on: None):
        self.node, self.settings, self.folder = node, settings, folder
        self.on_change, self.tell = on_change, tell

        # What else WinLink does with that computer gets out of the way, one after the other and on its own: that can take long (Windows may
        # be asking for administrator rights for the shared keyboard just then), and a screen waits for nobody
        todo = queue.SimpleQueue()

        def one_by_one():
            while True:
                try:
                    busy(*todo.get())
                except Exception:  # noqa: BLE001  (sound, the keyboard: nothing to end a stream for)
                    log.exception("screen: getting out of its way")
        threading.Thread(target=one_by_one, daemon=True, name="screen out of the way").start()
        self.busy = lambda peer, on: todo.put((peer, on))
        for key, value in (("share_screen", False), ("screen_mode", "auto"), ("screen_chip", None), ("screen_extra", None), ("mac_asked_afresh", False),
                           ("screen_control", True),                # others may also control this computer, not only see it
                           ("screen_keys", True), ("screen_pads", True)):       # another one's screen: this keyboard and mouse, these controllers
            settings.data.setdefault(key, value)
        send, show, self.cant = program("sunshine"), program("moonlight"), ""
        if IS_MAC and send and (need := here.mac_needs(send)) > tuple(int(x) for x in platform.mac_ver()[0].split(".")[:2]):
            send, self.cant = None, f"This Mac can open other screens. For sharing its own it needs macOS {need[0]}.{need[1]} or newer."
        self.host = stream_host.Sunshine(send, os.path.join(folder, "host")) if send else None
        self.moonlight_at = show
        self.problem = ""                        # why this screen can't be opened at the moment
        self.trying = False                      # finding out what this computer can do
        self.viewer = None                       # who has this screen open: {"id", "name", "since", "picture", "chan"}
        self.view = None                         # View: another computer's, open here
        self.lock = threading.Lock()             # starting and stopping the sending program
        self.door = threading.Lock()             # who's the viewer
        self.rest = None                         # threading.Timer: stop the sending program
        self._screen, self._screen_at = None, 0.0
        self._games, self._games_at = [], 0.0
        self.setup = None                        # Windows: what's been set up (stream_setup.state)
        self.setting_up = False
        self.speaker, self.ears = None, threading.Lock()                       # Windows: a silent one for while somebody looks (stream_setup.Speaker)
        self.extra = None                        # Windows: _Extra while the extra screen is the one that's sent
        self.air = stream_air.Air(on_change) if IS_MAC else None                # a Mac: its Wi-Fi without pauses

    def start(self):
        """WinLink has started: tidies up after one that crashed, and looks at what Windows allows."""
        def work():
            try:
                if self.host is not None:
                    self.host.tidy()
                if self.moonlight_at is not None:
                    stream_child.clear(os.path.join(self.folder, "view", "moonlight", "running"), self.moonlight_at)
                if IS_WIN and self.host is not None:
                    self._look_at_windows(True)
            except Exception:  # noqa: BLE001
                log.exception("screen: at the start")
        threading.Thread(target=work, daemon=True, name="screen at the start").start()
        if self.air is not None:
            self.air.look(after=20)

    # ================================================================ this computer's screen, for others
    def shared(self):
        """What the other devices are told: None, or what they need to choose a good picture."""
        if self.host is None or not self.settings["share_screen"]:
            return None
        if (time.monotonic() - self._screen_at > 20 or self._screen is None) and not (IS_WIN and stream_setup.is_on()):
            self._screen, self._screen_at = here.screen(), time.monotonic()
        chip, setup = self.settings["screen_chip"] or {}, self.setup or {}
        return {"chip": chip.get("id"), "card": chip.get("card", ""), "cores": os.cpu_count() or 4, "monitor": self._screen, "virtual": bool(setup.get("screen")),
                "calm": self.air is not None and self.air.on,
                "ready": setup.get("firewall") is not False and here.mac_may()["record"], "games": [g["name"] for g in self.games()]}

    def missing(self):
        """What this computer's system still has to allow before anybody can see its screen, in words; "" when that's done."""
        if (self.setup or {}).get("firewall") is False:
            return "Windows has to allow it first. Open WinLink, Screens, and click Set up"
        if not here.mac_may()["record"]:
            return "macOS has to allow it first: turn WinLink on in System Settings, Privacy & Security, Screen & System Audio Recording"
        return ""

    def games(self):
        if time.monotonic() - self._games_at > 300 or not self._games_at:
            try:
                self._games = stream_games.find()
            except Exception as e:  # noqa: BLE001  (somebody else's files)
                log.info("screen: couldn't read the games: %s", e)
            self._games_at = time.monotonic()
        return self._games

    def set_share(self, on):
        self.settings["share_screen"] = bool(on)
        self.problem = ""
        if on and self.host is not None:
            threading.Thread(target=self._try_out, daemon=True, name="screen try").start()
        elif not on:
            self.stop_viewer(f"{self.node.name} doesn't share its screen any more")
            self._stop_host()
        self.on_change()

    def _try_out(self):
        """Starts the sending program once, to see whether it works here and which video chip it finds."""
        while here.locked():                     # (or Windows is asking for administrator rights: no program may see the screen then)
            time.sleep(1)
            if not self.settings["share_screen"]:
                return
        with self.lock:
            self.trying = True
            self.on_change()
            try:
                if not here.mac_ask(self.settings)["record"]:
                    return                       # (the page says what to do)
                if not self.host.running:
                    # (reachable from this computer only: Windows would ask about its firewall)
                    self.host.start(self.node.name, self.games(), bind_address="127.0.0.1")
                chip = self.host.chip()
                self.settings["screen_chip"] = {**chip, "card": here.card_for(chip["id"]) if chip["id"] != "software" else ""} if chip else None
                self.problem = ""
                if self.viewer is None:
                    self.host.stop()
            except StreamError as e:
                self.problem = str(e)
                log.warning("screen: %s", e)
            finally:
                self.trying = False
                self.on_change()
                if self.air is not None:
                    self.air.look()

    # ---- Windows: the one-time set-up, and the extra screen
    def _look_at_windows(self, first=False):
        self.setup = {**stream_setup.state(self.host.program), "dark": stream_setup.can_be_silent() or not stream_setup.sound_goes_dark()}
        if first and self.setup["screen"] and self.viewer is None:
            stream_setup.screen_off()            # (left on by a WinLink that crashed)
        self.on_change()

    def set_up(self, what="install"):
        """After a click. Windows asks the person for administrator rights once; a Mac does too, for its Wi-Fi."""
        if self.air is not None:
            self.air.set_up(what)
        if not IS_WIN or self.setting_up:
            return
        self.setting_up, self.problem = True, ""
        self.on_change()

        def work():
            try:
                failed = stream_setup.ask(what)
                self.settings["screen_extra"] = None
                self._look_at_windows()
                if what == "install" and failed:
                    self.problem = "Windows didn't take all of it: " + ", ".join(
                        t for bit, t in ((stream_setup.FIREWALL, "the firewall"), (stream_setup.SCREEN, "the extra screen"), (stream_setup.PADS, "the controller driver"), (stream_setup.SOUND, "Steam's speakers"))
                        if failed & bit or failed == 99) + ". Activity says why"
            except OSError as e:
                self.problem = str(e)[:1].upper() + str(e)[1:]
                log.warning("screen set-up: %s", e)
            finally:
                self.setting_up = False
                self.on_change()
        threading.Thread(target=work, daemon=True, name="screen set-up").start()

    def _choose(self, want, extra):
        """The best picture for who's asking. want: what they said of themselves (see the top)."""
        return stream_pick.choose(want["screen"], {**(self.shared() or {}), "virtual": extra}, want["link"], want["tune"], want["mode"])

    def _extra_for(self, want):
        """The extra screen in just the size that's sent, unless this PC's own has it. -> Sunshine's settings for it, or {}"""
        own, size = self._screen, want["screen"]
        if not (self.setup or {}).get("screen") or own and (own["w"], own["h"]) == (size["w"], size["h"]) and own["hz"] + 1 >= size["hz"]:
            return {}
        picture = self._choose(want, True)
        alone = not stream_setup.sound_goes_dark()                            # (else the PC would be silent)
        self.host.stop()                         # (so that it finds the screen when it looks at what there is)
        size = picture["w"], picture["h"]
        try:
            if not stream_setup.screen_on([size], [picture["hz"]]):
                return {}
            if not stream_setup.arrange(size, picture["hz"], alone):
                log.warning("screen: Windows left the extra screen as %s", stream_setup.monitors())
            which = self.settings["screen_extra"]
            for _ in range(2):                   # the first time, Sunshine has to say what it calls it
                if which:
                    self.host.start(self.node.name, self.games(), output_name=which)
                else:
                    self.host.start(self.node.name, self.games(), bind_address="127.0.0.1")
                now = stream_setup.extra_id(self.host.log_text())
                if now and now == which:
                    if self.host.blind():        # this PC's own screen is better than none
                        log.warning("screen: Sunshine can't send the extra screen. Its last lines:\n%s", self.host.last_words())
                        return {}
                    self.extra = _Extra(alone, self.stop_viewer)
                    return {"output_name": which}
                which = self.settings["screen_extra"] = now
                if not now:
                    break
            log.warning("screen: Sunshine doesn't see the extra screen")
            return {}
        finally:
            if self.extra is None:               # whatever went wrong: this PC's own screen mustn't stay dark
                stream_setup.screen_off()

    def _no_extra(self):
        """Nobody looks any more: this PC's own screen comes back."""
        extra, self.extra = self.extra, None
        if extra is not None:
            if extra.back is not None:
                extra.back.end()
            self._stop_host()
            stream_setup.screen_off()

    def _settle(self, picture, percent):
        """Once the extra screen has its size: what's on it is as large as the one who looks is used to."""
        end, extra = time.monotonic() + 20, self.extra
        while time.monotonic() < end and self.extra is extra:
            there = next((m for m in stream_setup.monitors() if m["extra"] and m["on"]), None)
            if there:
                stream_setup.arrange((picture["w"], picture["h"]), picture["hz"], extra.alone, 2)          # (if Windows has changed it since)
                if percent:
                    log.info("screen: things on the extra screen are drawn at %s %%", stream_setup.scale(there["name"], percent))
                log.info("screen: %d windows came over to the extra screen", stream_setup.gather())
                return
            time.sleep(0.3)

    def _start_for(self, chan, want):
        """Starts the sending program while telling whoever waits for it that it's still coming."""
        out = {}

        def work():
            try:
                with self.lock:
                    out["info"], out["chip"] = self._start_host(want), self.host.chip()
                    out["picture"] = self._choose(want, self.extra is not None)
                    if self.host.blind():
                        log.warning("screen: Sunshine can't send this screen. Its last lines:\n%s", self.host.last_words())
                        raise StreamError(f"{self.node.name} can't capture its screen at the moment. Is its monitor on?")
            except Exception as e:  # noqa: BLE001
                out["error"] = e
        t = threading.Thread(target=work, daemon=True, name="screen start")
        t.start()
        while t.is_alive():
            chan.send_json({"wait": f"Starting on {self.node.name}…"})
            t.join(3)
        if "error" in out:
            raise out["error"]
        return out["info"], out["chip"], out["picture"]

    def _mind_speaker(self, looking):
        """Windows: the silent speaker comes with whoever looks, and goes with them. Where nothing else plays, it stays until something does:
        a program that has lost its speaker often stays silent, even when the next one comes."""
        with self.ears:
            if self.speaker is not None and not self.speaker.there:
                self.speaker = None
            if looking and self.speaker is None and stream_setup.silent_speaker() is None and stream_setup.can_be_silent():
                try:
                    self.speaker = stream_setup.Speaker()
                except OSError as e:
                    log.warning("screen: the silent speaker: %s", e)
            elif not looking and self.speaker is not None and self.viewer is None:
                if stream_setup.plays_aloud() or not self.settings["share_screen"]:
                    self.speaker.close()
                    self.speaker = None
                else:
                    again = threading.Timer(5, self._mind_speaker, (False,))
                    again.daemon = True
                    again.start()

    def _no_sound(self):
        """What to tell whoever looks when this PC has no sound to send. (Windows: without anything that plays, programs can't make any.)"""
        if not IS_WIN or stream_setup.has_sound():
            return ""
        return f"There's no sound, because {self.node.name} has no speakers or headphones." + \
            (" Its Screens page can add a silent speaker." if stream_setup.speaker_to_add(self.host.program) else "")

    def _start_host(self, want=None):
        if self.rest is not None:
            self.rest.cancel()
            self.rest = None
        self._no_extra()                         # (the last one's, if the same device comes again right away)
        if want:
            self.host.let_control(**want["input"])
        if IS_WIN and want:
            self._mind_speaker(True)
        return self.host.start(self.node.name, self.games(), **(self._extra_for(want) if IS_WIN and want else {}))

    def _stop_host(self):
        if self.host is not None:
            self.host.stop()

    def _later(self):
        """Nobody looks any more: the sending program ends after a while."""
        def over():
            with self.lock:
                if self.viewer is None:
                    self._no_extra()
                    self._stop_host()
        if IS_WIN:
            threading.Timer(1.5, self._mind_speaker, (False,)).start()         # (once Sunshine has given the PC its own one back)
        if self.rest is not None:
            self.rest.cancel()
        self.rest = threading.Timer(0 if self.extra else REST, over)
        self.rest.daemon = True
        self.rest.start()

    def stop_viewer(self, why=None):
        v = self.viewer
        if v is not None:
            try:
                v["chan"].send_json({"bye": why or f"It was closed on {self.node.name}"})
            except (OSError, ValueError):
                pass
            v["chan"].close()

    def serve(self, peer, hdr, chan):
        """One "screen" connection from a paired device (on the network's thread)."""
        want = hdr.get("want")
        if want == "speed":
            self._hold(chan, True)               # (and a little longer: most often the screen is opened right after this)
            try:
                if self.air is not None:
                    self.air.settle(4)
                _let_measure(chan)
            finally:
                rest = threading.Timer(10, self._hold, (chan, False))
                rest.daemon = True
                rest.start()
            return
        def no(why):
            chan.send_json({"ok": False, "error": why})
        if want != "open":
            return no("this WinLink doesn't know that; update it")
        if self.host is None:
            return no(f"WinLink on {self.node.name} came without the program for that")
        if not self.settings["share_screen"]:
            return no(f"{self.node.name} doesn't share its screen. Switch it on there, on the Screens page")
        if (self.setup or {}).get("firewall") is False:
            return no(f"{self.node.name}'s Windows has to allow it first. On it, open WinLink, Screens, and click Set up")
        if not here.mac_may()["record"]:
            return no(f"{self.node.name}'s macOS has to allow it first. On it, open WinLink, Screens: it says what to do")
        if here.locked():
            return no(f"{self.node.name} is locked, or Windows is asking something on it. See to that there first")
        with self.door:
            old = self.viewer
            if old is not None and old["id"] != peer.id:
                return no(f"{old['name']} has that screen open already")
            mine = self.viewer = {"id": peer.id, "name": peer.name, "since": time.time(), "picture": "", "chan": chan}
            self._hold("shown", True)
        if old is not None:                      # the same device again: its first connection is dead
            old["chan"].close()
        app, opened, tunnel = str(hdr.get("app") or "Desktop"), False, None
        try:
            here_ip = chan.sock.getsockname()[0].removeprefix("::ffff:")
            want = self._asked(hdr, here_ip, chan.route)
            info, chip, picture = self._start_for(chan, want)
            self.problem = ""
            known = self.settings["screen_chip"]
            if chip and (known or {}).get("id") != chip["id"]:                # (another graphics card since it was tried out)
                self.settings["screen_chip"] = {**chip, "card": here.card_for(chip["id"]) if chip["id"] != "software" else ""}
                picture = self._choose(want, self.extra is not None)
            if chan.route == "tailscale" and self.node.in_tunnel(chan.sock):
                # The built-in Tailscale: the two programs can't see it, so its helper carries what they send each other
                who = _tailnet_address(hdr.get("ts"))
                try:
                    tunnel = self.node.embedded.screen_host(self.host.port, who)
                except (OSError, AttributeError) as e:
                    log.warning("screen: over Tailscale: %s", e)
                    raise StreamError(f"Tailscale on {self.node.name} doesn't let the picture through at the moment") from None
            chan.send_json({"ok": True, "port": self.host.port, "id": info["id"], "name": self.node.name, "addresses": _own_addresses(here_ip),
                            "app": app if app in {g["name"] for g in self.games()} else "Desktop", "picture": picture, "kind": want["link"]["kind"], "input": want["input"],
                            **({"note": note} if (note := self._no_sound()) else {})})
            self.on_change()
            chan.settimeout(45)                  # (it starts a program that it may never have started before)
            while True:
                line = chan.readline(16384)
                if not line.endswith(b"\n"):
                    break
                msg = json.loads(line)
                if not self.host.running:
                    log.warning("screen: Sunshine ended while %s was looking. Its last lines:\n%s", peer.name, self.host.last_words())
                    chan.send_json({"bye": f"{self.node.name} stopped sending its screen"})
                    break
                if "pair" in msg:
                    digits = str(msg["pair"])
                    good = len(digits) == 4 and digits.isdigit() and self.host.let_in(digits, _name_for(peer))
                    chan.send_json({"paired": good})
                    log.info("screen: %s %s", peer.name, "may look from now on" if good else "couldn't be let in")
                elif "go" in msg:
                    mine["picture"], mine["input"] = stream_pick.words(picture), want["input"]
                    chan.send_json({"ready": True})
                    chan.settimeout(GONE)
                    opened = True
                    self.busy(peer, True)
                    self.tell(f"{peer.name} has opened this screen.")
                    if self.extra is not None:       # (a smaller picture is enlarged over there)
                        percent = want["scale"] and want["scale"] * picture["w"] / want["screen"]["w"]
                        threading.Thread(target=self._settle, args=(picture, percent), daemon=True, name="screen settle").start()
                    log.info("screen: %s opened it (%s)", peer.name, mine["picture"])
                    self.on_change()
                elif "still" in msg:
                    chan.send_json({"still": 1})
        except StreamError as e:
            self.problem = str(e)
            no(str(e))
        except (OSError, ValueError, ConnectionError):
            pass                                 # it's gone, or never was one of ours
        finally:
            if tunnel is not None:
                tunnel.close()
            with self.door:
                last = self.viewer is mine
                if last:
                    self.viewer = None
                    self._hold("shown", False)
            if last:
                self.busy(peer, False)
                if opened:
                    log.info("screen: %s closed it", peer.name)
                self._later()
            self.on_change()

    def _hold(self, why, on):
        """A Mac's Wi-Fi doesn't pause while a screen is open, if the person has allowed that."""
        if self.air is not None:
            self.air.hold(why, on)

    def _asked(self, hdr, here_ip, route):
        """What somebody said who wants to look, checked: {"screen", "scale", "mode", "link", "tune", "input"}"""
        def part(name):
            return hdr[name] if isinstance(hdr.get(name), dict) else {}
        def number(x, least, most):
            return x if isinstance(x, (int, float)) and not isinstance(x, bool) and least <= x <= most else None
        link = part("link")
        kind = "far" if route == "tailscale" or is_tailscale(here_ip) else "cable" if link.get("wifi") is False and here.over_wifi(here_ip) is False else "wifi"
        tune = part("tunes").get(kind)
        tune = {k: number(tune.get(k), .05, 2) or 1.0 for k in ("net", "chip")} if isinstance(tune, dict) else None
        return {"screen": clean_size(hdr.get("screen")) or {"w": 1920, "h": 1080, "hz": 60}, "scale": number(part("screen").get("scale"), 50, 600),
                "mode": hdr["mode"] if hdr.get("mode") in ("auto", "sharp", "light") else "auto", "tune": tune,
                "link": {"kind": kind, "mbit": number(link.get("mbit"), .1, 1e6), "stalls": number(link.get("stalls"), 0, 1000) or 0},
                "input": {k: part("input").get(k) is not False and bool(self.settings["screen_control"]) for k in ("keys", "pads")}}

    def forget(self, peer):
        """A device that isn't paired with WinLink any more mustn't get in here either."""
        for name in ("links.json", "known.json", "tunes.json"):
            path = os.path.join(self.folder, "view", name)
            kept = _kept(path)
            left = {k: v for k, v in kept.items() if not k.startswith(peer.id) and not (isinstance(v, dict) and v.get("device") == peer.id)}
            if left != kept:
                _keep(path, left)
        if self.view is not None and self.view.peer is peer:
            self.view.stop()
        if self.viewer is not None and self.viewer["id"] == peer.id:
            self.stop_viewer()
        if self.host is None or not os.path.exists(os.path.join(self.host.folder, "state.json")):
            return
        def work():
            with self.lock:
                try:
                    was = self.host.running
                    if not was:                  # (for this computer only: nobody is looking)
                        self.host.start(self.node.name, self.games(), bind_address="127.0.0.1")
                    self.host.forget(_name_for(peer))
                    if not was:
                        self.host.stop()
                except (StreamError, OSError) as e:
                    log.warning("screen: couldn't take %s off the list: %s", peer.name, e)
        threading.Thread(target=work, daemon=True, name="screen forget").start()

    # ================================================================ other computers' screens, here
    def open(self, pid, app="Desktop"):
        peer = self.node.peers.get(pid)
        if peer is None or self.moonlight_at is None:
            return
        if self.view is not None and self.view.running:
            if self.view.peer is peer:
                return
            self.view.stop()
        self.view = View(self, peer, app, self.settings["screen_mode"], {k: bool(self.settings["screen_" + k]) for k in ("keys", "pads")})
        self.on_change()

    def close(self):
        if self.view is not None:
            self.view.stop()

    def dismiss(self):
        if self.view is not None and not self.view.running:
            self.view = None
            self.on_change()

    def set_mode(self, mode):
        if mode in ("auto", "sharp", "light"):
            self.settings["screen_mode"] = mode
            self.on_change()

    def use(self, what, here):
        """Another computer's screen here: is this keyboard and mouse ("keys") to control it, and these controllers ("pads")? From the next one."""
        if what in ("keys", "pads"):
            self.settings["screen_" + what] = bool(here)
            self.on_change()

    def set_control(self, on):
        """May others control this computer, or only see it? Taken back, it ends an open screen: the sending program only asks when it starts."""
        self.settings["screen_control"] = bool(on)
        if not on and any((self.viewer or {}).get("input", {}).values()):
            self.stop_viewer(f"{self.node.name} only lets others watch now. Open it again for that")
        self.on_change()

    def quit(self):
        """WinLink ends."""
        if self.speaker is not None:
            self.speaker.close()
        ends = [threading.Thread(target=self._no_extra if self.extra else self._stop_host, daemon=True)]
        if self.view is not None and self.view.moonlight is not None:
            ends.append(threading.Thread(target=self.view.moonlight.stop, daemon=True))
        for t in ends:
            t.start()
        for t in ends:
            t.join(6)

    @property
    def viewed(self):
        """The View whose screen is open here now."""
        return self.view if self.view is not None and self.view.up else None

    @property
    def in_use(self):
        return bool(self.viewed or (self.viewer or {}).get("picture"))

    # ================================================================ for the window
    def state(self):
        v, w = self.viewer, self.view
        chip = self.settings["screen_chip"]
        may = here.mac_may() if self.host is not None and self.settings["share_screen"] else {"record": True, "control": True}
        return {
            "can_show": self.moonlight_at is not None, "leave": stream_view.LEAVE, "mode": self.settings["screen_mode"],
            "keys": bool(self.settings["screen_keys"]), "pads": bool(self.settings["screen_pads"]),
            "air": self.air.state() if self.air is not None else None,
            "share": {"available": self.host is not None, "cant": self.cant, "on": bool(self.settings["share_screen"]), "control": bool(self.settings["screen_control"]), "trying": self.trying, "problem": self.problem, "may": may,
                      "chip": {"name": stream_host.CHIPS.get(chip["id"], chip["id"]), "card": chip.get("card", ""), "none": chip["id"] == "software"} if chip else None,
                      "setup": self.setup, "setting_up": self.setting_up, "extra": None if self.extra is None else "alone" if self.extra.alone else "beside",
                      "viewer": {"id": v["id"], "name": v["name"], "since": v["since"], "picture": v["picture"], "input": v.get("input")} if v else None},
            "computers": [{"id": p.id, "name": p.name, "os": p.os, "shares": bool(s), **({"games": s["games"], "chip": s["chip"], "card": s["card"], "ready": s["ready"],
                                                                                          "monitor": s["monitor"]} if s else {})}
                          for p in self.node.connected() if p.os not in ("android", "ios") for s in [p.shared.get("screen")]],
            "view": None if w is None else {"id": w.peer.id, "name": w.peer.name, "app": w.app, "stage": w.stage, "text": w.text, "picture": w.picture_words,
                                            "limits": w.limits, "note": w.note, "since": w.since,
                                            "hands": w.hands, "may": w.may},
        }


class _Extra:
    """Windows: the extra screen is the one that's sent. alone: this PC's own is dark meanwhile."""

    def __init__(self, alone, end):
        self.alone, self.back = alone, stream_setup.WayBack(end) if alone else None


def _tailnet_address(a):
    """A device's IPv4 address on the tailnet, as it says itself."""
    if isinstance(a, str) and re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", a) and is_tailscale(a):
        return a
    raise StreamError("Tailscale isn't ready yet. Try again in a moment")


def _name_for(peer):
    """What the sending program calls a device: its name can change, or be the same as another's, so its number is in it."""
    return f"{peer.name[:40]} ({peer.id[:8]})"


def _own_addresses(first):
    """Where this computer can be reached, the one that's in use at the moment first. Only IPv4: that's what both programs do best.
    (Never ask the system for the addresses that belong to its name: a Mac may think about that for half a minute.)"""
    import net
    return [a for a in dict.fromkeys([first, net.local_ipv4()]) if a and ":" not in a]


# ---------------------------------------------------------------- how good the connection is
def _let_measure(chan, seconds=1.2):
    """The other side of measure(): answers what comes, then sends as much as gets through."""
    chan.settimeout(10)
    chan.send_json({"ok": True})
    while True:
        msg = chan.recv_json()
        if "ping" in msg:
            chan.send_json(msg)
        else:
            break
    block, end = os.urandom(1 << 16), time.monotonic() + seconds
    sent = 0
    while time.monotonic() < end and sent < 250e6:
        chan.sendall(b"\x01" + block)
        sent += len(block)
    chan.sendall(b"\x00" + block)


def measure(node, peer):
    """{"mbit", "ms", "stalls": pauses in ten seconds, "wifi": our end is Wi-Fi, "route", "here", "there"} or None."""
    try:
        chan = node.dial(peer, "screen")
    except (OSError, ValueError, ConnectionError):
        return None
    try:
        chan.settimeout(10)
        chan.send_json({"want": "speed"})
        if not chan.recv_json().get("ok"):
            return None
        times, began = [], time.monotonic()
        while time.monotonic() - began < 2.5:
            t = time.monotonic()
            chan.send_json({"ping": 1})
            chan.recv_json()
            times.append((time.monotonic() - t) * 1000)
            time.sleep(0.04)
        chan.send_json({"go": 1})
        size, got, t0 = (1 << 16) + 1, 0, None
        while True:
            block = chan.read(size)
            if t0 is None:
                t0 = time.monotonic()            # (from the first one: what was on its way before doesn't count)
            else:
                got += len(block)
            if len(block) < size or block[0] == 0:
                break
        took, middle = max(time.monotonic() - t0, 1e-3), statistics.median(times)
        late = [i for i, x in enumerate(times) if x > middle + PAUSE]
        pauses = sum(1 for a, b in zip([-9, *late], late) if b - a > 2)      # several in a row are one
        ours = chan.sock.getsockname()[0].removeprefix("::ffff:")
        return {"mbit": round(got * 8 / took / 1e6), "ms": round(middle, 1), "stalls": round(pauses * 10 / 2.5), "wifi": here.over_wifi(ours),
                "route": chan.route, "at": time.time()}
    except (OSError, ValueError, ConnectionError) as e:
        log.info("screen: couldn't measure the connection: %s", e)
        return None
    finally:
        chan.close()


class View:
    """Another computer's screen, open here, from the click until it's closed.

    stage: "busy" (text says with what), "open", "closed" or "failed" (text says why)."""

    def __init__(self, screens, peer, app, mode, hands):
        self.screens, self.peer, self.app, self.mode = screens, peer, app, mode
        self.hands = self.may = hands            # {"keys", "pads"}: what here is to control it, and what of that the other side lets in
        self.stage, self.text = "busy", "Connecting…"
        self.picture = None
        self.picture_words, self.limits = "", []
        self.note = ""                           # what the other side wants to say about it
        self.since = 0
        self.chan = self.moonlight = self.tunnel = None
        self.up = self.sound = False             # Moonlight has the screen; and it plays that computer's sound
        self.stopped = False                     # by the person, here
        self.why = ""                            # ended by the other side
        threading.Thread(target=self._run, daemon=True, name="screen").start()

    @property
    def running(self):
        return self.stage in ("busy", "open")

    def stop(self):
        self.stopped = True
        m, chan = self.moonlight, self.chan
        if m is not None:
            m.stop()
        if chan is not None:
            chan.close()

    def _say(self, stage, text=""):
        self.stage, self.text = stage, text
        self.screens.on_change()

    # ---- the steps
    def _run(self):
        s, name = self.screens, self.peer.name
        folder = os.path.join(s.folder, "view")
        plain = os.path.join(folder, "draw-plainly")     # (a file: this computer's graphics don't take the other way)
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            s._hold(self, True)
            link = self._link(folder)
            while not self.stopped:
                simple = os.path.exists(plain)
                crashed = self._open(folder, link, simple)
                if not crashed or simple or not IS_MAC or self.since and time.time() - self.since > 20:
                    break
                log.warning("screen: Moonlight crashed; once more from the beginning, drawing the plain way")
                with open(plain, "w"):
                    pass
        except StreamError as e:
            self._failed(str(e))
        except TimeoutError:
            self._failed(f"{name} doesn't answer")
        except (OSError, ValueError, KeyError, ConnectionError) as e:
            log.info("screen: %s: %s: %s", name, type(e).__name__, e)
            self._failed(f"The connection to {name} broke" if self.chan is not None else f"{name} can't be reached")
        except Exception:  # noqa: BLE001
            log.exception("screen")
            self._failed("Something went wrong. Activity says more")
        finally:
            self._end()
            s._hold(self, False)
            if self.stage != "failed":
                if self.why and not self.stopped:
                    s.tell(self.why + ".")
                self._say("closed", self.why + "." if self.why and not self.stopped else self.note if self.since else "")

    def _end(self):
        if self.moonlight is not None:
            self.moonlight.stop()
        chan, self.chan = self.chan, None
        tunnel, self.tunnel = self.tunnel, None
        for c in (chan, tunnel):
            if c is not None:
                c.close()
        was, self.up, self.sound = self.up, False, False
        if was:
            self.screens.busy(self.peer, False)

    def _open(self, folder, link, simple):
        """Everything from the first question to the end of the stream. True if Moonlight crashed."""
        s, name = self.screens, self.peer.name
        known, tunes = (_kept(os.path.join(folder, n)) for n in ("known.json", "tunes.json"))
        self._say("busy", f"Asking {name}…")
        chan = self.chan = s.node.dial(self.peer, "screen")
        chan.settimeout(20)                      # (it says every few seconds that it's still at it)
        chan.send_json({"want": "open", "app": self.app, "screen": here.screen() or {"w": 1920, "h": 1080, "hz": 60}, "mode": self.mode,
                        "link": {k: (link or {}).get(k) for k in ("mbit", "stalls", "wifi")}, "input": self.hands,
                        "tunes": {kind: tunes.get(f"{self.peer.id} {kind}") for kind in ("cable", "wifi", "far")},
                        **({"ts": next((ip for ip in s.node.embedded.status().get("ips") or [] if "." in ip), None)} if s.node.in_tunnel(chan.sock) else {})})
        there = self._answer("ok")
        picture = self.picture = clean_picture(there.get("picture"))
        self.note = str(there.get("note") or "")[:200]
        may = there.get("input")                 # (a WinLink from before that lets everything in)
        self.may = {k: may.get(k) is not False for k in ("keys", "pads")} if isinstance(may, dict) else {"keys": True, "pads": True}
        identity = Identity(os.path.join(folder, "me"))
        address = self._reach(there)
        server = Server(address, there["port"], identity, (known.get(there["id"]) or {}).get("cert"))
        if not server.info()["paired"]:
            self._say("busy", f"Getting to know {name}…")
            digits = f"{secrets.randbelow(10000):04d}"
            chan.send_json({"pair": digits})
            cert = server.pair(digits)
            if not self._answer("paired")["paired"]:
                raise StreamError(f"{name} didn't let this computer in. Try again")
            known[there["id"]] = {"cert": cert, "device": self.peer.id}
            _keep(os.path.join(folder, "known.json"), known)
        cert = known[there["id"]]["cert"]

        tune_for = f"{self.peer.id} {there.get('kind')}"
        self.picture_words, self.limits = stream_pick.words(picture), picture["limits"]
        log.info("screen: %s over %s %s: %s, kept down by %s", name, there.get("kind"), link, self.picture_words, picture["limits"] or "nothing")
        chan.send_json({"go": True})
        self._answer("ready")

        threading.Thread(target=self._listen, args=(chan,), daemon=True, name="screen link").start()
        self.up = True
        s.busy(self.peer, True)
        m = self.moonlight = stream_view.Moonlight(s.moonlight_at, os.path.join(folder, "moonlight"), identity)
        self._say("busy", "Opening…")
        m.remember([{"id": there["id"], "name": name, "address": address, "port": there["port"], "cert": cert}], simple)
        m.start(f"{address}:{there['port']}", there["app"], {**picture, "far": there.get("kind") == "far", "watch": not self.may["keys"]})
        self._show(m)
        crashed = not m.running and m.child.proc.returncode < 0 and not self.stopped and not self.why
        m.stop()
        report = m.report()
        if self.since:
            self._learn(report.get("numbers"), picture, tunes, tune_for, folder)
        elif not crashed and not self.stopped and not self.why:
            log.warning("screen: no picture. Moonlight's last words: %s", m.last_words())
            said = report.get("host_said")
            raise StreamError(f"{name} sent no picture. " + (f"It says: {said}" if said else "Its firewall may be in the way"))
        self._end()
        return crashed

    def _show(self, m):
        """From Moonlight's start to its end."""
        self.since, end = 0, time.monotonic() + 40
        while m.running and not self.stopped and not self.why:
            if not self.since:
                report = m.report()
                if report.get("shown"):
                    self.since = time.time()
                    self._say("open")
                elif report.get("gave_up") or time.monotonic() > end:
                    return
            elif not self.sound and time.time() - self.since < 30 and m.report().get("sound"):
                self.sound = True
                self.screens.on_change()
            time.sleep(0.3)

    def _failed(self, why):
        if self.stopped:
            return
        why = self.why or why
        self._say("failed", why[:1].upper() + why[1:] + ("" if why[-1:] in (".", "?", "!") else "."))

    def _answer(self, what):
        """The next line that has it; on the way there it may say what takes so long."""
        while True:
            msg = self.chan.recv_json()
            if "bye" in msg:
                self.why = str(msg["bye"])[:200]
                raise StreamError(self.why)
            if "wait" in msg:
                self._say("busy", str(msg["wait"])[:120])
            elif what in msg:
                if what == "ok" and not msg["ok"]:
                    raise StreamError(str(msg.get("error") or "no")[:240])
                return msg

    def _link(self, folder):
        """How good the connection is: measured now, or not long ago on the same one."""
        import net
        links = _kept(os.path.join(folder, "links.json"))
        old = links.get(self.peer.id)
        network, air = net.local_ipv4(), self.screens.air
        # (a Mac's Wi-Fi without its pauses is another connection: here, or there)
        calm = [air is not None and air.on, bool((self.peer.shared.get("screen") or {}).get("calm"))]
        if old and time.time() - old.get("at", 0) < LINK_LASTS and old.get("network") == network and old.get("calm", [False, False]) == calm \
                and old.get("route") == getattr(self.peer.control, "route", None):                       # (through Tailscale it's another one, even from the same address)
            return old
        self._say("busy", "Testing the connection…")
        if calm[0]:
            air.settle()
        new = measure(self.screens.node, self.peer)
        if new:
            links[self.peer.id] = {**new, "network": network, "calm": calm}
            _keep(os.path.join(folder, "links.json"), links)
        return new

    def _reach(self, there):
        """The address where the sending program answers: the one this link uses, or another of that computer's."""
        first = self.chan.getpeername()[0].removeprefix("::ffff:")
        node = self.screens.node
        if node.in_tunnel(self.chan.sock):       # the built-in Tailscale: its helper carries it
            try:
                where = next(a[3:] for a in self.peer.addresses() if a.startswith("ts:") and "." in a)
                self.tunnel = node.embedded.screen_view(where, there["port"])
                first = "127.0.0.1"
            except StopIteration:
                raise StreamError("Tailscale isn't ready yet. Try again in a moment") from None
            except OSError as e:
                log.warning("screen: over Tailscale: %s", e)
                raise StreamError("another program uses the ports this needs" if "port " in str(e) else "WinLink has to be restarted for this") from None
        for address in dict.fromkeys([first, *(a for a in there.get("addresses") or [] if isinstance(a, str))]):
            try:
                if ipaddress.ip_address(address).version != 4:
                    continue
                if Server(address, there["port"], timeout=3).info()["id"] == there["id"]:
                    return address
            except (OSError, ValueError, StreamError):
                continue
        raise StreamError(f"{self.peer.name}'s firewall doesn't let the picture through")

    def _listen(self, chan):
        """Signs of life, both ways, while the screen is open."""
        chan.settimeout(GONE)

        def beat():
            while self.chan is chan:
                try:
                    chan.send_json({"still": 1})
                except (OSError, ValueError):
                    return
                time.sleep(STILL)
        threading.Thread(target=beat, daemon=True, name="screen alive").start()
        try:
            while True:
                msg = chan.recv_json()
                if "bye" in msg:
                    self.why = str(msg["bye"])[:200]
                    return
        except (OSError, ValueError, ConnectionError):
            if self.chan is chan and not self.stopped and not self.why:
                self.why = f"The connection to {self.peer.name} broke"

    def _learn(self, numbers, picture, tunes, tune_for, folder):
        if not numbers:
            return
        log.info("screen: how it went: %s", numbers)
        if time.time() - self.since > 20:        # (a short look says nothing)
            tunes[tune_for] = stream_pick.learn(tunes.get(tune_for), picture, numbers)
            _keep(os.path.join(folder, "tunes.json"), tunes)
