**A new look: WinLink is now black and white, with animations.**

**New**
- **Graphite theme** on the computer and the phone: the blue is gone. Light mode is crisp white with black buttons and switches; dark mode is deep black with white ones. Green and red still mark connected and problems.
- **Animations**: pages slide in section by section, switches snap across, buttons press in, cards lift on hover and the "connected" dot pulses. If *Reduce motion* is on in your system settings, WinLink keeps still.

**Fixed**
- **Keyboard and mouse: screens were cut off at the left** of the arrangement (often hiding *This Mac*) when WinLink opened on another page. They're now always centred.
- **Mac: clearer note on game controllers.** A Mac can share its controllers, but can't use one from another computer; the message now says why in plain words.

Everything else is as in [2026.12.12](https://github.com/AG2M4N/WinLink/releases/tag/v2026.12.12). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed); on a Mac, allow WinLink again in Accessibility and Input Monitoring.

**Downloads**
| System | File | How |
|---|---|---|
| Windows 10/11 (x64, ARM) | `WinLink-Setup.exe` | Run it. Installs for your user, no administrator needed. |
| Mac, Apple Silicon | `WinLink-mac-AppleSilicon.dmg` | Drag WinLink to Applications. First time: right-click → Open (macOS 15: Privacy & Security → Open Anyway). |
| Mac, Intel | `WinLink-mac-Intel.dmg` | Same. |
| Ubuntu, Debian, Mint, Pop!_OS | `winlink_*_amd64.deb` / `_arm64.deb` | `sudo apt install ./winlink_*.deb` |
| Fedora | `winlink-*.x86_64.rpm` / `.aarch64.rpm` | `sudo dnf install ./winlink-*.rpm` |
| Android 10+ | `WinLink-Basic.apk` or `WinLink-Full.apk` | Open it on the phone. **Full** also lets your computer's mouse and keyboard control the phone; **Basic** never asks for Accessibility. |

On Linux, install Deskflow 1.27+ for keyboard and mouse sharing (see the [Linux guide](https://github.com/AG2M4N/winlink/blob/main/docs/linux.md)). The Mac and Windows downloads include Deskflow's engine (GPL-2.0), built from its unmodified source: https://github.com/deskflow/deskflow/tree/v1.27.0, and libopus (BSD-3-Clause).
