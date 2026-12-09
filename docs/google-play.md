# WinLink on Google Play

The Play build is **WinLink Basic** as an app bundle (`WinLink-Play.aab`), made by the Release
workflow (artifact `google-play`). It differs from the APKs on GitHub in two ways:

- **No in-app updater.** Play updates it. Play doesn't allow apps to update themselves, so the
  updater is off and its `REQUEST_INSTALL_PACKAGES` permission is removed.
- **No accessibility service** (the computer's mouse and keyboard on the phone), as in WinLink
  Basic. Play only accepts that service from apps built for people with disabilities, after a
  declaration.

It targets Android 16 (API 36), and its native code uses 16 KB pages; the workflow checks both.
The bundle is signed with WinLink's Android key (`packaging/android/make_signing_key.sh`), which
Play uses as the **upload key**.

## First upload

1. Play Console › Create app. Package name: `local.akshat.winlink` (it can't change later).
2. **App signing:** choose to let Google manage the app signing key. Or, so the Play version can
   install over the APKs from GitHub (same key), choose *Use existing app signing key* and upload
   WinLink's key with the tool the Console offers (PEPK).
3. Testing › Internal testing (up to 100 testers, no review wait) or Closed testing › Create
   release › upload `WinLink-Play.aab`.

## Forms the Console asks for

**Privacy policy URL:** this file's *Privacy policy* section below, for example
`https://github.com/AG2M4N/WinLink/blob/main/docs/google-play.md#privacy-policy`.

**Data safety:** WinLink collects no data and shares none with anyone: everything goes directly
between your own devices, encrypted (on other networks, through your own Tailscale network). No
analytics, no accounts, no ads. Answer *No data collected* and *No data shared*; data is encrypted
in transit.

**Foreground services** (Policy › App content › Foreground service permissions):
- `connectedDevice`: "Stays connected to the user's own computers in the background, so files,
  the clipboard and sound sent from them arrive, with a notification while it's on. Turned on by
  the user (Settings › In the background › Stay connected)."
- `mediaProjection`: "Captures the sound this phone plays, only after the user taps *Share this
  phone's sound* and accepts Android's screen-capture prompt, to play it on their computer."
  Play asks for a short video of each.

**Other permissions Play may ask about:**
- `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`: WinLink keeps a connection to the user's computers;
  without being left out of battery optimisation, phones pause it in the background. It asks once,
  with Android's own prompt.
- `SYSTEM_ALERT_WINDOW` and `READ_LOGS`: only for the optional *Send copies automatically*, which
  the user turns on, and which needs `READ_LOGS` granted by the user from a computer (adb).
- `RECORD_AUDIO`: needed by Android to capture the phone's sound for *Share this phone's sound*.
  No microphone is recorded.

**Ads:** no. **Content rating:** utility, no user-generated content shared publicly.
**Target audience:** 18+ (simplest; nothing in it is aimed at children).

## Privacy policy

WinLink connects your own devices: your computers and phones. What you send with it (files, the
clipboard, sound, printing, keyboard and mouse) goes directly from one of your devices to another,
encrypted. Nothing goes to WinLink's developers or to anyone else, and WinLink has no servers,
accounts, analytics or ads.

- Devices find each other on your network with Bonjour and short broadcasts that carry a device's
  name and WinLink's port.
- On other networks, WinLink connects through Tailscale, signed in with your own account, if you
  turn on *Connect from anywhere*. Tailscale's own privacy policy applies to that.
- The app checks GitHub (github.com) for new versions in the versions downloaded from GitHub; the
  Google Play version doesn't (Play updates it).
- Files you receive are saved on your device; WinLink keeps a short list of recent clipboard items
  in memory only, cleared when it quits.
- Permissions are used only for the features named in the app, when you use them.

Questions: https://github.com/AG2M4N/WinLink/issues
