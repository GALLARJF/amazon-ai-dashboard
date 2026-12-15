"""AHT-PRO-ONBOARDING-006 · el procedimiento debe valer en el MODO EFECTIVO real de Frankfurt (históricamente MFA activo SIN AMAZON_PRO_STAGING=1) y en staging.
Se ejecuta el servidor en ambos modos con datos sintéticos (subproceso por modo: server.py lee el entorno al importar). No introduce STAGING ni otras variables por suposición."""
import base64, http.client, json, os, subprocess, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if len(sys.argv) < 3:
    ok = True
    for modo in ("PRODUCCIONLIKE", "STAGING"):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--modo", modo], capture_output=True, text=True, timeout=250); print(r.stdout, end=""); sys.stderr.write(r.stderr[-600:]); ok &= r.returncode == 0
    sys.path.insert(0, ROOT); from tools import contrastar_entorno as CE
    R = []
    def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
    h = CE.evaluar({"AMAZON_PRO_PUBLIC_HOST": "x.example.com", "AMAZON_PRO_MFA_CONFIG": "SET", "AMAZON_PRO_CONNECTORS": ""})
    check("C1 metadatos 'MFA activo sin STAGING' → modo efectivo producción-like, MFA obligatorio, conectores bloqueados", h["modo_efectivo"].startswith("cloud-PRODUCCION") and h["mfa_obligatorio_ahora"] and h["conectores_bloqueados"])
    check("C2 en ese modo el visor recibe 403 y la restauración por API es viable (avisado)", any("403" in a for a in h["avisos"]) and h["restauracion_api"].startswith("viable"))
    s = CE.evaluar({"AMAZON_PRO_PUBLIC_HOST": "x.example.com", "AMAZON_PRO_STAGING": "1", "AMAZON_PRO_MFA_CONFIG": "SET"})
    check("C3 con STAGING=1 la restauración por API NO es viable (POST bloqueado)", s["restauracion_api"].startswith("NO viable"))
    check("C4 ONBOARDING sin clave maestra → aviso de fail-closed", any("SEED_KEY" in a for a in CE.evaluar({"AMAZON_PRO_PUBLIC_HOST": "x.example.com", "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_MFA_CONFIG": "SET"})["avisos"]))
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "contrastar_entorno.py")], input=json.dumps({"AMAZON_PRO_ADMIN_PASSWORD": "valor-real-inventado"}), capture_output=True, text=True)
    check("C5 la herramienta RECHAZA valores de variables secretas y no los imprime", p.returncode != 0 and "valor-real-inventado" not in p.stdout + p.stderr)
    print("%d/%d comprobaciones de contraste OK" % (sum(R), len(R))); sys.exit(0 if ok and all(R) else 1)
modo = sys.argv[2]
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
_t = [time.time()]; time.time = lambda: _t[0]; time.sleep = lambda x: _t.__setitem__(0, _t[0] + x)
import cloud_fixtures as CF
from backend import auth_policy as AUTH
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); FACT = CF.Factors("admin")
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, **FACT.env())
if modo == "STAGING": os.environ["AMAZON_PRO_STAGING"] = "1"
import server
R = []; M = modo + " "
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + M + n + (" " + str(extra) if extra and not c else ""))
tmp = tempfile.mkdtemp(); app = server.make_server(0, db_path=os.path.join(tmp, "a.db"), admin_password=CF.ADMIN_PW); server.APP["store"].clock = time.time
t = threading.Thread(target=app.serve_forever); t.start()
def rq(m, p, body=None, ck=None, cs=None, raw=False):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); h = {"Host": "demo.example.com", "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if cs: h["X-CSRF-Token"] = cs
    try:
        c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); b = r.read(); hd = {k.lower(): v for k, v in r.getheaders()}
        return r.status, hd, (b if raw else (json.loads(b) if b[:1] in (b"{", b"[") else b))
    finally: c.close()
def libre(): server.APP["login_limit"] = server.LoginLimit(); server.APP["alta_limit"] = server.LoginLimit(); server.APP["alta_limit"].per_account = 20; server.APP["alta_limit"].per_process = 60
def sesion(u, pw, otp):
    libre(); s, h, b = rq("POST", "/api/login", {"username": u, "password": pw, "otp": otp}); return (s, h["set-cookie"].split(";", 1)[0], b["csrf"]) if s == 200 else (s, None, None)
def cod(sec): time.sleep(31); return AUTH.totp(base64.b32decode(sec), int(time.time()) // 30)
try:
    check("el modo efectivo es el esperado (cabecera X-Env %s)" % ("presente" if modo == "STAGING" else "ausente"), (rq("GET", "/healthz")[1].get("x-env") == "staging") == (modo == "STAGING"))
    s, ck, cs = sesion("admin", CF.ADMIN_PW, FACT.code("admin")); check("el administrador entra con contraseña + TOTP", s == 200)
    libre(); rq("POST", "/api/admin/reauth", {"password": CF.ADMIN_PW, "otp": FACT.code("admin")}, ck, cs)
    s, h, b = rq("POST", "/api/admin/invitar", {"username": "mod_t", "role": "viewer"}, ck, cs); tk = b["enlace"].split("#", 1)[1]
    libre(); en = rq("POST", "/api/alta/canjear", {"token": tk})[2]["enroll"]; libre(); sec = rq("POST", "/api/alta/contrasena", {"enroll": en, "password": "Titular-Sintetica-7mK!"})[2]["clave_manual"]
    libre(); check("alta completa con TOTP en este modo", rq("POST", "/api/alta/confirmar", {"enroll": en, "code": cod(sec)})[0] == 200)
    sv, ckv, csv = sesion("mod_t", "Titular-Sintetica-7mK!", cod(sec)); check("el titular entra", sv == 200)
    lect = rq("GET", "/api/eu/overview", ck=ckv)[0]
    check("lectura ejecutiva del viewer: %s" % ("200 (staging)" if modo == "STAGING" else "403 (producción-like, VIEWER_PRODUCCION apagada: comportamiento de diseño)"), lect == (200 if modo == "STAGING" else 403), lect)
    check("el viewer nunca administra", rq("GET", "/api/admin/usuarios", ck=ckv)[0] == 403)
    st_ = rq("GET", "/api/status", ck=ck)[2]; con = st_.get("connectors", [])
    check("conectores: ninguno CONECTADO ni habilitado con AMAZON_PRO_CONNECTORS sin definir", all(not str(c.get("status", "")).startswith(("CONECTADO", "HABILITADO")) for c in con), [c.get("status") for c in con])
    d = rq("GET", "/api/v07/respaldo", ck=ck, raw=True); check("descarga de respaldo por API (admin): 200 y cabecera SHA-256", d[0] == 200 and "x-backup-sha256" in d[1])
    up = rq("POST", "/api/v07/respaldo/subir", {"content_b64_zlib": "x", "sha256": "0" * 64}, ck, cs)[0]
    check("restauración por API: %s" % ("BLOQUEADA en staging (403)" if modo == "STAGING" else "alcanzable (400 por contenido inválido, no 403)"), up == (403 if modo == "STAGING" else 400), up)
    w = rq("POST", "/api/records", {}, ck, cs)[0]
    check("escritura comercial del admin: %s" % ("bloqueada (403)" if modo == "STAGING" else "no bloqueada por staging (≠403)"), (w == 403) == (modo == "STAGING"), w)
finally:
    app.shutdown(); t.join(); app.server_close()
print("%d/%d OK (%s)" % (sum(R), len(R), modo)); sys.exit(0 if all(R) else 1)
