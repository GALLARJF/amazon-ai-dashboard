"""AHT-PRO-ONBOARDING-008 · DEMO AISLADA (STAGING=1 + MFA + ONBOARDING) con ROLLBACK PROBADO, todo sintético.
Fases en procesos separados sobre la misma BD (el servidor lee el entorno al importar):
 0 base: arranque STAGING sin onboarding y COPIA verificada (respaldo100) = «respaldo previo»
 1 demo: ONBOARDING activo; el admin invita a un visor, alta con TOTP, el visor lee la lista cerrada y NO escribe; el admin tampoco escribe (staging)
 2 rollback A (quitar ONBOARDING, misma BD): rutas de identidad desaparecen, el admin sigue entrando, el visor creado deja de entrar (fail-closed)
 3 rollback B (restaurar el respaldo previo): el visor ya no existe, la cadena de auditoría verifica, el admin entra
 4 de nuevo demo sobre el estado restaurado (el procedimiento es repetible)."""
import base64, http.client, json, os, shutil, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PW_V = "Titular-Sintetica-7mK!"
if len(sys.argv) < 3:
    d = tempfile.mkdtemp(prefix="aht_demo_"); ok = True
    try:
        for fase in "01234":
            r = subprocess.run([sys.executable, os.path.abspath(__file__), "--fase", fase, d], capture_output=True, text=True, timeout=280, encoding="utf-8", errors="replace")
            print("\n".join(l for l in r.stdout.splitlines() if not l.startswith('{"event')), flush=True); ok &= r.returncode == 0
            if r.returncode: sys.stderr.write(r.stderr[-800:])
    finally: shutil.rmtree(d, ignore_errors=True)
    y = open(os.path.join(ROOT, "render.demo-aislada.yaml"), encoding="utf-8").read(); import re
    def chk(n, c): global ok; ok &= bool(c); print(("OK   " if c else "FAIL ") + "PLANTILLA " + n, flush=True)
    chk("servicio y disco NUEVOS (no Frankfurt ni producción)", "name: amazon-pro-intelligence-demo" in y and "datos-demo" in y and "amazon-pro-intelligence-staging" not in y and "name: amazon-pro-intelligence\n" not in y)
    chk("autoDeploy false y rama candidata independiente", "autoDeploy: false" in y and "branch: candidate/onboarding-demo-008" in y)
    chk("STAGING=1 y ONBOARDING=1; conectores vacíos; IA/Keepa/worker apagados", all(x in y for x in ('key: AMAZON_PRO_STAGING\n        value: "1"', 'key: AMAZON_PRO_ONBOARDING\n        value: "1"', 'key: AMAZON_PRO_CONNECTORS\n        value: ""', 'key: AMAZON_PRO_AI_ENABLE\n        value: "0"', 'key: AMAZON_PRO_KEEPA_ENABLE\n        value: "0"')))
    chk("secretos solo como sync:false (sin valores)", len(re.findall(r"key: AMAZON_PRO_(ADMIN_PASSWORD|MFA_CONFIG|SEED_KEY)", y)) == 3 and y.count("sync: false") == 3)
    chk("no define variables prohibidas ni VIEWER_PRODUCCION como clave", not re.search(r"key: (KEEPA_API_KEY|OPENAI|ANTHROPIC|AMAZON_PRO_(SPAPI|ADS|LIVE|VIEWER_PRODUCCION))", y))
    sys.exit(0 if ok else 1)
fase, D = int(sys.argv[2]), sys.argv[3]
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
_t = [time.time() + fase * 4000]; time.time = lambda: _t[0]; time.sleep = lambda x: _t.__setitem__(0, _t[0] + x)
import cloud_fixtures as CF
from backend import auth_policy as AUTH
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
FACT = CF.Factors("admin"); KEY = "v1:" + base64.b64encode(bytes(range(32))).decode()
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_CONNECTORS="", **FACT.env())
if fase in (1, 4): os.environ.update(AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY)
import server
from backend import respaldo100
DB = os.path.join(D, "demo.db"); PRE = os.path.join(D, "previo"); SEC = os.path.join(D, "sec.json")
R = []; M = "F%d " % fase
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + M + n + (" " + str(extra) if extra and not c else ""), flush=True)
if fase == 3:   # restauración del respaldo previo ANTES de arrancar (como haría el operador con el servicio parado)
    cp = [f for f in os.listdir(PRE) if f.endswith(".db")][0]
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(DB + ext): os.remove(DB + ext)
    shutil.copyfile(os.path.join(PRE, cp), DB)
app = server.make_server(0, db_path=DB, admin_password=CF.ADMIN_PW); server.APP["store"].clock = time.time
t = threading.Thread(target=app.serve_forever); t.start()
def rq(m, p, body=None, ck=None, cs=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); h = {"Host": "demo.example.com", "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if cs: h["X-CSRF-Token"] = cs
    try:
        c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); b = r.read(); hd = {k.lower(): v for k, v in r.getheaders()}
        return r.status, hd, (json.loads(b) if b[:1] in (b"{", b"[") else b)
    finally: c.close()
