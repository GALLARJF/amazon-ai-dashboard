"""AHT-PRO-ONBOARDING-004 · incorporación por invitación, gestión de usuarios, custodia cifrada TOTP, perfil ejecutivo y escritura mínima en staging.
TODO SINTÉTICO: usuarios, contraseñas, claves maestras y TOTP inventados; reloj simulado; sin red, SMTP, SP-API, Render ni datos reales.
Estas pruebas NO sustituyen la validación real en Frankfurt con dispositivos reales (eso queda PENDIENTE / NO PROBADO)."""
import hashlib, base64, contextlib, http.client, io, json, os, shutil, sqlite3, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
_t = [time.time()]
time.time = lambda: _t[0]
time.sleep = lambda x: _t.__setitem__(0, _t[0] + x)   # el paso del tiempo es simulado (códigos TOTP y caducidades sin esperas reales)
import cloud_fixtures as CF
from backend import auth_policy as AUTH, arranque as AR, identidad as ID
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
KEY1, KEY2 = "v1:" + base64.b64encode(bytes(range(32))).decode(), "v2:" + base64.b64encode(bytes(range(32, 64))).decode()
FACT = CF.Factors("admin")
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY1,
                  AMAZON_PRO_CONNECTORS="keepa,sp-api,ads", **FACT.env())
LOG = io.StringIO(); _stdout = sys.stdout; sys.stdout = LOG   # captura de registros: ningún secreto debe aparecer
import server
R = []
def check(n, c, extra=""):
    R.append(bool(c)); _stdout.write(("OK   " if c else "FAIL ") + n + ((" " + str(extra)) if extra and not c else "") + "\n"); _stdout.flush()
H = "demo.example.com"; tmp = tempfile.mkdtemp(); db = os.path.join(tmp, "a.db")
def arrancar(path=None):
    app = server.make_server(0, db_path=path or db, admin_password=CF.ADMIN_PW); server.APP["store"].clock = time.time
    t = threading.Thread(target=app.serve_forever); t.start(); return app, t
def parar(app, t): app.shutdown(); t.join(); app.server_close()
def rq(app, m, p, body=None, ck=None, csrf=None, hdr=None, raw=False):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15)
    h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    h.update(hdr or {})
    try:
        c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); b = r.read()
        hd = {k.lower(): v for k, v in r.getheaders()}
        return r.status, hd, (b if raw else (json.loads(b) if b[:1] in (b"{", b"[") else b))
    finally: c.close()
