# Handoff: WinLink 2026.11.9 – 2026.11.11

What changed from commit `b67e49a` ("No second encryption inside the built-in Tailscale", the state this
work started from) to `v2026.11.11`, why, and how. `git log b67e49a..v2026.11.11` has every commit;
`git diff b67e49a v2026.11.11 -- <file>` shows any one change.

Three releases came out of it: [2026.11.9](https://github.com/AG2M4N/WinLink/releases/tag/v2026.11.9),
[2026.11.10](https://github.com/AG2M4N/WinLink/releases/tag/v2026.11.10) and
[2026.11.11](https://github.com/AG2M4N/WinLink/releases/tag/v2026.11.11). `main` and `test-opus` point at the same commit.

---

## 1. Android app

### 1.1 Freezing while receiving files
- **Problem:** the app froze while a big file arrived.
- **Cause:** `mobile/src/core/wire.ts` joined every incoming chunk onto one growing buffer (quadratic
  copying), and the JS thread never yielded.
- **Fix:** incoming data is kept as a queue of chunks (`ensure(n)` joins only what a read needs). The
  socket is paused above 4 MB buffered and resumed below 1 MB. `breathe()` yields to the UI, but only
  while the app is on screen (`setOnScreen()`). Large sends go frame by frame, and other sends wait for
  them (`bigSend`).

### 1.2 Staying connected in the background
- **Problem:** the app dropped offline a few minutes after leaving the screen.
- **Cause:** React Native pauses all JS timers in the background (`JavaTimerManager.onHostPause`), so
  keep-alives and retries stopped.
- **Fix:** a native 200 ms clock (`onTick` from `WinlinkNativeModule.kt`) drives JS timers.
  `mobile/src/bgtimers.ts` replaces `setTimeout`/`setInterval`, with ids starting at 2^30 and errors
  rethrown through the original timer. It is installed from `polyfills.ts`.

### 1.3 Battery
- `LinkService.kt` holds the wake lock and Wi-Fi locks only while the screen is on, or while the app is
  busy (sound playing or shared, a transfer running), via a SCREEN_ON/OFF receiver and `markBusy()`.
  The function is not called `setBusy`, which clashed with the `busy` property's setter on the JVM.
- On screen-on it sends `onScreen` so JS reconnects at once.

### 1.4 Hands-free copying ("Send copies automatically")
- **How it works:** with `READ_LOGS` (granted once over ADB) and "display over other apps",
  `ClipWatcher.kt` runs `logcat -b system -T <now> ClipboardService:E *:S`. When Android logs that it
  denied WinLink clipboard access, the watcher opens the invisible `ClipboardActivity` (`AUTO` extra,
  2 s timeout), which reads the clip and passes it to JS. `markOwnClip()` stops clips that came from a
  computer being sent back. The UI is `AutoClipCard` in `App.tsx`; the manifest declares both permissions.
- **Fix in 2026.11.10, stopping after about an hour:** on Android 13+ the system asks the user before
  every new log reader, and refuses silently if the app isn't on screen. A reader restarted from the
  background read nothing forever while looking alive. Now the reader is only (re)started while the app
  is in front (`inFront()`). A probe (`canRead()`, `logcat -d -t 5`) runs first, so the prompt is
  answered before the long-running reader starts. If the reader ends, the watcher pauses, posts a
  notification, and resumes from `OnActivityEntersForeground` or the JS status poll. If the user
  answers "Don't allow", it isn't asked again until the switch is toggled. `paused`/`refused` show in the card.
- The reader's end is logged as `clipboard watcher: the log reader ended after N min (exit code X)`.

### 1.5 Crash after a few hours (2026.11.11)
- **Symptom:** `OutOfMemoryError: pthread_create (1040KB stack) failed`, with the app at about 640 MB.
  Seen in `adb logcat -b crash -d` and `dumpsys activity exit-info`.
- **Cause:** `react-native-tcp-socket` 6.4.3 (the latest) gives each socket two
  `Executors.newSingleThreadExecutor()`s and never shuts them down, so every connection leaked two
  threads. The built-in Tailscale status check (`src/anywhere.ts`) opens a connection every 10 s, which
  is about 720 leaked threads an hour.
- **Fix:** the library is now a copy in `mobile/vendor/react-native-tcp-socket`, used through
  `"file:./vendor/react-native-tcp-socket"`, with `mobile/.npmrc` `install-links=true` so it's copied,
  not symlinked. Changes, each marked "WinLink" and listed in its `WINLINK.md`:
  - `Threads.single()` executors whose thread ends after 5 idle seconds.
  - Destroyed and failed sockets are removed from the socket map.
  - `end()`, `write()`, `pause()`, `resume()` and the socket options tolerate unknown ids.
  - A socket destroyed before it connected is closed on connect.
  - The network-request timer is shut down.
- **Updating the library later:** copy the new version over it and re-apply `WINLINK.md`'s list.

### 1.6 Phone as a trackpad
- A **Trackpad** tab (`TrackpadPage` and `Trackpad` in `App.tsx`, icon `assets/tabs/trackpad.png`)
  handles PanResponder gestures: move, tap, double-tap, two-finger tap (right-click), two-finger
  scroll, tap-and-drag, and Left/Right buttons.
- `controller.ts` coalesces moves to one message per 16 ms and sends
  `{"type":"pointer","op":"move|button|click|scroll",…}` on the control link (`node.ts` `sendPointer`).
  If the computer refuses (`op:"no"`), the reason shows as a notice.

### 1.7 Pairing
- **Problem:** a pairing request flashed up and disappeared.
- **Fix:** a Bonjour "gone" no longer deletes a peer that's mid-pairing (`node.ts`).
- The matching fixes on the computers are under 2.3.

---

## 2. Mac, Windows and Linux app (`src/`)

### 2.1 Trackpad receiver: `src/pointer.py`
- `Pointer.handle(peer, msg)` is used only while kvm conf `allow` ("Let other computers control this
  one") is on. If it can't work, it tells the phone why, once.
- **Backends:**
  - **Windows:** `user32.mouse_event`.
  - **Mac:** CoreGraphics, with `CGEventCreateScrollWheelEvent2`. It's the non-variadic one; the
    variadic call breaks on Apple Silicon. Needs Accessibility.
  - **Linux** (2026.11.10): a virtual mouse through `/dev/uinput` (`_Uinput`: REL_X/Y, hi-res wheel
    plus whole notches), which works on Wayland and X11. It falls back to XTest on X11 without uinput
    access.
- Fractions of a pixel are carried over, so slow moves still move. Scrolling follows the fingers.
- **Linux access:** the packages install `/usr/lib/udev/rules.d/70-winlink-uinput.rules` (`TAG+="uaccess"`,
  the same rule Steam uses for controllers) and `/usr/lib/modules-load.d/winlink-uinput.conf`, and
  `postinstall.sh` loads the module and triggers udev. `install_linux.sh` offers the same with sudo.
  `winlink --check` reports the trackpad and Opus.

### 2.2 Keyboard and mouse (`src/kvm.py`)
- **"Starting" forever after an update** (PermissionError on `deskflow-core.exe`): `portable_core`
  stops stray `deskflow-core` processes from its own folder (`_stop_strays`) and renames locked old
  files to `.old-*` (`_old_copies`).
- **On a Mac it needs Accessibility.** Without it `deskflow-core` ends at once with "assistive devices does not trust this
  process". macOS gives the permission to WinLink's signature, not to its name: signed ad hoc, as until 2027.1.5, every
  update lost it, although WinLink was still ticked in the list. See "The Mac app's signature" below.
- **Certificate mismatch between two computers:** detected in Deskflow's output and fixed by swapping
  fingerprints again with a `rejoin` op (`_reswap`, `RESWAP_*`). Dial-backs are limited to 6 a minute,
  and only while the server runs.
- **Windows admin windows** (`src/kvm_elevated.py`, new): with *Work over admin windows* on, WinLink
  starts itself elevated through UAC (`ShellExecuteExW` "runas") as `WinLink --kvm-helper <port>
  <token>` (routed in `link.py`). The helper connects back to 127.0.0.1 with the one-time token and can
  only start or stop `deskflow-core`; it exits when WinLink closes. This avoids Deskflow's own daemon
  and its named-pipe weakness (CVE-2026-41477). `Engine.set_elevated` and `Sharing.set_elevated` are
  exposed in `app.py`; `state()` gains `can_elevate`, `elevated` and `elevated_problem`.

### 2.3 Pairing (`src/net.py`)
- The peer clean-up skips peers that are waiting for a code or connecting.
- `_peer_for` refreshes `last_seen`, and `_ask` and `_run_control` re-register a peer that was dropped
  meanwhile.
- The decline cool-down applies only after an explicit **Decline** (`peer.last_answer`).

### 2.4 Pictures
- `net.bmp_to_png` and `net.png_to_bmp` use Pillow, and `send_clip` always includes PNG (what phones use).
- `clip_win.py` also writes a DIB made from the PNG, so Paint and Office can paste.
- `clip_mac.py` reads JPEG, HEIC or any NSImage (iPhone photos through Universal Clipboard) and sends PNG.

### 2.5 Window (`src/webui/index.html`)
- **Look:** black whatever theme the computer uses (the title bar too: `App._black_frame`), flat blocks in a few
  bold colours, and one yellow for the thing to press. The colours are the variables at the top of the page; the phone
  has the same ones at the top of `mobile/App.tsx`, the notch in `src/notch_mac.py`, Android's own dialogs and launch
  screen in `mobile/plugins/black-theme.js`. The drawings are made in the page (`iso`, `box`, `ART`); the phone's
  `assets/art/*.png` are pictures of them.
- **Windows' contrast themes** are the exception: Windows picks the colours then, and takes away shadows, gradients and
  background colours. What those showed (edges, what's chosen, what's on, how far it is) is drawn with the theme's own
  colours under `@media (forced-colors: active)`, and the title bar is left to Windows. Anything new that's told by a
  shadow or a background needs a line there. To see it: Chromium's developer tools → Rendering → forced colors.
- **Motion:** nothing jumps. A redraw keeps the elements that are still there (`paint`, `blend`), so switches, bars and
  colours animate by themselves (CSS). `glide()` around a change lets what's new open, what's gone close, and everything
  that changed size or place get there on springs, the rest of the page with it; `fit()` does the same when the window
  changes size, and `hold()` keeps what you clicked under the pointer when a page gets shorter. New lists need a
  `data-key` per item, and what other code draws into needs `data-js`.
- **The page in a browser:** open `src/webui/index.html`. `sample.js` gives it sample data and answers clicks like Python
  does; the app never loads it. The phone app's motion is Reanimated's (`Part`, `Block`, `Chips` in `App.tsx`).
- **Controllers page:** the tester. `gamepad.Tester` reads one controller 60 times a second, only while the page is
  looked at, and `onPad` draws it. Another computer's controller can be tested without using it (`Use(virtual=False)`).
- **WinLink's own virtual controllers on Windows** look like real ones to XInput, and ViGEm's own answer for their
  slot is wrong. `_ViGEm` lets each one rest at tiny stick values of its own, and `_Windows.list()` leaves out the slot
  that shows exactly what was last sent. While Windows 11's on-screen keyboard for controllers is open, they all show
  nothing: then a new one is known by the slot that's new.
- **Vibration on a Mac** (`_MacMotor`): an engine stopped while its motor runs leaves the motor running until the
  controller is switched off, so it's stopped first, and every vibration ends by itself after 3 seconds unless it's asked
  for again. macOS squares the strength, so WinLink sends the root. What really reaches the controller (strong and weak
  motor in %, the 5th and 6th byte) is in the Bluetooth log:
  `log stream --predicate 'process == "bluetoothd" AND eventMessage CONTAINS "Set report {"'`.
- Responsive layout: a slimmer sidebar below 760 px, bottom bar below 480 px.
- **The notch (`src/notch_mac.py`, Mac):** one hand-drawn panel. `Notch.wanted()` picks what it shows (drop cards, a
  pairing request, transfers, a message, or the two ears) from `App._notch_live()`; `NotchView` springs to that size
  and draws it, with the window's drawings (`iso`, `box`) as paths. It uses no processor time while there's nothing to
  show. A click in the first half second is ignored: it was meant for what was there before. Minimised (`Notch.mini`),
  only the two ears show, until a click or a new device.
- **The corner (`src/corner.py`, Windows, and Linux under X11):** the same as the notch, as pop-ups at the bottom right.
  They're the page itself (`corner` in `index.html`, with the class "corner" on the body) in a second window without a
  frame, made the first time there's something to show. The page decides what shows and for how long, and says how high
  its panel is (`pop_size`); `corner.py` shows that much of the window (a window region; on Linux the rest is see-through)
  and never activates it. Nothing shows while WinLink's window is in front or a game or presentation fills the screen.
  Minimised (`mini`), it's a bar that stays until what it's about is over, somebody clicks it, or a new device asks. While
  the mouse is on the panel nothing leaves, but it only counts once it has moved there, as the panel may come up under it.
  WebKitGTK can miss that it left, so `corner.py` tells the page where the system sees it (`over`). In a browser:
  `index.html#corner`.
- The keyboard-and-mouse arrangement scales (`putAt`).
- The KVM tile shows a short status, with notes underneath.
- The *Detailed logging* switch layout is fixed, and there's a *Work over admin windows* row.

---

### 2.6 Screens (`src/stream*.py`, from 2027.1.7)
Another computer's screen, opened here, on a phone, or from another network. **[docs/streaming.md](streaming.md)** explains all of it: what's
inside, how new versions of Sunshine and Moonlight come in, the extra screen on Windows, and what to do when something changes.
- `stream.py` brings it together: `Screens` (this computer's screen for others, `serve`) and `View` (another one's, here). `app.py` only ties it
  in: `_screen_busy` (keyboard sharing and sound keep out of the way), `_can_update_now`, `_awake_loop`, `_quit`.
- `stream_host.py` is the only file that knows Sunshine, `stream_view.py` the only one that knows Moonlight, `stream_pair.py` the handshake
  between the two, `stream_pick.py` chooses the picture, `stream_here.py` says what this computer has, `stream_games.py` finds the games,
  `stream_setup.py` is Windows' one-time set-up, `stream_child.py` runs programs that end with WinLink.
- Phone: `mobile/src/core/screen.ts`, `mobile/modules/winlink-moonlight` (Moonlight's own source is fetched, not in this repository).
- From anywhere: `helper/screen.go`.
- `stream_air.py`: a Mac's Wi-Fi without pauses while a screen is open.
- **Sound** comes along by itself on a Mac and Linux. A Windows PC needs an output for it, and many have none (no speakers, monitor off): so the
  set-up adds a silent one, Steam's or VB-CABLE (the only part that isn't open source; one entry in `upstream.json` decides whether it's inside).
  Every real stream in the tests carries a tone that has to arrive (`mobile/tests/harness/sound.py`).
- What a stream teaches (`stream_pick.learn`) only counts when the graphics card had something to do: on a still desktop it's half asleep, and
  looks slow.
- A program started on Linux ends when the *thread* that started it does (`PR_SET_PDEATHSIG`), so they're all started by one thread that stays.
- Names in `index.html`'s script must not be ones that pywebview uses in the page (`keys`, for example): the whole window stops working then.

## 3. Builds, tests, docs

- **`packaging/build_opus.sh`:** curl retries, plus `--ssl-revoke-best-effort` on Windows runners,
  fixing CRYPT_E_REVOCATION_OFFLINE.
- **`.github/workflows/tests.yml`:** new jobs alongside the existing ones:
  - `windows-controllers`: `mobile/tests/harness/win_controllers.py` on GitHub's Windows 11, with the real ViGEmBus
    driver and the real window: which controllers are listed, the tester, vibration, the black title bar, and a contrast
    theme switched on and off again. It leaves pictures of the window with the run. Then the pop-ups
    (`corner_window.py`): a second WinLink pairs and sends files, real clicks press the buttons, and the program in front
    must keep the focus. On Windows Server also on a screen scaled to 150%. `linux-popups` does the same under X11.
  - `page-motion`: `mobile/tests/harness/page_motion.mjs` opens the page in WebKit and Chromium: random changes end up as
    if drawn afresh, nothing moves far in one frame, what you look at stays put, screens can be dragged around, and
    (Chromium) everything can still be told with a contrast theme.
  - `mac-notch`: `mobile/tests/harness/mac_notch.py` runs the notch panel with made-up events and clicks. Add `pill` to see
    it as on a Mac without a notch (GitHub's have none), `calm` for reduced motion.
  - `mac-permission`: `mobile/tests/harness/mac_permission.sh` gives a tiny WinLink.app the Accessibility permission and
    updates it: signed with a key it keeps it, signed ad hoc it loses it.
  - `phone` (only when started with *phone* ticked; `phone.yml`): builds the Android app and runs it on an emulator, paired with a
    real WinLink (`mobile/tests/harness/android_app.py`), filming it. It also opens that computer's screen, sent by a real Sunshine.
  - `mac-wifi`: puts the service for a Mac's Wi-Fi without pauses there for real (`mobile/tests/harness/mac_air.py --for-real`), uses it, crashes
    WinLink with it, and takes it away.
  - `screens`: three WinLinks open each other's screens, and a phone does, with stand-ins for Sunshine and Moonlight.
  - `tailscale-helper`: the built-in Tailscale's tests, among them a screen's connections over a tailnet of its own.
- **`.github/workflows/stream.yml`** streams a real picture with the real programs on Windows, Mac and Linux, and does Windows' set-up for real
  (drivers, firewall, the extra screen, a crash in the middle). **`stream-updates.yml`** looks for new versions every Monday.
  - `linux-trackpad`: `mobile/tests/harness/linux_trackpad.py` creates the real uinput device and
    reads its events back, 10 checks.
  - `phone-socket-threads`: `mobile/tests/harness/TcpThreadsTest.java` shows that 1,000 connections
    use 2,000 threads briefly, then 0, with tasks kept in order.
- **Phone suites** (`npm run test:protocol / faults / switch`) pass. On Windows, run them with
  `PYTHONUTF8=1`.
- **Docs:**
  - **README:** rewritten twice; now short, with every feature in a collapsible section and the apps
    named by system.
  - **Screenshots:** `docs/screenshots/` was re-rendered, including replicas of the Android app.
  - **Linux guide:** notes on Wayland, uinput, Opus and apt's harmless "unsandboxed" message.
- **The Mac app's signature** (`packaging/mac/sign.sh`): releases are signed with a certificate WinLink made for itself
  (`packaging/mac/make_signing_key.sh`), so macOS takes every version for the same app and keeps its permissions. The key is
  only in the repository's secrets (`MAC_SIGNING_KEY_BASE64`, `MAC_SIGNING_KEY_PASSWORD`), and `certificate.txt` says which
  one it is: the build stops if it's another one. It isn't a certificate from Apple, so macOS still asks the first time.
- **Releases:** pushing a `v<version>` tag (matching `VERSION` in `src/net.py`) builds a draft with 8
  downloads; it was published with `gh release edit <tag> --draft=false --latest`.

## 4. Not verified, and open questions

- Screens: GitHub's machines have no real graphics chips, controllers, loudspeakers or Wi-Fi, don't restart, and have no laptop's second
  screen. Before a release about screens, try it on real devices. Done on 2027-01-02: HP (RTX 5060 Ti) → MSI laptop by cable at 2560 × 1440,
  165 Hz; MSI (RTX 3060) ↔ MacBook Air by Wi-Fi at 60 Hz; MacBook Air → Galaxy S23 with touch, typing and sound. Not tried yet: controllers
  through a screen, games in full screen, HDR, and real Linux PCs.
- The real UAC prompt for *Work over admin windows*. The helper was tested end to end with a stand-in
  program.
- The Linux trackpad on a real Wayland desktop. CI proves the kernel gets the right events.
- The 2026.11.11 thread fix on the phone over a full day. Confirm with
  `adb shell dumpsys activity exit-info local.winlink` (no new `APP CRASH`) and
  `adb shell ps -T -p $(adb shell pidof local.winlink) | wc -l` (the thread count should stay
  flat, in the low hundreds).
- On Android 13+, a restarted log reader always needs the user's **Allow**. A way round it with no
  prompt is a Shizuku helper (shell-level access); this was discussed but not built.
- Keyboard and mouse sharing on Wayland depends on the desktop: GNOME and KDE Plasma 6.1+ work, Sway
  and Hyprland don't. Untested here.
