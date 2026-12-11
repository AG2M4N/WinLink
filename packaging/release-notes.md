**Fixes updating: checking for updates on a Mac, and installing them on Windows.**

**Fixed**
- **Mac: *Check now* said "Couldn't reach GitHub to check for updates."** WinLink reached GitHub but couldn't check its certificate, because the Python inside the Mac app couldn't find macOS's trusted certificates. It now asks macOS (and Windows) directly. Install this version by hand on a Mac; after that, updates come by themselves.
- **Windows: an update started, said *Rolling back changes*, and closed.** WinLink's keyboard-and-mouse engine or its Tailscale helper could still be running when the installer began, so it couldn't replace their files and undid the update. The installer now closes everything running from WinLink's folder first (a Deskflow you installed yourself is left alone). If yours rolled back, run `WinLink-Setup.exe` from below once.

Everything else is as in [2026.12.11](https://github.com/AG2M4N/WinLink/releases/tag/v2026.12.11): shared printers and game controllers, updates from inside WinLink, computers finding phones by themselves, and file transfers that pause instead of failing. Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed); on a Mac, allow WinLink again in Accessibility and Input Monitoring.

**Downloads**
| System | File | How |
|---|---|---|
| Windows 10/11 (x64, ARM) | `WinLink-Setup.exe` | Run it. Installs for your user, no administrator needed. |
| Mac, Apple Silicon | `WinLink-mac-AppleSilicon.dmg` | Drag WinLink to Applications. First time: right-click → Open (macOS 15: Privacy & Security → Open Anyway). |
| Mac, Intel | `WinLink-mac-Intel.dmg` | Same. |
| Ubuntu, Debian, Mint, Pop!_OS | `winlink_*_amd64.deb` / `_arm64.deb` | `sudo apt install ./winlink_*.deb` |
| Fedora | `winlink-*.x86_64.rpm` / `.aarch64.rpm` | `sudo dnf install ./winlink-*.rpm` |
| Android 10+ | `WinLink-Basic.apk` or `WinLink-Full.apk` | Open it on the phone (see above for which). |

On Linux, install Deskflow 1.27+ for keyboard and mouse sharing (see the [Linux guide](https://github.com/AG2M4N/winlink/blob/main/docs/linux.md)). The Mac and Windows downloads include Deskflow's engine (GPL-2.0), built from its unmodified source: https://github.com/deskflow/deskflow/tree/v1.27.0, and libopus (BSD-3-Clause).