def libre(): server.APP["login_limit"] = server.LoginLimit(); server.APP["alta_limit"] = server.LoginLimit(); server.APP["alta_limit"].per_account = 20; server.APP["alta_limit"].per_process = 60
def codigo(secret_b32):
    time.sleep(31); return AUTH.totp(base64.b32decode(secret_b32), int(time.time()) // 30)
def login(app, u, pw, otp):
    libre(); s, h, b = rq(app, "POST", "/api/login", {"username": u, "password": pw, "otp": otp})
    return (s, h["set-cookie"].split(";", 1)[0], b["csrf"]) if s == 200 else (s, None, None)
class Admin:
    def __init__(s, app): s.app = app; s.a, s.ck, s.cs = None, None, None
    def entra(s):
        st, s.ck, s.cs = login(s.app, "admin", CF.ADMIN_PW, FACT.code("admin")); return st
    def reauth(s, pw=CF.ADMIN_PW, otp=None):
        libre(); return rq(s.app, "POST", "/api/admin/reauth", {"password": pw, "otp": otp or FACT.code("admin")}, s.ck, s.cs)
    def post(s, p, body): return rq(s.app, "POST", p, body, s.ck, s.cs)
    def get(s, p): return rq(s.app, "GET", p, ck=s.ck)
def alta(app, adm, user, role, pw, ttl=72):
    """Flujo completo del titular; devuelve (secreto_b32, resultados)."""
    s, h, b = adm.post("/api/admin/invitar", {"username": user, "role": role, "ttl_hours": ttl}); tok = b["enlace"].split("#", 1)[1]
    libre(); s1, _, c = rq(app, "POST", "/api/alta/canjear", {"token": tok})
    s2, _, p = rq(app, "POST", "/api/alta/contrasena", {"enroll": c["enroll"], "password": pw})
    return tok, c, p

# ---- A. arranque fail-closed -----------------------------------------------------------------------
base = {"AMAZON_PRO_PUBLIC_HOST": "demo.example.com", "AMAZON_PRO_STAGING": "1", "AMAZON_PRO_ADMIN_PASSWORD": CF.ADMIN_PW, **FACT.env()}
check("A1 ONBOARDING sin clave maestra: arranque rechazado (SEED_KEY_AUSENTE)", "SEED_KEY_AUSENTE" in AR.evaluar({**base, "AMAZON_PRO_ONBOARDING": "1"}))
for bad in ("v1:corta", "v1:" + base64.b64encode(b"x" * 31).decode(), "sinversion", KEY1 + "," + KEY1):
    check("A2 clave maestra inválida rechazada: " + bad[:14], "SEED_KEY_INVALIDA" in AR.evaluar({**base, "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_SEED_KEY": bad}))
check("A3 clave válida (o con versión anterior para rotación): sin problemas", AR.evaluar({**base, "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_SEED_KEY": KEY2 + "," + KEY1}) == [])
check("A4 ONBOARDING en staging exige factor del administrador (MFA_AUSENTE sin AMAZON_PRO_MFA_CONFIG)", "MFA_AUSENTE" in AR.evaluar({k: v for k, v in {**base, "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_SEED_KEY": KEY1}.items() if k != "AMAZON_PRO_MFA_CONFIG"}))
check("A5 sin ONBOARDING el comportamiento anterior no cambia (staging sin MFA válido)", AR.evaluar({k: v for k, v in base.items() if k != "AMAZON_PRO_MFA_CONFIG"}) == [])
os.environ.pop("AMAZON_PRO_SEED_KEY")
try: server.make_server(0, db_path=os.path.join(tmp, "x.db"), admin_password=CF.ADMIN_PW); sin_clave = False
except ValueError: sin_clave = True
os.environ["AMAZON_PRO_SEED_KEY"] = KEY1
check("A6 make_server sin clave maestra no crea el servidor (fail-closed)", sin_clave)
check("A7 cifrado: la clave de 32 bytes y el formato vN:base64 son obligatorios; generar_clave produce una válida", ID.KeyRing(ID.generar_clave()).current == "v1")

app, th = arrancar(); st = server.APP["store"]; ident = server.APP["ident"]; adm = Admin(app)
try:
    # ---- B. administración e invitaciones -----------------------------------------------------------
    check("B1 sin sesión GET /api/admin/usuarios → 401", rq(app, "GET", "/api/admin/usuarios")[0] == 401)
    check("B2 admin entra (contraseña + TOTP)", adm.entra() == 200)
    check("B3 invitar SIN reautenticación reciente → 403 (reauth)", adm.post("/api/admin/invitar", {"username": "ana_t", "role": "viewer"})[0] == 403)
    check("B4 reautenticación con contraseña incorrecta → 401", adm.reauth(pw="Mala-Sintetica-1x!")[0] == 401)
    check("B5 reautenticación válida", adm.reauth()[0] == 200)
    check("B6 invitar sin CSRF → 403", rq(app, "POST", "/api/admin/invitar", {"username": "zeta_t", "role": "viewer"}, adm.ck)[0] == 403)
    check("B7 no se puede invitar como admin", adm.post("/api/admin/invitar", {"username": "zeta_t", "role": "admin"})[0] == 400)
    check("B8 rol desconocido rechazado", adm.post("/api/admin/invitar", {"username": "zeta_t", "role": "root"})[0] == 400)
    check("B9 nombre de usuario inválido rechazado", adm.post("/api/admin/invitar", {"username": "a b;--", "role": "viewer"})[0] == 400)
    check("B10 usuario existente (admin) no invitable", adm.post("/api/admin/invitar", {"username": "admin", "role": "viewer"})[0] == 400)
    check("B11 caducidad fuera de rango rechazada", adm.post("/api/admin/invitar", {"username": "zeta_t", "role": "viewer", "ttl_hours": 99999})[0] == 400)
    s, h, b = adm.post("/api/admin/invitar", {"username": "ana_t", "role": "viewer", "ttl_hours": 72}); tok_ana = b["enlace"].split("#", 1)[1]
    check("B12 invitación creada: enlace HTTPS con el token SOLO en el fragmento", s == 200 and b["enlace"].startswith("https://demo.example.com/alta#") and "?" not in b["enlace"])
    dbbytes = lambda: b"".join(open(os.path.join(tmp, f), "rb").read() for f in os.listdir(tmp) if f.startswith("a.db"))
    check("B13 en la BD solo existe el HASH del token (el token no aparece)", tok_ana.encode() not in dbbytes() and ID.sha(tok_ana).encode() in dbbytes())
    check("B14 invitación duplicada para el mismo usuario rechazada", adm.post("/api/admin/invitar", {"username": "ana_t", "role": "viewer"})[0] == 400)
    ls = adm.get("/api/admin/invitaciones")[2]["invitations"]
    check("B15 listado de invitaciones: estado pendiente y SIN token ni hash", ls[0]["state"] == "pendiente" and not any(k in ls[0] for k in ("token", "token_hash", "enroll_hash")))
    # revocación
    s, h, b = adm.post("/api/admin/invitar", {"username": "rev_t", "role": "viewer"}); tok_rev = b["enlace"].split("#", 1)[1]
    inv_id = [i for i in adm.get("/api/admin/invitaciones")[2]["invitations"] if i["username"] == "rev_t"][0]["id"]
    check("B16 revocar invitación", adm.post("/api/admin/invitacion/revocar", {"id": inv_id})[0] == 200)
    libre(); check("B17 invitación REVOCADA no se puede canjear", rq(app, "POST", "/api/alta/canjear", {"token": tok_rev})[0] == 400)
    # caducada
    s, h, b = adm.post("/api/admin/invitar", {"username": "exp_t", "role": "viewer", "ttl_hours": 1}); tok_exp = b["enlace"].split("#", 1)[1]
    time.sleep(3700)
    libre(); check("B18 invitación CADUCADA no se puede canjear", rq(app, "POST", "/api/alta/canjear", {"token": tok_exp})[0] == 400)
    adm.entra(); adm.reauth()

    # ---- C. alta del titular -------------------------------------------------------------------------
    s, h, pagina = rq(app, "GET", "/alta", raw=True)
    check("C1 /alta sirve la página pública con CSP estricta, no-store y sin referrer", s == 200 and b"Alta de usuario" in pagina and h["referrer-policy"] == "no-referrer" and "no-store" in h["cache-control"] and "script-src 'self'" in h["content-security-policy"])
    js = open(os.path.join(ROOT, "js", "alta.js")).read()
    check("C2 alta.js borra el token de la URL (replaceState) ANTES de enviarlo y lo manda en el cuerpo POST", js.index("replaceState") < js.index("/api/alta/canjear") and js.count("localStorage") == 3 and "aht_alta_res" in js and "sessionStorage" not in js and "document.cookie" not in js)
    html = open(os.path.join(ROOT, "alta.html")).read()
    check("C3 la página no carga recursos externos (sin http(s):// salvo rutas propias)", "http://" not in html and not [u for u in __import__("re").findall(r"(?:src|href|action)=\"(https://[^\"]+)", html) if not u.startswith(("https://play.google.com/", "https://apps.apple.com/", "https://www.microsoft.com/security/"))] and not __import__("re").search(r"<(?:script|link|img|iframe|form)[^>]+(?:src|href|action)=\"https?://", html) and "<script src=\"/js/alta.js\">" in html)   # 010: solo enlaces <a> de navegación a tiendas oficiales; ningún recurso externo cargado
    libre(); s, h, b = rq(app, "POST", "/api/alta/canjear", {"token": "x" * 43}); check("C4 token inexistente: 400 uniforme sin detalle", s == 400 and b == {"error": "invitación no válida"})
    libre(); s, h, c = rq(app, "POST", "/api/alta/canjear", {"token": tok_ana})
    check("C5 canje válido: devuelve sesión de alta, usuario y rol (sin token de invitación)", s == 200 and c["username"] == "ana_t" and c["role"] == "viewer" and tok_ana not in json.dumps(c) and "no-store" in h["cache-control"])
    # ONBOARDING-013: el MISMO enlace de un alta en curso (no activada) REANUDA con una sesión nueva; la anterior deja de valer. Un enlace ya ACTIVADO no se reutiliza (ver acceso 013).
    libre(); s6x, _, c6x = rq(app, "POST", "/api/alta/canjear", {"token": tok_ana})
    check("C6a 014 el poseedor del ENLACE ya canjeado, sin la credencial del dispositivo, NO obtiene sesión de alta", s6x == 400 and "enroll" not in c6x and "resume" not in c6x and "reemita" in c6x.get("error", ""))
    libre(); s6y, _, c6y = rq(app, "POST", "/api/alta/canjear", {"token": tok_ana, "resume": "z" * 43})
    check("C6b credencial de reanudación errónea → 400 sin sesión", s6y == 400 and "enroll" not in c6y)
    libre(); s6, h6, c6 = rq(app, "POST", "/api/alta/canjear", {"token": tok_ana, "resume": c["resume"]})
    check("C6 REANUDACIÓN con la credencial privada del dispositivo: rota la sesión de alta (la anterior queda inválida)", s6 == 200 and c6["enroll"] != c["enroll"] and c6.get("resumed") is True and c6.get("resume") == c["resume"])
    check("C6c el servidor guarda solo el HASH de la credencial", st.db.execute("SELECT resume_hash FROM invitations WHERE username='ana_t'").fetchone()[0] not in (None, c["resume"]))
    c = c6
    check("C7 la cuenta NO existe ni está activa antes de confirmar el segundo factor", st.db.execute("SELECT 1 FROM users WHERE username='ana_t'").fetchone() is None)
    PW = "Titular-Sintetica-7mK!"
    for malo, why in (("corta1A!", "corta"), ("sinnumeros-ABCDEF!", "sin dígitos"), ("Ana_t-Sintetica-77!", "contiene el usuario")):
        libre(); check("C8 contraseña rechazada (%s)" % why, rq(app, "POST", "/api/alta/contrasena", {"enroll": c["enroll"], "password": malo})[0] == 400)
    libre(); check("C9 contraseña sin sesión de alta válida → 400", rq(app, "POST", "/api/alta/contrasena", {"enroll": "y" * 43, "password": PW})[0] == 400)
    libre(); s, h, p = rq(app, "POST", "/api/alta/contrasena", {"enroll": c["enroll"], "password": PW}); sec = p["clave_manual"]
    check("C10 contraseña aceptada: QR local en SVG + clave manual (solo para el titular)", s == 200 and p["qr_svg"].lstrip().startswith("<svg") and len(sec) == 32)
    check("C11 el QR no referencia servicios externos (solo el espacio de nombres SVG)", "http" not in p["qr_svg"].replace("http://www.w3.org/2000/svg", "") and "<image" not in p["qr_svg"])
    time.sleep(1); libre(); check("C12 código incorrecto → 400 y la cuenta sigue sin existir", rq(app, "POST", "/api/alta/confirmar", {"enroll": c["enroll"], "code": "000000"})[0] == 400 and st.db.execute("SELECT 1 FROM users WHERE username='ana_t'").fetchone() is None)
    check("C13 el fallo de confirmación queda contado (persistente)", st.db.execute("SELECT failures FROM invitations WHERE username='ana_t'").fetchone()[0] == 1)
    cod = codigo(sec); libre(); s, h, b = rq(app, "POST", "/api/alta/confirmar", {"enroll": c["enroll"], "code": cod})
    check("C14 confirmación con TOTP válido: cuenta ACTIVADA como viewer", s == 200 and st.db.execute("SELECT role,active FROM users WHERE username='ana_t'").fetchone()[:] == ("viewer", 1))
    libre(); check("C15 la sesión de alta no se puede reutilizar tras activar", rq(app, "POST", "/api/alta/confirmar", {"enroll": c["enroll"], "code": codigo(sec)})[0] == 400)
    libre(); check("C16 el código usado en la confirmación NO sirve para iniciar sesión (anti-replay)", rq(app, "POST", "/api/login", {"username": "ana_t", "password": PW, "otp": cod})[0] == 401)
    sl, ck_a, cs_a = login(app, "ana_t", PW, codigo(sec)); check("C17 el titular inicia sesión con SU contraseña + SU TOTP", sl == 200)
    inv = st.db.execute("SELECT state,pw_hash,seed_ct,enroll_hash FROM invitations WHERE username='ana_t'").fetchone()
    check("C18 invitación consumida y datos temporales borrados", inv["state"] == "consumida" and inv["pw_hash"] is None and inv["seed_ct"] is None and inv["enroll_hash"] is None)
    b_ = dbbytes()
    check("C19 en BD no hay contraseña, semilla TOTP en claro ni enlaces", PW.encode() not in b_ and sec.encode() not in b_ and base64.b32decode(sec) not in b_ and tok_ana.encode() not in b_)
    fs = st.db.execute("SELECT key_version,nonce,ciphertext FROM factor_store WHERE username='ana_t'").fetchone()
    check("C20 factor guardado cifrado AES-256-GCM: versión de clave, nonce de 12 bytes y texto cifrado con etiqueta", fs["key_version"] == "v1" and len(fs["nonce"]) == 12 and len(fs["ciphertext"]) == 32 + 16)
    # concurrencia
    s, h, b = adm.post("/api/admin/invitar", {"username": "con_t", "role": "viewer"}); tok_con = b["enlace"].split("#", 1)[1]
    libre(); server.APP["alta_limit"].per_account = 200; server.APP["alta_limit"].per_process = 400; server.APP["alta_limit"].concurrency = 20
    res = []; ths = [threading.Thread(target=lambda: res.append(rq(app, "POST", "/api/alta/canjear", {"token": tok_con})[2].get("enroll"))) for _ in range(12)]
    [x.start() for x in ths]; [x.join() for x in ths]
    # 013: el canje concurrente del MISMO enlace resuelve en UNA sola sesión de alta válida (las demás quedan sustituidas)
    validas = [e for e in set(res) if e and st.db.execute("SELECT 1 FROM invitations WHERE enroll_hash=? AND state='en_curso'", (hashlib.sha256(e.encode()).hexdigest(),)).fetchone()]
    check("C21 CANJE CONCURRENTE: de 12 canjes simultáneos queda exactamente UNA sesión de alta válida", len(validas) == 1, len(validas))
    # bloqueo por fallos
    s, h, b = adm.post("/api/admin/invitar", {"username": "blo_t", "role": "viewer"}); tk = b["enlace"].split("#", 1)[1]
    libre(); c2 = rq(app, "POST", "/api/alta/canjear", {"token": tk})[2]; libre(); rq(app, "POST", "/api/alta/contrasena", {"enroll": c2["enroll"], "password": "Bloq-Sintetica-3zQ!"})
    for _ in range(ID.MAX_CONFIRM_FAILURES): libre(); r_ = rq(app, "POST", "/api/alta/confirmar", {"enroll": c2["enroll"], "code": "111111"})
    check("C22 tras %d códigos erróneos la invitación queda BLOQUEADA" % ID.MAX_CONFIRM_FAILURES, st.db.execute("SELECT state FROM invitations WHERE username='blo_t'").fetchone()[0] == "bloqueada")
    # sesión de alta caducada
    s, h, b = adm.post("/api/admin/invitar", {"username": "tar_t", "role": "viewer"}); tk = b["enlace"].split("#", 1)[1]
    libre(); c3 = rq(app, "POST", "/api/alta/canjear", {"token": tk})[2]; time.sleep(ID.ENROLL_TTL + 5)
    libre(); check("C23 sesión de alta CADUCADA (15 min) no permite continuar", rq(app, "POST", "/api/alta/contrasena", {"enroll": c3["enroll"], "password": "Tarde-Sintetica-3zQ!"})[0] == 400)
    # limitación de intentos
    libre(); codes = [rq(app, "POST", "/api/alta/canjear", {"token": "z%d" % i + "q" * 40})[0] for i in range(30)]
    check("C24 LIMITACIÓN de intentos en el canje: se obtiene 429 tras ráfagas", 429 in codes, codes)
    adm.entra(); adm.reauth()

    # ---- D. perfil ejecutivo (viewer) --------------------------------------------------------------
    libre(); sl, ck_a, cs_a = login(app, "ana_t", PW, codigo(sec))
    me = rq(app, "GET", "/api/me", ck=ck_a)[2]; check("D1 /api/me: role=viewer real", me["role"] == "viewer" and me["user"] == "ana_t")
    lect = {p: rq(app, "GET", p, ck=ck_a)[0] for p in ("/api/accounts", "/api/status", "/api/eu/overview", "/api/eu/benchmark", "/api/eu/economics", "/api/eu/k3", "/api/eu/k3/consultas", "/api/catalog", "/api/discovery/last", "/api/ai/status", "/api/amazon/ops", "/api/v06/ops", "/api/k4/estado")}
    check("D2 lectura ejecutiva autorizada (lista cerrada) → 200", all(v == 200 for v in lect.values()), lect)
    den = {p: rq(app, "GET", p, ck=ck_a)[0] for p in ("/api/audit", "/api/ai/usage", "/api/ai/calls", "/api/coworkers/status", "/api/v07/respaldo", "/api/keepa/status", "/api/amazon/read", "/api/eu/director", "/api/records", "/api/v07/respaldo", "/api/admin/usuarios", "/api/admin/invitaciones", "/api/admin/auditoria", "/api/security/alerts", "/api/eu/export")}
    check("D3 todo lo que no está en la lista cerrada → 403/404 para el viewer", all(v in (403, 404) for v in den.values()), den)
    check("D4 el viewer NO es administrador efectivo: no ve usuarios ni invitaciones ni auditoría", all(den[p] == 403 for p in ("/api/admin/usuarios", "/api/admin/invitaciones", "/api/admin/auditoria", "/api/audit")))
    wr = {p: rq(app, "POST", p, {}, ck_a, cs_a)[0] for p in ("/api/admin/invitar", "/api/admin/reauth", "/api/admin/usuario/suspender", "/api/records", "/api/v07/backup", "/api/ai/ask", "/api/connectors/test")}
    check("D5 el viewer no puede escribir ni administrar (403)", all(v == 403 for v in wr.values()), wr)
    check("D6 el admin real SÍ accede a la administración", adm.get("/api/admin/usuarios")[0] == 200)
    # ---- E. cambio de contraseña --------------------------------------------------------------------
    NEW = "Rotada-Sintetica-5vL!"
    libre(); check("E1 cambio con contraseña actual incorrecta → 400", rq(app, "POST", "/api/me/password", {"current": PW + "x", "otp": codigo(sec), "new": NEW}, ck_a, cs_a)[0] == 400)
    libre(); check("E2 cambio sin CSRF → 403", rq(app, "POST", "/api/me/password", {"current": PW, "otp": codigo(sec), "new": NEW}, ck_a)[0] == 403)
    libre(); check("E3 cambio sin sesión → 401", rq(app, "POST", "/api/me/password", {"current": PW, "otp": "123456", "new": NEW})[0] == 401)
    libre(); check("E4 contraseña nueva floja → 400", rq(app, "POST", "/api/me/password", {"current": PW, "otp": codigo(sec), "new": "corta"}, ck_a, cs_a)[0] == 400)
    libre(); s, h, b = rq(app, "POST", "/api/me/password", {"current": PW, "otp": codigo(sec), "new": NEW}, ck_a, cs_a)
    check("E5 cambio válido (contraseña actual + TOTP)", s == 200)
    check("E6 tras el cambio se REVOCAN las sesiones del titular", rq(app, "GET", "/api/me", ck=ck_a)[2] == {"user": None})
    libre(); check("E7 la contraseña anterior ya no sirve", rq(app, "POST", "/api/login", {"username": "ana_t", "password": PW, "otp": codigo(sec)})[0] == 401)
    sl, ck_a, cs_a = login(app, "ana_t", NEW, codigo(sec)); check("E8 la nueva contraseña sirve", sl == 200)
    libre(); check("E9 segundo cambio inmediato bloqueado por la antigüedad mínima (política existente intacta)", rq(app, "POST", "/api/me/password", {"current": NEW, "otp": codigo(sec), "new": "Otra-Sintetica-8tH!x"}, ck_a, cs_a)[0] == 400)
    PW = NEW
    # ---- F. gestión de usuarios ---------------------------------------------------------------------
    U = {u["username"]: u for u in adm.get("/api/admin/usuarios")[2]["users"]}
    check("F1 listado de usuarios: rol, estado, MFA y origen, SIN hashes ni semillas", U["ana_t"]["mfa"] and U["ana_t"]["origin"] == "invitacion" and not any(k in U["ana_t"] for k in ("pw_hash", "pw_salt", "secret", "seed")))
    adm.reauth()
    check("F2 suspender usuario", adm.post("/api/admin/usuario/suspender", {"username": "ana_t"})[0] == 200)
    check("F3 suspensión cierra las sesiones vivas", rq(app, "GET", "/api/me", ck=ck_a)[2] == {"user": None})
    libre(); check("F4 usuario suspendido no puede entrar", rq(app, "POST", "/api/login", {"username": "ana_t", "password": PW, "otp": codigo(sec)})[0] == 401)
    check("F5 reactivar usuario", adm.post("/api/admin/usuario/reactivar", {"username": "ana_t"})[0] == 200)
    sl, ck_a, cs_a = login(app, "ana_t", PW, codigo(sec)); check("F6 usuario reactivado entra de nuevo", sl == 200)
    check("F7 el administrador no puede suspenderse a sí mismo", adm.post("/api/admin/usuario/suspender", {"username": "admin"})[0] == 400)
    r_ = adm.post("/api/admin/usuario/sesiones", {"username": "ana_t"}); check("F8 revocar sesiones de un usuario", r_[0] == 200 and rq(app, "GET", "/api/me", ck=ck_a)[2] == {"user": None})
    check("F9 usuario inexistente → 400", adm.post("/api/admin/usuario/suspender", {"username": "nadie_t"})[0] == 400)
    # recuperación
    s, h, b = adm.post("/api/admin/usuario/recuperar", {"username": "ana_t"}); tk = b["enlace"].split("#", 1)[1]
    check("F10 recuperación segura: el admin genera un enlace de un solo uso (no una contraseña)", s == 200 and "password" not in json.dumps(b).lower())
    libre(); c4 = rq(app, "POST", "/api/alta/canjear", {"token": tk})[2]; PW2 = "Recup-Sintetica-6dN!"
    libre(); p4 = rq(app, "POST", "/api/alta/contrasena", {"enroll": c4["enroll"], "password": PW})[0]
    check("F11 recuperación: no se puede reutilizar la contraseña anterior", p4 == 400)
    libre(); p4 = rq(app, "POST", "/api/alta/contrasena", {"enroll": c4["enroll"], "password": PW2})[2]; sec2 = p4["clave_manual"]
    libre(); check("F12 recuperación confirmada con el factor NUEVO", rq(app, "POST", "/api/alta/confirmar", {"enroll": c4["enroll"], "code": codigo(sec2)})[0] == 200)
    libre(); check("F13 tras recuperar, el factor y la contraseña ANTIGUOS no sirven", rq(app, "POST", "/api/login", {"username": "ana_t", "password": PW, "otp": codigo(sec)})[0] == 401 and rq(app, "POST", "/api/login", {"username": "ana_t", "password": PW2, "otp": codigo(sec)})[0] == 401)
    sl, ck_a, cs_a = login(app, "ana_t", PW2, codigo(sec2)); check("F14 con contraseña y TOTP nuevos entra", sl == 200)
    check("F15 la recuperación del administrador NO se hace por invitación", adm.post("/api/admin/usuario/recuperar", {"username": "admin"})[0] == 400)
    adm.entra(); adm.reauth()
    au = adm.get("/api/admin/auditoria")[2]["audit"]; txt = json.dumps(au)
    check("F16 auditoría de identidad: invitaciones, alta, suspensión, recuperación, cambio de contraseña", {"invitation.create", "invitation.redeem", "user.activate", "user.suspend", "user.reactivate", "user.recovered", "password.change", "invitation.revoke"} <= {a["action"] for a in au})
    check("F17 la auditoría no contiene contraseñas, tokens, semillas ni códigos", not any(x in txt for x in (PW, PW2, NEW, tok_ana, sec, sec2)))
    # ---- G. cifrado: manipulación, clave perdida, rotación --------------------------------------------
    libre(); ok_ = login(app, "ana_t", PW2, codigo(sec2))[0]; check("G0 antes de manipular, el factor funciona", ok_ == 200)
    with st.lock, st.db:
        orig = st.db.execute("SELECT ciphertext FROM factor_store WHERE username='ana_t'").fetchone()[0]
        mal = bytearray(orig); mal[0] ^= 1
        st.db.execute("UPDATE factor_store SET ciphertext=? WHERE username='ana_t'", (bytes(mal),))
    libre(); check("G1 TEXTO CIFRADO MANIPULADO: el inicio de sesión se deniega (fail-closed, etiqueta GCM)", rq(app, "POST", "/api/login", {"username": "ana_t", "password": PW2, "otp": codigo(sec2)})[0] == 401)
    with st.lock, st.db: st.db.execute("UPDATE factor_store SET ciphertext=? WHERE username='ana_t'", (orig,))
    sl, _, _ = login(app, "ana_t", PW2, codigo(sec2)); check("G2 restaurado el dato original, vuelve a funcionar", sl == 200)
    with st.lock, st.db:   # trasplante del cifrado de otro usuario (AAD ligada al usuario)
        a_ = st.db.execute("SELECT * FROM factor_store WHERE username='ana_t'").fetchone()
        st.db.execute("INSERT INTO factor_store VALUES('otro_t',?,?,?,?)", (a_["key_version"], a_["nonce"], a_["ciphertext"], 0))
    check("G3 AAD: el factor de un usuario copiado a otro NO se descifra", ident.factor_ok("ana_t") and not ident.factor_ok("otro_t"))
    with st.lock, st.db: st.db.execute("DELETE FROM factor_store WHERE username='otro_t'")
    check("G4 la manipulación queda auditada como fallo de acceso (login.fail, motivo factor) sin secretos", st.db.execute("SELECT COUNT(*) FROM audit WHERE actor='ana_t' AND action='login.fail' AND detail LIKE '%factor%'").fetchone()[0] >= 1)
    # ---- H. respaldo, restauración y clave perdida ---------------------------------------------------
    bk = os.path.join(tmp, "copia.db"); src = sqlite3.connect(db); dst = sqlite3.connect(bk); src.backup(dst); dst.close(); src.close()
    cb = open(bk, "rb").read()
    check("H1 la copia de seguridad NO contiene la clave maestra, semillas en claro ni contraseñas", base64.b64decode(KEY1[3:]) not in cb and KEY1.encode() not in cb and sec2.encode() not in cb and PW2.encode() not in cb)
    adm.post("/api/logout", {}); parar(app, th)
    # clave perdida (otra clave distinta): el servidor arranca pero los factores cifrados no se pueden usar
    os.environ["AMAZON_PRO_SEED_KEY"] = KEY2
    shutil.copy(bk, os.path.join(tmp, "perdida.db")); app, th = arrancar(os.path.join(tmp, "perdida.db")); adm = Admin(app)
    check("H2 CLAVE MAESTRA PERDIDA/DISTINTA: el titular no puede entrar (fail-closed)", login(app, "ana_t", PW2, codigo(sec2))[0] == 401)
    check("H3 con clave perdida, el administrador de entorno SÍ puede entrar (recuperación del operador)", adm.entra() == 200)
    parar(app, th)
    # restauración con la clave correcta
    os.environ["AMAZON_PRO_SEED_KEY"] = KEY1
    shutil.copy(bk, os.path.join(tmp, "rest.db")); app, th = arrancar(os.path.join(tmp, "rest.db")); adm = Admin(app); st = server.APP["store"]; ident = server.APP["ident"]
    time.sleep(31); check("H4 RESTAURACIÓN con la clave correcta: el titular entra", login(app, "ana_t", PW2, codigo(sec2))[0] == 200)
    parar(app, th)
    # rotación de clave: v2 vigente + v1 anterior
    os.environ["AMAZON_PRO_SEED_KEY"] = KEY2 + "," + KEY1
    shutil.copy(bk, os.path.join(tmp, "rot.db")); app, th = arrancar(os.path.join(tmp, "rot.db")); adm = Admin(app); st = server.APP["store"]; ident = server.APP["ident"]
    time.sleep(31); check("H5 ROTACIÓN: con v2 vigente y v1 anterior sigue funcionando", login(app, "ana_t", PW2, codigo(sec2))[0] == 200)
    n = ident.rotate_key(); vers = {r[0] for r in st.db.execute("SELECT key_version FROM factor_store")}
    check("H6 rotación: todos los factores re-cifrados con la versión vigente (v2)", n >= 1 and vers == {"v2"}, vers)
    parar(app, th)
    os.environ["AMAZON_PRO_SEED_KEY"] = KEY2
    app, th = arrancar(os.path.join(tmp, "rot.db")); adm = Admin(app); st = server.APP["store"]; ident = server.APP["ident"]
    time.sleep(31); check("H7 retirada de la clave v1 tras rotar: sigue funcionando solo con v2", login(app, "ana_t", PW2, codigo(sec2))[0] == 200)
    parar(app, th); os.environ["AMAZON_PRO_SEED_KEY"] = KEY1
    app, th = arrancar(); adm = Admin(app); st = server.APP["store"]; ident = server.APP["ident"]
    # ---- I. staging: escritura mínima -----------------------------------------------------------------
    adm.entra(); adm.reauth()
    ajeno = {p: adm.post(p, {})[0] for p in ("/api/records", "/api/ai/ask", "/api/v07/backup", "/api/connectors/test", "/api/eu/settings", "/api/amazon/sync", "/api/coworkers/run")}
    check("I1 STAGING: ni el admin escribe fuera de identidad (comercial, conectores, SP-API, coworkers) → 403/404", all(v in (403, 404) for v in ajeno.values()), ajeno)
    check("I2 STAGING: las operaciones de identidad sí funcionan (invitar)", adm.post("/api/admin/invitar", {"username": "ok_t", "role": "approver"})[0] == 200)
    check("I3 el perfil APPROVER se puede invitar (validado en servidor)", st.db.execute("SELECT role FROM invitations WHERE username='ok_t'").fetchone()[0] == "approver")
    check("I4 auditoría: los intentos de escritura ajena quedan registrados", st.db.execute("SELECT COUNT(*) FROM audit WHERE action LIKE '%write_blocked'").fetchone()[0] >= 1)
    # ---- J. cabeceras y registros ----------------------------------------------------------------------
    s, h, _ = rq(app, "GET", "/api/admin/usuarios", ck=adm.ck)
    check("J1 respuestas de identidad: no-store, nosniff, sin referrer, HSTS", "no-store" in h["cache-control"] and h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer" and "strict-transport-security" in h)
    sys.stdout = _stdout; logs = LOG.getvalue()
    secretos = [PW, PW2, NEW, CF.ADMIN_PW, tok_ana, tok_exp, tok_rev, tk, sec, sec2, KEY1, KEY2, KEY1[3:], KEY2[3:]]
    check("J2 NINGÚN secreto (contraseñas, tokens, semillas, claves maestras) aparece en los registros del servidor", not any(x in logs for x in secretos if x))
    check("J3 los registros no contienen el fragmento /alta#", "/alta#" not in logs)
    front = open(os.path.join(ROOT, "js", "usuarios.js")).read() if os.path.exists(os.path.join(ROOT, "js", "usuarios.js")) else ""
    check("J4 la interfaz de administración no guarda enlaces ni secretos en almacenamiento del navegador ni los envía a terceros", "localStorage" not in front and "sessionStorage" not in front and "http://" not in front and "https://" not in front)
finally:
    sys.stdout = _stdout
    try: parar(app, th)
    except Exception: pass
print("\n%d/%d comprobaciones OK" % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
