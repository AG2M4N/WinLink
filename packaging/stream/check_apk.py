#!/usr/bin/env python3
"""Is everything in the finished app that Moonlight looks up by its name? A release is shrunk, and what nothing seems to use is thrown
away: what its C code calls, and the encryption Java looks up by name. Without them the app builds and starts, and no screen opens.

  python3 packaging/stream/check_apk.py WinLink-Full.apk WinLink-Play.aab ..."""
import os
import re
import struct
import sys
import zipfile

C_CODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "mobile", "modules", "winlink-moonlight", "android",
                      "moonlight", "app", "src", "main", "jni", "moonlight-core", "callbacks.c")
BRIDGE = "com.limelight.nvstream.jni.MoonBridge"
RSA = "org.bouncycastle.jcajce.provider.asymmetric."
NEEDED = ["com.limelight.Game", BRIDGE, RSA + "RSA$Mappings", RSA + "rsa.KeyPairGeneratorSpi", RSA + "rsa.KeyFactorySpi",
          RSA + "rsa.DigestSignatureSpi$SHA256", RSA + "X509$Mappings", RSA + "x509.CertificateFactory"]


def names(dex):
    """The classes a dex file defines, and the methods it knows of Moonlight's bridge to its C code."""
    def number(i):
        n = shift = 0
        while True:
            b = dex[i]; i += 1; n |= (b & 127) << shift; shift += 7
            if b < 128: return n, i
    (strings, s_at), (types, t_at), (methods, m_at), (classes, c_at) = (struct.unpack_from("<II", dex, at) for at in (0x38, 0x40, 0x58, 0x60))
    def text(k):
        _, i = number(struct.unpack_from("<I", dex, s_at + 4 * k)[0])
        return dex[i:dex.index(b"\0", i)].decode("utf-8", "replace")
    kind = [text(struct.unpack_from("<I", dex, t_at + 4 * k)[0])[1:-1].replace("/", ".") for k in range(types)]
    defined = {kind[struct.unpack_from("<I", dex, c_at + 32 * k)[0]] for k in range(classes)}
    calls = (struct.unpack_from("<HHI", dex, m_at + 8 * k) for k in range(methods))
    return defined, {text(name) for owner, _, name in calls if kind[owner] == BRIDGE}


def missing(path):
    there, bridge, files = set(), set(), []
    with zipfile.ZipFile(path) as z:
        files = z.namelist()
        for n in files:
            if re.search(r"(^|/)classes\d*\.dex$", n):
                a, b = names(z.read(n)); there |= a; bridge |= b
    with open(C_CODE, encoding="utf-8") as f:
        called = set(re.findall(r'"(bridge[A-Z]\w*)"', f.read()))
    if not called: raise SystemExit("callbacks.c calls nothing any more: this check needs a look")
    gone = [n for n in NEEDED if n not in there] + [f"{BRIDGE}.{n}()" for n in sorted(called - bridge)]
    return gone + ([] if any(n.endswith("/libmoonlight-core.so") for n in files) else ["libmoonlight-core.so"])


bad = {path: missing(path) for path in sys.argv[1:]}
for path, gone in bad.items():
    print(f"{os.path.basename(path)}: " + ("everything Moonlight needs is in it" if not gone else "it can't open screens, these are missing: " + ", ".join(gone)))
sys.exit(1 if any(bad.values()) or not bad else 0)
