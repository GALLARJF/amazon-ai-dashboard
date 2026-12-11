"""Perímetro cloud (modo NO staging, con MFA): qué es público, qué exige sesión y qué exige rol; y alcance SP-API (getCatalogItem, ASIN propios, Amazon España).
Distingue EXPOSICIÓN PÚBLICA (alcanzable desde Internet) de ACCESO SIN AUTENTICAR (devuelve datos sin sesión). Solo datos y TOTP sintéticos; sin red, sin SMTP, sin SP-API."""
import http.client, json, os, re, sys, threading
from unittest.mock import patch
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
FACT = CF.Factors("admin")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", **FACT.env())
import server
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + extra if extra else ""))
H = "demo.example.com"
# ---- 1. getCatalogItem: única operación, solo ASIN autorizados, solo Amazon España ----
def blocked(op, params, asins):
    with patch.dict(os.environ, {"AMAZON_PRO_SPAPI_OWN_ASINS": asins}), patch.object(server.C, "Conector", side_effect=AssertionError("llamada externa")):
        try: server.amazon_leer("sp-api", op, params)
        except server.Blocked: return True
        except AssertionError: return False
    return False
check("la única operación SP-API en cloud es catalog_item", server.CLOUD and server.CLOUD_SPAPI_READS == frozenset({"catalog_item"}))
for vacio in ("", " ", ",", " , ,"):
    check("lista de ASIN %r rechaza todas las consultas" % vacio, blocked("catalog_item", {"asin": "B000TEST01"}, vacio))
check("ASIN ausente / no listado / minúsculas / con espacios / lista / inyección de ruta: rechazados", all(blocked("catalog_item", p, "B000TEST01") for p in ({}, {"asin": "B000TEST99"}, {"asin": "b000test01"}, {"asin": " B000TEST01 x"}, {"asin": ["B000TEST01"]}, {"asin": "B000TEST01/../x"}, {"asin": None})))
ops = ["participations", "catalog_search", "finance_transactions", "inventory", "orders", "reports_list", "report_create", "report_document", "CATALOG_ITEM", "catalog_item ", "../catalog_item"]
check("cualquier otra operación SP-API rechazada aunque el ASIN esté autorizado", all(blocked(o, {"asin": "B000TEST01"}, "B000TEST01") for o in ops))
with patch.dict(os.environ, {"AMAZON_PRO_SPAPI_OWN_ASINS": " B000TEST01 , B000TEST02"}), patch.object(server.C, "Conector") as cn:
    server.amazon_leer("sp-api", "catalog_item", {"asin": "B000TEST02", "marketplaceIds": "ATVPDKIKX0DER,A1PA6795UKMFR9", "includedData": "attributes,relationships,salesRanks", "locale": "en_US", "extra": 1})
    a = cn.return_value.leer.call_args.args
check("el servidor fija Amazon España (A1RKKUPIHCS9HS) y solo 'summaries', ignorando lo que envíe el cliente", a == ("catalog_item", {"asin": "B000TEST02", "marketplaceIds": "A1RKKUPIHCS9HS", "includedData": "summaries"}), str(a))
check("run_test('sp-api') en cloud no hace ninguna consulta", server.run_test("sp-api") == (False, "SIN_PRUEBA"))
# ---- 2. Perímetro HTTP ----
routes = set()
for f in ["server.py"] + ["backend/" + x for x in os.listdir(os.path.join(ROOT, "backend")) if x.startswith(("api", "k4_director"))]:
    routes |= set(re.findall(r'"(/api/[A-Za-z0-9_/\-]*)"', open(os.path.join(ROOT, f)).read()))
