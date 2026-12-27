"""H1 · respaldo remoto: permisos 0700/0600 sin ventana, copia local SIN sesiones reutilizables, descarga interrumpida sin restos y recuperación.
Parte A (unitaria): servidor simulado con una BD sintética real. Parte B (extremo a extremo): servidor REAL en modo cloud tras proxy TLS local; el CLI se ejecuta como proceso aparte.
Solo datos y factores TOTP sintéticos (tests/cloud_fixtures.py). No usa red externa, ni SMTP, ni SP-API, ni Drive."""
import hashlib, http.client, http.server, os, shutil, socket, sqlite3, ssl, stat, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
import respaldo_remoto as RR
from backend import respaldo100 as RB
from backend.store import Store
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + extra if extra else ""))
def modo(p): return stat.S_IMODE(os.stat(p).st_mode)
def listar(d): return sorted(os.listdir(d)) if os.path.isdir(d) else None
POSIX = os.name != "nt"
tmp = tempfile.mkdtemp(); os.chmod(tmp, 0o700); OLD_UMASK = os.umask(0o022)

# ---------- Parte A: BD sintética que hace de "servidor" ----------
SRV_DB = os.path.join(tmp, "srv.db")
st = Store(SRV_DB, require_mfa=False); st.create_user("admin", CF.ADMIN_PW, "admin", []); st.create_account("acc1", "Cuenta sintética", "Entidad sintética")
st.put("acc1", "dossier", {"texto": "dato a conservar"}, id_="n1")
sesiones = [st.login("admin", CF.ADMIN_PW), st.login("admin", CF.ADMIN_PW)]
st.db.commit(); st.db.close()
n_ses_srv = sqlite3.connect(SRV_DB).execute("select count(*) from sessions").fetchone()[0]
check("preparación: la BD del servidor simulado tiene sesiones activas", n_ses_srv == 2, "(%d)" % n_ses_srv)
datos, sha_srv = RB.exportar_bytes(SRV_DB)
check("preparación: el respaldo del servidor trae las sesiones (origen del hallazgo H1)", b"sessions" in datos and any(x["csrf"].encode() in datos for x in sesiones))
hash_srv_antes = hashlib.sha256(open(SRV_DB, "rb").read()).hexdigest()

class Falsa:
    def __init__(self, respuesta=None, exc=None): self.r = respuesta if respuesta is not None else (200, datos, {"X-Backup-SHA256": sha_srv}); self.exc = exc
    def pedir(self, m, path, body=None):
        if self.exc: raise self.exc
        return self.r
def cae(fn):
    try: fn(); return None
    except SystemExit as e: return str(e)

# A1. Permisos con umask permisiva: la carpeta nace 0700 y el fichero 0600
os.umask(0)
dest = os.path.join(tmp, "nuevo", "respaldos"); llamadas = []
_open, _mkdir = os.open, os.mkdir
os.open = lambda p, fl, mode=0o777, **k: (llamadas.append(("open", str(p), fl, mode)), _open(p, fl, mode, **k))[1]
os.mkdir = lambda p, mode=0o777, **k: (llamadas.append(("mkdir", str(p), mode)), _mkdir(p, mode, **k))[1]
try: res = RR.descargar(Falsa(), dest)
finally: os.open, os.mkdir = _open, _mkdir; os.umask(0o022)
f = res["fichero"]
if POSIX:
    check("la carpeta de destino queda 0700 (con umask 000)", modo(dest) == 0o700, "(%o)" % modo(dest))
    check("el SQLite descargado queda 0600 (con umask 000)", modo(f) == 0o600, "(%o)" % modo(f))
    check("el sidecar .sha256 queda 0600", modo(f + ".sha256") == 0o600)
    mk = [c for c in llamadas if c[0] == "mkdir" and c[1] == dest]; ops = [c for c in llamadas if c[0] == "open" and dest in c[1]]
    check("sin ventana de permisos amplios: la carpeta se crea con modo 0700 y los ficheros con O_EXCL y modo 0600", bool(mk) and mk[0][2] == 0o700 and ops and all(c[3] == 0o600 and c[2] & os.O_EXCL for c in ops))
check("solo quedan el .db y su .sha256 (sin parciales ni journals)", listar(dest) == sorted([os.path.basename(f), os.path.basename(f) + ".sha256"]), str(listar(dest)))

