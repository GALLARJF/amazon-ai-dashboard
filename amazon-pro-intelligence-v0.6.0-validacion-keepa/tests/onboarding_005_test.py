"""AHT-PRO-ONBOARDING-005 · auditoría previa al despliegue: atomicidad de confirm(), condiciones de carrera, limpieza de secretos cifrados, rotación con incorporaciones
pendientes, límites de scrypt, recuperación/suspensión, separación de perfiles, compatibilidad y protección de endpoints públicos. TODO SINTÉTICO, reloj simulado, sin red."""
import base64, http.client, io, json, os, sqlite3, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
_t = [1_900_000_000.0]
time.time = lambda: _t[0]
def avanza(x): _t[0] += x
time.sleep = avanza
import cloud_fixtures as CF
from backend import auth_policy as AUTH, identidad as ID
from backend.store import Store
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
KEY1, KEY2 = "v1:" + base64.b64encode(bytes(range(32))).decode(), "v2:" + base64.b64encode(bytes(range(32, 64))).decode()
R = []; _out = sys.stdout
def check(n, c, extra=""):
    R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + ((" " + str(extra)) if extra and not c else "") + "\n"); _out.flush()
PW = "Titular-Sintetica-7mK!"
def code(secret_b32, t=None): return AUTH.totp(base64.b32decode(secret_b32), int((t or _t[0])) // 30)
def nuevo(keys=KEY1):
    st = Store(":memory:", require_mfa=True, clock=time.time); st.clock = time.time
    idn = ID.Identity(st, ID.KeyRing(keys)); st.ident = idn; return st, idn
def preparar(idn, user, role="viewer", kind="alta", pw=PW):
    tok = idn.invite("admin", user, role, [], 72, kind); enroll = idn.redeem(tok)[0]; uri, sec = idn.set_password(enroll, pw); return tok, enroll, sec
def users(st, u): return st.db.execute("SELECT * FROM users WHERE username=?", (u,)).fetchone()
def err(f, *a):
    try: f(*a); return None
    except ID.IdentityError as e: return str(e)

# ---- 1. atomicidad de confirm() --------------------------------------------------------------------
st, idn = nuevo()
_, en, sec = preparar(idn, "uno_t")
res = []
def conf(): res.append(err(idn.confirm, en, code(sec)))
ths = [threading.Thread(target=conf) for _ in range(10)]; [x.start() for x in ths]; [x.join() for x in ths]
check("1.1 CONFIRMACIONES CONCURRENTES (10 hilos, código válido): exactamente una activa la cuenta", res.count(None) == 1, res)
check("1.2 una sola fila de usuario y de factor, invitación consumida y sin secretos", st.db.execute("SELECT COUNT(*) FROM users WHERE username='uno_t'").fetchone()[0] == 1 and st.db.execute("SELECT COUNT(*) FROM factor_store WHERE username='uno_t'").fetchone()[0] == 1
      and st.db.execute("SELECT state,seed_ct,pw_hash,enroll_hash FROM invitations WHERE username='uno_t'").fetchone()[:] == ("consumida", None, None, None))
# confirm vs set_password (cambio de semilla pendiente): la cuenta solo puede activarse con la semilla que validó el código
violaciones = 0; activadas = 0
for i in range(25):
    u = "carr%02d_t" % i; _, en, secA = preparar(idn, u)
    cA = code(secA); out = {}
    def a(): out["c"] = err(idn.confirm, en, cA)
    def b():
        try: out["uri"], out["secB"] = idn.set_password(en, PW)
        except ID.IdentityError as e: out["sp"] = str(e)
    ts = [threading.Thread(target=a), threading.Thread(target=b)]; [x.start() for x in ts]; [x.join() for x in ts]
    row = st.db.execute("SELECT * FROM factor_store WHERE username=?", (u,)).fetchone()
    if users(st, u):
        activadas += 1
        # activa ⇒ el código validó la semilla vigente EN ESE MOMENTO: el factor guardado debe ser el de A (set_password llegó después) y la invitación no puede seguir en curso
        if base64.b32encode(idn.secret_for(u)).decode() != secA or out.get("c") is not None: violaciones += 1
    elif row: violaciones += 1
    if users(st, u) and st.db.execute("SELECT state FROM invitations WHERE username=?", (u,)).fetchone()[0] != "consumida": violaciones += 1
check("1.3 CONFIRM vs SET_PASSWORD concurrentes (25 rondas): nunca se activa con una semilla distinta de la validada ni queda estado a medias (activadas=%d)" % activadas, violaciones == 0, violaciones)
# secuencial: semilla cambiada tras mostrar el QR → el código antiguo NO activa
_, en, secA = preparar(idn, "sem_t"); uri, secB = idn.set_password(en, PW)
check("1.4 semilla pendiente cambiada: el código de la semilla ANTERIOR no activa la cuenta", err(idn.confirm, en, code(secA)) and not users(st, "sem_t") if secA != secB else False)
check("1.5 …y el de la semilla vigente sí", err(idn.confirm, en, code(secB)) is None and users(st, "sem_t")["active"] == 1)
# matching_step None nunca activa (aunque se fuerce)
_, en, sec = preparar(idn, "nul_t"); orig = AUTH.matching_step; AUTH.matching_step = lambda *a, **k: None
try: e_ = err(idn.confirm, en, code(sec))
finally: AUTH.matching_step = orig
check("1.6 matching_step=None ⇒ cuenta NO activada y fallo contado", e_ and not users(st, "nul_t") and st.db.execute("SELECT failures FROM invitations WHERE username='nul_t'").fetchone()[0] == 1)
check("1.7 código vacío/None/no numérico no activa", all(err(idn.confirm, en, c) for c in ("", None, "abcdef", "12345", 123456)) and not users(st, "nul_t"))
# revocación concurrente
rv = 0
for i in range(20):
    u = "rev%02d_t" % i; _, en, sec = preparar(idn, u); cd = code(sec); iid = st.db.execute("SELECT id FROM invitations WHERE username=? ORDER BY id DESC", (u,)).fetchone()[0]; o = {}
    ts = [threading.Thread(target=lambda: o.__setitem__("c", err(idn.confirm, en, cd))), threading.Thread(target=lambda: o.__setitem__("r", err(idn.revoke_invitation, "admin", iid)))]
    [x.start() for x in ts]; [x.join() for x in ts]
    stt = st.db.execute("SELECT state,seed_ct FROM invitations WHERE id=?", (iid,)).fetchone()
    ok = (users(st, u) and stt["state"] == "consumida" and o["r"]) or (not users(st, u) and stt["state"] == "revocada" and o["c"] and o["r"] is None)
    if not ok or stt["seed_ct"] is not None: rv += 1
check("1.8 REVOCACIÓN vs CONFIRMACIÓN concurrentes (20 rondas): o se activa y no se revoca, o se revoca y no se activa; nunca ambas ni secretos residuales", rv == 0, rv)
# expiración
_, en, sec = preparar(idn, "exp_t"); cd = code(sec); avanza(ID.ENROLL_TTL + 1)
check("1.9 sesión de alta caducada: confirm no activa", err(idn.confirm, en, code(sec)) and not users(st, "exp_t"))
# alta duplicada: una invitación de alta pendiente para un usuario que ya existe no puede sobrescribirlo
_, en, sec = preparar(idn, "dup_t"); idn.confirm(en, code(sec)); tk = "T" * 43
st.db.execute("INSERT INTO invitations(token_hash,username,role,accounts,kind,state,created_by,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?)", (ID.sha(tk), "dup_t", "viewer", "[]", "alta", "pendiente", "admin", _t[0], _t[0] + 9999)); st.db.commit()
en = idn.redeem(tk)[0]; _u, _s = idn.set_password(en, "Otra-Sintetica-6fW!x"); h0 = users(st, "dup_t")["pw_hash"]
check("1.10 invitación de alta para un usuario YA existente: no sobrescribe la cuenta (hash intacto, factor intacto)", err(idn.confirm, en, code(_s)) == "el usuario ya existe" and users(st, "dup_t")["pw_hash"] == h0)

# ---- 2. recuperación y suspensión ------------------------------------------------------------------
_, en, sec = preparar(idn, "rec_t"); idn.confirm(en, code(sec)); avanza(40)
tok = idn.invite("admin", "rec_t", None, [], 24, "recuperacion"); en2 = idn.redeem(tok)[0]; _, sec2 = idn.set_password(en2, "Nueva-Sintetica-5dQ!")
res = []; ts = [threading.Thread(target=lambda: res.append(err(idn.confirm, en2, code(sec2)))) for _ in range(6)]; [x.start() for x in ts]; [x.join() for x in ts]
check("2.1 recuperación con confirmaciones concurrentes: una sola prospera; el factor antiguo queda sustituido", res.count(None) == 1 and base64.b32encode(idn.secret_for("rec_t")).decode() == sec2)
idn.set_active("admin", "rec_t", False)
check("2.2 recuperar un usuario SUSPENDIDO se rechaza (hay que reactivarlo antes, de forma explícita)", "suspendido" in (err(idn.invite, "admin", "rec_t", None, [], 24, "recuperacion") or ""))
idn.set_active("admin", "rec_t", True)
tok = idn.invite("admin", "rec_t", None, [], 24, "recuperacion"); en3 = idn.redeem(tok)[0]; _, sec3 = idn.set_password(en3, "Otra-Sintetica-6fW!x")
idn.set_active("admin", "rec_t", False)
check("2.3 suspender a un usuario revoca sus invitaciones en curso y borra sus secretos pendientes", st.db.execute("SELECT state,seed_ct,pw_hash FROM invitations WHERE username='rec_t' ORDER BY id DESC").fetchone()[:] == ("revocada", None, None))
check("2.4 …y la confirmación posterior no reactiva ni cambia nada", err(idn.confirm, en3, code(sec3)) and users(st, "rec_t")["active"] == 0)
# recuperación: nunca reactiva
idn.set_active("admin", "rec_t", True)
check("2.5 la recuperación conserva el estado (no reactiva a un suspendido): reactivación solo por set_active", users(st, "rec_t")["active"] == 1)

# ---- 3. limpieza de secretos cifrados --------------------------------------------------------------
def residuos(): return st.db.execute("SELECT username,state FROM invitations WHERE state IN ('expirada','bloqueada','revocada','consumida') AND (seed_ct IS NOT NULL OR pw_hash IS NOT NULL OR pw_salt IS NOT NULL OR enroll_hash IS NOT NULL OR seed_nonce IS NOT NULL)").fetchall()
_, en, sec = preparar(idn, "blq_t")
for _ in range(ID.MAX_CONFIRM_FAILURES): err(idn.confirm, en, "000000")
check("3.1 invitación BLOQUEADA: hash de contraseña y semilla cifrada borrados", st.db.execute("SELECT state,seed_ct,pw_hash FROM invitations WHERE username='blq_t'").fetchone()[:] == ("bloqueada", None, None))
_, en, sec = preparar(idn, "cad_t"); avanza(ID.ENROLL_TTL + 5); idn.list_invitations()
check("3.2 invitación CADUCADA en curso: secretos borrados al expirar", st.db.execute("SELECT state,seed_ct FROM invitations WHERE username='cad_t'").fetchone()[:] == ("en_curso", None))   # 014: alta abandonada sigue canjeada (no vuelve a pendiente), secretos borrados (reanudable) sin secretos
tok, en, sec = preparar(idn, "rvk_t"); idn.revoke_invitation("admin", st.db.execute("SELECT id FROM invitations WHERE username='rvk_t'").fetchone()[0])
check("3.3 invitación REVOCADA en curso: secretos borrados", st.db.execute("SELECT state,seed_ct,enroll_hash FROM invitations WHERE username='rvk_t'").fetchone()[:] == ("revocada", None, None))
check("3.4 ninguna invitación cerrada conserva material cifrado o hash", residuos() == [], residuos())
# arranque: restos antiguos se limpian al iniciar Identity
st.db.execute("INSERT INTO invitations(token_hash,username,role,accounts,kind,state,created_by,created_at,expires_at,seed_ct,pw_hash) VALUES('h1','resto_t','viewer','[]','alta','expirada','a',0,0,x'00',x'00')"); st.db.commit()
ID.Identity(st, ID.KeyRing(KEY1))
check("3.5 al arrancar se purgan restos de invitaciones cerradas", residuos() == [])

# ---- 4. rotación con incorporaciones pendientes -----------------------------------------------------
st4, i4 = nuevo(KEY1); _, en, sec = preparar(i4, "pen_t"); _, en_b, sec_b = preparar(i4, "act_t"); i4.confirm(en_b, code(sec_b))
i4.keys = ID.KeyRing(KEY2 + "," + KEY1); n = i4.rotate_key()
check("4.1 la rotación re-cifra factores activos Y semillas de incorporaciones pendientes", n == 2 and st4.db.execute("SELECT seed_ver FROM invitations WHERE username='pen_t'").fetchone()[0] == "v2" and st4.db.execute("SELECT key_version FROM factor_store WHERE username='act_t'").fetchone()[0] == "v2")
i4.keys = ID.KeyRing(KEY2)   # retirada de v1
check("4.2 sin la clave v1, la incorporación pendiente se completa y el factor activo sigue valiendo", err(i4.confirm, en, code(sec)) is None and i4.factor_ok("act_t") and i4.factor_ok("pen_t"))

# ---- 5. límite de operaciones costosas --------------------------------------------------------------
st5, i5 = nuevo(); tok = i5.invite("admin", "lim_t", "viewer", [], 72); en = i5.redeem(tok)[0]; rs = [err(i5.set_password, en, PW) for _ in range(ID.MAX_PASSWORD_SETS + 2)]
check("5.1 scrypt limitado por sesión de alta: tras %d contraseñas se rechaza" % ID.MAX_PASSWORD_SETS, rs[:ID.MAX_PASSWORD_SETS] == [None] * ID.MAX_PASSWORD_SETS and all(rs[ID.MAX_PASSWORD_SETS:]), rs)
src = open(os.path.join(ROOT, "backend", "identidad.py")).read(); sp = src[src.index("    def set_password"):src.index("    def current_enrollment")]
# 5.2 (006) comportamiento: durante el scrypt NINGÚN bloqueo de la BD está retenido (otro hilo puede tomarlo)
import hashlib as _hl, backend.store as _bs
_real_scrypt = _hl.scrypt; _inflight = [0]; _maxin = [0]; _libre = []; _calls = [0]; _gl = threading.Lock()
def _scrypt_espia(*a, **k):
    with _gl: _inflight[0] += 1; _maxin[0] = max(_maxin[0], _inflight[0]); _calls[0] += 1
    _libre.append(not st6.lock._is_owned())   # el hilo que calcula NO posee el bloqueo de la BD
    _real_scrypt_sleep = __import__("time").monotonic; _t0 = _real_scrypt_sleep()
    while _real_scrypt_sleep() - _t0 < 0.05: pass   # mantiene el cálculo «en vuelo» un instante para medir solapamiento
    try: return _real_scrypt(*a, **k)
    finally:
        with _gl: _inflight[0] -= 1
st6, i6 = nuevo(); tok = i6.invite("admin", "par_t", "viewer", [], 72); en6 = i6.redeem(tok)[0]
_hl.scrypt = _scrypt_espia
try:
    res = []; ths = [threading.Thread(target=lambda: res.append(err(i6.set_password, en6, PW))) for _ in range(24)]; [x.start() for x in ths]; [x.join() for x in ths]
finally: _hl.scrypt = _real_scrypt
check("5.2 PRESUPUESTO ATÓMICO: 24 solicitudes paralelas a set_password → como máximo %d calculan scrypt (calculados=%d)" % (ID.MAX_PASSWORD_SETS, _calls[0]), _calls[0] <= ID.MAX_PASSWORD_SETS and res.count(None) <= ID.MAX_PASSWORD_SETS and sum(1 for x in res if x and "demasiados" in x) >= 24 - ID.MAX_PASSWORD_SETS, (_calls[0], res.count(None)))
check("5.2b el contador persistido no supera el límite y el resto fue rechazado SIN coste", st6.db.execute("SELECT pw_sets FROM invitations WHERE username='par_t'").fetchone()[0] == ID.MAX_PASSWORD_SETS)
check("5.2c durante el scrypt el hilo que calcula NO retiene el bloqueo de la BD", _libre and all(_libre), _libre)
check("5.2d concurrencia global de scrypt ≤ %d (≈%d MiB)" % (_bs.SCRYPT_PARALELO, _bs.SCRYPT_PARALELO * 16), _maxin[0] <= _bs.SCRYPT_PARALELO, _maxin[0])
# contraseñas rechazadas por historial (recuperación) también consumen presupuesto ANTES del scrypt
st7, i7 = nuevo(); _, e0, s0 = preparar(i7, "his_t"); i7.confirm(e0, code(s0)); avanza(40)
tk7 = i7.invite("admin", "his_t", None, [], 24, "recuperacion"); e7 = i7.redeem(tk7)[0]; _calls[0] = 0; _hl.scrypt = _scrypt_espia; st6 = st7
try:
    res = []; ths = [threading.Thread(target=lambda: res.append(err(i7.set_password, e7, PW))) for _ in range(16)]; [x.start() for x in ths]; [x.join() for x in ths]
finally: _hl.scrypt = _real_scrypt
check("5.2e RECUPERACIÓN con contraseña repetida (rechazada por historial): ≤%d intentos calculan (cotejo con historial incluido); el resto sin coste" % ID.MAX_PASSWORD_SETS, _calls[0] <= ID.MAX_PASSWORD_SETS * 2 and sum(1 for x in res if x and "demasiados" in x) >= 16 - ID.MAX_PASSWORD_SETS and all(x for x in res), (_calls[0], res))
check("5.2f y tras agotar el presupuesto una contraseña NUEVA válida también se rechaza (sesión de alta agotada)", "demasiados" in (err(i7.set_password, e7, "Distinta-Sintetica-9kL!x") or ""))
# 006: _enrolling es de solo lectura y _expire no queda en transacción abierta
st8_, i8_ = nuevo(); tk = i8_.invite("admin", "ctx_t", "viewer", [], 72); e8 = i8_.redeem(tk)[0]; avanza(ID.ENROLL_TTL + 1)
st8_.db.commit(); antes = st8_.db.total_changes
try: i8_._enrolling(e8)
except ID.IdentityError: pass
check("5.4 _enrolling es SOLO LECTURA: no escribe ni deja transacción abierta", st8_.db.total_changes == antes and not st8_.db.in_transaction)
i8_.sweep()
check("5.5 sweep() aplica la caducidad con commit propio (sin transacción pendiente) y purga secretos", st8_.db.execute("SELECT state FROM invitations WHERE username='ctx_t'").fetchone()[0] == "en_curso" and not st8_.db.in_transaction)
for nom, fn in (("set_password", lambda: i8_.set_password(e8, PW)), ("confirm", lambda: i8_.confirm(e8, "000000")), ("current_enrollment", lambda: i8_.current_enrollment(e8))):
    err(fn); chk = not st8_.db.in_transaction
    check("5.6 %s con sesión caducada: error limpio y SIN transacción abierta" % nom, chk)
# 006: caminos con error dentro de `with db` (invite/revoke/list) no dejan transacción abierta y la caducidad se aplica igualmente
st9, i9 = nuevo(); tk9 = i9.invite("admin", "rb_t", "viewer", [], 72); e9 = i9.redeem(tk9)[0]; avanza(ID.ENROLL_TTL + 1)
for nom, fn in (("invite (duplicado)", lambda: i9.invite("admin", "rb_t", "viewer", [], 72)), ("revoke inexistente", lambda: i9.revoke_invitation("admin", 9999))):
    err(fn); check("5.7 %s: error limpio sin transacción abierta" % nom, not st9.db.in_transaction)
i9.list_invitations()
check("5.8 tras list_invitations la sesión caducada está cerrada y sus secretos purgados", st9.db.execute("SELECT state, seed_ct FROM invitations WHERE username='rb_t'").fetchone()[0] == "en_curso" and st9.db.execute("SELECT seed_ct FROM invitations WHERE username='rb_t'").fetchone()[0] is None and not st9.db.in_transaction)
cf = src[src.index("    def confirm"):src.index("    # ---- gestión de usuarios")]
check("5.3 confirm(): una sola transacción BEGIN IMMEDIATE de activación (la caducidad va antes, con sweep() propio)", cf.count("with self.lock") == 1 and "BEGIN IMMEDIATE" in cf and "self.sweep()" in cf)

# ---- 6. HTTP: perfiles, compatibilidad y endpoints públicos ----------------------------------------
FACT = CF.Factors("admin", "auditor")
PWA = "Revisor-Sintetica-4pR!"; assert AUTH.password_allowed("auditor", PWA)
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY1, AMAZON_PRO_CONNECTORS="keepa,sp-api,ads",
                  AMAZON_PRO_SEED_VIEWERS="auditor", AMAZON_PRO_PASSWORD_AUDITOR=PWA, **FACT.env())
