"""
New versions of WinLink, from its GitHub releases.

Checks the latest release now and then (and when asked). If it's newer than this copy, the
window offers it; "Update now" (or the automatic option, while nothing is going on) downloads
the file for this computer, checks it against the SHA-256 GitHub publishes for it, installs it
and starts the new WinLink:

  Windows  WinLink-Setup.exe, run silently (it installs for this user, no administrator); the
           installer starts WinLink again when it's done.
  Mac      the .dmg for this Mac's chip; the app in it replaces this one, then it's opened.
  Linux    the .deb or .rpm, installed with the system's package tool (pkexec asks for the
           password); then WinLink is started again.

A copy that wasn't installed from a release (run from source, or a Linux server without a
desktop to ask for the password) only says a new version is out and links to it.
"""

import hashlib
import json
import logging
import os
import platform
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("winlink")

REPO = "AG2M4N/WinLink"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
FIRST_CHECK = 30            # seconds after starting
EVERY = 6 * 3600            # then this often
TIMEOUT = 20


def parse_version(v):
    """"v2026.11.16" or "2026.11.16" -> (2026, 11, 16); None if it isn't one."""
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("vV").split("."))
    except ValueError:
        return None


def newer(latest, current):
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def _version_of(tag):
    version = str(tag or "").lstrip("vV")
    if parse_version(version) is None:
        raise ValueError(f"unexpected release name {tag!r}")
    return version


def _arch():
    m = platform.machine().lower()
    return "arm64" if m in ("arm64", "aarch64") else "amd64"


def _linux_package():
    """"deb" or "rpm": how this copy was installed; None if it wasn't (run from source)."""
    here = os.path.abspath(__file__)
    if not here.startswith("/usr/lib/winlink/"):
        return None
    if os.path.exists("/var/lib/dpkg/info/winlink.list"):
        return "deb"
    if shutil.which("rpm"):
        try:
            if subprocess.run(["rpm", "-q", "winlink"], capture_output=True, timeout=10).returncode == 0:
                return "rpm"
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def _mac_bundle():
    """The WinLink.app this is running from, or None (run from source)."""
    if not getattr(sys, "frozen", False):
        return None
    path = os.path.abspath(sys.executable)
    while path != "/" and not path.endswith(".app"):
        path = os.path.dirname(path)
    return path if path.endswith(".app") else None


def asset_name(version):
    """The release file for this computer, or None if updates can't install here."""
    if sys.platform == "win32":
        return "WinLink-Setup.exe" if getattr(sys, "frozen", False) else None
    if sys.platform == "darwin":
        if _mac_bundle() is None:
            return None
        return "WinLink-mac-AppleSilicon.dmg" if _arch() == "arm64" else "WinLink-mac-Intel.dmg"
    kind = _linux_package()
    if kind == "deb":
        return f"winlink_{version}_{_arch()}.deb"
    if kind == "rpm":
        return f"winlink-{version}-1.{'aarch64' if _arch() == 'arm64' else 'x86_64'}.rpm"
    return None


_tls = None


def _tls_context():
    """Checks GitHub's certificate against the certificates this computer trusts. The Python packed
    into the Mac app can't find macOS's own (every check failed with CERTIFICATE_VERIFY_FAILED), so
    ask the system directly (truststore: macOS Keychain, Windows' certificate store), or else use
    certifi's list; plain Python's default only where neither is there (Linux's own Python)."""
    global _tls
    if _tls is None:
        try:
            import truststore
            _tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except Exception:  # noqa: BLE001  (not installed, or too old a system)
            try:
                import certifi
                _tls = ssl.create_default_context(cafile=certifi.where())
            except Exception:  # noqa: BLE001
                _tls = ssl.create_default_context()
    return _tls


def _get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "WinLink-updater"})
    return urllib.request.urlopen(req, timeout=TIMEOUT, context=_tls_context())    # noqa: S310  (https only, fixed host)


