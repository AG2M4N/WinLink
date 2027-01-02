<p align="center">
  <img src="assets/WinLink.png" width="96" alt="WinLink icon">
</p>

<h1 align="center">WinLink</h1>

<p align="center">
  <b>Your Mac, Windows, Linux and Android devices, working as one.</b><br>
  One clipboard · files and folders · any computer's screen and games · sound anywhere · one keyboard and mouse · your phone as a trackpad
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-blue"></a>
  <img alt="macOS" src="https://img.shields.io/badge/macOS-13%2B-555">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%7C%2011-555">
  <img alt="Linux" src="https://img.shields.io/badge/Linux-X11%20%7C%20Wayland-555">
  <img alt="Android" src="https://img.shields.io/badge/Android-10%2B-555">
</p>

<p align="center">
  <a href="https://github.com/AG2M4N/WinLink/raw/main/docs/demo/winlink-demo.mp4"><img src="docs/demo/winlink-demo.gif" width="880" alt="The WinLink demo (54 seconds): pairing, one clipboard, one keyboard and mouse, the phone as a trackpad, files, sound and connecting from anywhere"></a>
</p>

WinLink is a free app for **Mac, Windows, Linux and Android**. Install it on each device and pair them
once: from then on they find each other and stay connected by themselves. No accounts, no cloud, no IP
addresses to type. Everything goes directly between your own devices, encrypted.

## Highlights

- 📋 **One clipboard.** Copy text, pictures or files on any device, paste on any other.
- 📱 **Hands-free copying from Android.** What you copy on the phone reaches your computers with no tap.
- 🖱️ **Your phone as a trackpad** for any of your Macs and PCs.
- ⌨️ **One keyboard and mouse** across Mac, Windows, Linux and Android phones: move the pointer off one screen onto the next.
- 📁 **Files and folders** in any direction, with resume if the connection drops.
- 🖥️ **Any computer's screen, here:** open a PC's desktop or its games on another computer or your phone, fast enough to play.
- 🔊 **Sound anywhere:** play one device's sound on another.
- 🎮 **Game controllers:** use a controller on another computer, with vibration, and test every button.
- 🌍 **From anywhere:** at home on Wi‑Fi, or across the internet with built-in Tailscale.
- 🔒 **Private:** paired with a 4-digit code, encrypted end to end, no cloud.

## Download

Get the latest version from the **[Releases](../../releases/latest) page**.

| System | File | Install |
|---|---|---|
| **Mac** (macOS 13+) | `WinLink-mac-AppleSilicon.dmg` or `WinLink-mac-Intel.dmg` | Drag **WinLink** to Applications. First time: right-click → **Open** (macOS 15: *Privacy & Security* → **Open Anyway**). |
| **Windows** 10/11 | `WinLink-Setup.exe` | Run it. No administrator needed. |
| **Ubuntu, Debian, Mint** | `winlink_…_amd64.deb` (`_arm64.deb` for ARM) | `sudo apt install ./winlink_*.deb` |
| **Fedora** | `winlink-….x86_64.rpm` (`.aarch64.rpm` for ARM) | `sudo dnf install ./winlink-*.rpm` |
| **Other Linux** | the source code | `sh install_linux.sh` |
| **Android** 10+ | `WinLink-Basic.apk` or `WinLink-Full.apk` | Open it on the phone (see below for which). |

To update, install the new version over the old one: pairings and settings stay.

**Which Android app?** Both do everything (clipboard with photos, files, sound, trackpad, from anywhere)
except one thing:

| | **WinLink Basic** | **WinLink Full** |
|---|---|---|
| Use the phone with your **computer's mouse and keyboard** | — | ✓ |
| Accessibility permission | never asked for | needed for that one feature, and only if you turn it on |
| Play Protect warning when installing | no | yes (any app with an accessibility service gets one) |

Not sure? Take **Basic**. You can switch at any time by installing the other one over it: they're the same
app, so pairings and settings stay.

