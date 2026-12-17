"""AHT-PRO-013 · catálogo autorizado por cuenta/rol (/api/v13/catalogo), contexto del Director IA, cálculo ponderado de filtros (Node) y reemisión de invitaciones por HTTP.
Servidor REAL en subproceso (STAGING+ONBOARDING, BD temporal). Todo sintético."""
import base64, http.client, json, os, shutil, socket, sqlite3, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
from backend import auth_policy as AUTH
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra)[:300] if extra and not c else ""), flush=True)
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); FACT = CF.Factors("admin")
def libre_puerto():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def rq(port, m, path, body=None, ck=None, cs=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15); h = {"Host": "demo.example.com", "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if cs: h["X-CSRF-Token"] = cs
    try: c.request(m, path, None if m in ("GET", "HEAD") else json.dumps(body or {}), h); r = c.getresponse(); return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally: c.close()
def login(port, u, pw, otp):
    s, h, b = rq(port, "POST", "/api/login", {"username": u, "password": pw, "otp": otp}); j = json.loads(b or b"{}")
    return s, (h.get("set-cookie", "").split(";", 1)[0] if s == 200 else None), j.get("csrf")
def code(sec, t=None): return AUTH.totp(base64.b32decode(sec), int(t or time.time()) // 30)
import re
tmp = tempfile.mkdtemp(prefix="aht_cat013_"); p = None
PW = {"v_con": "Visor-Sintetica-3mN!x", "v_sin": "Visor-Sintetica-8rT!x", "ap_con": "Aprob-Sintetica-6pQ!x"}
try:
    port = libre_puerto(); env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW,
               AMAZON_PRO_DB=tmp + "/d/amazon_pro.db", AMAZON_PRO_BACKUP_DIR=tmp + "/d/backups", AMAZON_PRO_PORT=str(port), PORT=str(port), **FACT.env())
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    up = False
    for _ in range(60):
        if p.poll() is not None: break
        try:
            if rq(port, "GET", "/healthz")[0] == 200: up = True; break
        except OSError: pass
        time.sleep(0.5)
    check("servidor real arranca", up)
    if not up: raise SystemExit(1)
    s, ck, cs = login(port, "admin", CF.ADMIN_PW, FACT.code("admin")); check("login admin", s == 200 and ck)
    s, h, b = rq(port, "GET", "/api/accounts", ck=ck); cuentas = [a["id"] if isinstance(a, dict) else a for a in (json.loads(b).get("accounts") or json.loads(b) if isinstance(json.loads(b), (list, dict)) else [])]
    check("hay al menos 2 cuentas en el servidor", len(cuentas) >= 2, cuentas); A1 = "activcore-eu"; A2 = "phivital-pendiente"
    check("013 catálogo SIN sesión → 401", rq(port, "GET", "/api/v13/catalogo?account=" + A1)[0] == 401)
    s, h, b = rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=ck); j = json.loads(b)
    check("013 admin: catálogo autorizado con id estable, nombre y división (sin SKU/ASIN)", s == 200 and isinstance(j["products"], list) and all(set(x) == {"id", "name", "division"} for x in j["products"]), (s, str(j)[:200]))
    check("013 cuenta inexistente / vacía → 403", rq(port, "GET", "/api/v13/catalogo?account=no-existe-x", ck=ck)[0] in (200, 403) and rq(port, "GET", "/api/v13/catalogo", ck=ck)[0] == 403)
    s, h, b = rq(port, "POST", "/api/admin/reauth", {"password": CF.ADMIN_PW, "otp": FACT.code("admin")}, ck, cs); check("reautenticación admin", s == 200)
    def alta(u, rol, cuentas_):
        s, h, b = rq(port, "POST", "/api/admin/invitar", {"username": u, "role": rol, "accounts": cuentas_}, ck, cs); t = json.loads(b)["enlace"].split("#", 1)[1]
        en = json.loads(rq(port, "POST", "/api/alta/canjear", {"token": t})[2])["enroll"]; sc = json.loads(rq(port, "POST", "/api/alta/contrasena", {"enroll": en, "password": PW[u]})[2])["clave_manual"]
        s2 = rq(port, "POST", "/api/alta/confirmar", {"enroll": en, "code": code(sc)})[0]
        for k in range(1, 5):
            s3, c3, x3 = login(port, u, PW[u], code(sc, (int(time.time()) // 30 + k) * 30))
            if s3 == 200: return t, c3, x3
        return t, None, None
    t1, c1, x1 = alta("v_con", "viewer", [A1, "catalogo-aht"]); t2, c2, x2 = alta("v_sin", "viewer", [A1]); t3, c3, x3 = alta("ap_con", "approver", [A2, "catalogo-aht"])
    check("013 los tres invitados sintéticos entran", c1 and c2 and c3)
    j = json.loads(rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=c1)[2]); check("013 viewer con ACL de catálogo: ve el catálogo de su cuenta", len(j["products"]) == len(json.loads(rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=ck)[2])["products"]) and j["scope"] == "catalogo-aht")
    s, h, b = rq(port, "GET", "/api/v13/catalogo?account=" + A2, ck=c1); check("013 viewer en una cuenta que NO tiene → 403 (no se amplía el alcance)", s == 403, s)
    j = json.loads(rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=c2)[2]); check("013 viewer SIN ACL de catálogo: catálogo vacío y alcance explícito", j["products"] == [] and j["scope"] == "sin-catalogo-autorizado", j)
    check("013 approver: solo su cuenta (A1 → 403) y su catálogo", rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=c3)[0] == 403 and rq(port, "GET", "/api/v13/catalogo?account=" + A2, ck=c3)[0] == 200)
    check("013 el catálogo es de solo lectura: POST → denegado", rq(port, "POST", "/api/v13/catalogo", {}, c1, x1)[0] in (400, 401, 403, 404))
    blob = rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=ck)[2].decode().lower(); check("013 la respuesta no contiene SKU, ASIN, costes ni precios", not re.search(r"asin|sku|cost|precio|price", blob), blob[:200])
    # reemisión por HTTP
    s, h, b = rq(port, "POST", "/api/admin/invitar", {"username": "reem_t", "role": "viewer"}, ck, cs); t0 = json.loads(b)["enlace"].split("#", 1)[1]
    iid = [x for x in json.loads(rq(port, "GET", "/api/admin/invitaciones", ck=ck)[2])["invitations"] if x["username"] == "reem_t"][0]["id"]
    check("013 reemitir: viewer → 403", rq(port, "POST", "/api/admin/invitacion/reemitir", {"id": iid}, c1, x1)[0] in (401, 403))
    check("013 reemitir: sin sesión → 401/403", rq(port, "POST", "/api/admin/invitacion/reemitir", {"id": iid})[0] in (401, 403))
    s, h, b = rq(port, "POST", "/api/admin/invitacion/reemitir", {"id": iid}, ck, cs); j = json.loads(b); t_new = j.get("enlace", "").split("#", 1)[-1]
    check("013 reemitir (admin con reautenticación): enlace NUEVO distinto", s == 200 and t_new and t_new != t0, (s, b[:120]))
    check("013 el enlace antiguo ya no canjea; el nuevo sí", rq(port, "POST", "/api/alta/canjear", {"token": t0})[0] == 400 and rq(port, "POST", "/api/alta/canjear", {"token": t_new})[0] == 200)
    check("013 reemitir sobre un id inexistente → 400", rq(port, "POST", "/api/admin/invitacion/reemitir", {"id": 99999}, ck, cs)[0] == 400)
    s_, h_, b_ = rq(port, "GET", "/api/v13/catalogo?account=" + A1, ck=ck); check("013 el catálogo se sirve con Cache-Control: no-store", "no-store" in h_.get("cache-control", ""), h_.get("cache-control"))
    check("013 reemitir SIN token CSRF → denegado", rq(port, "POST", "/api/admin/invitacion/reemitir", {"id": iid}, ck, None)[0] in (400, 403))
    s_, h_, b_ = rq(port, "GET", "/api/admin/auditoria", ck=ck); aud = b_.decode()
    check("013 auditoría de invitación/reemisión SIN secretos (ni tokens, ni contraseñas, ni semillas)", "invitation.reissue" in aud and t0 not in aud and t_new not in aud and not any(x in aud for x in PW.values()), aud[:200])
    # contexto del Director IA: lista blanca
    sys.path.insert(0, ROOT); import importlib; S = importlib.import_module("server"); v = S.validate_dash_context
    base = {"line": "cosm", "sub": "all", "region": "eu", "country": "ES", "period": "mes"}
    check("013 contexto válido con producto, rango y ámbito", v({**base, "product": "demo-cosm-2", "period": "custom", "from": "2026-11-01", "to": "2026-11-30", "gran": "semana", "scope": "DEMO consolidado ficticio", "mode": "demo"}, set(), "ámbito servidor", "demo")[1] is None)
    for etiqueta, mal in (("producto de otra división", {**base, "product": "demo-agri-1"}), ("producto con inyección", {**base, "product": "x;DROP"}), ("rango invertido", {**base, "period": "custom", "from": "2026-12-01", "to": "2026-11-01"}),
                          ("fecha mal formada", {**base, "from": "01/12/2026"}), ("granularidad", {**base, "gran": "hora"}), ("campo extra", {**base, "sql": "x"}), ("país incompatible", {**base, "region": "am", "country": "ES"})):
        check("013 contexto rechazado: " + etiqueta, v(mal, set(), "x", "demo")[0] is None)
    check("014 ámbito con HTML enviado por el cliente: se descarta y se usa el del servidor", v({**base, "scope": "<b>x</b>"}, set(), "cuenta s · viewer", "demo")[0]["scope"] == "cuenta s · viewer")
    # 014: JSON hostil, calendario, autorización y derivación servidor de scope/mode
    for etiqueta, mal in (("región lista", {**base, "region": ["eu"]}), ("país objeto", {**base, "country": {"a": 1}}), ("línea número", {**base, "line": 7}), ("producto null", {**base, "product": None}),
                          ("periodo lista", {**base, "period": ["mes"]}), ("fecha 30-feb", {**base, "period": "custom", "from": "2026-02-30", "to": "2026-03-10"}), ("fecha mes 13", {**base, "period": "custom", "from": "2026-13-01", "to": "2026-12-01"}),
                          ("rango > 400 días", {**base, "period": "custom", "from": "2024-01-01", "to": "2026-01-01"}), ("custom sin fechas", {**base, "period": "custom"}), ("año 1900", {**base, "period": "custom", "from": "1900-01-01", "to": "1900-01-05"}),
                          ("producto no autorizado", {**base, "line": "all", "product": "P-ajeno-1"}), ("scope enorme", {**base, "scope": "x" * 500}), ("context lista", [1, 2]), ("context cadena", "x")):
        try: r_ = v(mal, set(), "x", "demo")[0]
        except Exception as e_: r_ = "EXC %r" % e_
        check("014 contexto hostil rechazado sin excepción: " + etiqueta, r_ is None, r_)
    check("014 producto de catálogo AUTORIZADO aceptado; fuera del conjunto, no", v({**base, "line": "all", "product": "P-ok-1"}, {"P-ok-1"}, "x", "real")[0] is not None and v({**base, "line": "all", "product": "P-ok-2"}, {"P-ok-1"}, "x", "real")[0] is None)
    check("014 ids demo-* solo en modo demo", v({**base, "product": "demo-cosm-1"}, set(), "x", "real")[0] is None and v({**base, "product": "demo-cosm-1"}, set(), "x", "demo")[0] is not None)
    o_ = v({**base, "scope": "cuenta de otro", "mode": "real"}, set(), "cuenta activcore-eu · viewer", "demo")[0]
    check("014 scope y mode los deriva el servidor (lo del cliente se descarta)", o_["scope"] == "cuenta activcore-eu · viewer" and o_["mode"] == "demo", o_)
    # cálculo ponderado en Node (módulo puro)
    nodo = subprocess.run(["node", "-e", """
const D=require('./js/dash7calc.js');const F={line:'all',sub:'all',product:'all',region:'all',country:'all',period:'mes',from:'',to:'',gran:'dia'};
const out={};const b=D.compute(F);out.base=b.neto;out.ratio=b.bruto/b.neto;
let sum=0;D.LINES.forEach(l=>{sum+=D.compute({...F,line:l.id}).neto});out.lines=sum;
let ps=0;D.PRODUCTS.forEach(x=>{ps+=D.compute({...F,line:x.line,product:x.id}).neto});out.prods=ps;
let cs=0;D.REGIONS.forEach(r=>r.countries.forEach(c=>{cs+=D.compute({...F,region:r.id,country:c.id}).neto}));out.countries=cs;
out.anio=D.compute({...F,period:'anio'}).neto/b.neto;out.incomp=D.compute({...F,line:'cosm',product:'demo-agri-1'});
out.inv=D.compute({...F,period:'custom',from:'2026-12-10',to:'2026-12-01'});out.fuera=D.compute({...F,period:'custom',from:'2020-01-01',to:'2020-01-10'});
out.r30=D.compute({...F,period:'custom',from:'2026-11-17',to:'2026-12-16'}).neto;out.ratios=[];
D.LINES.forEach(l=>D.REGIONS.forEach(r=>{const c=D.compute({...F,line:l.id,region:r.id});out.ratios.push(c.bruto/c.neto)}));
out.pct=b.contribPct;out.contrib=b.contrib/b.neto;
console.log(JSON.stringify(out));"""], capture_output=True, text=True, cwd=ROOT, timeout=30)
    o = json.loads(nodo.stdout) if nodo.returncode == 0 else {}
    check("013 node: el módulo de cálculo carga y devuelve el consolidado base", nodo.returncode == 0 and abs(o.get("base", 0) - 41239.67) < 0.01, nodo.stderr[-200:])
    check("013 ponderación: suma de divisiones = consolidado", abs(o["lines"] - o["base"]) < 0.05, o)
    check("013 ponderación: suma de los 15 productos = consolidado", abs(o["prods"] - o["base"]) < 0.1, o)
    check("013 ponderación: suma de países = consolidado", abs(o["countries"] - o["base"]) < 0.1, o)
    check("013 IVA: bruto/neto = 1,21 en consolidado y en todas las combinaciones división×región", abs(o["ratio"] - 1.21) < 0.001 and all(abs(x - 1.21) < 0.002 for x in o["ratios"]), o["ratios"][:3])
    check("013 periodos: año = 12× mes; rango 30 días = mes", abs(o["anio"] - 12) < 0.01 and abs(o["r30"] - o["base"]) < 0.01, (o["anio"], o["r30"]))
    check("013 filtros incompatibles/inválidos → estado vacío explícito (sin cifras)", o["incomp"].get("empty") is True and o["inv"].get("empty") is True and o["inv"].get("error") and o["fuera"].get("empty") is True, (o["incomp"], o["inv"]))
    check("013 el margen ponderado (contribución/neto) es el mismo en el consolidado que el KPI de porcentaje", abs(o["contrib"] * 100 - o["pct"]) < 0.05, (o["contrib"], o["pct"]))
finally:
    if p and p.poll() is None:
        p.terminate()
        try: out = p.communicate(timeout=15)[0]
        except subprocess.TimeoutExpired: p.kill(); out = p.communicate()[0]
        check("el log del servidor no contiene contraseñas ni claves", all(x not in (out or "") for x in (CF.ADMIN_PW, "Visor-Sintetica", "Aprob-Sintetica", KEY)))
    shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
