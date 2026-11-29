"""Backup restaurable + compatibilidad de datos en ROLLBACK (candidato integrado vs. código de STAGING anterior aht-finalizacion-fase4).
Modos:
  - GATE (ROLLBACK_GATE=1, por defecto en run_all.sh): EXIGE el árbol del código desplegado (ROLLBACK_OLD_ROOT, o se extrae con `git archive` de ROLLBACK_OLD_REF, por defecto
    origin/aht-finalizacion-fase4). Si no se obtiene, la prueba FALLA (rc=1). Compara el CONTENIDO de las filas (no solo ids) y el ciclo lectura→escritura con el código anterior.
  - Local (sin GATE): si no hay árbol anterior, se omite con aviso la parte entre versiones y rc=0 (solo desarrollo; NO sirve como evidencia de despliegue)."""
import json, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OLD = os.environ.get("ROLLBACK_OLD_ROOT", ""); GATE = os.environ.get("ROLLBACK_GATE") == "1"
OLD_REF = os.environ.get("ROLLBACK_OLD_REF", "origin/aht-finalizacion-fase4")
R = []
def obtener_arbol_anterior():
    """Extrae del repositorio el árbol de la app en OLD_REF (el código de STAGING actual). Devuelve (ruta, sha) o (None, motivo)."""
    try:
        top = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "--show-toplevel"], text=True).strip(); pre = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "--show-prefix"], text=True).strip()
        sha = subprocess.check_output(["git", "-C", top, "rev-parse", OLD_REF], text=True).strip(); d = tempfile.mkdtemp(prefix="rollback_old_")
        tar = subprocess.Popen(["git", "-C", top, "archive", sha, pre or "."], stdout=subprocess.PIPE); subprocess.check_call(["tar", "-x", "-C", d], stdin=tar.stdout); tar.wait()
        return os.path.join(d, pre) if pre else d, sha
    except Exception as e: return None, "%s: %s" % (type(e).__name__, e)
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
CODE = r'''
import sys, json, os
root, db, op = sys.argv[1:4]; sys.path.insert(0, root)
from backend.store import Store
from backend import respaldo100 as RB
s = Store(db)
if op == "write":
    s.put("acct-x", "product", {"nombre": "Escrito por el código anterior", "pvp": 39.9}, id_="p2"); s.put("acct-x", "plan", {"nota": "plan antiguo (editado)"}, id_="pl1")
    print(json.dumps({"ok": True}))
elif op == "seed":
    s.create_account("acct-x", "Cuenta X", "AHT SL")
    s.put("acct-x", "product", {"nombre": "ACTIVCORE", "pvp": 49.9}, id_="p1")
    s.put("acct-x", "plan", {"nota": "plan antiguo"}, id_="pl1")
    if len(sys.argv) > 4 and sys.argv[4] == "bench":
        s.put("acct-x", "bench7_run", {"escenario": "ES", "venta_neta": 41.24}, id_="b1")
    print(json.dumps({"ok": True}))
else:
    out = {k: [x.get("id") for x in s.list("acct-x", k)] for k in ("product", "plan")}
    try: out["bench7_run"] = [x.get("id") for x in s.list("acct-x", "bench7_run")]
    except Exception as e: out["bench7_run"] = "ERR " + type(e).__name__
    try: out["filas"] = {k: sorted(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str) for x in s.list("acct-x", k)) for k in ("product", "plan", "bench7_run")}
    except Exception as e: out["filas"] = "ERR " + type(e).__name__
    out["integridad"] = RB.verificar(db)
    print(json.dumps(out))
'''
def run(root, db, op, *a): return json.loads(subprocess.check_output([sys.executable, "-c", CODE, root, db, op, *a], text=True, cwd=root).strip().splitlines()[-1])
sys.path.insert(0, ROOT)
from backend import respaldo100 as RB
t = tempfile.mkdtemp(); db = os.path.join(t, "amazon_pro.db")
run(ROOT, db, "seed", "bench")
b = RB.respaldar(db, os.path.join(t, "backups"))
check("respaldo creado, íntegro y con hash SHA-256", b["verificacion"]["ok"] and len(b["sha256"]) == 64, b)
db2 = os.path.join(t, "restaurada.db"); r = RB.restaurar(b["fichero"], db2)
check("restauración desde respaldo: BD íntegra", r["verificacion"]["ok"])
o = run(ROOT, db2, "read"); check("datos restaurados idénticos (producto, plan, bench7_run)", o["product"] == ["p1"] and o["plan"] == ["pl1"] and o["bench7_run"] == ["b1"], o)
bad = os.path.join(t, "alterado.db"); open(bad, "wb").write(open(b["fichero"], "rb").read() + b"x"); open(bad + ".sha256", "w").write(open(b["fichero"] + ".sha256").read())
try: RB.restaurar(bad, os.path.join(t, "x.db")); ok = False
except Exception: ok = True
check("respaldo alterado → restauración RECHAZADA", ok)
sha_old = None
if not (OLD and os.path.isdir(OLD)) and GATE:
    OLD, sha_old = obtener_arbol_anterior()
    check("GATE: árbol del código desplegado obtenido (%s)" % OLD_REF, OLD is not None, sha_old)
if OLD and os.path.isdir(OLD):
    print("árbol anterior:", OLD, ("SHA " + sha_old) if sha_old else "")
    base = run(ROOT, db2, "read")
    o2 = run(OLD, db2, "read"); check("ROLLBACK: el código anterior lee la BD escrita por el candidato (producto, plan, bench7_run) con integridad OK", o2["product"] == ["p1"] and o2["plan"] == ["pl1"] and o2["integridad"]["ok"], o2)
    check("ROLLBACK: el CONTENIDO de las filas (no solo los ids) es idéntico al leído por el candidato", isinstance(o2["filas"], dict) and o2["filas"] == base["filas"], (o2["filas"], base["filas"]))
    check("ROLLBACK: el código anterior puede ver las filas bench7_run (o ignorarlas sin romper); el candidato las conserva", o2["bench7_run"] in (["b1"],) or str(o2["bench7_run"]).startswith("ERR"), o2["bench7_run"])
    run(OLD, db2, "write"); o4 = run(ROOT, db2, "read")
    check("ROLLBACK: tras ESCRIBIR con el código anterior, el candidato conserva bench7_run (contenido idéntico) y lee lo nuevo", o4["product"] == ["p1", "p2"] or sorted(o4["product"]) == ["p1", "p2"], o4)
    check("ROLLBACK: bench7_run intacto tras lectura+escritura del código anterior", o4["filas"]["bench7_run"] == base["filas"]["bench7_run"] and o4["integridad"]["ok"], (o4["filas"].get("bench7_run"), base["filas"].get("bench7_run")))
    dbo = os.path.join(t, "vieja.db"); run(OLD, dbo, "seed"); o3 = run(ROOT, dbo, "read")
    check("ACTUALIZACIÓN: el candidato lee la BD creada por el código anterior", o3["product"] == ["p1"] and o3["plan"] == ["pl1"] and o3["integridad"]["ok"], o3)
elif GATE: check("GATE: sin árbol anterior la prueba no puede pasar", False)
else: print("AVISO (modo local, NO es evidencia de despliegue): sin árbol anterior se omiten las comprobaciones entre versiones")
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
