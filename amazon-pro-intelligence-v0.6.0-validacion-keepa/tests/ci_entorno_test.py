"""tools/ci_comprobar_entorno.py: detecta variables prohibidas, aborta, y NUNCA imprime sus valores (centinelas ficticios). Cubre los nombres reales de integración del proyecto."""
import os, subprocess, sys, secrets
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
import ci_comprobar_entorno as CE
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + extra if extra and not c else ""))
limpio = {k: v for k, v in os.environ.items() if not CE.prohibidas({k: v})}
def run(extra):
    return subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ci_comprobar_entorno.py")], env=dict(limpio, **extra), capture_output=True, text=True, timeout=30)
r = run({}); check("entorno limpio: rc=0", r.returncode == 0, r.stdout)
import server
reales = set(server.FORBIDDEN_ENV) | {"AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_SPAPI_OWN_ASINS", "AMAZON_PRO_CONNECTORS", "AMAZON_PRO_ALERT_SMTP_PASSWORD", "AMAZON_PRO_ADMIN_PASSWORD", "KEEPA_KEY"}
check("cubre todos los nombres de FORBIDDEN_ENV del servidor y los secretos de despliegue", all(CE.prohibidas({n: "x"}) == [n] for n in reales), str([n for n in reales if CE.prohibidas({n: "x"}) != [n]]))
cent = {n: "CENTINELA-%s-%d" % (secrets.token_hex(6), i) for i, n in enumerate(sorted(reales))}
todo_ok = True; fugas = []
for n, v in cent.items():
    r = run({n: v}); salida = r.stdout + r.stderr
    if r.returncode != 1 or n not in salida: todo_ok = False
    if v in salida or "CENTINELA" in salida: fugas.append(n)
check("cada variable real de integración con valor centinela: aborta (rc=1) y nombra la variable", todo_ok)
check("ningún valor centinela aparece en stdout/stderr (individual)", not fugas, str(fugas))
r = run(cent); salida = r.stdout + r.stderr
check("todas a la vez: rc=1 y ningún centinela en los logs", r.returncode == 1 and "CENTINELA" not in salida and not any(v in salida for v in cent.values()))
r = run({"amazon_pro_x": "CENTINELA-minusculas", "SMTP_PASS": "CENTINELA-smtp", "AWS_SECRET_ACCESS_KEY": "CENTINELA-aws"}); salida = r.stdout + r.stderr
check("prefijos (minúsculas, SMTP_, AWS_) detectados sin imprimir valores", r.returncode == 1 and "CENTINELA" not in salida)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
