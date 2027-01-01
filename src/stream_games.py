"""
The games on this computer, so that another one can open them: from Steam, and on Windows from the Epic Games launcher too.
Both keep a small file for each game; nothing is started to find them.
"""

import glob
import json
import os
import re
import sys

IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"

NOT_GAMES = re.compile(r"^(Steamworks|Proton\b|Steam Linux Runtime|SteamVR$)", re.I)


def find():
    """[{"name": "Hades", "detached": ["steam://rungameid/1145360"]}, ...], as Sunshine's documentation (app_examples.md) wants them."""
    found = {}
    for game in [*_steam(), *(_epic() if IS_WIN else [])]:
        found.setdefault(game["name"].casefold(), game)
    return [found[k] for k in sorted(found)][:300]


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(1 << 20)
    except OSError:
        return ""


def _steam_folders():
    if IS_WIN:
        import winreg
        for root, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(root, key) as k:
                    yield os.path.normpath(winreg.QueryValueEx(k, value)[0])
            except OSError:
                pass
    else:
        for place in (["~/Library/Application Support/Steam"] if IS_MAC else
                      ["~/.local/share/Steam", "~/.steam/steam", "~/.var/app/com.valvesoftware.Steam/data/Steam", "~/snap/steam/common/.local/share/Steam"]):
            yield os.path.expanduser(place)


def _value(text, key):
    """"key"   "value" in one of Steam's files."""
    m = re.search(rf'"{key}"\s+"((?:[^"\\]|\\.)*)"', text, re.I)
    return re.sub(r"\\(.)", r"\1", m[1]) if m else ""


def _steam():
    libraries = []
    for folder in _steam_folders():
        libraries.append(folder)
        listed = _read(os.path.join(folder, "steamapps", "libraryfolders.vdf"))
        libraries += [re.sub(r"\\(.)", r"\1", m) for m in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', listed)]
    for library in {os.path.normcase(os.path.realpath(x)): x for x in libraries}.values():
        for path in glob.glob(os.path.join(glob.escape(os.path.join(library, "steamapps")), "appmanifest_*.acf")):
            text = _read(path)
            number, name, state = _value(text, "appid"), _value(text, "name").strip(), _value(text, "StateFlags")
            if not number.isdigit() or not name or NOT_GAMES.match(name) or not (state.isdigit() and int(state) & 4):       # (4: it's all there)
                continue
            address = f"steam://rungameid/{number}"
            yield {"name": name[:80], "detached": [address if IS_WIN else f"open {address}" if IS_MAC else f"setsid steam {address}"]}


def _epic():
    for path in glob.glob(os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Epic", "EpicGamesLauncher", "Data", "Manifests", "*.item")):
        try:
            g = json.loads(_read(path))
            parts = [g["CatalogNamespace"], g["CatalogItemId"], g["AppName"]]
            if not g.get("bIsApplication") or g.get("bIsIncompleteInstall") or "games" not in g.get("AppCategories", ["games"]) \
                    or g.get("MainGameAppName", parts[2]) != parts[2] or not all(re.fullmatch(r"[\w.-]+", p) for p in parts):
                continue                         # (something that belongs to a game isn't one)
            yield {"name": g["DisplayName"].strip()[:80], "cmd": f"com.epicgames.launcher://apps/{'%3A'.join(parts)}?action=launch&silent=true"}
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
