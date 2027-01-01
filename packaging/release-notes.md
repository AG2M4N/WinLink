**Everything moves now, and the Mac's notch tells you what's going on.**

**New**
- **Animations on every page,** on computers and in the phone app. Cards, lists, switches and numbers glide to their places, and nothing jumps any more when something comes, goes or changes size, or when you resize the window. If your system is set to reduce motion, WinLink stays still.
- **Keyboard and mouse:** a computer you add springs into place and plugs in, and when it connects, a pointer travels across to it. Besides dragging a waiting screen, you can now click it: it goes next to yours.
- **Mac: WinLink in the notch,** in the new look, does more than take the files you drop on it:
  - A device that wants to pair shows there with its code. Allow or decline it without opening WinLink.
  - Files on their way show how far they are, then shrink to two small ears beside the notch. Point at them to see more or to stop a transfer. When a file has arrived, **Show** takes you to it.
  - WinLink's messages show there while its window isn't in front.
  - It's in Settings → WinLink in the notch. On a Mac without a notch it's a slim pill at the top of the screen.

Everything else is as in [2027.1.2](https://github.com/AG2M4N/WinLink/releases/tag/v2027.1.2). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed); on a Mac, allow WinLink again in Accessibility and Input Monitoring.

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