routes = sorted(routes)
PUBLICAS = {"/healthz": "solo {ok:true}", "/api/status": "estado de conectores"}
with server.make_server(0, db_path=":memory:", admin_password=CF.ADMIN_PW) as app:
    t = threading.Thread(target=app.serve_forever); t.start()
    ck = [None]
    def rq(m, p, body=None, hdr=None):
        c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=5)
        h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
        if ck[0]: h["Cookie"] = ck[0]
        h.update(hdr or {})
        try:
            c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); b = r.read(); return r.status, dict(r.getheaders()), b
        finally: c.close()
    try:
        abiertas = []
        for m in ("GET", "POST"):
            for p in routes + ["/", "/index.html", "/js/app.js", "/healthz"]:
                if p == "/api/login": continue
                s, h, b = rq(m, p)
                if s not in (401, 403, 404, 405): abiertas.append((m, p, s, b[:120]))
        pub = {(m, p) for m, p, s, b in abiertas}
        extra = sorted(x for x in abiertas if x[1] not in ("/", "/index.html", "/js/app.js", "/healthz") )
        print("      alcanzables sin sesión:", [(m, p, s) for m, p, s, b in abiertas])
        check("sin sesión, fuera de salud/estático solo responde /api/me (devuelve {user:null}); ningún dato", [x[1] for x in extra] == ["/api/me"] and extra[0][3] == b'{"user": null}', str(extra))
        s, h, b = rq("GET", "/healthz"); check("/healthz devuelve únicamente {ok:true}", json.loads(b) == {"ok": True})
        s, h, b = rq("GET", "/api/status")
        st = json.loads(b) if s == 200 else {}
        txt = json.dumps(st)
        check("/api/status sin sesión: 401 y sin nombres de variables de entorno ni estado de conectores", s == 401 and not re.search(r"AMAZON_PRO_|KEEPA|OPENAI|missing|SPAPI", txt), "%s %s" % (s, txt[:100]))
        s, h, b = rq("GET", "/", hdr={"Host": "otro.example.com"}); check("Host ajeno rechazado", s == 403)
        s, h, b = rq("GET", "/", hdr={"X-Forwarded-Proto": "http"}); check("HTTP sin TLS rechazado", s == 403)
        # login con MFA
        s, h, b = rq("POST", "/api/login", {"username": "admin", "password": CF.ADMIN_PW}); check("contraseña correcta SIN código TOTP: rechazado", s == 401)
        s, h, b = rq("POST", "/api/login", {"username": "admin", "password": CF.ADMIN_PW, "otp": FACT.code("admin")})
        check("login con contraseña + TOTP: 200, cookie Secure/HttpOnly/SameSite=Strict", s == 200 and all(f in h["Set-Cookie"] for f in ("Secure", "HttpOnly", "SameSite=Strict")))
        ck[0] = h["Set-Cookie"].split(";", 1)[0]; csrf = json.loads(b)["csrf"]
        s, h2, b2 = rq("GET", "/api/status"); check("/api/status con sesión de administrador: 200", s == 200)
        s, h2, b2 = rq("POST", "/api/connectors/test", {"name": "sp-api"}); check("POST autenticado sin CSRF rechazado", s in (400, 403), str(s))
        s, h2, b2 = rq("GET", "/api/amazon/ops"); ops_ = json.loads(b2)["operaciones"]["spapi"]
        check("/api/amazon/ops en cloud solo anuncia catalog_item", list(ops_) == ["catalog_item"], str(list(ops_)))
        s, h2, b2 = rq("GET", "/api/amazon/read?service=sp-api&op=participations"); check("lectura SP-API con conector no habilitado: denegada", s in (400, 403), str(s))
        with patch.dict(os.environ, {"AMAZON_PRO_CONNECTORS": "sp-api", "AMAZON_PRO_SPAPI_OWN_ASINS": ""}):
            s, h2, b2 = rq("GET", "/api/amazon/read?service=sp-api&op=catalog_item&asin=B000TEST01"); check("con conector habilitado y lista vacía: catálogo cerrado (sin llamada externa)", s in (400, 403, 409, 422) or b"fuera" in b2, "%s %s" % (s, b2[:100]))
        s, h2, b2 = rq("POST", "/api/logout", {}, {"X-CSRF-Token": csrf}); check("logout invalida la sesión", s == 200 and rq("GET", "/api/accounts")[0] == 401)
    finally: app.shutdown(); t.join()
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
