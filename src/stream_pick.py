"""
Which picture to ask for when another computer's screen is opened: size, refresh rate, bitrate, codec. Nobody should have to
know these words, so WinLink works them out from
  the screen in front of the person       no more than it can show
  the other computer's screen             no more than that has, unless Windows can add one that isn't there ("virtual")
  its video chip                          how many pictures a second it can pack
  the connection                          measured just before (stream.py)
  the last streams between these two      (learn): what was too slow or got lost is lowered, what had room is raised again

Everything here is arithmetic, without a network or a screen, so mobile/tests/harness/stream_units.py can try any case.
"""

import math

FULL = 1920 * 1080
RATES = (240, 165, 144, 120, 90, 75, 60, 30)
SIZES = (2160, 1440, 1080, 720)                  # heights to step down to
MOST = {"cable": 150_000, "wifi": 100_000, "far": 40_000}           # kbit/s; more isn't seen (and Moonlight's own limit is 150)
ROOM = 0.6                                       # of what the chip can do at best: games need the rest, and it gets warm

# 1080p pictures a second a chip can pack at its fastest. NVIDIA: its "NVENC Application Note" 13.1 (RTX: 930 to 1130); Apple:
# measured on an M4 (250); the others: what people measured. Careful guesses; learn() finds out the rest.
SPEED = {"nvenc": 600, "amdvce": 300, "quicksync": 240, "videotoolbox": 250, "vaapi": 200, "vulkan": 200, "mediafoundation": 150}
BETTER = (("nvenc", "RTX", 900), ("nvenc", "GTX 16", 900), ("nvenc", "GTX 9", 250), ("nvenc", "GTX 7", 200), ("quicksync", "ARC", 360))


def speed(sender):
    """sender: {"chip": Sunshine's name for it, "card": what it's called, "cores"}"""
    chip, card = sender.get("chip"), (sender.get("card") or "").upper()
    if chip in (None, "software"):               # the processor does it: measured 64 on four slow cores, 129 on four fast ones
        return max(40, min(130, 16 * (sender.get("cores") or 4)))
    return next((s for c, word, s in BETTER if c == chip and word in card), SPEED.get(chip, 150))


def bitrate(w, h, hz, sharp=False):
    """kbit/s for a good picture: the rule Moonlight has (streamingpreferences.cpp), which comes from NVIDIA's Shield."""
    table = ((640 * 360, 1), (1280 * 720, 5), (FULL, 10), (2560 * 1440, 20), (3840 * 2160, 40))
    px = w * h
    if px <= table[0][0]:
        f = 1.0
    elif px >= table[-1][0]:
        f = 40.0
    else:
        (a, x), (b, y) = next(((a, b) for a, b in zip(table, table[1:]) if px <= b[0]))
        f = x + (px - a) / (b - a) * (y - x)
    times = hz / 30 if hz <= 60 else 2 * math.sqrt(hz / 60)                  # (twice the pictures don't need twice the bits)
    return round(f * times * (2 if sharp else 1) * 1000)


def _sizes(w, h):
    """That size, then smaller ones of the same shape."""
    yield w, h
    for short in SIZES:
        if short < min(w, h):
            k = short / min(w, h)
            yield round(w * k) & ~1, round(h * k) & ~1


