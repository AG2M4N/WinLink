"""
GameStream, the small part of it WinLink speaks itself: who this computer is towards a computer that sends its screen, and
the handshake that makes the two know each other ("pairing").

Moonlight can do the handshake too, but only in a window of its own that waits for a click. The four digits that prove both
sides mean each other travel over WinLink's encrypted link; nobody sees or types them (see docs/streaming.md).

The protocol is NVIDIA's from 2013, and Sunshine, Apollo and Moonlight all keep to it:
  1  the client sends its certificate and a salt; the answer (the server's certificate) comes once the digits are in
  2  the client sends a random challenge, encrypted with a key made of the salt and the digits
  3  both show, with hashes over certificates and secrets, that they have the same digits
  4  both sign their secrets
  5  from now on the client's certificate opens the encrypted door
"""

import datetime
import hashlib
import http.client
import os
import re
import secrets
import ssl
import uuid
from urllib.parse import urlencode
from xml.etree import ElementTree

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.x509.oid import NameOID

ANSWER_MAX = 4 << 20

# ServerCodecModeSupport: what the other side can send (moonlight-common-c's Limelight.h)
CODECS = {"h264": 0x00001, "hevc": 0x00100, "hevc10": 0x00200, "av1": 0x10000, "av1_10": 0x20000,
          "h264_444": 0x40000, "hevc_444": 0x80000, "hevc10_444": 0x100000, "av1_444": 0x200000, "av1_10_444": 0x400000}


class StreamError(Exception):
    """In words for the person."""


class Identity:
    """This computer as a client: a certificate it made for itself, kept in `folder`."""

    def __init__(self, folder):
        self.cert_file, self.key_file = os.path.join(folder, "client.crt"), os.path.join(folder, "client.key")
        try:
            self._load()
        except (OSError, ValueError):
            os.makedirs(folder, mode=0o700, exist_ok=True)
            self._make()
            self._load()

    def _load(self):
        with open(self.cert_file, "rb") as f:
            self.cert = f.read()
        with open(self.key_file, "rb") as f:
            self.key = f.read()
        self.x509 = x509.load_pem_x509_certificate(self.cert)
        self.private = serialization.load_pem_private_key(self.key, None)

    def _make(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NVIDIA GameStream Client")])      # (what Moonlight's says)
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=365 * 20)).sign(key, hashes.SHA256()))
        with open(os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        with open(self.cert_file, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))

    def sign(self, data):
        return self.private.sign(data, padding.PKCS1v15(), hashes.SHA256())


