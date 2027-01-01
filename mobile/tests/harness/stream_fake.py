#!/usr/bin/env python3
"""A stand-in for Sunshine: started like it (`stream_fake.py <settings file>`), it pairs devices and answers Moonlight and
WinLink as the real one does, but sends no picture. For quick tests on any computer; the real ones are in stream_real.py.

FAKE_KIND: "new" (Sunshine since 2026.906: says which devices are waiting), "old" (before), "apollo" (signs in with a cookie), "blind" (finds no screen)."""
import base64, datetime, hashlib, html, http.server, json, os, re, secrets, ssl, sys, threading, time
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.x509.oid import NameOID

KIND = os.environ.get("FAKE_KIND", "new")
conf = dict(l.strip().split(" = ", 1) for l in open(sys.argv[1], encoding="utf-8") if " = " in l)
PORT, apps = int(conf["port"]), json.load(open(conf["file_apps"], encoding="utf-8"))["apps"]
log = open(conf["log_path"], "a", encoding="utf-8", buffering=1)
say = lambda text, level="Info": log.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S.000}]: {level}: {text}\n")
say("Sunshine version: 2026.1.1 commit: fake")
if KIND == "blind": say("Unable to find display or encoder during startup.", "Fatal"); KIND = "new"
else: say("Found H.264 encoder: libx264 [software]"); say("Found HEVC encoder: libx265 [software]")

def state(change=None, file=conf["file_state"]):
    try: s = json.load(open(file, encoding="utf-8"))
    except (OSError, ValueError): s = {"id": "FAKE-" + secrets.token_hex(8), "devices": []}
    if change: change(s); json.dump(s, open(file, "w", encoding="utf-8"))
    return s
state(lambda s: None)

def made():                                     # its certificate
    try: return open(conf["cert"], "rb").read(), serialization.load_pem_private_key(open(conf["pkey"], "rb").read(), None)
    except OSError: pass
    key, name, now = rsa.generate_private_key(65537, 2048), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Sunshine Gamestream Host")]), datetime.datetime.now(datetime.timezone.utc)
    cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=7300)).sign(key, hashes.SHA256())
    open(conf["pkey"], "wb").write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    open(conf["cert"], "wb").write(cert.public_bytes(serialization.Encoding.PEM)); return made()
CERT, KEY = made(); SIGNATURE = x509.load_pem_x509_certificate(CERT).signature
sign = lambda d: KEY.sign(d, padding.PKCS1v15(), hashes.SHA256())
def aes(key, data, back=False):
    c = Cipher(algorithms.AES(key), modes.ECB()); w = c.decryptor() if back else c.encryptor(); return w.update(data) + w.finalize()