# A2. Sesiones
con = sqlite3.connect(f); n_ses = con.execute("select count(*) from sessions").fetchone()[0]
check("la copia local NO contiene sesiones", n_ses == 0, "(%d)" % n_ses)
raw = open(f, "rb").read()
check("no quedan restos de csrf ni de token_hash de las sesiones en el fichero (páginas libres purgadas)", not any(x["csrf"].encode() in raw or hashlib.sha256(x["token"].encode()).hexdigest().encode() in raw for x in sesiones))
check("se conservan usuarios, datos y la cadena de auditoría íntegra", con.execute("select count(*) from users").fetchone()[0] == 1 and con.execute("select count(*) from records").fetchone()[0] >= 1 and RB.verificar(f)["ok"] and res["sesiones_purgadas"])
check("el sidecar coincide con el hash del fichero guardado, y el hash del servidor se informa aparte", open(f + ".sha256").read().split()[0] == hashlib.sha256(raw).hexdigest() == res["sha256"] and res["sha256_servidor"] == sha_srv and res["sha256"] != sha_srv)
check("la BD original del servidor NO se modifica (mismos bytes, sesiones intactas)", hashlib.sha256(open(SRV_DB, "rb").read()).hexdigest() == hash_srv_antes and sqlite3.connect(SRV_DB).execute("select count(*) from sessions").fetchone()[0] == 2)
con.close()

# A3. Carpeta existente
amplia = os.path.join(tmp, "amplia"); os.mkdir(amplia); os.chmod(amplia, 0o755)
if POSIX:
    m = cae(lambda: RR.descargar(Falsa(), amplia))
    check("carpeta existente accesible a otros (0755): se rechaza, no se cambian sus permisos y no se escribe nada", m and "accesible" in m and modo(amplia) == 0o755 and listar(amplia) == [], str(m)[:60])
    propia = os.path.join(tmp, "propia"); os.mkdir(propia); os.chmod(propia, 0o700); r2 = RR.descargar(Falsa(), propia)
    check("carpeta existente 0700: se usa y conserva sus permisos", modo(propia) == 0o700 and modo(r2["fichero"]) == 0o600)
    fichero_como_carpeta = os.path.join(tmp, "unfichero"); open(fichero_como_carpeta, "w").close()
    check("si el destino es un fichero: error claro", "no es un directorio" in (cae(lambda: RR.descargar(Falsa(), fichero_como_carpeta)) or ""))

# A4. Descarga interrumpida y errores: nada parcial
def limpio(nombre, fn, esperado=None, carpeta=None):
    d = carpeta or os.path.join(tmp, "e_" + nombre); m = cae(lambda: fn(d))
    ok = m is not None and (esperado is None or esperado in m) and (listar(d) in (None, []))
    check("%s: aborta con mensaje claro y sin ficheros en el destino" % nombre, ok, "(%s | %s)" % ((m or "NO ABORTÓ")[:50], listar(d)))
