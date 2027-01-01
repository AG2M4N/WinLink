**Windows gets pop-ups at the bottom right of the screen, like the notch on a Mac.**

**New**
- **Windows, and Linux with X11: pop-ups in the corner.** They show while WinLink's window isn't in front:
  - A device that wants to pair shows with its code. Allow or decline it right there.
  - A file on its way shows how far it is, slides away, and comes back with **Show** when it has arrived.
  - WinLink's messages show there too.
  - They never take the keyboard from what you're doing, and stay away during full-screen games and presentations.
  - Turn them off in Settings → Pop-ups in the corner. (On Linux they need desktop effects, which are usually on.)
- **Minimise them:** **–** makes a pop-up a small bar that keeps showing how far a file is. Click it to open it again. On a Mac, the notch has the same **–** and becomes its two small ears.

**Fixed**
- **Keyboard and mouse:** a connected computer was shown in pink, as if something were wrong, as soon as WinLink knew its delay. It's green now. And the line between two screens no longer runs into their boxes.
- **Windows 11:** a controller you took over from another computer was listed twice if Windows' on-screen keyboard for controllers was open at that moment.

Everything else is as in [2027.1.4](https://github.com/AG2M4N/WinLink/releases/tag/v2027.1.4). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed); on a Mac, allow WinLink again in Accessibility and Input Monitoring.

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
