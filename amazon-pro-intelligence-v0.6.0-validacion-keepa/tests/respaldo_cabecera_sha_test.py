"""Respaldo remoto: la cabecera X-Backup-SHA256 se busca SIN distinguir mayúsculas (proxy/HTTP2 las reenvía en minúscula),
pero la verificación NO se relaja: cabecera ausente, hash inválido/discrepante o bytes alterados siguen rechazándose y no se guarda nada.
Sesión simulada con BD sintética (sin red, sin credenciales, sin datos reales)."""
import hashlib, os, shutil, sqlite3, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
import respaldo_remoto as RR
from backend.store import Store
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + extra if extra else ""))
tmp = tempfile.mkdtemp(); os.chmod(tmp, 0o700); os.umask(0o077)
DB = os.path.join(tmp, "srv.db")
st = Store(DB, require_mfa=False); st.create_user("admin", CF.ADMIN_PW, "admin", []); st.create_account("acc1", "Cuenta sintética", "Entidad sintética"); st.login("admin", CF.ADMIN_PW); st.db.commit(); st.db.close()
DATOS = open(DB, "rb").read(); SHA = hashlib.sha256(DATOS).hexdigest()
class Falsa:
    def __init__(s, cab, datos=DATOS, code=200): s.cab, s.datos, s.code = cab, datos, code
    def pedir(s, m, p, body=None): return s.code, s.datos, dict(s.cab)
def intento(nombre, cab, datos=DATOS):
    d = tempfile.mkdtemp(dir=tmp); os.chmod(d, 0o700)
    try: r = RR.descargar(Falsa(cab, datos), d); return ("ok", r, os.listdir(d))
    except SystemExit as e: return ("rechazo", str(e), os.listdir(d))
for nombre, cab in (("canónica", {"X-Backup-SHA256": SHA}), ("minúscula (proxy/HTTP2)", {"x-backup-sha256": SHA}), ("mixta", {"X-BACKUP-sha256": SHA}), ("hash en mayúsculas", {"x-backup-sha256": SHA.upper()}), ("con espacios", {"x-backup-sha256": " %s " % SHA})):
    t, r, f = intento(nombre, cab)
    check("A cabecera %s + bytes íntegros ⇒ descarga válida y sin sesiones" % nombre, t == "ok" and r["sesiones_purgadas"] is True and r["sha256_servidor"] == SHA and len(f) == 2, "" if t == "ok" else str(r))
t, r, f = intento("ausente", {})
check("B cabecera ausente ⇒ RECHAZO explícito y nada guardado", t == "rechazo" and "falta la cabecera" in r and f == [])
t, r, f = intento("vacía", {"x-backup-sha256": ""})
check("B2 cabecera vacía ⇒ rechazo", t == "rechazo" and f == [])
t, r, f = intento("otra", {"x-backup-sha256": "0" * 64})
check("C hash discrepante (formato válido) ⇒ «hash distinto», nada guardado", t == "rechazo" and "hash distinto" in r and f == [])
for malo in ("zz", SHA[:-1], SHA + "0", "no es hex" * 8):
    t, r, f = intento("inválido", {"X-Backup-SHA256": malo})
    check("C2 hash con formato inválido (%d car.) ⇒ rechazo, nada guardado" % len(malo), t == "rechazo" and f == [])
alterado = bytearray(DATOS); alterado[600] ^= 1
t, r, f = intento("bytes alterados", {"x-backup-sha256": SHA}, bytes(alterado))
check("D bytes alterados con cabecera correcta ⇒ «hash distinto», nada guardado (la verificación NO se relajó)", t == "rechazo" and "hash distinto" in r and f == [])
t, r, f = intento("403", {})
class F403(Falsa):
    def pedir(s, m, p, body=None): return 403, b"x", {}
try: RR.descargar(F403({}), tmp); ok = False
except SystemExit as e: ok = "rechazó" in str(e)
check("E respuesta no 200 ⇒ rechazo", ok)
shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