<details>
<summary><b>Notes for each system</b></summary>

- **Mac:** allow WinLink to find devices on your local network when asked. Keyboard and mouse sharing and
  the trackpad need WinLink under *System Settings → Privacy & Security → Accessibility*; sharing the
  Mac's sound or screen needs *Screen & System Audio Recording*. WinLink shows a button for each.
- **Windows:** if Windows Firewall asks, allow **Private networks**. Works on Windows on ARM too.
- **Linux:** works with GNOME, KDE, Cinnamon, Xfce and others, on Wayland or X11. Log out and back in once
  after installing (for the phone trackpad). `winlink --check` shows what works and what to install. If
  apt ends with *"N: Download is performed unsandboxed as root…"*, that's only a note: WinLink is installed.
  Servers without a desktop: see the **[Linux guide](docs/linux.md)** (`winlink daemon`, every command, systemd).
- **iPhone:** no app yet, but your iPhone can join in through a Mac (see *iPhone copies* below).

</details>

## Getting started

1. Install WinLink on two devices on the same Wi‑Fi and open it.
2. They find each other. Click **Connect** on one (in the Android app: tap the computer).
3. The other shows a **4-digit code**. If both screens show the same code, click **Allow**.

That's it: they reconnect by themselves from now on. Pair each pair of devices once.

## Features

Click a feature for how it works.

<details>
<summary>📋 <b>Clipboard</b>: copy on one device, paste on the others</summary>
<br>

<p align="center"><img src="docs/screenshots/clipboard.png" width="680" alt="Clipboard page with history"></p>

- **Text and pictures** just appear on your other devices, with nothing to press. Pictures paste into any
  Windows app (Paint, Word, Outlook…), and go both ways with the Android app.
- **Photos and Android:** copy a photo in Gallery or Google Photos and it reaches your computers as it was
  taken (full quality JPEG; HEIC and WebP are converted). A photo *file* copied in Finder, Explorer or a
  Linux file manager goes straight onto the phone's clipboard, ready to paste into any app (up to 30 MB,
  the first photo if you copied several). Phones can't paste files, so for them the photo travels when you
  copy it, not when you paste.
- **Files and folders** copied in Finder, Explorer or a Linux file manager work too. Only their names go
  across when you copy; the files travel when you paste (in Explorer, or with ⌘V in a Finder window), or
  click *Save* on the Clipboard page.
- **History:** the last 50 things copied on any device. Click one to copy it again.
- **From the Android app:** tap **Send clipboard**, the Quick Settings tile, or the notification's button.
  Or set it up once to send with no tap at all (next feature).
- **iPhone copies, through your Mac:** with Apple's Universal Clipboard (Handoff on, same Apple ID), what
  you copy on an iPhone lands on your Mac, and WinLink passes it on to everything else.

</details>

<a name="automatic-copying-from-an-android-phone-one-time-setup"></a>
<details>
<summary>📱 <b>Hands-free copying from Android</b>: a one-time setup with ADB</summary>
<br>

<table>
  <tr>
    <td width="36%" align="center">
      <img src="docs/screenshots/phone-clipboard-setup.png" width="240" alt="The setup steps in the Android app's Clipboard tab, with the adb command">
    </td>
    <td>

After this setup, **everything you copy on the phone, in any app, reaches your computers straight away.**

Android stops apps reading the clipboard in the background, for privacy. The way around it on a normal
(not rooted) phone is a permission you give WinLink once **from a computer**, with Google's free ADB tool.
It takes about 10 minutes, once. The Android app shows the same steps in **Clipboard → Send copies
automatically**.

</td>
  </tr>
</table>

**1. Install ADB on a computer**

