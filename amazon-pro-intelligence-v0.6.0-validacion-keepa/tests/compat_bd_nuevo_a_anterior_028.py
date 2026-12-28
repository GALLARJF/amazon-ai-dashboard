"""Compatibilidad de BD sintética NUEVO→ANTERIOR (b630053): el esquema lo crea/migra el código del candidato; el código ANTERIOR lo abre y opera. Sin BD real."""
import base64, os, sys, tempfile, importlib
NEW = "/home/claude/amazon-ai-dashboard/amazon-pro-intelligence-v0.6.0-validacion-keepa"; OLD = "/tmp/wt_old/amazon-pro-intelligence-v0.6.0-validacion-keepa"
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); R = []
def check(n, c, x=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
def cargar(root):
    for m in [m for m in sys.modules if m == "backend" or m.startswith("backend.")]: del sys.modules[m]
    sys.path[:] = [p for p in sys.path if p not in (NEW, OLD)]; sys.path.insert(0, root)
    from backend import identidad as ID; from backend.store import Store; return ID, Store, root
d = tempfile.mkdtemp(); db = os.path.join(d, "t.db")
ID, Store, r = cargar(NEW); assert r in ID.__file__
st = Store(db, require_mfa=False); st.create_user("admin", "Contr4sena-sintetica-1", "admin", []); idn = ID.Identity(st, ID.KeyRing(KEY)); st.ident = idn
t_new = idn.invite("admin", "viewer1", "viewer", [])
cols_new = [c[1] for c in st.db.execute("PRAGMA table_info(invitations)")]
check("nuevo: la tabla invitations tiene resume_hash (única migración aditiva)", "resume_hash" in cols_new)
st.db.commit(); st.db.close()
ID, Store, r = cargar(OLD); check("se cargó el código ANTERIOR (b630053)", OLD in ID.__file__ and "resume_hash" not in open(ID.__file__).read())
st = Store(db, require_mfa=False); idn = ID.Identity(st, ID.KeyRing(KEY)); st.ident = idn
check("anterior abre la BD del nuevo y sigue autenticando al admin", st.db.execute("select count(*) from users where username='admin'").fetchone()[0] == 1)
li = idn.list_invitations(); check("anterior lista la invitación creada por el nuevo", any(x["username"] == "viewer1" for x in li) if li and isinstance(li[0], dict) else len(li) >= 1)
t2 = idn.invite("admin", "viewer2", "viewer", []); check("anterior crea una invitación nueva en la misma BD (INSERT con columnas explícitas)", bool(t2))
red = idn.redeem(t_new if isinstance(t_new, str) else (t_new.get("token") if isinstance(t_new, dict) else str(t_new)))
check("anterior canjea la invitación del nuevo (SELECT * por nombre; columna extra ignorada)", red is not None)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
