"""Arranque cloud fail-closed: una configuración pública incompleta o insegura no abre el puerto; los modos legítimos arrancan. Datos y TOTP sintéticos; sin red externa."""
import http.client, json, os, socket, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
from backend import arranque as ARR
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
F = CF.Factors("admin"); MFA = F.config()
BASE = {k: v for k, v in os.environ.items() if not k.startswith(("AMAZON_PRO", "RENDER", "KEEPA", "OPENAI"))}
def ev(**kw): return ARR.evaluar(dict(BASE, **kw))
# ---- función pura ----
check("local legítimo (sin variables): aceptable", ev() == [])
check("local con bind 127.0.0.1 / localhost / ::1: aceptable", all(ev(AMAZON_PRO_BIND=b) == [] for b in ("127.0.0.1", "localhost", "::1")))
check("bind 0.0.0.0 SIN PUBLIC_HOST: rechazado", "BIND_PUBLICO_SIN_HOST" in ev(AMAZON_PRO_BIND="0.0.0.0"))
check("bind de interfaz concreta (192.168.1.5) sin PUBLIC_HOST: rechazado", "BIND_PUBLICO_SIN_HOST" in ev(AMAZON_PRO_BIND="192.168.1.5"))
check("entorno Render (RENDER=true) sin hostname: rechazado", "RENDER_SIN_HOSTNAME" in ev(RENDER="true"))
check("Render con servicio pero sin hostname: rechazado", "RENDER_SIN_HOSTNAME" in ev(RENDER_SERVICE_ID="srv-x"))
check("staging declarado sin configuración cloud: rechazado", "STAGING_SIN_CLOUD" in ev(AMAZON_PRO_STAGING="1"))
check("PUBLIC_HOST definido pero vacío / solo espacios: rechazado", all("HOSTNAME_VACIO_DEFINIDO" in ev(AMAZON_PRO_PUBLIC_HOST=v) for v in ("", "   ")))
for malo in ("https://demo.example.com", "demo.example.com:443", "demo.example.com/ruta", "demo example.com", "sinpunto", "-a.example.com", "a..example.com", "demo.example.com.", "dem_o.example.com", "x"):
    check("hostname inválido %r: rechazado" % malo, "HOSTNAME_INVALIDO" in ev(AMAZON_PRO_PUBLIC_HOST=malo, AMAZON_PRO_MFA_CONFIG=MFA))
