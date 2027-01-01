#!/bin/sh
# Does macOS keep WinLink's permission (Accessibility) when WinLink is updated?   sh mac_permission.sh
# Two versions of a tiny WinLink.app, signed as the release is (packaging/mac/sign.sh), with a key made for this. The first
# gets the permission as System Settings notes it, then the second takes its place. The same signed ad hoc, as it was until
# 2027.1.5: there the permission has to be gone, or this test wouldn't notice anything.
#
# Only for GitHub's Macs: it writes into macOS's own list of permissions.
set -e
[ "$GITHUB_ACTIONS" = true ] || { echo "only for GitHub's machines"; exit 1; }
cd "$(dirname "$0")/../../.."
T=$(mktemp -d); APP=/Applications/WinLink.app; LIST="/Library/Application Support/com.apple.TCC/TCC.db"; BAD=0
[ ! -e $APP ] || { echo "there's a WinLink here already"; exit 1; }
sh packaging/mac/make_signing_key.sh --to "$T"

make() {                                        # a version: make <folder> <version>
  mkdir -p "$1/WinLink.app/Contents/MacOS"
  printf '#include <ApplicationServices/ApplicationServices.h>\n#include <stdio.h>\nint main(void) { FILE *f = fopen("/tmp/winlink-says", "w"); fprintf(f, "%%s %%s", "%s", AXIsProcessTrusted() ? "allowed" : "refused"); return fclose(f); }\n' "$2" > "$T/main.c"
  clang -framework ApplicationServices -o "$1/WinLink.app/Contents/MacOS/WinLink" "$T/main.c"
  plutil -create xml1 "$1/WinLink.app/Contents/Info.plist"
  for kv in CFBundleIdentifier=local.winlink CFBundleExecutable=WinLink CFBundlePackageType=APPL CFBundleName=WinLink CFBundleShortVersionString=$2; do
    plutil -insert "${kv%%=*}" -string "${kv#*=}" "$1/WinLink.app/Contents/Info.plist"
  done
}
with_key() { MAC_SIGNING_KEY_BASE64=$(cat "$T/key.txt") MAC_SIGNING_KEY_PASSWORD=$(cat "$T/password.txt") MAC_CERTIFICATE="$T/certificate.txt" sh packaging/mac/sign.sh "$1/WinLink.app"; }
ad_hoc() { sh packaging/mac/sign.sh "$1/WinLink.app"; }
install() { rm -rf $APP; ditto "$1/WinLink.app" $APP; }
list() { sudo sqlite3 "$LIST" "$1"; sudo pkill -x tccd || true; sleep 2; }
allow() {                                       # as System Settings does: for the app with this signature
  csreq "-r=$(codesign -d -r- $APP 2>/dev/null | sed -n 's/^.*designated => //p')" -b "$T/who"
  list "REPLACE INTO access (service, client, client_type, auth_value, auth_reason, auth_version, csreq, indirect_object_identifier_type, indirect_object_identifier, flags) VALUES ('kTCCServiceAccessibility', 'local.winlink', 0, 2, 4, 1, X'$(xxd -p "$T/who" | tr -d '\n')', 0, 'UNUSED', 0);"
}
says() {                                        # says <what it should say> <when>
  rm -f /tmp/winlink-says; open -W -n $APP; now=$(cat /tmp/winlink-says)
  if [ "$now" = "$1" ]; then echo "PASS $2: $now"; else echo "FAIL $2: $now, not $1"; BAD=1; fi
}

for v in 1 2; do make "$T/key$v" $v; with_key "$T/key$v"; make "$T/adhoc$v" $v; ad_hoc "$T/adhoc$v"; done
for v in key1 key2 adhoc1 adhoc2; do echo "$v: $(codesign -d -r- "$T/$v/WinLink.app" 2>/dev/null)"; done
install "$T/key1";   says "1 refused" "with a key, before anybody allowed it"
allow;               says "1 allowed" "with a key, allowed"
install "$T/key2";   says "2 allowed" "with a key, after an update"
list "DELETE FROM access WHERE client = 'local.winlink';"
install "$T/adhoc1"; says "1 refused" "ad hoc, before anybody allowed it"
allow;               says "1 allowed" "ad hoc, allowed"
install "$T/adhoc2"; says "2 refused" "ad hoc, after an update (this is what the key is for)"
exit $BAD