pairing, lock = {}, threading.Lock()            # uniqueid -> what's known about a device that's pairing
def pin(body):
    with lock:
        which = next((p for p in pairing.values() if "digits" not in p and (KIND != "new" or p["id"] == body.get("pairing_id"))), None)
    if which is None or not re.fullmatch(r"\d{4}", body.get("pin", "")): return False
    which["name"], which["digits"] = body.get("name", ""), body["pin"]; which["in"].set()
    return which["done"].wait(10) and which["ok"] if KIND == "new" else True

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version, secure = "HTTP/1.1", False
    def log_message(self, *_): pass
    def answer(self, text, kind="text/xml", code=200, **more):
        data = text.encode(); self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(data))); self.send_header("Connection", "close")
        for k, v in more.items(): self.send_header(k.replace("_", "-"), v)
        self.end_headers(); self.wfile.write(data); self.close_connection = True
    def xml(self, status=200, message="", **f): self.answer(f'<?xml version="1.0" encoding="utf-8"?>\n<root status_code="{status}" status_message="{message}">' + "".join(v if k == "raw" else f"<{k}>{html.escape(str(v))}</{k}>" for k, v in f.items()) + "</root>")
    def known(self): return self.secure and bool(self.connection.getpeercert(True))
    def do_GET(self):
        u = urlsplit(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/serverinfo":
            return self.xml(hostname=conf["sunshine_name"], appversion="7.1.431.-1", GfeVersion="3.23.0.74", uniqueid=state()["id"], HttpsPort=PORT - 5, ExternalPort=PORT, MaxLumaPixelsHEVC=1869449984,
                            mac="00:00:00:00:00:00", LocalIP="127.0.0.1", ServerCodecModeSupport=0x101, PairStatus=int(self.known()), currentgame=0, state="SUNSHINE_SERVER_FREE")
        if u.path == "/applist" and self.known():
            return self.xml(raw="".join(f"<App><IsHdrSupported>0</IsHdrSupported><AppTitle>{html.escape(a['name'])}</AppTitle><ID>{i + 1000}</ID></App>" for i, a in enumerate(apps)))
        if u.path == "/unpair": pairing.pop(q.get("uniqueid"), None); return self.xml()
        if u.path == "/pair": return self.pair(q)
        self.xml(404, "Not found") if not self.secure or u.path != "/applist" else self.xml(401, "The client is not authorized")
    def pair(self, q):
        who = q["uniqueid"]
        if q.get("phrase") == "pairchallenge": return self.xml(paired=int(self.known()))
        if q.get("phrase") == "getservercert":
            p = pairing[who] = {"id": secrets.token_hex(16), "cert": bytes.fromhex(q["clientcert"]), "salt": bytes.fromhex(q["salt"]), "in": threading.Event(), "done": threading.Event(), "ok": False}
            if not p["in"].wait(20): pairing.pop(who, None); return self.xml(paired=0)
            p["key"] = hashlib.sha256(p["salt"] + p["digits"].encode()).digest()[:16]; return self.xml(paired=1, plaincert=CERT.hex())
        p = pairing.get(who)
        if p is None: return self.xml(400, "Invalid uniqueid")
        if "clientchallenge" in q:
            p["secret"], p["challenge"] = os.urandom(16), os.urandom(16)
            return self.xml(paired=1, challengeresponse=aes(p["key"], hashlib.sha256(aes(p["key"], bytes.fromhex(q["clientchallenge"]), True) + SIGNATURE + p["secret"]).digest() + p["challenge"]).hex())
        if "serverchallengeresp" in q: p["hash"] = aes(p["key"], bytes.fromhex(q["serverchallengeresp"]), True); return self.xml(paired=1, pairingsecret=(p["secret"] + sign(p["secret"])).hex())
        secret = bytes.fromhex(q["clientpairingsecret"]); cert = x509.load_pem_x509_certificate(p["cert"]); cert.public_key().verify(secret[16:], secret[:16], padding.PKCS1v15(), hashes.SHA256())
        p["ok"] = hashlib.sha256(p["challenge"] + cert.signature + secret[:16]).digest() == p["hash"]
        if p["ok"]: state(lambda s: s["devices"].append({"name": p["name"], "uuid": secrets.token_hex(8), "cert": p["cert"].decode()})); knows()
        pairing.pop(who, None); self.xml(paired=int(p["ok"])); p["done"].set()

class Web(Handler):
    cookie = secrets.token_hex(8)
    def allowed(self):
        try: u, p = open(conf["credentials_file"], encoding="utf-8").read().split(":")
        except OSError: return False
        if KIND == "apollo": return self.headers.get("Cookie") == "auth=" + Web.cookie
        return self.headers.get("Authorization") == "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode()
    def json(self, d, code=200, **more): self.answer(json.dumps(d), "application/json", code, **more)
    def do_GET(self):
        if not self.allowed(): return self.json({"error": "Unauthorized"}, 401)
        if self.path == "/api/clients/list": return self.json({"named_certs": [{"name": d["name"], "uuid": d["uuid"]} for d in state()["devices"]]})
        if self.path == "/api/pin" and KIND == "new": return self.json({"pairings": [{"id": p["id"], "name": "", "address": "127.0.0.1"} for p in pairing.values() if "digits" not in p]})
        self.json({"error": "Not Found"}, 404)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/api/password" and not os.path.exists(conf["credentials_file"]):
            open(conf["credentials_file"], "w", encoding="utf-8").write(f"{body['newUsername']}:{body['newPassword']}"); return self.json({"status": True})
        if self.path == "/api/login" and KIND == "apollo":
            good = os.path.exists(conf["credentials_file"]) and open(conf["credentials_file"], encoding="utf-8").read() == f"{body['username']}:{body['password']}"
            return self.json({"status": good}, 200 if good else 401, **({"Set_Cookie": f"auth={Web.cookie}; Secure; HttpOnly"} if good else {}))
        if not self.allowed(): return self.json({"error": "Unauthorized"}, 401)
        if self.path == "/api/pin": return self.json({"status": pin(body)})
        if self.path == "/api/clients/unpair": state(lambda s: s.update(devices=[d for d in s["devices"] if d["uuid"] != body["uuid"]])); knows(); return self.json({"status": True})
        self.json({"status": True})

def serve(port, handler, door=None):
    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        def finish_request(self, request, address):
            if door is not None: request.settimeout(10); request = door[0].wrap_socket(request, server_side=True)
            self.RequestHandlerClass(request, address, self)
        def handle_error(self, *_): pass
    s = Server(("127.0.0.1", port), handler); threading.Thread(target=s.serve_forever, daemon=True).start()
def door(ask):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(conf["cert"], conf["pkey"])
    if ask:
        c.verify_mode = ssl.CERT_OPTIONAL; c.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
        for d in state()["devices"]: c.load_verify_locations(cadata=d["cert"])
    return c
doors = [door(True)]
def knows(): doors[0] = door(True)
Secure = type("Secure", (Handler,), {"secure": True})
serve(PORT - 5, Secure, doors); serve(PORT + 1, Web, [door(False)]); serve(PORT, Handler); say("Configuration UI available at [https://localhost:" + str(PORT + 1) + "]")
while True: time.sleep(3600)
