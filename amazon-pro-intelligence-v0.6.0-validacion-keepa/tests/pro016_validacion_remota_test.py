"""AHT-PRO-016 · Prueba de la herramienta de verificación remota (tools/validacion_frankfurt_016.py) con servidores LOCALES: sin red externa, sin credenciales.
Comprueba que PASA contra el servidor real (staging sintético), que FALLA (fail-closed) contra un servidor hostil, que TLS autofirmado se rechaza y que lo no verificable queda NO PROBADO."""
import datetime, http.server, json, os, ssl, sys, tempfile, threading, http.client
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_NO_WORKER="1")
import cloud_fixtures as CF, server
from tools import validacion_frankfurt_016 as V
R = []; _out = sys.stdout; sys.stdout = open(os.devnull, "w")
def check(n, c, extra=""): R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else "") + "\n"); _out.flush()
app = server.make_server(0, db_path=os.path.join(tempfile.mkdtemp(), "x.db"), admin_password=CF.ADMIN_PW); t = threading.Thread(target=app.serve_forever); t.start()
def f_real(base, p, m="GET", timeout=10, ctx=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=10); c.request("GET", p, headers={"Host": "demo.example.com", "X-Forwarded-Proto": "https"}); r = c.getresponse()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode("utf-8", "replace")
est = lambda r: {x["id"]: x["estado"] for x in r}
try:
    r = V.validar("http://x", "staging", f=f_real); e = est(r)
    check("A1 servidor real (staging sintético): sin ningún FAIL", "FAIL" not in e.values(), [x for x in r if x["estado"] == "FAIL"])
    check("A2 salud, cabeceras, denegación sin sesión, sin secretos y separación de entorno = PASS", all(e[k] == "PASS" for k in ("HEALTH", "CABECERAS", "SERVER_BANNER", "DENEGAR_SIN_SESION", "SIN_SECRETOS", "SEPARACION_ENTORNO")), e)
    check("A3 TLS sobre http local = NO PROBADO (no se declara PASS)", e["TLS"] == "NO PROBADO")
    check("A4 lo que exige proveedor/sesión/persona queda NO PROBADO (SHA, restauración, custodia, incidentes, acceso autenticado, dispositivo real)", all(e[k] == "NO PROBADO" for k in ("SHA_DESPLEGADO", "RESTAURACION_CIFRADA", "CUSTODIA_CLAVES", "RESPUESTA_INCIDENTES", "ACCESO_AUTENTICADO", "DISPOSITIVO_REAL")))
    e2 = est(V.validar("http://x", "produccion", f=f_real))
    check("A5 el servidor staging verificado como «producción» FALLA la separación de entorno", e2["SEPARACION_ENTORNO"] == "FAIL")
finally:
    app.shutdown(); app.server_close(); t.join(5)
# ---- servidor hostil: filtra un secreto, abre rutas protegidas, sin cabeceras, banner con Python, salud con datos
def hostil(base, p, m="GET", timeout=10, ctx=None):
    if p == "/healthz": return 200, {"server": "BaseHTTP/0.6 Python/3.13"}, json.dumps({"ok": True, "db": "/data/a.db"})
    if p == "/": return 200, {"server": "BaseHTTP/0.6 Python/3.13"}, "<html>AMAZON_PRO_SPAPI_CLIENT_SECRET=abc STAGING DATOS SINTÉTICOS</html>"
    return 200, {}, json.dumps({"pw_hash": "x"})
r = V.validar("https://prod.example.com", "produccion", f=hostil, tls_f=lambda b: ("PASS", "ok")); e = est(r)
check("B1 servidor hostil: FALLAN salud, cabeceras, banner, denegación, secretos y separación de entorno", all(e[k] == "FAIL" for k in ("HEALTH", "CABECERAS", "SERVER_BANNER", "DENEGAR_SIN_SESION", "SIN_SECRETOS", "SEPARACION_ENTORNO")), e)
def caido(base, p, **k): raise ConnectionRefusedError()
r = V.validar("https://x.example.com", "produccion", f=caido, tls_f=lambda b: ("NO PROBADO", "sin conexión")); check("B2 servidor caído: NO PROBADO, nunca PASS", all(x["estado"] != "PASS" for x in r))
# ---- TLS: certificado autofirmado ⇒ FAIL (la verificación nunca se desactiva)
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
k = ec.generate_private_key(ec.SECP256R1()); nm = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]); now = datetime.datetime.now(datetime.timezone.utc)
cert = x509.CertificateBuilder().subject_name(nm).issuer_name(nm).public_key(k.public_key()).serial_number(1).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=90)).add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False).sign(k, hashes.SHA256())
d = tempfile.mkdtemp(); open(d + "/c.pem", "wb").write(cert.public_bytes(serialization.Encoding.PEM)); open(d + "/k.pem", "wb").write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
class Hh(http.server.BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), Hh); c_ = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c_.load_cert_chain(d + "/c.pem", d + "/k.pem"); srv.socket = c_.wrap_socket(srv.socket, server_side=True)
th = threading.Thread(target=lambda: [srv.handle_request() for _ in range(3)], daemon=True); th.start()
res = V.tls("https://localhost:%d" % srv.server_port)
check("C1 certificado autofirmado/no verificable ⇒ FAIL (verificación de cadena siempre activa)", res[0] == "FAIL", res)
check("C2 TLS sobre http ⇒ NO PROBADO y host inexistente ⇒ NO PROBADO", V.tls("http://x")[0] == "NO PROBADO" and V.tls("https://127.0.0.1:1")[0] == "NO PROBADO")
srv.server_close()
_out.write("%d/%d OK\n" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