| | |
|---|---|
| **Windows** | `winget install Google.PlatformTools` (in Terminal), or download [Platform-Tools](https://developer.android.com/tools/releases/platform-tools) and unzip it. |
| **Mac** | `brew install android-platform-tools`, or download [Platform-Tools](https://developer.android.com/tools/releases/platform-tools) (then type `./adb` instead of `adb`). |
| **Linux** | `sudo apt install adb` · `sudo dnf install android-tools` · `sudo pacman -S android-tools` |

**2. Turn on USB debugging on the phone:** *Settings → About phone*, tap **Build number** seven times
(Samsung: *About phone → Software information*). Then *Developer options* → **USB debugging** on.

**3. Connect it** with a USB cable and run `adb devices`. On the phone, tick *Always allow* and tap **Allow**.

<details>
<summary>No cable? Use Wi‑Fi (Android 11+)</summary>

On the phone: *Developer options → Wireless debugging → Pair device with pairing code*. Then on the
computer: `adb pair <address:port shown>`, type the code, and `adb connect <IP address & port shown>`.

</details>

**4. Give WinLink the permission:**

```bash
adb shell pm grant local.winlink android.permission.READ_LOGS
```

If it prints nothing, it worked.

**5. On the phone:** close WinLink fully (swipe it away from recent apps) and open it again. In
**Clipboard → Send copies automatically**, turn the switch on and allow **display over other apps**. If
Android asks *"Allow WinLink to access all device logs?"*, tap **Allow**. Now copy something in any app
and paste it on your computer.

**Good to know**
- The permission stays through restarts and updates; redo it only after uninstalling WinLink.
- If Android pauses it, a notification says so: open WinLink and tap **Allow** if asked.
- WinLink only looks for the one line Android writes when something is copied, and the copy only goes
  to your own paired devices, encrypted. To undo it: turn the switch off, or uninstall WinLink.

| Problem | Fix |
|---|---|
| `adb` not found | Install ADB (step 1); on Windows, open a new terminal afterwards. |
| `adb devices` shows nothing or `unauthorized` | Unlock the phone, tap **Allow**, try another cable or port. |
| `more than one device/emulator` | Run `adb devices`, then add `-s` and the phone's serial: `adb -s <serial> shell pm grant …`. (The same phone can show up twice, by cable and by Wi‑Fi; either line works.) |
| `has not requested permission` | Update the Android app, then run the command again. |
| `Neither user 2000 nor current process has android.permission.GRANT_RUNTIME_PERMISSIONS` | Your phone's maker blocks ADB from granting permissions. **Xiaomi, Redmi, POCO:** in *Developer options*, also turn on **USB debugging (Security settings)** (it needs a SIM card and a Xiaomi account). **OPPO, Realme, OnePlus:** turn on **Disable permission monitoring**. Then unplug the phone, plug it back in, and run the command again. |
| `Shell does not have permission to access user 150` | Leave out `--user`: that's a protected profile such as Samsung's Secure Folder. |

</details>

<details>
<summary>🖱️ <b>Phone as a trackpad</b>: control any of your Macs and PCs from the Android app</summary>
<br>

<table>
  <tr>
    <td width="36%" align="center">
      <img src="docs/screenshots/phone-trackpad.png" width="240" alt="The Trackpad tab controlling Studio PC">
    </td>
    <td>

Open the **Trackpad** tab and pick a computer.

| Do this | To |
|---|---|
| Slide one finger | move the pointer |
| Tap / tap twice | click / double-click |
| Tap with two fingers | right-click |
| Slide two fingers | scroll |
| Tap, then touch again and slide | drag |

The computer needs *Let other computers control this one* on (the default). On a Mac, allow WinLink
under *Accessibility*. On Linux it works on Wayland and X11.

</td>
  </tr>
</table>

</details>

<details>
<summary>⌨️ <b>One keyboard and mouse</b>: move off one screen onto the next, Mac, Windows and Linux</summary>
<br>

<p align="center"><img src="docs/screenshots/keyboard-mouse.png" width="640" alt="Keyboard and mouse: screens arranged like on the desk"></p>

1. On the computer whose keyboard and mouse you want to use: **Devices → Keyboard and mouse → Share this
   computer's keyboard and mouse**.
2. Drag your other computers next to this screen, the way they stand on your desk.

- Built into the Mac and Windows apps. On Linux, install [Deskflow](https://github.com/deskflow/deskflow/releases/latest) 1.27+.
- **Ctrl and ⌘ swap** between Mac and PC, so ⌘C on a Mac keyboard is Ctrl+C on the PC.
- **Windows admin windows:** Task Manager and installers block ordinary apps. Turn on **Work over admin
  windows** and click **Yes** on Windows' prompt to keep control over them.
- It works at home and from anywhere, and fixes its own security certificates after a reinstall.
- **Android phones too** (WinLink Full only): see the next section.

</details>

<a name="your-computers-mouse-and-keyboard-on-android"></a>
<details>
<summary>📲 <b>Your computer's mouse and keyboard on Android</b>: the phone as one more screen (WinLink Full)</summary>
<br>

Move the pointer off your computer's screen and onto the phone, and use it with the mouse and keyboard.
It needs **WinLink Full** on the phone (`WinLink-Full.apk`) and keyboard and mouse sharing on the computer.

**Set it up once:**

1. **On the phone,** open WinLink → **Trackpad** tab → **Turn on in Accessibility**.
2. Find **WinLink mouse and keyboard** (on some phones under *Installed apps* or *Downloaded apps*), open
   it and turn it on. Android warns that it can control the phone: tap **Allow**.
   - **Greyed out, or "Restricted setting"?** Android 13+ blocks this for apps installed from a file. Go
     back, open **Settings → Apps → WinLink**, tap **⋮** (top right) → **Allow restricted settings**,
     confirm, then turn it on in Accessibility again. (The ⋮ item only appears after you've tried once.)
3. **On the computer:** **Devices → Keyboard and mouse → Share this computer's keyboard and mouse**, then
   drag the phone next to the screen, on the side where it sits on your desk.
4. Keep the phone connected to the computer in WinLink (*Stay connected* on, and run unrestricted in the
   background, so it isn't dropped when the screen is off).

**Using it:**

| On the computer | On the phone |
|---|---|
| Click | tap |
| Hold the button | long-press |
| Click and drag | swipe, scroll a list, or move things (picks up after a short hold) |
| Right-click | long-press |
| Mouse wheel | scroll |
| Typing | types into the text box you're in |
| Ctrl+C, V, X, A (⌘ on a Mac) | copy, paste, cut, select all |
| Esc, or the mouse's back button | Back |
| Windows key on its own (Ctrl on a Mac) | Home |
| Alt+Tab | Recents |
| Windows+N / Windows+A | notifications / quick settings |
| Volume and media keys | volume, play and pause, next and previous |

- **Android 13 and newer** type like a real keyboard. On Android 10–12, WinLink edits the text box
  directly, so a few apps may ignore the arrow keys or Enter.
- Some screens don't accept taps from other apps: the lock screen, some banking apps, and some games.
- **Play Protect** may warn when you install WinLink Full. Tap **More details → Install anyway**. If it
  blocks the install outright, install it from a computer with `adb install WinLink-Full.apk`, or use
  WinLink Basic, which never asks for this.
- **Privacy:** WinLink only acts on the mouse and keyboard from a computer you paired, over WinLink's
  encrypted link. The only thing it reads is the text box you're typing in, and it sends nothing from the
  phone. To take it back, turn it off in Accessibility, or install WinLink Basic over it.

</details>

<details>
<summary>📁 <b>Files and folders</b>: send anything, in any direction</summary>
<br>

<p align="center"><img src="docs/screenshots/files.png" width="640" alt="Files: transfers with progress"></p>

- **Mac, Windows and Linux app:** drop files on the window; on a Mac, drop them on the notch (below); on Windows,
  right-click → *Send to → WinLink*; on Linux, from Files, Dolphin or Nemo.
- **Android app:** *Share → WinLink* from any app. Received files go to *Downloads › WinLink*.
- Progress and **Cancel** on both sides. If the connection drops it carries on where it stopped, and
  switches to your home Wi‑Fi by itself when you get home.

</details>

<details>
<summary>⬛ <b>The notch on your Mac</b>: drop files on it, see what arrives, allow new devices</summary>
<br>

<p align="center"><img src="docs/screenshots/notch.png" width="680" alt="WinLink in the notch: a device that wants to pair with its code, a file on its way, and the cards to drop files on"></p>

Turn it on under **Settings → WinLink in the notch**. It's invisible until there's something to show:

- **Drag files to the top of the screen** and drop them on a device's card.
- **A device that wants to pair** shows there with its code: allow or decline it without opening WinLink.
- **Files on the move** show how far they are, then shrink to two small ears beside the notch. Point at them to see
  more or to stop a transfer; when a file has arrived, **Show** opens its folder.
- **Messages** from WinLink, while its window isn't in front.

On a Mac without a notch it's a slim pill at the top of the screen.

</details>

<details>
<summary>🔊 <b>Sound anywhere</b>: play one device's sound on another</summary>
<br>

<p align="center"><img src="docs/screenshots/sound.png" width="640" alt="Sound: sharing and playing"></p>

On the device whose sound you want elsewhere: **Sound → Share sound**, then pick where it plays. Works
between any of the apps, the Android app included.

- **At home:** lossless, about 20–50 ms behind (fine for videos).
- **Away from home:** compressed with Opus so it stays smooth on mobile data.
- **Delay:** *Auto* by default, or pick from *Lowest* to *Smooth*.

</details>

<details>
<summary>🖥️ <b>Screens</b>: open a computer's desktop or its games on another computer, or on your phone</summary>
<br>

<p align="center"><img src="docs/screenshots/screens.png" width="680" alt="The Screens page: a game from another PC open here, two PCs whose screens can be opened, and the choice of picture"></p>

1. On the computer whose screen you want elsewhere: **Screens → Share this computer's screen**. (Windows then has one more step,
   **Set up**, and asks you once. A Mac asks for *Screen & System Audio Recording*: turn WinLink on there, then **Quit & Reopen**.)
2. On the other computer: **Screens → Open its screen**, or pick one of its games. In the Android app: **Screen** on the computer's card.
3. To leave: **Ctrl+Alt+Shift+Q** (on a Mac **Control-Option-Shift-Q**). On the phone, swipe back twice.

Nothing else to install, no codes to type, and nothing to adjust:

- **The picture** is the best that both screens, the graphics chips and the connection can do together, up to 4K or 240 pictures a
  second. WinLink measures the connection first and learns from every time. *Sharp text* is for reading and writing, *Less data* for weak
  connections. The page says what kept it from being better.
- **Windows gets an extra screen** in the other computer's size and speed, so a PC with a small monitor, or with none, still gives a sharp
  picture. Meanwhile its own monitor is dark (unless its sound comes from there). The same keys on the PC itself bring it back.
- **Sound, keyboard, mouse and controllers** go along. The computer itself stays quiet meanwhile, and **Set up** gives a PC without
  speakers a silent one, so that there's sound too. Games come from Steam and the Epic Games launcher.
- **You choose who's in control:** the keyboard and mouse in front of you, or only the other computer's own, for example when it stands
  next to you. The same for controllers. And each computer can say that others may only watch.
- **Private:** off until you switch it on, only for devices you've paired, always encrypted. The computer says who's looking, and
  **Stop** ends it.
- **A cable is best.** On Wi‑Fi, 5 GHz works well.
- **A Mac's Wi‑Fi pauses** twice a second to look for AirDrop and AirPlay devices, and then pictures jump. WinLink notices that and offers
  **Set up**: after one question for your password, it stops that searching whenever a screen is open, and only then.
- **From anywhere** too, with *Connect from anywhere* on. The picture then uses less data.
- Windows' own sign-in and administrator questions can't be seen from elsewhere.

Inside are [Sunshine](https://github.com/SunshineStream/Sunshine) and [Moonlight](https://github.com/moonlight-stream), unchanged, and the
[Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver). The silent speaker is Steam's where Steam is, else
it's made with the driver of [Synchronous Audio Router](https://github.com/eiz/SynchronousAudioRouter). New versions of them come with WinLink's
updates ([how](docs/streaming.md)).

</details>

<details>
<summary>🎮 <b>Game controllers</b>: play on another computer, and test that every button works</summary>
<br>

<p align="center"><img src="docs/screenshots/controllers.png" width="640" alt="The Controllers page: a controller shown live, with a value for every button, both sticks and vibration"></p>

- **Test it:** open **Controllers** and press something. Buttons light up, triggers and sticks show their values, and
  the vibration buttons shake the real controller. It counts what you've tried, so you know when everything works.
- **Use it on another computer:** on the computer with the controller, turn on **Share this computer's controllers**.
  On the one with the game, press **Use here**: games see an Xbox controller. **Test** there shows what arrives.
- Xbox, PlayStation, Switch Pro and most others work. The game can run on **Windows** (WinLink offers a small driver, once)
  or **Linux**; a Mac can share its controllers, but macOS doesn't let apps add one.
- **Vibration** comes back to the real controller when the game runs on Windows and the controller is on a Mac or Windows PC.
  No vibration at all? Many controllers switch it off when their battery is low. On a Mac, **Controllers** shows how full it is.

</details>

<details>
<summary>🌍 <b>Connect from anywhere</b>: your devices find each other on any network</summary>
<br>

1. Switch on **Connect from anywhere** in each app (in the Android app: *Away from home*).
2. Click **Sign in** and use the **same Tailscale account** on every device (a free one is enough).

Tailscale is built in: nothing else to install. Back home, WinLink switches to your Wi‑Fi without
interrupting anything.

</details>

<details>
<summary>🔋 <b>Android app in the background, and battery</b></summary>
<br>

- Turn on **Stay connected** and allow WinLink to run in the background when asked, so files, clipboard
  and sound keep arriving with the app closed.
- With the screen off and nothing going on, WinLink lets the phone sleep and your computers show it as
  offline. It reconnects as soon as you turn the screen on.

</details>

<details>
<summary>🪟 <b>The Mac, Windows and Linux app</b>: any window size, tray and menu bar</summary>
<br>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/settings.png" alt="Settings"></td>
    <td width="50%" align="center"><img src="docs/screenshots/small-window.png" width="200" alt="A narrow window: the pages move to a bar along the bottom"></td>
  </tr>
</table>

- Make the window any size: in a narrow one, the pages move to a bar along the bottom.
- With one of Windows' **contrast themes** on, WinLink uses that theme's colours.
- Lives in the **menu bar** (Mac) or **tray** (Windows, Linux), with quick switches. **Open at login** in Settings.
- **Pop-ups in the corner** (Windows, and Linux with X11 and desktop effects): a device that wants to pair shows at the bottom right of the
  screen, with its code and **Allow**, and so do files on their way and WinLink's messages. They never take the keyboard
  from what you're doing and stay away during full-screen games. **–** minimises them to a small bar that keeps showing how
  far a file is; a click opens it again. Turn them off in Settings. On a Mac, the notch does all this.
- The computer doesn't sleep while sound plays or a transfer runs.

</details>

<details>
<summary>📸 <b>Android app screenshots</b></summary>
<br>

<table>
  <tr>
    <td width="33%" align="center"><img src="docs/screenshots/phone-devices.png" width="220" alt="Devices tab"><br><b>Devices</b></td>
    <td width="33%" align="center"><img src="docs/screenshots/phone-trackpad.png" width="220" alt="Trackpad tab"><br><b>Trackpad</b></td>
    <td width="33%" align="center"><img src="docs/screenshots/phone-clipboard.png" width="220" alt="Clipboard tab"><br><b>Clipboard</b></td>
  </tr>
</table>

Screenshots use sample data.

</details>

## What's new

<details open>
<summary><b>2026.11.16</b>: copies sent automatically again on Android 15 and 16</summary>

- **Android: *Send copies automatically* works on Android 15 and 16.** Android stopped letting WinLink
  open its invisible clipboard screen from the background, so copies weren't sent (seen on OnePlus).
  WinLink now reads the clipboard from a tiny invisible window instead, with the permissions you
  already gave.

</details>

<details>
<summary><b>2026.11.15</b>: the tray icon on Linux</summary>

- **Linux: the tray icon is back.** WinLink couldn't find its own icon in the .deb and .rpm packages, so
  it showed no tray icon (the log said *'NoneType' object has no attribute 'read'*) and no window icon.
- **Android setup:** the README now explains two more ADB messages: *more than one device/emulator*,
  and *GRANT_RUNTIME_PERMISSIONS* on Xiaomi, OPPO and OnePlus phones.

</details>

<details>
<summary><b>2026.11.14</b>: your computer's mouse and keyboard on Android, photos on the clipboard, two Android apps</summary>

- **Use the phone with your computer's mouse and keyboard:** drag the phone next to your screen and move
  the pointer onto it ([how](#your-computers-mouse-and-keyboard-on-android)). In WinLink Full.
- **Photos copy both ways with Android:** a photo copied on the phone reaches your computers at full
  quality, and a photo file copied on a computer lands on the phone's clipboard.
- **Two Android apps:** WinLink Basic never asks for accessibility access (and gets no Play Protect
  warning); WinLink Full adds the mouse and keyboard. Same app otherwise, and either installs over the other.

</details>

<details>
<summary><b>2026.11.11</b>: a much more reliable Android app</summary>

- **The Android app no longer crashes after a few hours.** Each connection left a little behind, and with
  *Connect from anywhere* on that added up until Android closed WinLink. This also stopped hands-free copying.
- **Hands-free copying recovers by itself:** if Android pauses it, a notification says so, and opening
  WinLink starts it again.
- **Linux: the phone trackpad works on Wayland,** not only X11.

</details>

<details>
<summary><b>2026.11.9</b>: phone trackpad, hands-free copying, admin windows</summary>

- Your phone as a trackpad; hands-free copying from Android; keyboard and mouse over admin windows on Windows.
- Pictures both ways with the Android app; iPhone photos through your Mac.
- Smoother sound over the internet (Opus); the window fits any size.
- The Android app stays connected and saves battery; no freezes on big files; more reliable pairing.

</details>

## Help

<details>
<summary><b>Troubleshooting</b></summary>
<br>

| Problem | What to try |
|---|---|
| **Devices don't find each other** | Same Wi‑Fi? Turn off "guest network" or "AP isolation" on the router, or use *Connect from anywhere*. On Windows, allow WinLink through the firewall. |
| **The pairing code disappears** | Update both devices, then click **Connect** again. |
| **The Android app goes offline** | With the screen off and nothing playing that's normal; it reconnects when you wake the phone. Otherwise turn on **Stay connected**. |
| **Pointer or sound lags away from home** | If the status says **"relayed"**, allow WinLink through the firewall or let UDP 41642 in on your router. Sound on **Balanced** helps. |
| **Keyboard sharing stuck on "Starting"** | Update to the latest version. On a Mac, check *Accessibility*. |
| **Pointer freezes over Task Manager** | Turn on **Work over admin windows** (Windows). |
| **Something else** | The **Activity** page shows what's happening; *Copy* puts the log on your clipboard for an issue. |

</details>

<details>
<summary><b>Privacy and security</b></summary>
<br>

- **Only your devices:** pairing needs a 4-digit code checked on both screens, and every connection must
  prove it's a paired device.
- **Encrypted** clipboard, files and sound, on your home Wi‑Fi too.
- **No cloud:** things go straight between your devices. Away from home they travel through Tailscale's
  encrypted tunnel, which Tailscale can't see into.
- **Keys** are kept in the system's own secure storage (Keychain, Windows data protection, Linux keyring,
  Android keystore).
- **Optional extras are opt-in:** hands-free copying (a permission you give and can take back) and *Work
  over admin windows* (Windows asks each time).

</details>

<details>
<summary><b>For developers</b>: how it works, building, tests</summary>
<br>

```text
┌──── Mac · Windows · Linux app ───────────┐               ┌──────── Android app ───────┐
│ window (pywebview, src/webui) · tray     │               │ React Native UI (Expo)     │
│ app.py, net.py: discovery, pairing,      │   TCP 50555   │ node.ts: the same protocol │
│   control link, files, clipboard         │◄─────────────►│   in TypeScript            │
│ audio.py: capture, adaptive player, Opus │  encrypted    │ Kotlin: player, capture,   │
│ kvm.py: Deskflow · pointer.py: trackpad  │               │   service, clipboard watch │
│ linkts (Go, tsnet): built-in Tailscale   │◄── tailnet ──►│ linkts for Android         │
└──────────────────────────────────────────┘               └────────────────────────────┘
```

- **Discovery:** UDP beacons (port 50556) and Bonjour (`_winlink._tcp`).
- **Security:** X25519 pairing, HMAC proof of the pairing key on every connection, ChaCha20-Poly1305
  (`secure.py`, `secure.ts`).
- **Sound:** lossless PCM at home, Opus (20 ms frames) over remote routes, adaptive jitter buffer.
- **Android:** a native 200 ms clock drives JS timers in the background (`mobile/src/bgtimers.ts`);
  hands-free copying watches the log for the clipboard service's refusal line (`ClipWatcher.kt`); the
  socket library is a fixed copy in `mobile/vendor` (see its `WINLINK.md`).
- **Trackpad:** `src/pointer.py` (user32, CoreGraphics, uinput or XTest).
- **Admin windows:** `kvm_elevated.py` starts an elevated helper through UAC that only runs `deskflow-core`.

**Build:** `sh helper/build_all.sh` (Tailscale helper), `sh build_mac.sh`, `build_windows.bat`,
`sh install_linux.sh`; Android: `cd mobile && npm install && npx eas build -p android --profile preview`.
Releases are built by [`.github/workflows/release.yml`](.github/workflows/release.yml) when a `v<version>`
tag is pushed (matching `VERSION` in `src/net.py`).

**Tests:** `cd mobile && npm run test:protocol` (also `test:faults`, `test:switch`, `test:tailnet`; on
Windows set `PYTHONUTF8=1`). [`.github/workflows/tests.yml`](.github/workflows/tests.yml) runs the
system-specific ones.

```text
src/        the Mac, Windows and Linux app (Python) and its window (webui/)
helper/     the built-in Tailscale helper (Go)
mobile/     the Android app (Expo): src/core protocol, modules/winlink-native (Kotlin), vendor/, tests/
packaging/  installers and packages        docs/  the Linux guide and screenshots
```

</details>

## License

WinLink is free software under the [GNU General Public License v3.0](LICENSE). Keyboard and mouse sharing
runs [Deskflow](https://github.com/deskflow/deskflow) (GPL-2.0) as its own program; the Mac and Windows
downloads include its engine, built from Deskflow's unmodified source. WinLink also builds on
[Tailscale](https://github.com/tailscale/tailscale), [Opus](https://opus-codec.org),
[pywebview](https://github.com/r0x0r/pywebview), [Expo](https://expo.dev),
[React Native](https://reactnative.dev),
[react-native-tcp-socket](https://github.com/Rapsssito/react-native-tcp-socket),
[python-zeroconf](https://github.com/python-zeroconf/python-zeroconf),
[sounddevice](https://github.com/spatialaudio/python-sounddevice),
[cryptography](https://github.com/pyca/cryptography) and the [noble](https://paulmillr.com/noble/) libraries.
