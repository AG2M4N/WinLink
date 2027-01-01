# Opening another computer's screen

WinLink shows one computer's screen on another, with its sound, keyboard, mouse and controllers, fast enough for games.
Inside are two programs by other people, unchanged:

| Job | Program | Where it runs |
|---|---|---|
| Sends the screen | [Sunshine](https://github.com/LizardByte/Sunshine) (GPL-3.0) | the computer whose screen is opened |
| Shows it | [Moonlight](https://github.com/moonlight-stream/moonlight-qt) (GPL-3.0) | the computer in front of you |
| A screen that isn't there | [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver) (MIT, signed) | Windows, when the monitor can't do what the other side can |

They come with WinLink. Nobody installs them, types a code, or sees their settings.

## Two rules

1. **Unchanged.** No patches, no copied code. A new version by their developers is a new file, nothing more.
2. **Only the doors they built.** Sunshine: its settings file, its local web API, the GameStream protocol. Moonlight: its
   command line, its settings file, its log. What a version can do is asked, not assumed (see "When something changes").

## New versions

`packaging/stream/upstream.json` says which version of each program is inside, with the checksum of every file.

- `packaging/stream/fetch.py` fetches them for one system, checks them and unpacks them into `bin/stream/`.
- `packaging/stream/updates.py` asks GitHub for newer versions and for security advisories that touch the ones inside.
  With `--write` it puts the newer ones into the list.
- `.github/workflows/stream-updates.yml` does that every Monday: it builds the new list, **streams a real picture with it**
  (`stream.yml`), and opens a pull request that says what's new and whether it passed.

So an update is: read the pull request, merge it, release WinLink.

**Apollo** is a variant of Sunshine with a virtual screen of its own. WinLink can drive it (`Apollo` in
`src/stream_host.py`; the tests cover both), but doesn't ship it: its last release, 0.4.6 of July 2025, lets devices in
that were never paired ([GHSA-ph75-mgxh-mv57](https://github.com/LizardByte/Sunshine/security/advisories/GHSA-ph75-mgxh-mv57),
critical; fixed in Sunshine 2026.516). When there's a release without that hole, it can go into the list.

## How it works

```
  the computer in front of you                      the computer whose screen is opened
  ----------------------------                      -----------------------------------
  page "Screens" -> stream.View   == WinLink's ==>  stream.serve    (allowed? which picture?)
                        |          encrypted link        |
                        |   <== port, code, who ==       |-- stream_host.Sunshine   starts it, waits, hands in the code
  stream_pair.pair  ----|------- GameStream ----------->|        (its own folder, ports 46984-47010, login)
  stream_view.Moonlight |------- picture, sound ------->|
```

- **The link** is an ordinary WinLink connection of its own kind (`screen`, like `pad` for controllers), so only paired
  devices get that far. While it's open, the screen is; when it closes, for whatever reason, Sunshine stops.
- **Sunshine only runs while somebody looks.** Its folder is `<WinLink's folder>/stream/host`. It uses ports of its own, so
  it gets along with a Sunshine or Apollo somebody installed.
- **Pairing** is the GameStream handshake (`stream_pair.py`). The four digits travel over WinLink's encrypted link, and
  WinLink hands them in on the other side.
- **Moonlight** runs in `<WinLink's folder>/stream/view`, in its own "portable" mode, so it never mixes with an installed one.

## The picture

`stream_pick.py` decides resolution, refresh rate, bitrate and codec from what's known:
the receiving screen, the sender's chip, the connection, and how the last streams between these two went. Moonlight writes
down after every stream how long encoding, the network and decoding took; what was too slow is lowered next time, what had
room is raised.

## When something changes

- `src/stream_host.py` and `src/stream_view.py` are the only files that know these programs. Each asks first: Sunshine's
  API whether it lists waiting devices (since 2026.906), Moonlight's `--help` which options there are.
- The tests in `mobile/tests/harness/stream_*.py` say which door has moved.
