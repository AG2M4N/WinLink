**Better vibration for controllers on a Mac, and Windows' contrast themes work.**

**New**
- **Mac: the controller's battery** shows on the Controllers page, also when you test that controller from another computer. When it's nearly empty, WinLink tells you: many controllers don't vibrate then.

**Fixed**
- **Mac: vibration.** What a game asked for reached a controller on a Mac much too weakly (half strength came through as a quarter). And WinLink could leave a controller vibrating after letting go of it, until its battery was empty.
- **Windows: contrast themes.** With one on, switches, the volume and progress bars disappeared, nothing showed which option or page was chosen, every printer in the sharing list looked ticked, and WinLink's title was hard to read. WinLink now uses the theme's own colours.
- **Phone:** when a page with option buttons opened, the chosen one couldn't be read for a moment.
- **Mac:** Finder shows WinLink's real version. It said 0.0.0.

Everything else is as in [2027.1.3](https://github.com/AG2M4N/WinLink/releases/tag/v2027.1.3). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed); on a Mac, allow WinLink again in Accessibility and Input Monitoring.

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