def libre(): server.APP["login_limit"] = server.LoginLimit(); server.APP["alta_limit"] = server.LoginLimit(); server.APP["alta_limit"].per_account = 20; server.APP["alta_limit"].per_process = 60
def sesion(u, pw, otp):
    libre(); s, h, b = rq("POST", "/api/login", {"username": u, "password": pw, "otp": otp}); return (s, h["set-cookie"].split(";", 1)[0], b["csrf"]) if s == 200 else (s, None, None)
def cod(sec): time.sleep(31); return AUTH.totp(base64.b32decode(sec), int(time.time()) // 30)
try:
    s, ck, cs = sesion("admin", CF.ADMIN_PW, FACT.code("admin")); admin_ok = s == 200
    if fase == 0:
        check("base STAGING (sin onboarding): el admin entra con MFA", admin_ok)
        check("/alta no existe sin ONBOARDING", rq("GET", "/alta")[0] in (404, 403))
        server.APP["store"].db.commit(); os.makedirs(PRE, exist_ok=True); r = respaldo100.respaldar(DB, PRE)
        check("respaldo previo verificado (integridad + cadena de auditoría)", r.get("ok", True) is not False and respaldo100.verificar([os.path.join(PRE, f) for f in os.listdir(PRE) if f.endswith(".db")][0])["ok"], r)
    elif fase in (1, 4):
        check("demo: el admin entra con MFA", admin_ok)
        libre(); rq("POST", "/api/admin/reauth", {"password": CF.ADMIN_PW, "otp": FACT.code("admin")}, ck, cs)
        s, h, b = rq("POST", "/api/admin/invitar", {"username": "demo_v", "role": "viewer"}, ck, cs); check("el admin invita a un visor", s == 200, s)
        tk = b["enlace"].split("#", 1)[1]; libre(); en = rq("POST", "/api/alta/canjear", {"token": tk})[2]["enroll"]; libre()
        sec = rq("POST", "/api/alta/contrasena", {"enroll": en, "password": PW_V})[2]["clave_manual"]; libre()
        check("alta del visor con TOTP", rq("POST", "/api/alta/confirmar", {"enroll": en, "code": cod(sec)})[0] == 200)
        json.dump({"sec": sec}, open(SEC, "w"))
        sv, ckv, csv = sesion("demo_v", PW_V, cod(sec)); check("el visor entra con MFA", sv == 200)
        check("el visor lee la lista cerrada (200)", rq("GET", "/api/eu/overview", ck=ckv)[0] == 200)
        for r_ in ("/api/records", "/api/admin/invitar", "/api/v07/respaldo/subir"): check("el visor NO escribe en %s" % r_, rq("POST", r_, {}, ckv, csv)[0] in (403, 404))
        for r_ in ("/api/v07/respaldo", "/api/admin/usuarios", "/api/keepa/status"): check("el visor NO lee %s" % r_, rq("GET", r_, ck=ckv)[0] in (403, 404))
        check("el admin NO escribe en staging (POST comercial 403)", rq("POST", "/api/records", {}, ck, cs)[0] == 403)
        check("respaldo por API (GET admin) disponible para el procedimiento", rq("GET", "/api/v07/respaldo", ck=ck)[0] == 200)
        con = rq("GET", "/api/status", ck=ck)[2].get("connectors", []); check("conectores no habilitados", all(not str(c.get("status", "")).startswith(("CONECTADO", "HABILITADO")) for c in con))
    elif fase == 2:
        sec = json.load(open(SEC))["sec"]
        check("ROLLBACK A (sin ONBOARDING, misma BD): el admin sigue entrando", admin_ok)
        check("las rutas de alta/administración de identidad desaparecen", rq("GET", "/alta")[0] in (404, 403) and rq("POST", "/api/alta/canjear", {"token": "x" * 40})[0] in (404, 403, 405))
        sv, _, _ = sesion("demo_v", PW_V, cod(sec)); check("el visor creado en la demo NO entra (fail-closed, sin factor legible)", sv in (401, 403), sv)
    elif fase == 3:
        sec = json.load(open(SEC))["sec"]
        check("ROLLBACK B (respaldo previo restaurado): el admin entra", admin_ok)
        sv, _, _ = sesion("demo_v", PW_V, cod(sec)); check("el visor de la demo ya no existe tras restaurar", sv in (401, 403), sv)
        check("cadena de auditoría íntegra tras restaurar", respaldo100.verificar(DB)["ok"])
    if fase == 4: check("el procedimiento es repetible tras el rollback (alta de nuevo OK)", all(R))
finally:
    app.shutdown(); t.join(); app.server_close()
print("%d/%d OK (fase %d)" % (sum(R), len(R), fase)); sys.exit(0 if all(R) else 1)
