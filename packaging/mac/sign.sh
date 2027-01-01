#!/bin/sh
# Signs WinLink.app and the Deskflow inside it:   sh packaging/mac/sign.sh WinLink.app
#   with the key in MAC_SIGNING_KEY_BASE64 and MAC_SIGNING_KEY_PASSWORD (the release workflow; see make_signing_key.sh),
#   or with WINLINK_SIGN_IDENTITY, one of this Mac's own (security find-identity -v -p codesigning),
#   or else ad hoc.
# macOS ties permissions (Accessibility, sound capture) to the signature. An ad hoc one is new with every build, so every
# update loses them; with a key they stay.
set -e
APP=$1
ID=${WINLINK_SIGN_IDENTITY:--}
if [ -n "$MAC_SIGNING_KEY_BASE64" ]; then
  T=$(mktemp -d); K="$T/winlink.keychain-db"; PASS=$(uuidgen)
  trap 'security delete-keychain "$K" 2>/dev/null; rm -f "$T/key.p12"; rmdir "$T" 2>/dev/null' EXIT
  security create-keychain -p "$PASS" "$K"
  security set-keychain-settings "$K"                        # (it doesn't lock itself after a while)
  security unlock-keychain -p "$PASS" "$K"
  eval "security list-keychains -d user -s '$K' $(security list-keychains -d user | tr '\n' ' ')"     # (codesign only looks there; deleting it takes it off again)
  (umask 077; printf '%s' "$MAC_SIGNING_KEY_BASE64" | base64 -D > "$T/key.p12")
  security import "$T/key.p12" -k "$K" -P "$MAC_SIGNING_KEY_PASSWORD" -T /usr/bin/codesign > /dev/null
  security set-key-partition-list -S apple-tool:,apple: -s -k "$PASS" "$K" > /dev/null      # (no question on the screen)
  ID=$(security find-identity -p codesigning "$K" | sed -n 's/.*) \([0-9A-F]\{40\}\) .*/\1/p' | head -1)
  [ -n "$ID" ] || { echo "there's no signing identity in the key"; exit 1; }
fi
sign() { codesign --force --timestamp=none -s "$ID" "$@"; }

D="$APP/Contents/Library/Deskflow.app"
if [ -d "$D" ]; then
  # Inside out and without the hardened runtime: macOS won't load its Qt frameworks into deskflow-core if the two end up
  # signed by different teams ("different Team IDs"), and the --deep below doesn't reach into Contents/Library.
  find "$D/Contents/Frameworks" "$D/Contents/PlugIns" -name '*.dylib' -type f | while read -r f; do sign "$f"; done
  for f in "$D"/Contents/Frameworks/*.framework "$D"/Contents/MacOS/*; do
    [ "$f" = "$D/Contents/MacOS/Deskflow" ] || sign "$f"
  done
  sign "$D"
  "$D/Contents/MacOS/deskflow-core" --version > /dev/null   # stop here if it still can't start
fi
sign --deep "$APP"
codesign --verify --deep "$APP"
if [ -n "$K" ]; then                                         # the same one as always, or macOS takes it for another app
  CERT=$(cat "${MAC_CERTIFICATE:-$(dirname "$0")/certificate.txt}")
  codesign --verify -R="=identifier \"local.winlink\" and certificate leaf = H\"$CERT\"" "$APP"
  echo "Signed as WinLink ($CERT)"
fi