class Updater:
    """Keeps the update state the window shows; does the checking and installing on its own thread."""

    def __init__(self, current, folder, on_change, can_ask=True):
        self.current = current
        self.folder = folder                     # where downloads go (WinLink's own folder)
        self.on_change = on_change               # the window should redraw
        self.can_ask = can_ask                   # False: headless, nobody to ask for a password
        self.lock = threading.Lock()
        self.latest = None                       # version of the newest release, once known
        self.notes_url = PAGE
        self.asset = None                        # its file for this computer: {name, url, size, digest}
        self.state = "idle"                      # idle, checking, downloading, installing, failed
        self.progress = 0.0
        self.error = ""
        self.checked_at = 0.0
        self._wake = threading.Event()
        self.quit = None                         # set by the app: ends WinLink so the new one can start

    # ------------------------------------------------------------ what the window shows
    def view(self, auto):
        available = self.latest is not None and newer(self.latest, self.current)
        return {
            "current": self.current,
            "latest": self.latest,
            "available": available,
            "can_install": bool(available and self.asset and self.asset.get("digest") and self.can_ask),
            "state": self.state,
            "progress": round(self.progress, 3),
            "error": self.error,
            "checked_at": self.checked_at,
            "auto": bool(auto),
            "url": self.notes_url,
        }

    def _set(self, **kw):
        with self.lock:
            for k, v in kw.items():
                setattr(self, k, v)
        self.on_change()

    # ------------------------------------------------------------ checking
    def start(self, auto_ok):
        """Check now and then on a thread; auto_ok() says whether to install by itself right now."""
        def loop():
            self._wake.wait(FIRST_CHECK)
            while True:
                self._wake.clear()
                self.check()
                if auto_ok() and self.view(True)["can_install"] and self.state == "idle":
                    log.info("update: installing %s by itself (automatic updates are on)", self.latest)
                    self.install()
                self._wake.wait(EVERY)
        threading.Thread(target=loop, daemon=True, name="updates").start()

    def check_now(self):
        threading.Thread(target=self.check, daemon=True, name="update check").start()

    def check(self):
        if self.state in ("checking", "downloading", "installing"):
            return
        self._set(state="checking", error="")
        try:
            try:
                version, asset, url = self._from_api()
            except urllib.error.HTTPError as e:
                if e.code not in (403, 429):
                    raise
                # GitHub's API allows 60 questions an hour per address (shared by everyone behind
                # it): read the release page and its SHA256SUMS file instead.
                version, asset, url = self._from_page()
            self._set(latest=version, asset=asset, notes_url=url, state="idle", checked_at=time.time())
            if newer(version, self.current):
                log.info("update: WinLink %s is out (this is %s)%s", version, self.current,
                         "" if asset else "; it can't install by itself on this computer")
        except Exception as e:  # noqa: BLE001  (offline, GitHub busy: try again later)
            log.info("update: couldn't check for a new version: %s", e)
            self._set(state="failed", error="Couldn't reach GitHub to check for updates.", checked_at=time.time())

    def _from_api(self):
        with _get(API) as r:
            rel = json.load(r)
        version = _version_of(rel.get("tag_name"))
        want = asset_name(version)
        asset = None
        for a in rel.get("assets") or []:
            if a.get("name") == want:
                asset = {"name": a["name"], "url": a.get("browser_download_url"), "size": a.get("size") or 0,
                         "digest": (a.get("digest") or "").removeprefix("sha256:") or None}
        return version, asset, rel.get("html_url") or PAGE

    def _from_page(self):
        with _get(PAGE, accept="text/html") as r:          # redirects to .../releases/tag/v<version>
            tag = r.geturl().rstrip("/").rsplit("/", 1)[-1]
        version = _version_of(tag)
        want = asset_name(version)
        asset = None
        if want:
            digest = None
            try:
                with _get(f"{DOWNLOAD}/{tag}/SHA256SUMS", accept="text/plain") as r:
                    for line in r.read(1 << 16).decode("utf-8", "replace").splitlines():
                        parts = line.split()
                        if len(parts) == 2 and parts[1].lstrip("*") == want:
                            digest = parts[0].lower()
            except urllib.error.HTTPError:
                pass                                    # an older release, without the file
            asset = {"name": want, "url": f"{DOWNLOAD}/{tag}/{want}", "size": 0, "digest": digest}
        return version, asset, f"https://github.com/{REPO}/releases/tag/{tag}"

    # ------------------------------------------------------------ installing
    def install_now(self):
        threading.Thread(target=self.install, daemon=True, name="update").start()

    def install(self):
        asset = self.asset
        if not asset or not asset.get("digest") or self.state in ("downloading", "installing"):
            return
        try:
            path = self._download(asset)
            self._set(state="installing", progress=1.0)
            log.info("update: installing WinLink %s", self.latest)
            if sys.platform == "win32":
                self._install_windows(path)
            elif sys.platform == "darwin":
                self._install_mac(path)
            else:
                self._install_linux(path)
        except Exception as e:  # noqa: BLE001
            log.warning("update: couldn't install %s: %s", self.latest, e)
            self._set(state="failed", error=f"Couldn't update: {e}")

    def _download(self, asset):
        os.makedirs(self.folder, exist_ok=True)
        for old in os.listdir(self.folder):          # earlier downloads: not needed any more
            try:
                os.remove(os.path.join(self.folder, old))
            except OSError:
                pass
        path = os.path.join(self.folder, asset["name"])
        self._set(state="downloading", progress=0.0, error="")
        digest = hashlib.sha256()
        done = 0
        last = 0.0
        with _get(asset["url"], accept="application/octet-stream") as r, open(path + ".part", "wb") as f:
            size = asset.get("size") or int(r.headers.get("Content-Length") or 0)
            while chunk := r.read(1 << 20):
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if size and time.time() - last > 0.3:
                    last = time.time()
                    self._set(progress=min(0.99, done / size))
        if digest.hexdigest() != asset["digest"].lower():
            os.remove(path + ".part")
            raise ValueError("the download doesn't match the release (its SHA-256 differs); nothing was installed")
        os.replace(path + ".part", path)
        return path

    def _restart(self, command):
        """Start `command` (which brings WinLink back) once this one has quit, then quit."""
        if sys.platform == "win32":
            flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(command, creationflags=flags, close_fds=True)
        else:
            subprocess.Popen(command, start_new_session=True, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.5)
        if self.quit:
            self.quit()

    def _install_windows(self, setup):
        # Silent: no questions. It closes this WinLink if it's still running, and starts the new one.
        self._restart([setup, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"])

    def _install_mac(self, dmg):
        bundle = _mac_bundle()
        if bundle is None:
            raise OSError("this copy isn't an installed app")
        parent = os.path.dirname(bundle)
        if not os.access(parent, os.W_OK):
            raise OSError(f"WinLink can't write to {parent}; drag the new version there yourself")
        mount = tempfile.mkdtemp(prefix="winlink-update-")
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount, dmg],
                       check=True, capture_output=True, timeout=120)
        try:
            apps = [n for n in os.listdir(mount) if n.endswith(".app")]
            if not apps:
                raise OSError("there's no app in the download")
            fresh = bundle + ".new"
            shutil.rmtree(fresh, ignore_errors=True)
            subprocess.run(["ditto", os.path.join(mount, apps[0]), fresh], check=True, capture_output=True, timeout=300)
        finally:
            subprocess.run(["hdiutil", "detach", mount, "-quiet"], capture_output=True, timeout=60)
            shutil.rmtree(mount, ignore_errors=True)
        # Swap the apps once this one has quit (it loads parts of itself from the bundle while it
        # runs), then open the new one. If the swap fails, the old one is put back and opened.
        script = ('while kill -0 "$3" 2>/dev/null; do sleep 0.2; done; '
                  'rm -rf "$2"; mv "$0" "$2" && { mv "$1" "$0" || mv "$2" "$0"; }; rm -rf "$2" "$1"; open "$0"')
        self._restart(["/bin/sh", "-c", script, bundle, fresh, bundle + ".old", str(os.getpid())])

    def _install_linux(self, package):
        if not shutil.which("pkexec"):
            raise OSError("pkexec isn't installed; open the downloaded file to install it")
        tool = (["apt-get", "install", "-y"] if package.endswith(".deb")
                else ["dnf", "install", "-y"])
        if not shutil.which(tool[0]):
            raise OSError(f"{tool[0]} isn't installed")
        # pkexec shows the system's password prompt; installing replaces /usr/lib/winlink.
        done = subprocess.run(["pkexec", shutil.which(tool[0]), *tool[1:], package],
                              capture_output=True, text=True, timeout=900)
        if done.returncode != 0:
            why = (done.stderr or done.stdout or "").strip().splitlines()
            raise OSError("the password prompt was cancelled" if done.returncode in (126, 127)
                          else (why[-1] if why else f"exit code {done.returncode}"))
        self._restart(["/bin/sh", "-c", 'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; exec winlink', str(os.getpid())])
