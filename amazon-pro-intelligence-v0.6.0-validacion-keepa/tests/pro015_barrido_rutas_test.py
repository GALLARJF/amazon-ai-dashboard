"""AHT-PRO-015 · Barrido deny-by-default: TODAS las rutas /api/* que cita server.py (extraídas del código, no de una lista a mano) frente a sin sesión, viewer y aprobador.
Invariantes: (1) sin sesión solo responden las rutas de la lista pública cerrada; (2) un viewer nunca consigue 2xx en un método de escritura; (3) ningún cuerpo de respuesta contiene secretos/semillas/hashes; (4) una ruta nueva no listada falla el test (hay que clasificarla).
Todo sintético: MFA/TOTP de prueba, sin red. Ejecutar: python tests/pro015_barrido_rutas_test.py [--informe RUTA.json]"""
import http.client, json, os, re, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
from backend import auth_policy as AUTH
VIEW_PW = "Lectura-Sintetica-7m3V!"; assert AUTH.password_allowed("auditor", VIEW_PW)
FACT = CF.Factors("admin", "sergio", "auditor")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_SEED_USERS="sergio:approver", AMAZON_PRO_PASSWORD_SERGIO=CF.SERGIO_PW, AMAZON_PRO_SEED_VIEWERS="auditor", AMAZON_PRO_PASSWORD_AUDITOR=VIEW_PW, AMAZON_PRO_MFA_CONFIG=FACT.config(), AMAZON_PRO_NO_WORKER="1")
import server, contextlib, io
R = []; INFORME = []
try: sys.stdout.reconfigure(encoding="utf-8")   # consola cp1252 de Windows
except Exception: pass
_out = sys.stdout; sys.stdout = open(os.devnull, "w")     # el servidor escribe logs JSON en stdout: se descartan; los resultados van a _out
def check(n, c, extra=""): R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else "") + "\n"); _out.flush()
H = "demo.example.com"
# Rutas públicas sin sesión (cerradas): acceso, login, alta por invitación y estado mínimo de la página. Cualquier otra debe pedir sesión.
PUBLICAS = {"/api/login", "/api/logout", "/api/me", "/api/alta/canjear", "/api/alta/contrasena", "/api/alta/confirmar"}
rutas = sorted(set(re.findall(r'"(/api/[A-Za-z0-9_/.-]*)"', open(os.path.join(ROOT, "server.py"), encoding="utf-8").read())))
db = os.path.join(tempfile.mkdtemp(), "x.db"); app = server.make_server(0, db_path=db, admin_password=CF.ADMIN_PW); t = threading.Thread(target=app.serve_forever); t.start()
REINTENTOS = []
def rq(m, p, body=None, ck=None, csrf=None):
    """Una petición; ante un reset/abort de conexión (Windows cierra el socket si el servidor responde sin leer el cuerpo de un PUT/POST) se reintenta UNA vez y se registra. Un segundo fallo sigue siendo fallo."""
    try: return _rq(m, p, body, ck, csrf)
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError): REINTENTOS.append((m, p)); return _rq(m, p, body, ck, csrf)
def _rq(m, p, body=None, ck=None, csrf=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    try: c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); return r.status, r.read()
    finally: c.close()
def login(u, pw):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); c.request("POST", "/api/login", json.dumps({"username": u, "password": pw, "otp": FACT.code(u)}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}); r = c.getresponse(); b = r.read(); ck = r.getheader("Set-Cookie"); c.close()
    return (ck.split(";", 1)[0], json.loads(b)["csrf"]) if r.status == 200 else None
