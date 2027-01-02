"""Is there something newer than what's inside WinLink, or a security warning about it?

  python packaging/stream/updates.py            says what there is        (exit code 1: something to do)
  python packaging/stream/updates.py --write    puts the newest releases into upstream.json, with their checksums
  python packaging/stream/updates.py --report FILE    the same as text for a pull request

Asks GitHub (with GITHUB_TOKEN, or as `gh` is signed in, if there is one), and the maker's page for what isn't there. Pre-releases
aren't taken."""
import hashlib, json, os, re, subprocess, sys, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LIST = os.path.join(HERE, "upstream.json")


def token():
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def ask(path, _token=[None]):
    if _token[0] is None:
        _token[0] = token()
    head = {"Accept": "application/vnd.github+json", "User-Agent": "WinLink-stream-updates"}
    if _token[0]:
        head["Authorization"] = "Bearer " + _token[0]
    try:
        with urllib.request.urlopen(urllib.request.Request("https://api.github.com/" + path, headers=head), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def number(tag):
    """v2026.914.233613 -> (2026, 914, 233613), to compare; anything that isn't a number counts as 0."""
    return tuple(int(x) for x in re.findall(r"\d+", tag))


def affected(tag, ranges, fixed=""):
    """Does a warning hold for this version? ranges: ">= 1.0, < 2.0" as GitHub's advisories say it; fixed: the version
    without the hole ("v2026.906.222525"). Many only name the first bad and the first good one."""
    def bounds(text):
        for one in re.split(r",", text or ""):
            m = re.fullmatch(r"\s*(<=|>=|<|>|=)?\s*v?(\d+(?:\.\d+)+)\s*", one)          # (not a commit's "fd7e684...")
            if m:
                yield m[1] or "=", number(m[2])
    have = number(tag)
    if any(have >= good for _, good in bounds(fixed)):
        return False
    return all({"<": have < v, "<=": have <= v, ">": have > v, ">=": have >= v, "=": have == v}[sign] for sign, v in bounds(ranges))


def page(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
        return r.read()


def look_there(p):
    """A program that isn't on GitHub: the newest file its maker's page links to, by its name."""
    f = next(iter(p["files"].values()))
    found = re.findall(re.escape(f["name"]).replace(re.escape("{version}"), r"(\d+(?:\.\d+)*)"), page(p["site"]).decode("utf-8", "replace"))
    if not found:
        raise SystemExit(f"{p['site']} doesn't offer a {f['name']} any more. Is it called something else now? Then change upstream.json.")
    tag = max(found, key=number)
    return {"new": {"tag_name": tag, "html_url": p["site"], "published_at": ""} if number(tag) > number(p["tag"]) else None, "warnings": []}


def look(name, p):
    """-> {"new": release or None, "warnings": [...]} for one program"""
    if "site" in p:
        return look_there(p)
    new = ask(f"repos/{p['repo']}/releases/latest") if p["follow"] else None
    if new and p["tag"] and number(new["tag_name"]) <= number(p["tag"]):
        new = None
    tag = new["tag_name"] if new else p["tag"]
    warnings = []
    for a in ask(f"repos/{p['repo']}/security-advisories?per_page=50&state=published") or []:
        spots = [(v.get("vulnerable_version_range") or "", v.get("patched_versions") or "") for v in a.get("vulnerabilities") or []]
        hit = lambda version: any(affected(version, *x) for x in spots)
        if p["tag"] and hit(p["tag"]):
            warnings.append({"id": a["ghsa_id"], "severity": a["severity"], "title": a["summary"], "url": a["html_url"], "still": hit(tag)})
    return {"new": new, "warnings": warnings}


def take(p, release):
    """Puts this release into the list: its tag, and the checksum GitHub keeps for every file."""
    if "site" in p:                              # (there, nobody keeps a checksum: it's the file's as it is today)
        for f in p["files"].values():
            f["sha256"] = hashlib.sha256(page(f["url"] + f["name"].replace("{version}", release["tag_name"]))).hexdigest()
        p["tag"] = release["tag_name"]
        return
    version, files = release["tag_name"].lstrip("v"), {a["name"]: a for a in release["assets"]}
    for system, f in p["files"].items():
        asset = files.get(f["name"].replace("{version}", version))
        if asset is None:
            raise SystemExit(f"{p['repo']} {release['tag_name']} has no {f['name'].replace('{version}', version)} (for {system}).\n"
                             f"There are: {', '.join(sorted(files))}\nIs it called something else now? Then change upstream.json.")
        digest = asset.get("digest") or ""
        if not digest.startswith("sha256:"):
            raise SystemExit(f"GitHub has no checksum for {asset['name']}")
        f["sha256"] = digest[7:]
    p["tag"] = release["tag_name"]
    if p.get("commit"):                          # built from its source
        p["commit"] = ask(f"repos/{p['repo']}/commits/{p['tag']}")["sha"]


def main():
    write = "--write" in sys.argv
    with open(LIST, encoding="utf-8") as f:
        data = json.load(f)
    out, todo = [], False
    for name, p in data["programs"].items():
        was, r, inside = p["tag"], look(name, p), bool(p["files"] or p.get("commit"))
        if r["new"]:
            todo = True
            out.append(f"**{name}** {was or '(nothing)'} → [{r['new']['tag_name']}]({r['new']['html_url']})" + (f" of {r['new']['published_at'][:10]}" if r["new"]["published_at"] else ""))
            if write:
                take(p, r["new"])
        elif inside:
            out.append(f"**{name}** {was}: the newest")
        for w in r["warnings"] if inside else []:
            todo = True
            out.append(f"- {'⚠️ still in the newest one: ' if w['still'] else 'fixes '}{w['severity']}: [{w['title']}]({w['url']})")
        if not inside and r["warnings"]:
            out.append(f"**{name}** {was} isn't inside WinLink, and shouldn't be: {len(r['warnings'])} open security warnings")
    if write:
        with open(LIST, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
    text = "\n".join(out)
    print(text)
    if "--report" in sys.argv:
        with open(sys.argv[sys.argv.index("--report") + 1], "w", encoding="utf-8") as f:
            f.write(text + "\n")
    sys.exit(1 if todo and not write else 0)


if __name__ == "__main__":
    main()