limpio("conexión cortada a mitad (IncompleteRead)", lambda d: RR.descargar(Falsa(exc=http.client.IncompleteRead(b"SQLite", 1000)), d), "interrumpida")
limpio("tiempo agotado", lambda d: RR.descargar(Falsa(exc=socket.timeout("t")), d), "interrumpida")
limpio("cuerpo truncado con la cabecera de hash del servidor", lambda d: RR.descargar(Falsa((200, datos[: len(datos) // 2], {"X-Backup-SHA256": sha_srv})), d), "hash distinto")
limpio("respuesta sin cabecera de hash", lambda d: RR.descargar(Falsa((200, datos, {})), d), "falta la cabecera")   # antes: «hash distinto»; ahora el motivo se distingue (sigue rechazando)
limpio("servidor responde 403", lambda d: RR.descargar(Falsa((403, b"{}", {})), d), "403")
basura = b"esto no es sqlite" * 500
limpio("contenido que no es SQLite pero con hash coincidente", lambda d: RR.descargar(Falsa((200, basura, {"X-Backup-SHA256": hashlib.sha256(basura).hexdigest()})), d), "SQLite")
# fallo del sistema de ficheros en la publicación y Ctrl+C durante la depuración, con carpeta ya creada y fichero parcial escrito
d1 = os.path.join(tmp, "e_replace"); _rep = os.replace
def boom(*a, **k): raise OSError("disco lleno simulado")
os.replace = boom
try: m = cae(lambda: RR.descargar(Falsa(), d1))
except OSError as e: m = "OSError"
finally: os.replace = _rep
check("fallo al publicar (disco lleno simulado): no quedan parciales ni sidecars", listar(d1) == [], str(listar(d1)))
d2 = os.path.join(tmp, "e_ctrlc"); _p = RR.depurar_en_memoria
def ctrlc(datos): raise KeyboardInterrupt()
RR.depurar_en_memoria = ctrlc
try:
    try: RR.descargar(Falsa(), d2); k = False
    except KeyboardInterrupt: k = True
finally: RR.depurar_en_memoria = _p
check("Ctrl+C durante la depuración: no queda nada en disco", k and listar(d2) in (None, []), str(listar(d2)))
d3 = os.path.join(tmp, "e_integridad"); _v = RB.verificar; RB.verificar = lambda p: {"ok": False, "motivo": "simulada"}
try: m = cae(lambda: RR.descargar(Falsa(), d3))
finally: RB.verificar = _v
check("la verificación de integridad falla tras depurar: se borra todo", m and "íntegro" in m and listar(d3) == [], str(listar(d3)))
# tras errores, una descarga normal sigue funcionando en la misma carpeta
r3 = RR.descargar(Falsa(), d1); check("tras los errores la misma carpeta sirve para una descarga correcta", os.path.exists(r3["fichero"]) and len(listar(d1)) == 2)

# A5. Recuperación desde la copia depurada (flujo real de restauración, sin tocar la BD en uso)
rest = os.path.join(tmp, "restaurado.db"); shutil.copy(SRV_DB, rest)   # BD "perdida" y sustituida por una copia cualquiera
bytes_ = open(r3["fichero"], "rb").read(); RB.guardar_pendiente(rest, bytes_, hashlib.sha256(bytes_).hexdigest())
ap = RB.aplicar_pendiente(rest); s2 = Store(rest, require_mfa=False)
check("la copia depurada se acepta como respaldo y se restaura (usuarios y datos recuperados)", ap and ap.get("restaurado") and s2.get("acc1", "n1") is not None)
check("tras restaurar no existe ninguna sesión previa y la auditoría verifica", s2.db.execute("select count(*) from sessions").fetchone()[0] == 0 and s2.verify_audit()["ok"] if isinstance(s2.verify_audit(), dict) else s2.verify_audit())
check("las contraseñas siguen funcionando con la política vigente (login con credenciales sintéticas)", s2.login("admin", CF.ADMIN_PW) is not None); s2.db.close()

# ---------- Parte B: servidor real en modo cloud + CLI como proceso ----------
H = "demo.example.com"
def libre():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, H)])
now = datetime.now(timezone.utc)
certificate = (
    x509.CertificateBuilder().subject_name(name).issuer_name(name)
    .public_key(key.public_key()).serial_number(x509.random_serial_number())
    .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
    .add_extension(x509.SubjectAlternativeName([x509.DNSName(H), x509.IPAddress(ip_address("127.0.0.1"))]), critical=False)
    .sign(key, hashes.SHA256())
)
Path(tmp, "k.pem").write_bytes(key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
))
Path(tmp, "c.pem").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
BP, PP = libre(), libre(); FACT = CF.Factors("admin"); CA = tmp + "/c.pem"; URL = "https://127.0.0.1:%d" % PP
class Proxy(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"; corte = [False]
    def setup(self):
        self.request.settimeout(20)
        try: self.request.do_handshake()
        except Exception: self.request.close(); raise ConnectionAbortedError()
        super().setup()
    def handle(self):
        try: super().handle()
        except (OSError, ssl.SSLError): pass
    def _fw(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n) if n else None
        h = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection")}; h["Host"] = H; h["X-Forwarded-Proto"] = "https"
        c = http.client.HTTPConnection("127.0.0.1", BP, timeout=30); c.request(self.command, self.path, body, h); r = c.getresponse(); d = r.read()
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("connection", "transfer-encoding", "content-length"): self.send_header(k, v)
        if Proxy.corte[0] and self.path == "/api/v07/respaldo":   # anuncia el tamaño completo y corta a mitad de la descarga
            self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d[: len(d) // 2]); self.wfile.flush(); self.close_connection = True; self.connection.shutdown(socket.SHUT_RDWR) if False else None; return
        self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
    do_GET = do_POST = _fw
    def log_message(self, *a): pass
ps = http.server.ThreadingHTTPServer(("127.0.0.1", PP), Proxy)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(tmp + "/c.pem", tmp + "/k.pem"); ps.socket = ctx.wrap_socket(ps.socket, server_side=True, do_handshake_on_connect=False); threading.Thread(target=ps.serve_forever, daemon=True).start()
def arrancar():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))}
    env.update(AMAZON_PRO_PUBLIC_HOST=H, AMAZON_PRO_DB=tmp + "/s.db", AMAZON_PRO_BACKUP_DIR=tmp + "/bk", AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW, AMAZON_PRO_NO_WORKER="1", AMAZON_PRO_KEEPA_ENABLE="0", PORT=str(BP), **FACT.env())
    p = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(100):
        try: c = http.client.HTTPConnection("127.0.0.1", BP, timeout=2); c.request("GET", "/healthz"); c.getresponse().read(); return p
        except OSError: time.sleep(0.1)
    return p