try:
    ses = {"viewer": login("auditor", VIEW_PW), "approver": login("sergio", CF.SERGIO_PW), "admin": login("admin", CF.ADMIN_PW)}
    check("sesiones sintéticas viewer, aprobador y admin obtenidas con contraseña + TOTP", all(ses.values()))
    check("el barrido encuentra las rutas del servidor (≥ 80)", len(rutas) >= 80, len(rutas))
    SECRETO = re.compile(rb'(pw_hash|pw_salt|seed_ct|enroll_hash|resume_hash|token_hash|totp_secret|"secret"\s*:|BEGIN [A-Z ]*PRIVATE|AMAZON_PRO_[A-Z_]*(KEY|SECRET|TOKEN))', re.I)
    sin_sesion_ok = []; abiertas = []; viewer_escribe = []; fuga = []; nunca_cierra = []
    for p in rutas:
        ruta = p if p.endswith(("/",)) is False else p + "x"
        for m in ("GET", "POST", "PUT"):
            try: s, b = rq(m, ruta, {})
            except Exception as e: nunca_cierra.append((m, ruta, type(e).__name__)); continue
            INFORME.append({"ruta": ruta, "metodo": m, "perfil": "sin_sesion", "status": s})
            if s in (200, 201, 202, 204) and p not in PUBLICAS: abiertas.append((m, ruta, s))
            if SECRETO.search(b): fuga.append(("sin_sesion", m, ruta))
        for perfil in ("viewer", "approver"):
            ck, cs = ses[perfil]
            for m in ("GET", "POST", "PUT"):
                if ruta in ("/api/logout",): continue
                try: s, b = rq(m, ruta, {}, ck, cs)
                except Exception as e: nunca_cierra.append((m, ruta, type(e).__name__)); continue
                INFORME.append({"ruta": ruta, "metodo": m, "perfil": perfil, "status": s})
                if perfil == "viewer" and m in ("POST", "PUT") and 200 <= s < 300 and ruta not in ("/api/me/password",): viewer_escribe.append((m, ruta, s))
                if SECRETO.search(b): fuga.append((perfil, m, ruta))
    check("sin sesión: ninguna ruta /api fuera de la lista pública responde 2xx (%d rutas × GET/POST/PUT)" % len(rutas), not abiertas, abiertas[:6])
    check("viewer: ningún POST/PUT devuelve 2xx", not viewer_escribe, viewer_escribe[:6])
    check("ninguna respuesta (sin sesión, viewer, aprobador) contiene hashes/semillas/secretos", not fuga, fuga[:6])
    check("el servidor responde a todo sin caerse ni colgarse", not nunca_cierra, nunca_cierra[:6])
    st5 = [(i["metodo"], i["ruta"], i["perfil"]) for i in INFORME if i["status"] >= 500]
    check("ninguna petición hostil vacía provoca 5xx (errores no controlados)", not st5, st5[:8])
    # Aislamiento de cuentas: el aprobador (solo «catalogo-aht») pide datos de otra cuenta existente en TODAS las rutas
    AJENA = "activcore-eu"; ck, cs = ses["approver"]; ajena_2xx = []
    for p in rutas:
        ruta = p if not p.endswith("/") else p + "x"
        for m, path, body in (("GET", ruta + ("&" if "?" in ruta else "?") + "account=" + AJENA, None), ("POST", ruta, {"account": AJENA, "account_id": AJENA, "id": AJENA})):
            try: s_, b_ = rq(m, path, body, ck, cs)
            except Exception: continue
            if 200 <= s_ < 300 and AJENA.encode() in b_ and b'"error"' not in b_[:20]: ajena_2xx.append((m, ruta, s_, b_[:80]))
    adm = ses["admin"]; sa, ba = rq("GET", "/api/catalog", None, *adm); ap2 = login("sergio", CF.SERGIO_PW); sp, bp = rq("GET", "/api/catalog", None, *ap2)   # sesión nueva: el barrido (POST /api/login hostil) invalida la anterior
    check("PRO-015-F1 (corregido): el aprobador ya no ve expedientes de otras cuentas en el catálogo, el admin sí (sin regresión)", sa == 200 and b"activcore-eu" in ba and sp == 200 and b"activcore-eu" not in bp and b"phivital-pendiente" not in bp, (sa, sp, adm is not None, b"activcore-eu" in ba, b"activcore-eu" in bp, b"phivital-pendiente" in bp, ba[:80]))
    check("aislamiento: el aprobador no obtiene 2xx con datos de una cuenta ajena en ninguna ruta", not ajena_2xx, ajena_2xx[:5])
finally: app.shutdown(); t.join(); app.server_close()
if "--informe" in sys.argv: json.dump(INFORME, open(sys.argv[sys.argv.index("--informe") + 1], "w"), indent=0, sort_keys=True)
_out.write("%d/%d OK\n" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
