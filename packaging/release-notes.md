**See that your controller works, and a new look.**

**New**
- **Controllers page: test your controller.** It shows the controller live. Buttons light up, every button and trigger has its value, and each stick shows how far it reaches. **Strong**, **Light** and **Both** make it vibrate. It counts what you've tried, tells you when everything works, and warns when a stick doesn't rest in the middle.
  - **Test** next to another computer's controller shows what arrives from it, even before you use it. Only the computer you're looking at needs this version (vibration needs 2027.1.1 or newer on the other one).
- **New look:** black, with yellow, indigo, violet, green and pink blocks, on computers and in the phone app, and a new icon. It stays black whatever theme your computer or phone uses.

**Fixed**
- Mac: WinLink used more and more memory for as long as another computer used its controller.
- Windows: a controller you were using from another computer was also listed as this computer's own.
- Linux: a controller taken again right after letting go of it looked unplugged.
- When a controller can't be used, the message says which computer it's about.

Everything else is as in [2027.1.1](https://github.com/AG2M4N/WinLink/releases/tag/v2027.1.1). Coming from an older version than 2026.12.11? On Android, uninstall the old WinLink first (its name inside Android changed); on a Mac, allow WinLink again in Accessibility and Input Monitoring.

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