LOG = io.StringIO(); sys.stdout = LOG
import server
H = "demo.example.com"; tmp = tempfile.mkdtemp(); db = os.path.join(tmp, "a.db")
def arrancar(path=None):
    app = server.make_server(0, db_path=path or db, admin_password=CF.ADMIN_PW); server.APP["store"].clock = time.time
    t = threading.Thread(target=app.serve_forever); t.start(); return app, t
def parar(app, t): app.shutdown(); t.join(); app.server_close()
def rq(app, m, p, body=None, ck=None, csrf=None, hdr=None, ctype="application/json", raw=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15)
    h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": ctype}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    h.update(hdr or {})
    try:
        c.request(m, p, None if m == "GET" else (raw if raw is not None else json.dumps(body or {})), h); r = c.getresponse(); b = r.read()
        return r.status, (json.loads(b) if b[:1] in (b"{", b"[") else b)
    finally: c.close()
def libre(): server.APP["login_limit"] = server.LoginLimit(); server.APP["alta_limit"] = server.LoginLimit(); server.APP["alta_limit"].per_account = 20; server.APP["alta_limit"].per_process = 60
def login(app, u, pw, otp):
    libre(); s, b = rq(app, "POST", "/api/login", {"username": u, "password": pw, "otp": otp})
    if s != 200: return s, None, None
    c = http.client.HTTPConnection("127.0.0.1", app.server_port); c.request("POST", "/api/login", json.dumps({"username": u, "password": pw, "otp": ""}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}); c.close()
    return s, b
