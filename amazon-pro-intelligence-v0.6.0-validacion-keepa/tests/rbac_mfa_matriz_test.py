"""Matriz RBAC x endpoint x estado de sesión y comportamiento cloud (no staging) con MFA ausente / vacío / inválido / correcto. Solo datos y TOTP sintéticos; sin red, SMTP ni Amazon."""
import http.client, json, os, sys, tempfile, threading, itertools
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
from backend import auth_policy as AUTH
VIEW_PW = "Lectura-Sintetica-7m3V!"
assert AUTH.password_allowed("auditor", VIEW_PW)
FACT = CF.Factors("admin", "sergio", "auditor")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_SEED_USERS="sergio:approver", AMAZON_PRO_PASSWORD_SERGIO=CF.SERGIO_PW,
                  AMAZON_PRO_SEED_VIEWERS="auditor", AMAZON_PRO_PASSWORD_AUDITOR=VIEW_PW)
import server
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
H = "demo.example.com"; PW = {"admin": CF.ADMIN_PW, "approver": CF.SERGIO_PW, "viewer": VIEW_PW}; USER = {"admin": "admin", "approver": "sergio", "viewer": "auditor"}
class Srv:
    def __init__(self, mfa_env):
        if mfa_env is None: os.environ.pop("AMAZON_PRO_MFA_CONFIG", None)
        else: os.environ["AMAZON_PRO_MFA_CONFIG"] = mfa_env
        self.db = os.path.join(tempfile.mkdtemp(), "x.db")
        self.app = server.make_server(0, db_path=self.db, admin_password=CF.ADMIN_PW); self.t = threading.Thread(target=self.app.serve_forever); self.t.start()
    def rq(self, m, p, body=None, ck=None, csrf=None):
        c = http.client.HTTPConnection("127.0.0.1", self.app.server_port, timeout=10)
        h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
        if ck: h["Cookie"] = ck
        if csrf: h["X-CSRF-Token"] = csrf
        try:
            c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); b = r.read(); return r.status, dict(r.getheaders()), b
        finally: c.close()
    def login(self, who, otp=True):
        d = {"username": USER[who], "password": PW[who]}
        if otp: d["otp"] = FACT.code(USER[who])
        s, h, b = self.rq("POST", "/api/login", d)
        if s != 200: return None
        return h["Set-Cookie"].split(";", 1)[0], json.loads(b)["csrf"]
    def close(self): self.app.shutdown(); self.t.join(); self.app.server_close()
import contextlib, io
quiet = lambda: contextlib.redirect_stdout(io.StringIO())
# ---- A. MFA en cloud (no staging) ----
for etiqueta, env in (("ausente", None), ("vacío '{}'", "{}"), ("cadena vacía", "")):
    with quiet():
        S = Srv(env)
        try: res = {w: S.login(w) for w in PW}; res2 = {w: S.login(w, otp=False) for w in PW}
        finally: S.close()
    check("MFA %s: NADIE obtiene sesión (ni con contraseña correcta, ni con TOTP)" % etiqueta, all(v is None for v in list(res.values()) + list(res2.values())), res)
for etiqueta, env in (("JSON inválido", "no-json"), ("no es objeto", "[]"), ("base32 inválido", json.dumps({"admin": "NO-ES-BASE32"})), ("secreto corto", json.dumps({"admin": "AAAA"})), ("usuario inválido", json.dumps({"a b": "A" * 32}))):
    try:
        with quiet(): S = Srv(env); S.close()
        check("MFA %s: el arranque falla cerrado" % etiqueta, False)
    except ValueError: check("MFA %s: el arranque falla cerrado (ValueError)" % etiqueta, True)
    except Exception as e: check("MFA %s: el arranque falla cerrado" % etiqueta, False, type(e).__name__)