check("MFA ausente en cloud de producción: rechazado", "MFA_AUSENTE" in ev(AMAZON_PRO_PUBLIC_HOST="demo.example.com"))
check("MFA vacío ('', '{}', espacios): rechazado", all("MFA_VACIO" in ev(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_MFA_CONFIG=v) for v in ("", "{}", "  ")))
check("MFA inválido (no JSON, base32 mal, corto): rechazado", all("MFA_INVALIDO" in ev(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_MFA_CONFIG=v) for v in ("no-json", "[]", json.dumps({"admin": "AAAA"}), json.dumps({"admin": "NO-ES-BASE32-NO-ES-BASE32-NO-ES-"}))))
otro = CF.Factors("sergio").config()
check("MFA sin factor para admin: rechazado", "MFA_SIN_ADMIN" in ev(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_MFA_CONFIG=otro))
check("cloud de producción válido (host + MFA con admin): aceptable", ev(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="0.0.0.0", AMAZON_PRO_MFA_CONFIG=MFA) == [])
check("Render con RENDER_EXTERNAL_HOSTNAME válido + MFA: aceptable", ev(RENDER="true", RENDER_EXTERNAL_HOSTNAME="app.onrender.com", AMAZON_PRO_BIND="0.0.0.0", AMAZON_PRO_MFA_CONFIG=MFA) == [])
check("staging con host (sin MFA): aceptable", ev(AMAZON_PRO_STAGING="1", AMAZON_PRO_PUBLIC_HOST="stg.example.com", AMAZON_PRO_BIND="0.0.0.0") == [])
check("los mensajes no contienen valores de variables", all("example.com" not in m and MFA not in m for m in ARR.MENSAJES.values()))
# ---- arranque real (subproceso): rechazo ANTES de abrir el puerto ----
def libre():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def lanzar(env, esperar=6):
    d = tempfile.mkdtemp(); port = libre()
    e = dict(BASE, AMAZON_PRO_DB=os.path.join(d, "x.db"), AMAZON_PRO_NO_WORKER="1", PYTHONUNBUFFERED="1", **env)
    p = subprocess.Popen([sys.executable, "server.py", str(port)], cwd=ROOT, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.time(); abierto = False
    while time.time() - t0 < esperar:
        if p.poll() is not None: break
        try: socket.create_connection(("127.0.0.1", port), timeout=0.3).close(); abierto = True; break
        except OSError: time.sleep(0.2)
    return p, port, abierto
SECRETO = "Clave-Sintetica-9x7Q!"
for nombre, env in (("bind 0.0.0.0 sin PUBLIC_HOST", {"AMAZON_PRO_BIND": "0.0.0.0"}), ("RENDER=true sin hostname", {"RENDER": "true", "AMAZON_PRO_BIND": "0.0.0.0"}), ("staging sin cloud", {"AMAZON_PRO_STAGING": "1"}),
                    ("PUBLIC_HOST vacío", {"AMAZON_PRO_PUBLIC_HOST": ""}), ("hostname inválido", {"AMAZON_PRO_PUBLIC_HOST": "https://x.example.com", "AMAZON_PRO_ADMIN_PASSWORD": SECRETO, "AMAZON_PRO_MFA_CONFIG": MFA}),
                    ("cloud sin MFA", {"AMAZON_PRO_PUBLIC_HOST": "demo.example.com", "AMAZON_PRO_ADMIN_PASSWORD": SECRETO}), ("cloud con MFA vacío", {"AMAZON_PRO_PUBLIC_HOST": "demo.example.com", "AMAZON_PRO_ADMIN_PASSWORD": SECRETO, "AMAZON_PRO_MFA_CONFIG": "{}"}),
                    ("cloud con MFA inválido", {"AMAZON_PRO_PUBLIC_HOST": "demo.example.com", "AMAZON_PRO_ADMIN_PASSWORD": SECRETO, "AMAZON_PRO_MFA_CONFIG": "no-json"})):
    p, port, abierto = lanzar(env)
    try: out = p.communicate(timeout=10)[0]
    except subprocess.TimeoutExpired: p.kill(); out = p.communicate()[0]
    check("arranque rechazado (%s): salida distinta de 0, puerto NUNCA abierto, sin valores en el mensaje" % nombre, p.returncode not in (0, None) and not abierto and "ARRANQUE RECHAZADO" in out and SECRETO not in out and MFA not in out, "rc=%s abierto=%s" % (p.returncode, abierto))
def vivo(env, nombre, host=None):
    p, port, abierto = lanzar(env, 20)
    try:
        ok = abierto and p.poll() is None
        if ok and host:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5); c.request("GET", "/healthz", headers={"Host": host, "X-Forwarded-Proto": "https"}); ok = c.getresponse().status == 200
        check("arranque legítimo (%s): abre el puerto" % nombre, ok, p.poll())
    finally: p.kill(); p.communicate()
vivo({}, "local, loopback")
vivo({"AMAZON_PRO_PUBLIC_HOST": "demo.example.com", "AMAZON_PRO_BIND": "127.0.0.1", "AMAZON_PRO_ADMIN_PASSWORD": SECRETO, "AMAZON_PRO_MFA_CONFIG": MFA}, "cloud producción con MFA", "demo.example.com")
vivo({"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_PUBLIC_HOST": "stg.example.com", "AMAZON_PRO_ADMIN_PASSWORD": SECRETO}, "staging con host", "stg.example.com")
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
