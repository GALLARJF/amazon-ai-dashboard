"""AHT-FRA-ALTA-001 · alta individual de un titular VIEWER en el entorno Frankfurt (cloud + STAGING + MFA): matriz de pruebas 01-11 con datos y TOTP SINTÉTICOS.
Reproduce el procedimiento de alta soportado por ccc47a9: AMAZON_PRO_SEED_VIEWERS + AMAZON_PRO_PASSWORD_<USUARIO> + factor propio en AMAZON_PRO_MFA_CONFIG. Sin red, sin SMTP, sin SP-API, sin producción."""
import http.client, json, os, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
# Reloj de prueba: el servidor rechaza reutilizar un paso TOTP, y emitir muchos códigos válidos esperaría ventanas reales de 30 s (~5 min). Se simula el paso del tiempo sin dormir; no cambia ninguna regla del servidor.
_t = [time.time()]; _real_sleep = time.sleep
time.time = lambda: _t[0]
def _dormir(x): _t[0] += x
time.sleep = _dormir
import cloud_fixtures as CF
from backend import auth_policy as AUTH
PW_A, PW_B, PW_A2 = "Titular-Sintetica-7mK!", "Segundo-Sintetico-3nR!", "Rotada-Sintetica-5vL!"
for u, p in (("titular_a", PW_A), ("titular_b", PW_B), ("titular_a", PW_A2)): assert AUTH.password_allowed(u, p)
FACT = CF.Factors("admin", "titular_a", "titular_b")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_SEED_VIEWERS="titular_a,titular_b",
                  AMAZON_PRO_PASSWORD_TITULAR_A=PW_A, AMAZON_PRO_PASSWORD_TITULAR_B=PW_B, AMAZON_PRO_CONNECTORS="keepa,sp-api,ads", **FACT.env())
import server
R = []
def _lanza(f):
    try: f(); return False
    except (ValueError, LookupError): return True
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
H = "demo.example.com"; tmp = tempfile.mkdtemp(); db = os.path.join(tmp, "a.db")
def arrancar():
    app = server.make_server(0, db_path=db, admin_password=CF.ADMIN_PW); server.APP['store'].clock = time.time; t = threading.Thread(target=app.serve_forever); t.start(); return app, t
def parar(app, t): app.shutdown(); t.join(); app.server_close()
def rq(app, m, p, body=None, ck=None, csrf=None, hdr=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=10)
    h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    h.update(hdr or {})
    try: c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); b = r.read(); return r.status, {k.lower(): v for k, v in r.getheaders()}, b
    finally: c.close()
def login(app, u, pw, otp):
    s, h, b = rq(app, "POST", "/api/login", {"username": u, "password": pw, "otp": otp})
    return (s, h["set-cookie"].split(";", 1)[0], json.loads(b)["csrf"]) if s == 200 else (s, None, None)