class Server:
    """The GameStream side of Sunshine or Apollo at host:port. With `cert` (its certificate, known from pairing) and an
    identity it answers over its encrypted door, where it says more."""

    def __init__(self, host, port, identity=None, cert=None, timeout=8):
        self.host, self.port, self.identity, self.cert, self.timeout = host, port, identity, cert, timeout
        self.asking = secrets.token_hex(8)       # (only keeps two devices apart that pair at once: the certificate counts)

    def _get(self, path, args=(), secure_port=None, timeout=None):
        query = urlencode([("uniqueid", self.asking), ("uuid", uuid.uuid4().hex), *args])
        timeout = timeout or self.timeout
        if secure_port:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE       # (it has to be the one certificate we know)
            tls.load_cert_chain(self.identity.cert_file, self.identity.key_file)
            c = http.client.HTTPSConnection(self.host, secure_port, timeout=timeout, context=tls)
        else:
            c = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            c.connect()
            if secure_port and ssl.DER_cert_to_PEM_cert(c.sock.getpeercert(True)) != _tidy(self.cert):
                raise StreamError("a different computer answered there")
            c.request("GET", f"/{path}?{query}", headers={"Connection": "close"})
            text = c.getresponse().read(ANSWER_MAX)
        finally:
            c.close()
        try:
            root = ElementTree.fromstring(text)
        except ElementTree.ParseError as e:
            raise StreamError("the answer makes no sense") from e
        status = root.get("status_code")
        if status != "200":
            raise StreamError(root.get("status_message") or f"it said {status}")
        return root

    def info(self):
        """What it is and what it can send. Raises OSError when nothing answers, StreamError when it's something else."""
        root = self._get("serverinfo")
        self.secure_port = _number(root, "HttpsPort") or self.port - 5
        if self.cert and self.identity:
            try:
                root = self._get("serverinfo", secure_port=self.secure_port)
            except (StreamError, ssl.SSLError, ConnectionError, http.client.HTTPException):
                pass                             # (it doesn't know us any more: what it tells everybody will do)
        modes_ = _number(root, "ServerCodecModeSupport")
        return {"name": _text(root, "hostname"), "id": _text(root, "uniqueid"), "version": _text(root, "appversion"),
                "paired": _text(root, "PairStatus") == "1", "busy": _number(root, "currentgame") != 0,
                "codecs": [n for n, bit in CODECS.items() if modes_ & bit]}

    def apps(self):
        """What can be opened there: [{"id", "name"}]."""
        root = self._get("applist", secure_port=self.secure_port)
        return [{"id": _number(a, "ID"), "name": _text(a, "AppTitle")} for a in root.iter("App")]

    def pair(self, digits, wait=30):
        """The handshake. Returns the other side's certificate (PEM), to be kept. digits: what was handed in there."""
        me, salt = self.identity, os.urandom(16)
        key = hashlib.sha256(salt + digits.encode()).digest()[:16]
        step = [("devicename", "WinLink"), ("updateState", "1")]
        try:
            r = self._get("pair", [*step, ("phrase", "getservercert"), ("salt", salt.hex()), ("clientcert", me.cert.hex())], timeout=wait)
            theirs = _hex(r, "plaincert")
            if _text(r, "paired") != "1" or not theirs:
                raise StreamError("it's busy with another device; try again in a minute")
            their_cert = x509.load_pem_x509_certificate(theirs)

            challenge = os.urandom(16)
            r = self._get("pair", [*step, ("clientchallenge", _aes(key, challenge).hex())])
            answer = _aes(key, _hex(r, "challengeresponse"), back=True)
            if _text(r, "paired") != "1" or len(answer) < 48:
                raise StreamError("the code wasn't accepted")
            their_hash, their_challenge = answer[:32], answer[32:48]

            secret = os.urandom(16)
            mine = hashlib.sha256(their_challenge + me.x509.signature + secret).digest()
            r = self._get("pair", [*step, ("serverchallengeresp", _aes(key, mine).hex())])
            proof = _hex(r, "pairingsecret")
            if _text(r, "paired") != "1" or len(proof) <= 16:
                raise StreamError("the code wasn't accepted")
            try:
                their_cert.public_key().verify(proof[16:], proof[:16], padding.PKCS1v15(), hashes.SHA256())
            except InvalidSignature as e:
                raise StreamError("somebody is in between") from e
            if hashlib.sha256(challenge + their_cert.signature + proof[:16]).digest() != their_hash:
                raise StreamError("the code didn't match")

            r = self._get("pair", [*step, ("clientpairingsecret", (secret + me.sign(secret)).hex())])
            if _text(r, "paired") != "1":
                raise StreamError("the code wasn't accepted")
            self.cert = theirs.decode("ascii")
            self.secure_port = _number(self._get("serverinfo"), "HttpsPort") or self.port - 5
            if _text(self._get("pair", [*step, ("phrase", "pairchallenge")], secure_port=self.secure_port), "paired") != "1":
                raise StreamError("it didn't keep this computer")
        except BaseException:
            self.cert = None
            try:
                self._get("unpair")              # so it doesn't wait for the rest
            except (OSError, StreamError, http.client.HTTPException):
                pass
            raise
        return self.cert


def _aes(key, data, back=False):
    """AES-128-ECB over whole blocks, as the protocol has it."""
    if len(data) % 16:
        raise StreamError("the answer makes no sense")
    c = Cipher(algorithms.AES(key), modes.ECB())                             # noqa: S305  (the protocol's choice)
    way = c.decryptor() if back else c.encryptor()
    return way.update(data) + way.finalize()


def _text(root, name):
    e = root.find(name)
    return (e.text or "").strip() if e is not None else ""


def _number(root, name):
    t = _text(root, name)
    return int(t) if re.fullmatch(r"-?\d{1,18}", t) else 0


def _hex(root, name):
    t = _text(root, name)
    return bytes.fromhex(t) if re.fullmatch(r"(?:[0-9a-fA-F]{2})*", t) else b""


def _tidy(pem):
    """The same certificate, written the way Python writes it."""
    return ssl.DER_cert_to_PEM_cert(ssl.PEM_cert_to_DER_cert(pem if isinstance(pem, str) else pem.decode("ascii")))
