**Printers and game controllers shared between your devices, updates from inside WinLink, and file transfers that survive a dropped network.**

**New**
- **Share printers.** Print from one computer, or from your phone, on a printer plugged into another of your computers. Choose which printers each computer shares (Devices › Printers). On Android, turn on WinLink in Settings › Connected devices › Printing, and the shared printers appear in every app's Print screen.
- **Share game controllers.** Plug a controller into one computer and play with it on another: games there see an Xbox controller. Choose which controllers are shared. Windows needs the free ViGEmBus driver, which WinLink offers to install.
- **Updates from inside WinLink.** WinLink checks for new versions here and installs them for you (Settings › Updates; on by choice). Android too.
- **"Send to PC" after a copy** on Android: a small button appears after you copy, while a computer is connected.

**Better**
- **Computers find phones by themselves.** Before, a computer only saw a phone once the phone had connected to it, so when Windows Firewall blocked that, the phone saw the computer but not the other way round. Phones now announce themselves, and a paired computer connects to the phone from its side.
- **File transfers pause instead of failing**: when Wi-Fi drops (they carry on where they stopped when it's back, up to 30 minutes later), and when the receiving device runs out of space (it says up front how much to free, and continues once there's room).
- **Sound:** no clicks when it starts, stops or catches up, and fewer dropouts on busy Wi-Fi.

**Please note, once**
- **Android:** the app's name inside Android changed to `local.winlink` (for Google Play), so this version **doesn't install over the one you have: uninstall the old WinLink first**, then pair again.
- **Mac:** allow WinLink again in System Settings › Privacy & Security › Accessibility (and Input Monitoring) for keyboard and mouse sharing.
- Updates from inside WinLink start with this version, so install this one by hand.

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