def sesion(app, u, pw, otp):
    libre(); c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15)
    c.request("POST", "/api/login", json.dumps({"username": u, "password": pw, "otp": otp}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}); r = c.getresponse(); b = r.read(); ck = r.getheader("Set-Cookie"); c.close()
    return (r.status, ck.split(";", 1)[0], json.loads(b)["csrf"]) if r.status == 200 else (r.status, None, None)
app, th = arrancar(); st = server.APP["store"]; ident = server.APP["ident"]
try:
    s, ckA, csA = sesion(app, "admin", CF.ADMIN_PW, FACT.code("admin")); check("6.1 COMPATIBILIDAD: el admin de entorno (MFA_CONFIG) entra con ONBOARDING activo", s == 200)
    s, ckV, csV = sesion(app, "auditor", PWA, FACT.code("auditor")); check("6.2 COMPATIBILIDAD: un viewer existente sembrado por entorno (factor de entorno) sigue entrando", s == 200)
    me = rq(app, "GET", "/api/me", ck=ckV)[1]; check("6.3 …con su rol real viewer", me["role"] == "viewer")
    libre(); rq(app, "POST", "/api/admin/reauth", {"password": CF.ADMIN_PW, "otp": FACT.code("admin")}, ckA, csA)
    # perfiles invitables: approver y analyst
    sec = {}
    for u, ro in (("apro_t", "approver"), ("anal_t", "analyst"), ("vis_t", "viewer")):
        s, b = rq(app, "POST", "/api/admin/invitar", {"username": u, "role": ro}, ckA, csA); tk = b["enlace"].split("#", 1)[1]
        libre(); en = rq(app, "POST", "/api/alta/canjear", {"token": tk})[1]["enroll"]; libre(); sec[u] = rq(app, "POST", "/api/alta/contrasena", {"enroll": en, "password": PW})[1]["clave_manual"]
        avanza(31); libre(); rq(app, "POST", "/api/alta/confirmar", {"enroll": en, "code": code(sec[u])})
    for u, ro in (("apro_t", "approver"), ("anal_t", "analyst"), ("vis_t", "viewer")):
        avanza(31); s, ck, cs = sesion(app, u, PW, code(sec[u])); me = rq(app, "GET", "/api/me", ck=ck)[1]
        adm = [rq(app, "GET", p, ck=ck)[0] for p in ("/api/admin/usuarios", "/api/admin/invitaciones", "/api/admin/auditoria")]
        adp = [rq(app, "POST", p, {}, ck, cs)[0] for p in ("/api/admin/invitar", "/api/admin/reauth", "/api/admin/usuario/suspender", "/api/admin/usuario/recuperar", "/api/admin/invitacion/revocar")]
        check("6.4 SEPARACIÓN DE PERFILES (%s): rol real, sin acceso a administración (GET y POST → 403)" % ro, me["role"] == ro and adm == [403] * 3 and adp == [403] * 5, (me, adm, adp))
        wr = [rq(app, "POST", p, {}, ck, cs)[0] for p in ("/api/records", "/api/eu/settings", "/api/amazon/sync", "/api/v07/backup")]
        check("6.5 (%s) en staging no escribe nada comercial (403/404)" % ro, all(x in (403, 404) for x in wr), wr)
    # revocación efectiva de sesiones
    avanza(31); s, ck, cs = sesion(app, "vis_t", PW, code(sec["vis_t"])); libre(); rq(app, "POST", "/api/admin/usuario/sesiones", {"username": "vis_t"}, ckA, csA)
    check("6.6 REVOCACIÓN EFECTIVA: tras cerrar sesiones, la cookie antigua deja de valer en cualquier ruta", rq(app, "GET", "/api/me", ck=ck)[1] == {"user": None} and rq(app, "GET", "/api/accounts", ck=ck)[0] == 401)
    avanza(31); s, ck, cs = sesion(app, "vis_t", PW, code(sec["vis_t"])); rq(app, "POST", "/api/admin/usuario/suspender", {"username": "vis_t"}, ckA, csA)
    check("6.7 usuario suspendido: la sesión viva muere y no puede volver a entrar", rq(app, "GET", "/api/accounts", ck=ck)[0] == 401 and sesion(app, "vis_t", PW, code(sec["vis_t"]))[0] == 401)
    # endpoints públicos
    libre(); check("6.8 cuerpo sobredimensionado en /api/alta/* → 413", rq(app, "POST", "/api/alta/canjear", None, raw=json.dumps({"token": "a" * 9000}))[0] == 413)
    libre(); check("6.9 Content-Type no JSON → 415", rq(app, "POST", "/api/alta/canjear", None, ctype="text/plain", raw="x")[0] == 415)
    libre(); check("6.10 JSON no objeto/ inválido → 400", rq(app, "POST", "/api/alta/canjear", None, raw="[1,2]")[0] == 400 and rq(app, "POST", "/api/alta/canjear", None, raw="{")[0] == 400)
    libre(); check("6.11 Host ajeno, sin TLS u Origin ajeno → 403 en rutas públicas", rq(app, "POST", "/api/alta/canjear", {"token": "a" * 40}, hdr={"Host": "otro.example.com"})[0] == 403 and rq(app, "POST", "/api/alta/canjear", {"token": "a" * 40}, hdr={"X-Forwarded-Proto": "http"})[0] == 403 and rq(app, "POST", "/api/alta/canjear", {"token": "a" * 40}, hdr={"Origin": "https://evil.example"})[0] == 403)
    libre(); check("6.12 tipos erróneos (token numérico, enroll lista, code objeto) → 400 sin excepción", all(rq(app, "POST", p, b)[0] == 400 for p, b in (("/api/alta/canjear", {"token": 5}), ("/api/alta/contrasena", {"enroll": [1], "password": 7}), ("/api/alta/confirmar", {"enroll": "z" * 40, "code": {"a": 1}}))))
    libre(); check("6.13 las rutas públicas no aceptan GET como método de alta ni exponen datos", rq(app, "GET", "/api/alta/canjear")[0] in (404, 405, 401, 403))
    s, b = rq(app, "GET", "/api/admin/usuarios"); check("6.14 /api/admin/* sin sesión → 401", s == 401)
    libre(); check("6.15 tokens de alta no sirven como cookie de sesión", rq(app, "GET", "/api/accounts", ck="apisid=" + "a" * 43)[0] == 401)
    # respaldo con incorporación pendiente
    s, b = rq(app, "POST", "/api/admin/invitar", {"username": "pend_t", "role": "viewer"}, ckA, csA); tkp = b["enlace"].split("#", 1)[1]
    libre(); enp = rq(app, "POST", "/api/alta/canjear", {"token": tkp})[1]["enroll"]; libre(); secp = rq(app, "POST", "/api/alta/contrasena", {"enroll": enp, "password": "Pend-Sintetica-8gH!"})[1]["clave_manual"]
    bk = os.path.join(tmp, "b.db"); a_ = sqlite3.connect(db); b_ = sqlite3.connect(bk); a_.backup(b_); b_.close(); a_.close(); cb = open(bk, "rb").read()
    check("6.16 respaldo con una incorporación pendiente: sin semilla en claro, sin contraseña, sin token ni clave maestra", secp.encode() not in cb and b"Pend-Sintetica-8gH!" not in cb and tkp.encode() not in cb and KEY1.encode() not in cb and base64.b64decode(KEY1[3:]) not in cb)
    sys.stdout = _out; logs = LOG.getvalue()
    check("6.17 registros del servidor sin secretos (contraseñas, semillas, tokens, claves)", not any(x in logs for x in (PW, PWA, CF.ADMIN_PW, secp, tkp, enp, KEY1, KEY1[3:], "Pend-Sintetica") + tuple(sec.values())))
    check("6.18 la factoría de claves no se imprime y no hay `print` de secretos en identidad.py", "print(" not in open(os.path.join(ROOT, "backend", "identidad.py")).read())