def choose(screen, sender, link, tune=None, mode="auto"):
    """screen: {"w", "h", "hz"} of the one in front of the person. sender: {"chip", "card", "cores", "monitor": {"w", "h", "hz"}
    or None, "virtual": can it add a screen}. link: {"kind": cable | wifi | far, "mbit": measured or None, "stalls": pauses in ten
    seconds}. tune: from learn(). mode: auto, sharp (for reading and writing), light (little data).
    -> {"w", "h", "hz", "kbit", "codec", "sharp", "office", "limits": what kept it down, for the person}"""
    tune = tune or {}
    limits = []
    w, h, hz = screen["w"] & ~1, screen["h"] & ~1, max(30, round(screen["hz"] or 60))
    mine = sender.get("monitor")
    if mine and not sender.get("virtual"):       # it can only send what its own screen shows
        if mine["w"] * mine["h"] < w * h:
            w, h = mine["w"] & ~1, mine["h"] & ~1
            limits.append("monitor")
        if mine["hz"] + 1 < hz:
            hz = max(30, round(mine["hz"]))
            if "monitor" not in limits:
                limits.append("monitor")
    sharp = mode == "sharp"
    if mode != "auto" and hz > 60:               # reading doesn't get better with more pictures
        hz = 60
    if mode == "light" and min(w, h) > 1080:
        w, h = list(_sizes(w, h))[[min(x) for x in _sizes(w, h)].index(1080)] if 1080 in [min(x) for x in _sizes(w, h)] else (w, h)
    if link.get("stalls", 0) >= 3 and hz > 60:   # it pauses for longer than several pictures anyway
        hz = 60
        limits.append("pauses")

    can = speed(sender) * ROOM * tune.get("chip", 1.0)
    kind = link.get("kind", "wifi")
    most = MOST[kind] * min(1.0, tune.get("net", 1.0))
    if link.get("mbit"):
        most = min(most, link["mbit"] * 1000 * (0.6 if kind == "cable" else 0.45) * tune.get("net", 1.0))          # (20 % of it is Sunshine's, to mend losses)
    rates = [hz] + [r for r in RATES if r < hz]
    best = None
    for size in _sizes(w, h):                    # first fewer pictures, down to 60; then a smaller one; 30 only at the very end
        for rate in rates:
            if rate < 60 <= hz and size != list(_sizes(w, h))[-1]:
                continue
            load, want = size[0] * size[1] * rate / FULL, bitrate(*size, rate, sharp)
            fits_chip, fits_net = load <= can * (0.5 if sharp else 1), want * 0.6 <= most          # (a little less than good still looks good)
            if fits_chip and fits_net:
                best = (size, rate)
                break
            limits.append("chip" if not fits_chip else "network")
        if best:
            break
    size, rate = best or (list(_sizes(w, h))[-1], 30)
    want = bitrate(*size, rate, sharp) * (0.6 if mode == "light" else 1.5 if kind == "cable" else 1.0)
    kbit = int(max(1500, min(want, most)) // 500 * 500)
    return {"w": size[0], "h": size[1], "hz": rate, "kbit": kbit, "sharp": sharp, "office": mode == "sharp",
            # Without a video chip the newer codecs are too much work; else the two programs agree on the best they both have
            "codec": "h264" if sender.get("chip") in (None, "software") else "auto",
            "limits": list(dict.fromkeys(limits))}


def learn(tune, picture, numbers):
    """What the last stream taught: numbers is Moonlight's summary (stream_view.numbers). Returns the new `tune`:
    {"net", "chip"}, both 1 to begin with. It goes down at once and up slowly."""
    tune = {"net": 1.0, "chip": 1.0, **(tune or {})}
    if not numbers or not picture:
        return tune
    between = 1000 / picture["hz"]               # the time for one picture
    lost = numbers.get("lost", 0) + numbers.get("jitter", 0) / 2
    if lost > 2:
        tune["net"] = max(0.15, tune["net"] * (0.5 if lost > 10 else 0.7))
    elif lost < 0.5:
        tune["net"] = min(1.0, tune["net"] * 1.15)
    send, decode, came = numbers.get("send_ms", 0), numbers.get("decode_ms", 0), numbers.get("arrived", picture["hz"])

    def too_slow(ms, least):
        """More than there's time for. A still desktop doesn't count (few pictures, from a graphics card that's half asleep), and
        neither does one odd moment that spoils the average."""
        return ms > between and least > between * 0.5 and came > 0.6 * min(picture["hz"], 1000 / ms)
    slow = max(send if too_slow(send, numbers.get("send_least", send)) else 0, decode if too_slow(decode, decode) else 0)
    if slow:
        tune["chip"] = max(0.1, tune["chip"] * max(0.4, between / slow) * 0.9)
    elif 0 < max(send, decode) < between * 0.5:
        tune["chip"] = min(1.5, tune["chip"] * 1.15)
    elif tune["chip"] < 1 and came < 0.6 * picture["hz"]:                    # nothing to see here: what it learned fades
        tune["chip"] = min(1.0, tune["chip"] * 1.1)
    return {k: round(v, 3) for k, v in tune.items()}


def words(picture):
    """"2560 × 1440, 165 Hz, 100 Mbit/s\""""
    return f"{picture['w']} × {picture['h']}, {picture['hz']} Hz, {picture['kbit'] / 1000:.3g} Mbit/s"
