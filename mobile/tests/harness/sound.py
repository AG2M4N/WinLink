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


def whole(path):
    """Is the tone in one piece? {"seconds", "jumps": places where something is missing, doubled or late}"""
    with open(path, "rb") as f:
        data = f.read()
    x = array.array("f"); x.frombytes(data[:len(data) // 8 * 8]); x = x[::2]
    n, turns = RATE // 100, []                   # every 10 ms: where in its swing the tone is. 440 Hz fit in 4.4 times
    turn = [cmath.exp(-2j * math.pi * PITCH * i / RATE) for i in range(n)]
    for k, at in enumerate(range(0, len(x) - n, n)):
        z = sum(a * b for a, b in zip(x[at:at + n], turn)) * 2 / n
        turns.append(cmath.phase(z) / (2 * math.pi) - k * (PITCH / 100 % 1) if abs(z) > LEVEL / 4 else None)
    heard = [i for i, t in enumerate(turns) if t is not None]
    if len(heard) < 20:
        return {"seconds": len(heard) / 100, "jumps": None}
    part = turns[heard[0] + 2:heard[-1] - 1]; jumps = 0
    for a, b in zip(part, part[1:]):
        d = None if a is None or b is None else (b - a + .5) % 1 - .5
        jumps += d is None or abs(d) > .02       # (a fiftieth of a swing: 2 samples)
    return {"seconds": round((heard[-1] - heard[0] + 1) / 100, 2), "jumps": jumps}


def record(path, seconds):
    """Windows: what the default speaker plays, as Windows hands it out (WASAPI's loopback: where Sunshine gets it from too)."""
    script = path + ".ps1"
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(LOOPBACK.replace("SECONDS", str(seconds)).replace("PATH", path))
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script], capture_output=True, text=True, timeout=seconds + 60); os.remove(script)
    return (r.stdout + r.stderr[-400:]).strip()


LOOPBACK = r"""
Add-Type -TypeDefinition @'
using System; using System.IO; using System.Runtime.InteropServices; using System.Threading;
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class All {}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IAll { [PreserveSig] int x(int a, int b, out IntPtr c); [PreserveSig] int GetDefault(int flow, int role, out IDev d); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IDev { [PreserveSig] int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IClient {
  [PreserveSig] int Initialize(int mode, int flags, long buf, long period, IntPtr fmt, IntPtr g); [PreserveSig] int a(out uint n); [PreserveSig] int b(out long l); [PreserveSig] int c(out uint n);
  [PreserveSig] int d(int m, IntPtr f, out IntPtr c); [PreserveSig] int GetMixFormat(out IntPtr f); [PreserveSig] int e(out long a, out long b); [PreserveSig] int Start(); [PreserveSig] int Stop(); [PreserveSig] int f();
  [PreserveSig] int g(IntPtr h); [PreserveSig] int GetService(ref Guid iid, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface ICap { [PreserveSig] int GetBuffer(out IntPtr d, out uint n, out uint flags, out ulong pos, out ulong qpc); [PreserveSig] int Release(uint n); [PreserveSig] int Next(out uint n); }
public static class Rec { public static string Go(double seconds, string path) {
  IDev d; int hr = ((IAll)new All()).GetDefault(0, 0, out d); if (hr != 0) return "no speaker " + hr.ToString("x"); object o; var g = typeof(IClient).GUID; d.Activate(ref g, 23, IntPtr.Zero, out o); var c = (IClient)o; IntPtr f; c.GetMixFormat(out f);
  int ch = Marshal.ReadInt16(f, 2), rate = Marshal.ReadInt32(f, 4); hr = c.Initialize(0, 0x20000, 2000000, 0, f, IntPtr.Zero); if (hr != 0) return "Initialize " + hr.ToString("x");
  g = typeof(ICap).GUID; c.GetService(ref g, out o); var cap = (ICap)o; c.Start(); var end = DateTime.UtcNow.AddSeconds(seconds); long total = 0; int breaks = 0;
  using (var w = new BinaryWriter(new BufferedStream(File.Create(path), 1 << 20))) while (DateTime.UtcNow < end) { uint n; cap.Next(out n); if (n == 0) { Thread.Sleep(3); continue; }
    IntPtr p; uint got, flags; ulong a, b; cap.GetBuffer(out p, out got, out flags, out a, out b); if ((flags & 1) != 0) breaks++; var s = new float[got * ch]; if ((flags & 2) == 0) Marshal.Copy(p, s, 0, s.Length); cap.Release(got);
    for (int i = 0; i < got; i++) { w.Write(s[i * ch]); w.Write(s[i * ch + (ch > 1 ? 1 : 0)]); } total += got; }
  c.Stop(); return rate + " Hz, " + ch + " channels, " + (total / (double)rate).ToString("0.00") + " s, Windows itself counted " + breaks + " breaks"; } }
'@
[Rec]::Go(SECONDS, 'PATH')
"""