with quiet(): S = Srv(FACT.config())
try:
    s, h, b = S.rq("POST", "/api/login", {"username": "admin", "password": CF.ADMIN_PW, "otp": "000000"}); check("MFA correcto: TOTP erróneo rechazado", s == 401)
    s, h, b = S.rq("POST", "/api/login", {"username": "admin", "password": "x" * 14, "otp": FACT.code("admin")}); check("MFA correcto: contraseña errónea rechazada aun con TOTP válido", s == 401)
    sess = {w: S.login(w) for w in PW}
    check("MFA correcto: los tres perfiles acceden con contraseña + TOTP", all(sess.values()))
    # ---- B. Matriz de endpoints ----
    NONE = (None, None)
    def code(w, m, p, body=None, csrf=True):
        ck, cs = sess[w] if w in sess else NONE
        return S.rq(m, p, body, ck, cs if csrf else None)[0]
    ASIN = "/api/amazon/read?service=sp-api&op=catalog_item&asin=B000TEST01"
    matriz = [  # (método, ruta, cuerpo, esperado por perfil: sin sesión, viewer, aprobador, administrador)
        ("GET", "/api/status", None, (401, 403, 403, 200)),
        ("GET", "/api/amazon/ops", None, (401, 403, 200, 200)),
        ("GET", ASIN, None, (401, 403, 403, 403)),
        ("GET", "/api/amazon/read?service=ads&op=profiles", None, (401, 403, 403, 403)),
        ("GET", "/api/security/alerts", None, (401, 403, 403, 200)),
        ("GET", "/api/security/channel-failures", None, (401, 403, 403, 200)),
        ("GET", "/api/audit?account=phivital-pendiente", None, (401, 403, None, 200)),
        ("POST", "/api/connectors/test", {"name": "sp-api"}, (401, 403, 403, 403)),
        ("POST", "/api/connectors/test", {"name": "ads"}, (401, 403, 403, 404)),
        ("POST", "/api/records", {}, (401, 403, None, None)),
    ]
    perfiles = (None, "viewer", "approver", "admin")
    for m, p, body, esp in matriz:
        for w, e in zip(perfiles, esp):
            if e is None: continue
            got = code(w, m, p, body) if w else S.rq(m, p, body)[0]
            check("%s %s [%s] → %s" % (m, p.split("?")[0] + ("?" + p.split("op=")[1].split("&")[0] if "op=" in p else ""), w or "sin sesión", e), got == e, "obtuvo %s" % got)
    # CSRF: POST sensible del administrador sin token
    check("POST /api/connectors/test del administrador SIN CSRF rechazado", code("admin", "POST", "/api/connectors/test", {"name": "sp-api"}, csrf=False) == 403)
    check("POST /api/logout sin CSRF rechazado para cada perfil", all(code(w, "POST", "/api/logout", {}, csrf=False) == 403 for w in ("approver", "admin")))
    # ---- C. Sesión expirada y revocada ----
    ck, cs = sess["admin"]
    S.app.RequestHandlerClass  # noqa
    st = server.APP["store"]
    with st.lock: st.db.execute("UPDATE sessions SET expires=0 WHERE username='sergio'"); st.db.commit()
    check("sesión EXPIRADA (aprobador): /api/amazon/ops → 401", code("approver", "GET", "/api/amazon/ops") == 401)
    check("sesión EXPIRADA: POST sensible → 401", code("approver", "POST", "/api/logout", {}) == 401)
    st.revoke_sessions()
    check("sesión REVOCADA (administrador): /api/status → 401", code("admin", "GET", "/api/status") == 401)
    check("sesión REVOCADA: /api/security/alerts → 401", code("admin", "GET", "/api/security/alerts") == 401)
    check("sesión REVOCADA: POST /api/connectors/test → 401", code("admin", "POST", "/api/connectors/test", {"name": "sp-api"}) == 401)
    # ---- D. Ads cerrado aunque figure en AMAZON_PRO_CONNECTORS ----
    from unittest.mock import patch
    with patch.dict(os.environ, {"AMAZON_PRO_CONNECTORS": "ads,sp-api,keepa", "AMAZON_PRO_LIVE_ADS": "1", "AMAZON_PRO_LIVE_SPAPI": "1", "AMAZON_PRO_ADS_CLIENT_ID": "ficticio-id", "AMAZON_PRO_ADS_CLIENT_SECRET": "ficticio-secreto", "AMAZON_PRO_ADS_REFRESH_TOKEN": "ficticio-token"}):
        check("enabled_connectors() en cloud excluye ads aunque figure", "ads" not in server.enabled_connectors() and "sp-api" in server.enabled_connectors())
        with patch.object(server.C, "Conector", side_effect=AssertionError("llamada")), patch.object(server, "_open", side_effect=AssertionError("red")):
            for op in ("profiles", "campaigns", "participations"):
                try: server.amazon_leer("ads", op, {}); ok = False
                except server.Blocked: ok = True
                check("amazon_leer('ads', %r) en cloud: Blocked, sin conector ni red" % op, ok)
            check("run_test('ads') en cloud: SIN_PRUEBA y sin red", server.run_test("ads") == (False, "SIN_PRUEBA"))
            for url in ("https://advertising-api-eu.amazon.com/v2/profiles", "https://sellingpartnerapi-eu.amazon.com/orders/v0/orders", "https://sellingpartnerapi-eu.amazon.com/sellers/v1/marketplaceParticipations", "https://sellingpartnerapi-eu.amazon.com/catalog/2022-04-01/items?identifiers=B000TEST01"):
                try: server.guarded_request("GET", url); ok = False
                except server.Blocked: ok = True
                except AssertionError: ok = False
                check("transporte cloud bloquea %s" % url.split("amazon.com")[1][:34], ok)
            try: server.guarded_request("GET", "https://sellingpartnerapi-eu.amazon.com/catalog/2022-04-01/items/B000TEST01"); ok = False
            except AssertionError: ok = True   # llegó a la red simulada: ruta getCatalogItem permitida
            except server.Blocked: ok = False
            check("transporte cloud SÍ permite la ruta getCatalogItem de un ASIN", ok)
        with patch.object(server, "CLOUD", False):
            check("comportamiento local intacto: ads sigue habilitable fuera de cloud", "ads" in server.enabled_connectors())
            with patch.object(server, "_open", side_effect=AssertionError("red")):
                try: server.guarded_request("GET", "https://advertising-api-eu.amazon.com/v2/profiles"); ok = False
                except AssertionError: ok = True
                except server.Blocked: ok = False
            check("local: el transporte Ads sigue autorizado por la lista blanca de solo lectura (sin llamada real)", ok)
finally: S.close()
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
