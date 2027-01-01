**Mac: updates no longer cost you WinLink's permissions.**

**Mac**
- Until now, macOS took every new version for an unknown app. Sharing the keyboard and mouse then stopped until you allowed WinLink again. From this version on it's always the same app for macOS, and its permissions stay.
- **After this update, allow it one last time:** in System Settings → Privacy & Security → Accessibility, remove WinLink with **–** and add it again with **+**, then switch "Share this Mac's keyboard and mouse" off and on. If you share this Mac's sound, do the same under Screen & System Audio Recording. Later updates don't need this.

Everything else is as in [2027.1.5](https://github.com/AG2M4N/WinLink/releases/tag/v2027.1.5). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed).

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
