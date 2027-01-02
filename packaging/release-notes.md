**New: open any computer's screen on another one, or on your phone.**

**Screens**
- Open a computer's whole desktop, or one of its games, full screen on another computer or in the Android app, with its sound, keyboard, mouse and controllers, fast enough to play.
- One click, and nothing else to install: no codes, no addresses, no settings. WinLink looks at both screens, the graphics chips and the connection, chooses the best picture (up to 4K or 240 pictures a second) and learns from every time.
- It's **off until you switch it on**: on the computer whose screen you want elsewhere, **Screens → Share this computer's screen**. Only devices you've paired can open it, always encrypted, and it says who's looking.
- **Windows** has one more step there, **Set up**, and asks you once. It lets your devices through Windows' firewall and gives the PC an extra screen in the other computer's size and speed, so you get a sharp picture whatever monitor it has. Its own monitor is dark meanwhile; **Ctrl+Alt+Shift+Q** brings it back.
- **Sound** comes along, and the computer itself stays quiet meanwhile. That also works for a PC without speakers: **Set up** gives it a silent one, which is only there while somebody looks.
- **You choose who's in control:** the keyboard, mouse and controllers in front of you, or only the other computer's own. And each computer can say that others may only watch.
- **A Mac** asks for *Screen & System Audio Recording* the first time. On Wi‑Fi it may also offer **Set up**: its Wi‑Fi pauses twice a second to look for AirDrop devices, and WinLink can stop that while a screen is open.
- Works at home and, with *Connect from anywhere*, from other networks.
- To leave: **Ctrl+Alt+Shift+Q** (on a Mac Control-Option-Shift-Q). On the phone, swipe back twice.

**Android:** computers nearby show up sooner and stay in the list. The app now also hears what they announce all the time, and no longer depends on Bonjour alone, whose answers often get lost over Wi‑Fi.

**Windows:** installing a new version by hand no longer gives up ("Rolling back changes") while keyboard and mouse are being shared. With *Work over admin windows* on, sharing them no longer waits until somebody answers Windows' administrator question. Computers on two networks, such as a PC that shares its internet over a cable, are found on both.

Inside are [Sunshine](https://github.com/SunshineStream/Sunshine) and [Moonlight](https://github.com/moonlight-stream), unchanged. They make the downloads larger. Their new versions come with WinLink's updates.

Everything else is as in [2027.1.6](https://github.com/AG2M4N/WinLink/releases/tag/v2027.1.6). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed).

**Downloads**
| System | File | How |
|---|---|---|
| Windows 10/11 (x64, ARM) | `WinLink-Setup.exe` | Run it. Installs for your user, no administrator needed. |
| Mac, Apple Silicon | `WinLink-mac-AppleSilicon.dmg` | Drag WinLink to Applications. First time: right-click → Open (macOS 15: Privacy & Security → Open Anyway). |
| Mac, Intel | `WinLink-mac-Intel.dmg` | Same. |
| Ubuntu, Debian, Mint, Pop!_OS | `winlink_*_amd64.deb` / `_arm64.deb` | `sudo apt install ./winlink_*.deb` |
| Fedora | `winlink-*.x86_64.rpm` / `.aarch64.rpm` | `sudo dnf install ./winlink-*.rpm` |
| Android 10+ | `WinLink-Basic.apk` or `WinLink-Full.apk` | Open it on the phone. **Full** also lets your computer's mouse and keyboard control the phone; **Basic** never asks for Accessibility. |

On Linux, install Deskflow 1.27+ for keyboard and mouse sharing (see the [Linux guide](https://github.com/AG2M4N/winlink/blob/main/docs/linux.md)). The Mac and Windows downloads include Deskflow's engine (GPL-2.0), built from its unmodified source: https://github.com/deskflow/deskflow/tree/v1.27.0, and libopus (BSD-3-Clause). All downloads include Sunshine and Moonlight (GPL-3.0), and the one for Windows the Virtual Display Driver (MIT) and the driver of Synchronous Audio Router (MIT), as their developers released them; `SOURCES.txt` beside them says which versions and where their source is, and `licences` has their licences.