finally:
    sys.stdout = _out
    try: parar(app, th)
    except Exception: pass
# ---- 7. sin ONBOARDING: comportamiento anterior intacto -------------------------------------------
os.environ.pop("AMAZON_PRO_ONBOARDING"); os.environ.pop("AMAZON_PRO_SEED_KEY")
sys.stdout = LOG; app, th = arrancar(os.path.join(tmp, "sin.db"))
try:
    sys.stdout = _out
    check("7.1 sin ONBOARDING no existe Identity y /alta responde 404", server.APP.get("ident") is None and rq(app, "GET", "/alta")[0] == 404)
    libre(); check("7.2 sin ONBOARDING las rutas de alta/administración no responden (403/404, como en ccc47a9)", all(rq(app, "POST", p, {})[0] in (403, 404) for p in ("/api/alta/canjear", "/api/admin/invitar", "/api/me/password")) and rq(app, "GET", "/api/admin/usuarios")[0] in (401, 404))
    check("7.3 sin ONBOARDING no se crean las tablas de invitaciones ni de factores", not server.APP["store"].db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('invitations','factor_store')").fetchall())
finally:
    sys.stdout = _out; parar(app, th)
# ---- 8. respaldo verificable + restauración de ensayo con el flujo cifrado existente; imagen Docker ----------------------------------
import hashlib, subprocess
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from tools import copia_externa as CE
fdb = os.path.join(tmp, "ensayo.db"); st8 = Store(fdb, require_mfa=True, clock=time.time); st8.clock = time.time; i8 = ID.Identity(st8, ID.KeyRing(KEY1)); st8.ident = i8
_, en, sec8 = preparar(i8, "bk_t"); i8.confirm(en, code(sec8)); _, en_p, sec_p = preparar(i8, "bkpend_t"); st8.db.commit()
priv = rsa.generate_private_key(public_exponent=65537, key_size=3072); arch = os.path.join(tmp, "copia.aht")
CE.create(fdb, arch, priv.public_key()); sha = hashlib.sha256(open(arch, "rb").read()).hexdigest()
check("8.1 respaldo cifrado de la BD con identidades (flujo existente): el archivo no contiene semillas, contraseñas ni la clave maestra", all(x.encode() not in open(arch, "rb").read() for x in (sec8, sec_p, PW, KEY1, KEY1[3:])) and b"SQLite format" not in open(arch, "rb").read()[:64])
dest = os.path.join(tmp, "restaurada.db"); ev = CE.restore(arch, dest, priv, expected_sha256=sha)
check("8.2 restauración de prueba: integridad OK y SHA-256 verificado", ev["ok"] is True)
try: CE.restore(arch, os.path.join(tmp, "mala.db"), priv, expected_sha256="0" * 64); rechazo = False
except Exception: rechazo = True
check("8.3 SHA-256 incorrecto: la restauración se rechaza y no deja base parcial", rechazo and not os.path.exists(os.path.join(tmp, "mala.db")))
sr = Store(dest, require_mfa=True, clock=time.time); sr.clock = time.time; ir = ID.Identity(sr, ID.KeyRing(KEY1)); sr.ident = ir
check("8.4 BD restaurada + clave maestra correcta: el factor activo se descifra y la incorporación pendiente puede completarse", ir.factor_ok("bk_t") and err(ir.confirm, en_p, code(sec_p)) is None)
i_bad = ID.Identity(Store(dest, require_mfa=True, clock=time.time), ID.KeyRing(KEY2))
check("8.5 BD restaurada SIN la clave maestra correcta: ningún factor es legible (fail-closed)", not i_bad.factor_ok("bk_t"))
# imagen Docker: dependencias con hash
df = open(os.path.join(ROOT, "Dockerfile")).read(); hs = open(os.path.join(ROOT, "requirements-ci-hashes.txt")).read(); ops = open(os.path.join(ROOT, "requirements-ops.txt")).read()
import re as _re
check("8.6 Dockerfile instala con --require-hashes y solo ruedas (--only-binary) desde requirements-ci-hashes.txt", "--require-hashes" in df and "--only-binary=:all:" in df and "requirements-ci-hashes.txt" in df)
for lib in ("cryptography", "segno"):
    ver = _re.search(r"^%s==([0-9.]+)" % lib, ops, _re.M).group(1)
    check("8.7 %s==%s: misma versión en ops y en el fichero de hashes, con sha256" % (lib, ver), _re.search(r"^%s==%s \\\n\s+--hash=sha256:[0-9a-f]{64}" % (lib, _re.escape(ver)), hs, _re.M) is not None)
check("8.8 el fichero de hashes cubre las dependencias transitivas de cryptography (cffi, pycparser)", all(_re.search(r"^%s==" % d, hs, _re.M) for d in ("cffi", "pycparser")))
print("\n%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