srv = arrancar()
subida = RR.Sesion(URL, "admin", CF.ADMIN_PW, CA, FACT.code("admin")); testigo = RR.Sesion(URL, "admin", CF.ADMIN_PW, CA, FACT.code("admin"))
cookies = [c.value for c in testigo.op.handlers[[type(h).__name__ for h in testigo.op.handlers].index("HTTPCookieProcessor")].cookiejar]
envc = dict(os.environ, AMAZON_PRO_PASSWORD=CF.ADMIN_PW, AMAZON_PRO_OTP=FACT.code("admin")); carp = os.path.join(tmp, "cli", "respaldos")
p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "respaldo_remoto.py"), "descargar", URL, "--usuario", "admin", "--carpeta", carp, "--ca", CA], env=envc, capture_output=True, text=True, timeout=120)
check("CLI real: descarga correcta contra el servidor cloud con MFA", p.returncode == 0, p.stderr[-150:])
fb = [x for x in (listar(carp) or []) if x.endswith(".db")]; fb = os.path.join(carp, fb[0]) if fb else None
if fb and POSIX: check("CLI real: carpeta 0700 y fichero 0600", modo(carp) == 0o700 and modo(fb) == 0o600, "(%o/%o)" % (modo(carp), modo(fb)))
rawb = open(fb, "rb").read() if fb else b""
check("CLI real: sin sesiones, sin csrf ni cookie/hash de las sesiones vivas del servidor", fb and sqlite3.connect(fb).execute("select count(*) from sessions").fetchone()[0] == 0 and not any(c.encode() in rawb or hashlib.sha256(c.encode()).hexdigest().encode() in rawb for c in cookies) and not any(s_.csrf.encode() in rawb for s_ in (subida, testigo)))
check("CLI real: ni contraseña ni OTP en stdout/stderr", CF.ADMIN_PW not in p.stdout + p.stderr and envc["AMAZON_PRO_OTP"] not in p.stdout + p.stderr)
c, _, _ = testigo.pedir("GET", "/api/accounts"); check("el servidor NO se ha tocado: la sesión viva del servidor sigue válida tras la descarga", c == 200, "(HTTP %d)" % c)
# descarga cortada a mitad con el servidor real
Proxy.corte[0] = True; carp2 = os.path.join(tmp, "cli2")
m = cae(lambda: RR.descargar(testigo, carp2)); Proxy.corte[0] = False
check("servidor real: conexión cortada a mitad de la descarga → aborta sin dejar nada", m is not None and "interrumpida" in m and listar(carp2) in (None, []), "(%s | %s)" % (m, listar(carp2)))
# recuperación extremo a extremo: subir la copia depurada, reiniciar, restaurar
r = RR.subir(subida, fb); check("la copia depurada se sube y queda PENDIENTE", r.get("pendiente") is True)
srv.terminate(); srv.communicate(timeout=10); srv = arrancar(); FACT.restored()
log_ok = True
try: nueva = RR.Sesion(URL, "admin", CF.ADMIN_PW, CA, FACT.code("admin")); ok_login = True
except SystemExit: ok_login = False
check("tras reiniciar: restauración aplicada y el administrador entra con contraseña + TOTP (MFA intacto)", ok_login)
c, _, _ = testigo.pedir("GET", "/api/accounts"); check("las sesiones anteriores quedan invalidadas tras la restauración", c == 401, "(HTTP %d)" % c)
srv.terminate(); out = srv.communicate(timeout=10)[0]; ps.shutdown()
check("logs del servidor: restauración aplicada y sin contraseñas/OTP/secretos", "APLICADA" in out and CF.ADMIN_PW not in out and FACT.secrets["admin"] not in out and envc["AMAZON_PRO_OTP"] not in out)
os.umask(OLD_UMASK); shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
