"""Fetches the programs in upstream.json for one system, checks them, and unpacks them into bin/stream.

  python packaging/stream/fetch.py <system> [<folder>]      windows | mac-arm64 | mac-x86_64 | linux-x86_64 | linux-aarch64
  python packaging/stream/fetch.py android                  Moonlight's source, into the phone app's module

Nothing in them is changed. Left out: what nobody needs to run them (tools to look for faults, the other kind of processor).
STREAM_CACHE names a folder where the downloads are kept."""
import hashlib, json, os, shutil, stat, subprocess, sys, tempfile, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LEFT_OUT = {"sunshine": ["tools/dxgi-info.exe", "tools/audio-info.exe"]}


def download(p, f, folder):
    version = p["tag"].lstrip("v")
    name = f["name"].replace("{version}", version)
    path = os.path.join(folder, name)
    if not (os.path.exists(path) and checksum(path) == f["sha256"]):
        url = f"https://github.com/{p['repo']}/releases/download/{p['tag']}/{name}"
        for left in (2, 1, 0):                   # (GitHub stumbles now and then)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "WinLink-build"}), timeout=60) as r, open(path, "wb") as out:
                    shutil.copyfileobj(r, out, 1 << 20)
                break
            except OSError:
                if not left:
                    raise
    if checksum(path) != f["sha256"]:
        os.remove(path)
        raise SystemExit(f"{name} isn't the file upstream.json means (wrong checksum)")
    return path


def checksum(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def unpack(path, to, system, only=()):
    """What's in the package, without the one folder around it that some have. only: the files that are needed of an installer."""
    with tempfile.TemporaryDirectory(dir=os.path.dirname(to)) as t:
        if path.endswith(".msi"):                # (Windows unpacks those itself: "a" doesn't install anything)
            subprocess.run(["msiexec", "/a", os.path.abspath(path), "/qn", "TARGETDIR=" + os.path.join(t, "all")], check=True)
            found = {n: os.path.join(b, n) for b, _, files in os.walk(os.path.join(t, "all")) for n in files}
            os.mkdir(os.path.join(t, "it"))
            for n in only:
                shutil.move(found[n], os.path.join(t, "it", n))
            shutil.rmtree(os.path.join(t, "all"))
        elif path.endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                z.extractall(t)
        elif path.endswith(".AppImage"):
            path = shutil.copy(path, os.path.join(t, "it"))
            os.chmod(path, 0o755)
            subprocess.run([path, "--appimage-extract"], cwd=t, check=True, stdout=subprocess.DEVNULL)
            os.remove(path)
        elif path.endswith(".dmg"):
            at = os.path.join(t, "image")
            os.mkdir(at)
            subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-quiet", "-mountpoint", at, path], check=True)
            try:
                app = next(n for n in os.listdir(at) if n.endswith(".app"))
                subprocess.run(["ditto", "--arch", system.split("-")[1], os.path.join(at, app), os.path.join(t, app)], check=True)
            finally:
                subprocess.run(["hdiutil", "detach", "-quiet", at], check=True)
            os.rmdir(at)
        inside = [os.path.join(t, n) for n in os.listdir(t)]
        shutil.move(inside[0] if len(inside) == 1 and os.path.isdir(inside[0]) else t, to)
        os.makedirs(t, exist_ok=True)            # (it may have been moved as a whole)


def source(p, to):
    """A program's source at its version, with what it takes from others. Its commit says whether it's the one that's meant."""
    if os.path.isdir(to):
        shutil.rmtree(to)
    subprocess.run(["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--depth", "1", "--branch", p["tag"], "--recurse-submodules",
                    "--shallow-submodules", f"https://github.com/{p['repo']}.git", to], check=True)
    commit = subprocess.run(["git", "-C", to, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    if commit != p["commit"]:
        shutil.rmtree(to)
        raise SystemExit(f"{p['repo']} {p['tag']} is {commit} now, not the source upstream.json means")
    for base, folders, files in os.walk(to):
        for n in [x for x in (*folders, *files) if x == ".git"]:
            path = os.path.join(base, n)
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
        if ".git" in folders:
            folders.remove(".git")
    print(f"{p['repo']} {p['tag']} in {os.path.relpath(to, ROOT)}")


def main():
    system = sys.argv[1]
    if system == "android":
        with open(os.path.join(HERE, "upstream.json"), encoding="utf-8") as f:
            return source(json.load(f)["programs"]["moonlight-android"], os.path.join(ROOT, "mobile", "modules", "winlink-moonlight", "android", "moonlight"))
    out = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "bin", "stream"))
    cache = os.environ.get("STREAM_CACHE") or tempfile.mkdtemp()
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(HERE, "upstream.json"), encoding="utf-8") as f:
        programs = json.load(f)["programs"]
    wanted = {n: p for n, p in programs.items() if system in p["files"]}
    if not wanted:
        raise SystemExit(f"nothing for {system}")
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    notes = []
    for name, p in wanted.items():
        to = os.path.join(out, name.capitalize() + ".app" if system.startswith("mac") else name)
        unpack(download(p, p["files"][system], cache), to, system, p["files"][system].get("only", ()))
        os.makedirs(os.path.join(out, "licences"), exist_ok=True)                                 # (not in their packages, but they have to come along)
        with urllib.request.urlopen(f"https://raw.githubusercontent.com/{p['repo']}/{p['tag']}/{p['licence_text']}", timeout=60) as r, \
                open(os.path.join(out, "licences", name + ".txt"), "wb") as f:
            shutil.copyfileobj(r, f)
        for extra in LEFT_OUT.get(name, []):
            if os.path.exists(os.path.join(to, extra)):
                os.remove(os.path.join(to, extra))
        for base, _, files in os.walk(to):       # (a zip doesn't say what may be started)
            for n in files:
                if n == "AppRun":
                    os.chmod(os.path.join(base, n), 0o755 | stat.S_IFREG)
        size = sum(os.path.getsize(os.path.join(b, n)) for b, _, files in os.walk(to) for n in files if not os.path.islink(os.path.join(b, n)))
        print(f"{name} {p['tag']}: {size / 1e6:.0f} MB in {os.path.relpath(to, ROOT)}")
        notes.append(f"{name} {p['tag']} ({p['licence']}), unchanged, by its developers"
                     + (f" (of it, only {', '.join(p['files'][system]['only'])})" if p["files"][system].get("only") else "") + "\n"
                     f"  source: https://github.com/{p['repo']}/tree/{p['tag']}\n"
                     f"  file:   https://github.com/{p['repo']}/releases/tag/{p['tag']}\n")
    with open(os.path.join(out, "versions.json"), "w", encoding="utf-8") as f:
        json.dump({n: p["tag"].lstrip("v") for n, p in wanted.items()}, f)
    with open(os.path.join(out, "SOURCES.txt"), "w", encoding="utf-8") as f:
        f.write("WinLink opens another computer's screen with these programs. They're other people's work:\n\n" + "\n".join(notes))


if __name__ == "__main__":
    main()
