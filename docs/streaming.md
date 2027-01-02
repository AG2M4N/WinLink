# Opening another computer's screen

WinLink shows one computer's screen on another, with its sound, keyboard, mouse and controllers, fast enough for games.
Inside are programs by other people, unchanged:

| Job | Program | Where it runs |
|---|---|---|
| Sends the screen | [Sunshine](https://github.com/SunshineStream/Sunshine) (GPL-3.0) | the computer whose screen is opened |
| Shows it | [Moonlight](https://github.com/moonlight-stream/moonlight-qt) (GPL-3.0) | the computer in front of you |
| Shows it on a phone | [Moonlight for Android](https://github.com/moonlight-stream/moonlight-android) (GPL-3.0), built from its source | WinLink's Android app |
| A screen that isn't there | [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver) (MIT, signed) | Windows, when the monitor can't do what the other side can |
| A speaker that isn't there | the driver of [Synchronous Audio Router](https://github.com/eiz/SynchronousAudioRouter) (MIT, signed by Microsoft) | Windows without Steam: sound even if the PC has no speakers |

They come with WinLink. Nobody installs them, types a code, or sees their settings.

## Two rules

1. **Unchanged.** No patches, no copied code. A new version by their developers is a new file, nothing more.
2. **Only the doors they built.** Sunshine: its settings file, its local web API, the GameStream protocol. Moonlight: its
   command line, its settings file, its log. What a version can do is asked, not assumed (see "When something changes").

## New versions

`packaging/stream/upstream.json` says which version of each program is inside, with the checksum of every file.

- `packaging/stream/fetch.py` fetches them for one system, checks them and unpacks them into `bin/stream/`. For the phone app
  (`fetch.py android`) it fetches Moonlight's source, and its commit has to be the one in the list. The libraries Moonlight needs there,
  and what may not be thrown away when the app is shrunk, are read from its own build files.
- `packaging/stream/updates.py` asks GitHub for newer versions and for security advisories that touch the ones inside.
  With `--write` it puts the newer ones into the list.
- `.github/workflows/stream-updates.yml` does that every Monday: it builds the new list, **streams a real picture and a tone with it**
  (`stream.yml` between computers, `phone.yml` to an Android phone), and opens a pull request that says what's new and whether it passed.

So an update is: read the pull request, merge it, release WinLink.

**Apollo** is a variant of Sunshine with a virtual screen of its own. WinLink can drive it (`Apollo` in
`src/stream_host.py`; the tests cover both), but doesn't ship it: its last release, 0.4.6 of July 2025, lets devices in
that were never paired ([GHSA-ph75-mgxh-mv57](https://github.com/LizardByte/Sunshine/security/advisories/GHSA-ph75-mgxh-mv57),
critical; fixed in Sunshine 2026.516). When there's a release without that hole, it can go into the list.

## How it works

```
  the computer in front of you                      the computer whose screen is opened
  ----------------------------                      -----------------------------------
  page "Screens" -> stream.View   == WinLink's ==>  stream.Screens.serve    allowed? which picture? the extra screen?
                        |          encrypted link        |
                        |   <== port, picture ==         |-- stream_host.Sunshine   starts it, waits, hands in the code
  stream_pair.pair  ----|------- GameStream ----------->|        (its own folder, ports 46984-47010, login)
  stream_view.Moonlight |------- picture, sound ------->|
```

- **The link** is an ordinary WinLink connection of its own kind (`screen`, like `pad` for controllers), so only paired devices get
  that far. The first lines of `src/stream.py` say what travels over it. While it's open, the screen is; when it closes, for
  whatever reason, Sunshine stops soon after. A phone does the same in `mobile/src/core/screen.ts`.
- **Off at first.** Nobody can open a screen until "Share this computer's screen" is switched on there.
- **Sunshine only runs while somebody looks** (and once for a moment when sharing is switched on, to see what the computer can do).
  Its folder is `<WinLink's folder>/stream/host`. It uses ports of its own, so it gets along with a Sunshine or Apollo somebody installed.
- **Pairing** is the GameStream handshake (`stream_pair.py`). The four digits travel over WinLink's encrypted link, and WinLink hands
  them in on the other side. Whoever is forgotten in WinLink is forgotten there too.
- **Moonlight** runs in `<WinLink's folder>/stream/view`, in its own "portable" mode, so it never mixes with an installed one.
- **From anywhere:** the two programs can't see the Tailscale that lives inside WinLink. Its helper (`helper/screen.go`) carries what they
  send each other, TCP and UDP, for as long as the screen is open, and only between those two devices.
- **Games** come from Steam and the Epic Games launcher (`stream_games.py`), and are opened the way Sunshine's documentation says.
- **On a Mac Sunshine doesn't announce itself** (`DNSSD_UDS_PATH` in `stream_host.py`): macOS would ask the person whether it may look for
  devices on the network, and WinLink tells the other side itself.
- **Out of the way:** while a screen is open, WinLink doesn't share that computer's keyboard and mouse (`kvm.Sharing.pause`), doesn't play
  its sound a second time, doesn't update itself, and doesn't let the computer sleep. Opening a screen never waits for that.

## Windows: the extra screen

A PC can only send what its own monitor shows. So "Set up" on the Screens page (`stream_setup.py`) does once, after one question of
Windows' own, what needs an administrator: firewall rules for Sunshine and for WinLink itself (from local networks and Tailscale only), the Virtual Display
Driver, ViGEmBus for controllers, and a silent speaker. "Undo" and the uninstaller take it away again.

- The driver's screen is a device that's **switched off**. Two scheduled tasks switch it on and off without an administrator. All they
  do is run `pnputil` on that one device, and nobody but an administrator can change them.
- The PC chooses the picture first and then adds a screen of just that size and rate. It becomes the only one, and the PC's own monitor is
  dark meanwhile. If the PC's only sound is in that monitor, the monitor stays on beside it: then the windows come over, and the two
  screens only touch at a corner so that the pointer doesn't slip away.
- Text on it is as large as the one who looks is used to (`stream_setup.scale`).
- **A laptop** shows the same picture on a new monitor at first ("Duplicate"), as one display with two monitors. Sunshine can't find the extra
  one then, so `arrange()` separates them first (`twin` in `monitors()`).
- **After a restart of Windows** `pnputil` says once that the device isn't connected. The task's second step uses PowerShell's
  `Enable-PnpDevice` then.
- When something about the set-up changes, count `REVISION` up: PCs with the older one are offered "Set up" again.
- **While Windows asks for administrator rights, or is locked, no program may see the screen.** WinLink waits with trying itself out, and tells
  whoever wants to look. If Sunshine can't use the extra screen, this PC's own is sent.
- **The own monitor always comes back:** when the screen is closed, with Ctrl+Alt+Shift+Q on the PC itself, by itself within a second or
  two if WinLink crashes (the task waits for that), and at every start of Windows.
- **Closed and opened again in the same moment:** the task that switches the screen off holds the file `in-use` while it does, and WinLink takes that
  file before it switches one on. So the last one's end can't take the next one with it.

## Keyboard, mouse and controllers

The ones of whoever looks control the computer, beside its own. Both sides have a say, and it takes a yes from both:

- who looks: *Keyboard and mouse* and *Controllers* on the Screens page, "this PC's" or "its own" (`input` in the question `open`; in the phone
  app what a finger does, and *Controllers*);
- the computer itself: *Others may control it too*. Taken back, an open screen closes.

What isn't wanted, Sunshine doesn't take (`keyboard`, `mouse` and `controller` in its settings, `Sunshine.let_control`). It reads those only when it
starts, so a change counts from the next screen on. Without keyboard and mouse, Moonlight leaves the ones here alone: no system keys, a pointer
that isn't caught, and a window without a frame instead of the whole screen, so the person can go on working on another monitor.

## Sound

It comes along with every screen (48 kHz stereo), and the computer whose screen it is stays quiet meanwhile. Moonlight plays it where it's
looked at. A microphone doesn't travel the other way: neither program does that.

- **A Mac:** Sunshine takes the sound of the whole system and mutes its speakers (macOS 14.2 and newer).
- **Linux:** Sunshine plays everything into a silent output of its own (PulseAudio, PipeWire).
- **Windows** can only pass on what some output plays. Without speakers, headphones or a monitor with sound, programs can't make any sound at all,
  which is how many a PC in another room is. So there's an output that plays into nothing, and while a screen is open everything goes there
  (`virtual_sink`): Steam's "Steam Streaming Speakers" if Steam is installed, else one of WinLink's own, called "WinLink".
- **WinLink's own** is only there while somebody looks (`Screens._mind_speaker`, `stream_setup.Speaker`), so it's never in anybody's way. The set-up adds
  the driver of [Synchronous Audio Router](https://github.com/eiz/SynchronousAudioRouter): it makes a speaker for the program that holds its door open,
  and takes it away when that program ends, however it ends. That program is WinLink's helper (`linkts speaker`, `helper/speaker_windows.go`). The driver
  has no clock, so the helper also says every 10 ms that another 10 ms have been played. Everything it uses is described in the driver's
  [docs/behavior.md](https://github.com/eiz/SynchronousAudioRouter/blob/v0.14.0/driver/docs/behavior.md) (appendix A has the numbers). Not on Windows for
  ARM, or older than Windows 10 2004. Only this person and Windows' own sound may use the driver.
- **The PC's own speaker comes back** when the screen is closed: Sunshine does that, and WinLink too (`sound_before`, `sound_back`), in case Sunshine
  ends hard.
- A PC without any output that wasn't set up says so to whoever looks (`note` in the answer to `open`).
- WinLink's own *Share sound* steps aside, so nothing is heard twice (`_mind_sound` in `app.py`).

## A Mac: its Wi-Fi without pauses

To look for AirDrop, AirPlay and Handoff devices (AWDL), a Mac's only Wi-Fi radio leaves the network twice a second, for up to a tenth of a
second. `stream_air.py` recognises that by its rhythm (every 524 ms, towards the router) and offers "Set up" on the Screens page. After
macOS has asked for the password once, there's a small service of the system: `/Library/LaunchDaemons/local.winlink.wifi.plist` and
`/Library/Application Support/WinLink/winlink-wifi`, six lines of shell that only root can change.

- macOS starts it when WinLink connects to its socket, as it does with ssh. It switches the search off for as long as WinLink sends a line every
  second. When a screen is closed, or WinLink ends or crashes, the connection is gone and the search is back at once.
- It does nothing else, and only the person who set it up can connect to it. "Undo" takes it away.
- Measured on a MacBook Air (M-series, 5 GHz): before, 12 pauses in 6 seconds, the longest 99 ms; after, none, and no answer above 14 ms.

## The picture

`stream_pick.py` decides resolution, refresh rate, bitrate and codec, on the computer that sends, from what's known:
the receiving screen, the sender's chip, the connection (measured by whoever opens it, and again after 12 hours or on another
network), and how the last streams between these two went. Moonlight writes down after every stream how long encoding, the
network and decoding took; what was too slow is lowered next time, what had room is raised.

## When something changes

- `src/stream_host.py` and `src/stream_view.py` are the only files that know these programs. Each asks first: Sunshine's
  API whether it lists waiting devices (since 2026.906), Moonlight's `--help` which options there are.
- The tests say which door has moved: `stream_real.py` (one stream with the real programs, and a tone that has to arrive: `sound.py`), `stream_two.py` (two whole WinLinks, with the
  real programs or with stand-ins), `win_screen.py` (Windows' set-up, the extra screen and the silent speaker), all run by `stream.yml`; `mac_air.py` (a Mac's Wi-Fi); and
  `android_app.py` (the phone), run by `phone.yml` (from `tests.yml`, with *phone* ticked).
- **Known, and worked around:** Sunshine 2026.9 looks for a paid controller driver for 24 seconds when it starts (`stream_host._Door`);
  on a Mac it ends itself 10 seconds after a stream (`stream.REST`); Moonlight's Vulkan drawing crashes on some Macs (then Metal is used).
  When a new version is without one of these, the workaround can go.
- **The phone app is shrunk**, and a part that only gets looked up by its name would be thrown away without a word. Moonlight's own list of
  what to keep is used as it is (`winlink-moonlight/android/build.gradle`), nothing is renamed (`-dontobfuscate` in `mobile/app.json`, as in
  Moonlight's own build), and `packaging/stream/check_apk.py` looks into every finished app.
