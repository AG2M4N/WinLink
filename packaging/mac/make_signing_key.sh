#!/bin/sh
# One time only: makes the key WinLink's Mac app is signed with, and gives it to GitHub for the release workflow.
#
#   sh packaging/mac/make_signing_key.sh                  (needs gh signed in)
#   sh packaging/mac/make_signing_key.sh --to <folder>    (only for trying it: a key that goes nowhere else)
#
# It's a certificate WinLink makes for itself, not one from Apple: macOS still asks before it opens WinLink the first time.
# But every version signed with it is the same app for macOS, and keeps the permissions the person gave it.
# The key is only in GitHub's secrets, and nobody can read it back from there. If it's ever lost, make a new one: then
# everybody has to allow WinLink in System Settings once more. certificate.txt says which one it is (it isn't secret).
set -e
cd "$(dirname "$0")/../.."
REPO=${WINLINK_REPO:-AG2M4N/WinLink}
SSL=/usr/bin/openssl                       # (macOS's own: it writes the kind of file macOS reads)
T=$(mktemp -d); trap 'rm -f "$T"/key.pem "$T"/cert.pem "$T"/key.p12 "$T"/cfg; rmdir "$T"' EXIT
umask 077
cat > "$T/cfg" <<'CFG'
[req]
prompt = no
distinguished_name = dn
x509_extensions = ext
[dn]
CN = WinLink
[ext]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = critical, codeSigning
subjectKeyIdentifier = hash
CFG
PASS=$($SSL rand -hex 24); export PASS
$SSL req -new -x509 -newkey rsa:2048 -nodes -sha256 -days 10950 -config "$T/cfg" -keyout "$T/key.pem" -out "$T/cert.pem" 2> /dev/null
$SSL pkcs12 -export -name WinLink -inkey "$T/key.pem" -in "$T/cert.pem" -passout env:PASS -out "$T/key.p12"
PRINT=$($SSL x509 -in "$T/cert.pem" -noout -fingerprint -sha1 | sed 's/.*=//; s/://g')
if [ "$1" = --to ]; then
  base64 < "$T/key.p12" | tr -d '\n' > "$2/key.txt"; printf '%s' "$PASS" > "$2/password.txt"; echo "$PRINT" > "$2/certificate.txt"
  echo "A key to try things with is in $2."; exit 0
fi
if gh secret list --repo "$REPO" | grep -q '^MAC_SIGNING_KEY_BASE64'; then
  echo "$REPO already has a key for the Mac app. With a new one everybody has to allow WinLink again:"
  echo "if you mean to, take the old one away first (gh secret delete MAC_SIGNING_KEY_BASE64 --repo $REPO)."; exit 1
fi
base64 < "$T/key.p12" | tr -d '\n' | gh secret set MAC_SIGNING_KEY_BASE64 --repo "$REPO"
printf '%s' "$PASS" | gh secret set MAC_SIGNING_KEY_PASSWORD --repo "$REPO"
echo "$PRINT" > packaging/mac/certificate.txt
echo "Done: the key is in GitHub's secrets for $REPO. Commit packaging/mac/certificate.txt."
