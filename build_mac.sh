#!/bin/sh
# Builds WinLink.app (needs Python 3.11+, and Go for the Tailscale helper).
#   sh build_mac.sh
# Keyboard and mouse: if bin/Deskflow.app exists (the release workflow builds it from Deskflow's
# source), it goes inside WinLink.app; otherwise WinLink uses an installed Deskflow.
# Screens: if bin/stream exists (python3 packaging/stream/fetch.py mac-arm64, or mac-x86_64), Sunshine and Moonlight go inside
# too, as their developers signed them.
# Signing: set WINLINK_SIGN_IDENTITY to a codesigning identity (security find-identity -v -p codesigning)
# so macOS keeps WinLink's permissions across rebuilds; otherwise it's signed ad hoc (packaging/mac/sign.sh).
set -e
cd "$(dirname "$0")"
L=$(pwd)
ARCH=$(uname -m); [ "$ARCH" = x86_64 ] && ARCH=amd64
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade -r requirements-mac.txt pyinstaller
[ -f "bin/linkts-mac-$ARCH" ] || (cd helper && CGO_ENABLED=0 go build -trimpath -ldflags "-s -w" -o "../bin/linkts-mac-$ARCH" .)
# Opus for sound over Tailscale (built from Xiph's source if cmake is here); without it sound goes as PCM
if [ ! -f bin/libopus.0.dylib ] && command -v cmake > /dev/null; then sh packaging/build_opus.sh; fi
set --
if [ -f bin/libopus.0.dylib ]; then
  set -- --add-binary "$L/bin/libopus.0.dylib:." --add-data "$L/bin/opus-COPYING.txt:."
else
  echo "No libopus (brew install cmake, then build again): sound over Tailscale will go as PCM"
fi
# (PyInstaller reads relative paths from --specpath, so every path here is absolute)
.venv/bin/python -m PyInstaller --noconfirm --clean --windowed --name WinLink --icon "$L/assets/WinLink.icns" \
  --osx-bundle-identifier local.winlink --paths "$L/src" --add-data "$L/src/webui:webui" --collect-all webview \
  --collect-submodules zeroconf --hidden-import ScreenCaptureKit --hidden-import CoreMedia --hidden-import dispatch \
  --add-data "$L/assets/WinLink.png:." --add-binary "$L/bin/linkts-mac-$ARCH:." "$@" \
  --distpath "$L/build/dist" --workpath "$L/build/work" --specpath "$L/build" "$L/src/link.py"
P=build/dist/WinLink.app/Contents/Info.plist
V=$(sed -n 's/^VERSION = "\([0-9.]*\)".*/\1/p' src/net.py)
plutil -replace CFBundleShortVersionString -string "${V:?no VERSION in src/net.py}" "$P"      # what Finder shows; PyInstaller says 0.0.0
plutil -replace CFBundleVersion -string "$V" "$P"
plutil -insert NSLocalNetworkUsageDescription -string "WinLink finds your other computers on this Wi-Fi to share the clipboard, files and sound." "$P"
plutil -insert NSBonjourServices -json '["_winlink._tcp"]' "$P"
# (Sunshine runs as a part of WinLink, so macOS asks for WinLink and shows these)
plutil -insert NSAudioCaptureUsageDescription -string "So that another of your computers hears this one while it has its screen open, or plays its sound." "$P"
plutil -insert NSScreenCaptureUsageDescription -string "So that another of your computers can open this one's screen." "$P"
plutil -insert NSMicrophoneUsageDescription -string "WinLink doesn't use the microphone. macOS asks this for a part of it that sends this computer's sound." "$P"
if [ -d "$L/bin/Deskflow.app" ]; then
  mkdir -p build/dist/WinLink.app/Contents/Library
  ditto "$L/bin/Deskflow.app" build/dist/WinLink.app/Contents/Library/Deskflow.app
  cp "$L"/bin/Deskflow-*.txt build/dist/WinLink.app/Contents/Library/ 2>/dev/null || true   # its licence and source
fi
if [ -d "$L/bin/stream/Sunshine.app" ]; then
  mkdir -p build/dist/WinLink.app/Contents/Library
  for a in Sunshine.app Moonlight.app; do ditto "$L/bin/stream/$a" "build/dist/WinLink.app/Contents/Library/$a"; done
  cp "$L/bin/stream/versions.json" build/dist/WinLink.app/Contents/Library/stream-versions.json
  cp "$L/bin/stream/SOURCES.txt" build/dist/WinLink.app/Contents/Library/stream-SOURCES.txt
  ditto "$L/bin/stream/licences" build/dist/WinLink.app/Contents/Library/stream-licences
fi
sh packaging/mac/sign.sh build/dist/WinLink.app
rm -rf WinLink.app && ditto build/dist/WinLink.app WinLink.app
echo "Built $L/WinLink.app"
