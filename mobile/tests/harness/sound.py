"""A tone that travels along with a screen: played on the computer whose screen it is, and looked for in what Moonlight would play.

Instead of a loudspeaker, Moonlight plays into a file (its sound library SDL can do that). That runs a little slower than a real one, and so
Moonlight leaves out 5 ms now and then: the tone has to be there, as loud as it was and for as long, but not without a flaw."""
import array, cmath, math, os, subprocess, sys, threading, wave

PITCH, RATE, LEVEL = 440, 48000, 0.1             # (a tenth of the loudest: -20 dB)


def into(path):
    """What Moonlight is started with, so that it plays into this file."""
    return {"SDL_AUDIO_DRIVER": "disk", "SDL_AUDIODRIVER": "disk", "SDL_AUDIO_DISK_OUTPUT_FILE": path, "SDL_DISKAUDIOFILE": path}


def play(folder, seconds=4):
    """Plays it here, as any program would: into whatever is this computer's default output now. -> a thread"""
    path = os.path.join(folder, "tone.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(array.array("h", [x for i in range(RATE * seconds) for x in 2 * [int(32767 * LEVEL * math.sin(2 * math.pi * PITCH * i / RATE))]]).tobytes())

    def work():
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME)
        else:
            subprocess.run(["afplay" if sys.platform == "darwin" else "paplay", path], timeout=seconds + 20)
    t = threading.Thread(target=work, daemon=True); t.start()
    return t


def heard(path):
    """{"seconds": how long the tone is in there, "db": how loud, "all": how long the recording is}"""
    if not os.path.exists(path):
        return {"seconds": 0, "db": None, "all": 0}
    with open(path, "rb") as f:
        data = f.read()
    x = array.array("f"); x.frombytes(data[:len(data) // 8 * 8]); x = x[::2]                          # (stereo, as 32-bit numbers; one side is enough)
    n, found = RATE // 50, []                    # in pieces of 20 ms: how much of this pitch, and how much of anything
    turn = [cmath.exp(-2j * math.pi * PITCH * i / RATE) for i in range(n)]
    for at in range(0, len(x) - n, n):
        piece = x[at:at + n]; height, everything = abs(sum(a * b for a, b in zip(piece, turn))) * 2 / n, math.sqrt(sum(a * a for a in piece) * 2 / n)
        if height > LEVEL / 10 and height > 0.7 * everything:
            found.append(height)
    return {"seconds": round(len(found) / 50, 2), "db": round(20 * math.log10(sorted(found)[len(found) // 2]), 1) if found else None, "all": round(len(x) / RATE, 1)}
