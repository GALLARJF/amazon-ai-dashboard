"""Backup restaurable + compatibilidad de datos en ROLLBACK (candidato integrado vs. código de STAGING anterior aht-finalizacion-fase4).
Uso: ROLLBACK_OLD_ROOT=/ruta/al/arbol/anterior python3 tests/rollback_compat_test.py  (si no existe, se omite con aviso y rc=0 SOLO la parte entre versiones)."""
import json, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OLD = os.environ.get("ROLLBACK_OLD_ROOT", "")
R = []
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
CODE = r'''
import sys, json, os
root, db, op = sys.argv[1:4]; sys.path.insert(0, root)
from backend.store import Store
from backend import respaldo100 as RB
s = Store(db)
if op == "seed":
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
if OLD and os.path.isdir(OLD):
    o2 = run(OLD, db2, "read"); check("ROLLBACK: el código anterior (STAGING actual) lee la BD escrita por el candidato, incl. filas bench7_run, sin romper", o2["product"] == ["p1"] and o2["plan"] == ["pl1"] and o2["integridad"]["ok"], o2)
    dbo = os.path.join(t, "vieja.db"); run(OLD, dbo, "seed"); o3 = run(ROOT, dbo, "read")
    check("ACTUALIZACIÓN: el candidato lee la BD creada por el código anterior", o3["product"] == ["p1"] and o3["plan"] == ["pl1"] and o3["integridad"]["ok"], o3)
else: print("AVISO: ROLLBACK_OLD_ROOT no definido; se omiten las 2 comprobaciones entre versiones")
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