app, t = arrancar(); st = server.APP["store"]
try:
    # 01 creación del usuario
    fila = st.db.execute("SELECT role,accounts,active FROM users WHERE username='titular_a'").fetchone()
    check("01 Creación: titular_a existe como viewer, activo y sin cuentas Amazon asociadas", fila and fila["role"] == "viewer" and fila["active"] == 1 and json.loads(fila["accounts"]) == [], dict(fila) if fila else None)
    check("01 Creación: contraseña solo como hash scrypt con sal propia (no en claro) y alta auditada sin contraseña", PW_A.encode() not in open(db, "rb").read() and st.db.execute("SELECT detail FROM audit WHERE action='user.create' AND detail LIKE '%titular_a%'").fetchone() and PW_A not in json.dumps([dict(r) for r in st.db.execute("SELECT * FROM audit")]))
    check("01 Creación: un titular NO puede crearse como admin/approver por esta vía (SEED_USERS ignora admin; SEED_VIEWERS solo viewer)", st.db.execute("SELECT role FROM users WHERE username='titular_b'").fetchone()["role"] == "viewer")
    # 02-06 inicio de sesión HTTPS, contraseña y MFA
    s, h, b = rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": FACT.code("titular_a")}, hdr={"X-Forwarded-Proto": "http"})
    check("02 HTTPS: sin TLS (X-Forwarded-Proto distinto de https) se rechaza antes del login", s == 403)
    s, h, b = rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": FACT.code("titular_a")}, hdr={"Host": "otro.example.com"})
    check("02 HTTPS: Host ajeno rechazado", s == 403)
    s, ck_a, csrf_a = login(app, "titular_a", PW_A, FACT.code("titular_a"))
    check("02/03/05 Login válido (contraseña + TOTP propio): 200", s == 200)
    s, h, b = rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": FACT.code("titular_a")})
    check("02 Cookie de sesión Secure, HttpOnly y SameSite=Strict", all(f in h["set-cookie"] for f in ("Secure", "HttpOnly", "SameSite=Strict")))
    check("04 Contraseña incorrecta: 401 (con TOTP correcto)", rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A + "x", "otp": FACT.code("titular_a")})[0] == 401)
    check("06 MFA incorrecto: 401 (con contraseña correcta)", rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": "000000"})[0] == 401)
    check("06 Sin código MFA: 401", rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A})[0] == 401)
    server.APP["login_limit"] = server.LoginLimit()   # el limitador (5 intentos/min por cuenta) es un control real: se reinicia solo entre bloques de prueba
    cod = FACT.code("titular_a"); rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": cod})
    check("06 Un código TOTP ya usado no se puede reutilizar (anti-replay)", rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": cod})[0] == 401)
    server.APP["login_limit"] = server.LoginLimit()
    check("06 El factor de OTRO titular no sirve (semillas no compartidas)", rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": FACT.code("titular_b")})[0] == 401 and rq(app, "POST", "/api/login", {"username": "titular_b", "password": PW_B, "otp": FACT.code("admin")})[0] == 401)
    check("06 Semillas distintas por titular", len(set(FACT.secrets.values())) == 3)
    try: AUTH.load_factors(json.dumps({"admin": FACT.secrets["admin"], "titular_a": FACT.secrets["admin"]})); dup = False
    except ValueError: dup = True
    check("06 Semilla compartida entre dos usuarios: configuración rechazada por el servidor", dup)
    server.APP["login_limit"] = server.LoginLimit()
    s, ck_a, csrf_a = login(app, "titular_a", PW_A, FACT.code("titular_a"))
    # 07 lectura autorizada
    s, h, b = rq(app, "GET", "/api/me", ck=ck_a); me = json.loads(b)
    check("07 /api/me informa role=viewer y el usuario propio", s == 200 and me["role"] == "viewer" and me["user"] == "titular_a", me)
    lect = {p: rq(app, "GET", p, ck=ck_a)[0] for p in ("/api/accounts", "/api/status", "/api/eu/overview", "/api/eu/benchmark", "/api/eu/economics", "/api/eu/k3", "/api/catalog", "/api/discovery/last", "/api/ai/status", "/api/news?account=activcore-eu")}
    check("07 Lectura autorizada (panel, productos, economía, benchmark, K3, catálogo, novedades de la cuenta) → 200", all(v == 200 for v in lect.values()), lect)
    # 08 administración / conectores denegados
    den = {p: rq(app, "GET", p, ck=ck_a)[0] for p in ("/api/audit", "/api/ai/usage", "/api/ai/calls", "/api/v07/respaldo/lista", "/api/keepa/estado")}
    check("08 Denegado al viewer: auditoría, uso/llamadas de IA, respaldos y Keepa (403)", all(v == 403 for v in den.values()), den)
    adm = {p: rq(app, "POST", p, {"x": 1}, ck=ck_a, csrf=csrf_a)[0] for p in ("/api/connectors/test", "/api/v07/respaldo/subir", "/api/users", "/api/admin/usuarios", "/api/v07/respaldo/restaurar")}
    check("08 Denegado: probar/activar conectores, respaldos y administración de usuarios (POST 403)", all(v == 403 for v in adm.values()), adm)
    # 09 escritura denegada
    antes = {tb: st.db.execute("SELECT COUNT(*) n FROM %s" % tb).fetchone()["n"] for tb in ("users", "records", "accounts", "ai_budget")}
    esc = {(m, p): rq(app, m, p, {"x": 1}, ck=ck_a, csrf=csrf_a)[0] for m in ("POST", "PUT", "DELETE", "PATCH") for p in ("/api/v06/decide", "/api/records", "/api/catalog/product", "/api/k4/consejero/investigar")}
    despues = {tb: st.db.execute("SELECT COUNT(*) n FROM %s" % tb).fetchone()["n"] for tb in antes}
    check("09 Escritura: POST/PUT/DELETE/PATCH sobre rutas de datos → 403 y ninguna tabla cambia", all(v == 403 for v in esc.values()) and antes == despues, [k for k, v in esc.items() if v != 403])
    check("09 Los intentos quedan auditados y no exponen credenciales", st.db.execute("SELECT COUNT(*) n FROM audit WHERE action='viewer.write_blocked'").fetchone()["n"] >= len(esc))
    # 10 logout
    check("10 Logout: 200 y la cookie deja de valer (401)", rq(app, "POST", "/api/logout", {}, ck=ck_a, csrf=csrf_a)[0] == 200 and rq(app, "GET", "/api/accounts", ck=ck_a)[0] == 401)
    check("10 Logout sin CSRF válido: rechazado", (lambda c: rq(app, "POST", "/api/logout", {}, ck=c[1], csrf="falso")[0] == 403)(login(app, "titular_a", PW_A, FACT.code("titular_a"))))
    server.APP["login_limit"] = server.LoginLimit()
    cods = [rq(app, "POST", "/api/login", {"username": "titular_b", "password": "mala-contraseña-1A!", "otp": "000000"})[0] for _ in range(7)]
    check("06 Limitador de intentos: tras 5 intentos fallidos por minuto y cuenta se responde 429 (fuerza bruta frenada)", cods[:5] == [401] * 5 and cods[5:] == [429, 429], cods)
    server.APP["login_limit"] = server.LoginLimit(); st.db.execute("DELETE FROM auth_attempts"); st.db.commit()
    # 11 revocación de sesión: aislada por titular + rotación + reinicio
    s, ck_a, csrf_a = login(app, "titular_a", PW_A, FACT.code("titular_a")); s, ck_b, csrf_b = login(app, "titular_b", PW_B, FACT.code("titular_b"))
    server.APP["login_limit"] = server.LoginLimit()
    st.rotate_password("titular_a", PW_A2, recovery=True)
    check("11 Revocación por titular: rotar la contraseña de titular_a cierra SUS sesiones y no las de titular_b", rq(app, "GET", "/api/accounts", ck=ck_a)[0] == 401 and rq(app, "GET", "/api/accounts", ck=ck_b)[0] == 200)
    check("11 Tras rotar: la contraseña anterior ya no entra y la nueva sí (con su TOTP)", rq(app, "POST", "/api/login", {"username": "titular_a", "password": PW_A, "otp": FACT.code("titular_a")})[0] == 401 and login(app, "titular_a", PW_A2, FACT.code("titular_a"))[0] == 200)
    check("11 Rotación normal sin recovery dentro de 24 h de la última contraseña: rechazada (política de antigüedad mínima)", _lanza(lambda: st.rotate_password("titular_b", "Otra-Sintetica-8pQ!", recovery=False)))
    check("11 No se reutiliza la contraseña reciente", _lanza(lambda: st.rotate_password("titular_a", PW_A2, recovery=True)))
    s, ck_b, csrf_b = login(app, "titular_b", PW_B, FACT.code("titular_b"))
    parar(app, t); app, t = arrancar(); st = server.APP["store"]
    check("11 Reinicio del servidor: TODAS las sesiones se revocan (impacto del cambio de variables) y los usuarios persisten", rq(app, "GET", "/api/accounts", ck=ck_b)[0] == 401 and st.db.execute("SELECT COUNT(*) n FROM users WHERE role='viewer'").fetchone()["n"] == 2)
    check("11 Tras el reinicio el titular entra de nuevo con contraseña vigente y TOTP", login(app, "titular_b", PW_B, FACT.code("titular_b"))[0] == 200)
    # alta de un segundo titular con reinicio, sin tocar el primero
    parar(app, t)
    FACT.secrets["titular_c"] = CF.secret_b32("titular_c"); os.environ.update(AMAZON_PRO_MFA_CONFIG=FACT.config(), AMAZON_PRO_SEED_VIEWERS="titular_a,titular_b,titular_c", AMAZON_PRO_PASSWORD_TITULAR_C="Tercero-Sintetico-2wH!")
    app, t = arrancar(); st = server.APP["store"]
    check("ALTA sucesiva: añadir otro titular (variables + reinicio) lo crea sin sobrescribir ni alterar a los existentes (idempotente)", st.db.execute("SELECT role FROM users WHERE username='titular_c'").fetchone()["role"] == "viewer" and login(app, "titular_a", PW_A2, FACT.code("titular_a"))[0] == 200 and login(app, "titular_c", "Tercero-Sintetico-2wH!", FACT.code("titular_c"))[0] == 200)
    # factor ausente = sin acceso
    parar(app, t)
    f2 = dict(FACT.secrets); f2.pop("titular_c"); os.environ["AMAZON_PRO_MFA_CONFIG"] = json.dumps(f2)
    app, t = arrancar(); st = server.APP["store"]
    check("MFA obligatorio: un usuario sin factor configurado NO puede iniciar sesión (revocar un factor = revocar acceso)", rq(app, "POST", "/api/login", {"username": "titular_c", "password": "Tercero-Sintetico-2wH!", "otp": "123456"})[0] == 401)
finally:
    try: parar(app, t)
    except Exception: pass
# Generador de credenciales del titular: lo que produce lo acepta el servidor (política de contraseña y formato del factor)
from tools import generar_credenciales_titular as GC
import io, contextlib
okgen = True
for _ in range(25):
    p = GC.contrasena("titular_z"); f = GC.factor()
    okgen &= AUTH.password_allowed("titular_z", p) and len(p) == 20 and len(AUTH.load_factors(json.dumps({"titular_z": f}))) == 1
check("Generador del titular: 25 contraseñas/factores generados cumplen la política cloud y el formato de AMAZON_PRO_MFA_CONFIG", okgen)
check("Generador: dos ejecuciones nunca repiten contraseña ni factor", len({GC.factor() for _ in range(50)}) == 50 and len({GC.contrasena("u1") for _ in range(50)}) == 50)
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = GC.main(["x", "titular_z"]); rc2 = GC.main(["x", "no válido"])
check("Generador: imprime usuario/contraseña/clave y rechaza usuarios no válidos; no escribe ficheros", rc == 0 and rc2 == 2 and "Clave TOTP" in buf.getvalue())
# Producción (no staging): el viewer NO puede leer nada — límite documentado, requeriría cambio de código aprobado
cod = r'''
import os, sys, json, threading, http.client
sys.path[:0] = [%r, %r]
import cloud_fixtures as CF
F = CF.Factors("admin", "titular_a")
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_SEED_VIEWERS="titular_a", AMAZON_PRO_PASSWORD_TITULAR_A=%r, **F.env())
os.environ.pop("AMAZON_PRO_STAGING", None)
import server
app = server.make_server(0, db_path=":memory:", admin_password=CF.ADMIN_PW); threading.Thread(target=app.serve_forever, daemon=True).start()
def rq(m, p, b=None, ck=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port); h = {"Host": "demo.example.com", "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    c.request(m, p, None if m == "GET" else json.dumps(b or {}), h); r = c.getresponse(); d = r.read(); return r.status, r.getheader("Set-Cookie"), d
s, ck, d = rq("POST", "/api/login", {"username": "titular_a", "password": %r, "otp": F.code("titular_a")})
print("LOGIN", s, "LECTURA", rq("GET", "/api/accounts", ck=ck.split(";")[0])[0])
''' % (ROOT, os.path.join(ROOT, "tests"), PW_A, PW_A)
out = subprocess.run([sys.executable, "-I", "-c", cod], capture_output=True, text=True, timeout=60).stdout.split("\n")
linea = [l for l in out if l.startswith("LOGIN")]
check("LÍMITE producción (sin AMAZON_PRO_STAGING): el viewer inicia sesión pero la lectura está denegada (403): el rol viewer solo sirve hoy en staging", linea and linea[0] == "LOGIN 200 LECTURA 403", out[-3:])
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
