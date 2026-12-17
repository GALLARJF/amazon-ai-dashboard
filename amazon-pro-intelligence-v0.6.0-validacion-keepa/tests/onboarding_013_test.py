"""AHT-PRO-013 · M2: ciclo de vida del alta y recuperación segura de un alta interrumpida. TODO SINTÉTICO, reloj simulado, sin red.
Ejecutar: python tests/onboarding_013_test.py"""
import base64, os, sys, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
_t = [1_900_000_000.0]
time.time = lambda: _t[0]
def avanza(x): _t[0] += x
time.sleep = avanza
from backend import auth_policy as AUTH, identidad as ID
from backend.store import Store
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode()
R = []; _out = sys.stdout
def check(n, c, extra=""):
    R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + ((" " + str(extra)) if extra and not c else "") + "\n"); _out.flush()
PW = "Titular-Sintetica-7mK!"
def code(sec): return AUTH.totp(base64.b32decode(sec), int(_t[0]) // 30)
def nuevo():
    st = Store(":memory:", require_mfa=True, clock=time.time); st.clock = time.time
    idn = ID.Identity(st, ID.KeyRing(KEY)); st.ident = idn; return st, idn
def err(f, *a):
    try: f(*a); return None
    except ID.IdentityError as e: return str(e)
def inv(st, u): return st.db.execute("SELECT * FROM invitations WHERE username=? ORDER BY id DESC", (u,)).fetchone()
def estado(idn, u): return next((r["state"] for r in idn.list_invitations() if r["username"] == u), None)   # la lista viene de más nueva a más antigua

st, idn = nuevo()
# 1. Abandono tras canjear: la ventana de alta caduca pero la invitación sigue en vigor → pendiente (reanudable), sin secretos
tok = idn.invite("admin", "ab_t", "viewer", [], 72); d = idn.redeem2(tok)
check("1.1 canje: estado en_curso y ventana de alta de 30 min", estado(idn, "ab_t") == "en_curso" and d["enroll_ttl"] == 30 * 60 and d["resumed"] is False)
uri, sec = idn.set_password(d["enroll"], PW)
avanza(ID.ENROLL_TTL + 5)
check("1.2 abandono (no confirmado): sigue «canjeada» (en_curso, interrumpida), NO vuelve a pendiente ni a expirada", estado(idn, "ab_t") == "en_curso" and next(x for x in idn.list_invitations() if x["username"] == "ab_t")["interrumpida"] is True)
r = inv(st, "ab_t")
check("1.3 sin secretos reutilizables tras el abandono (sesión, hash, semilla)", r["enroll_hash"] is None and r["pw_hash"] is None and r["seed_ct"] is None and r["pw_sets"] == 1)
check("1.4 la sesión de alta abandonada ya no sirve", err(idn.confirm, d["enroll"], code(sec)) is not None and st.db.execute("SELECT 1 FROM users WHERE username='ab_t'").fetchone() is None)
# 2. Reanudación con el MISMO enlace (recarga / otro día): sesión nueva, hay que fijar contraseña y escanear de nuevo
check("2.0 el enlace solo (sin credencial del dispositivo) NO reanuda: pide reemisión", "reemita" in (err(idn.redeem2, tok) or "") and "reemita" in (err(idn.redeem2, tok, "x" * 43) or ""))
d2 = idn.redeem2(tok, d["resume"])
check("2.1 enlace + credencial privada del dispositivo reanuda: sesión nueva y resumed=True", d2["enroll"] != d["enroll"] and d2["resumed"] is True and d2["resume"] == d["resume"])
check("2.1b el servidor no guarda la credencial en claro", inv(st, "ab_t")["resume_hash"] not in (None, d["resume"]))
check("2.2 reanudar NO re-muestra el QR ni la semilla (falta fijar la contraseña)", "contraseña" in (err(idn.current_enrollment, d2["enroll"]) or ""))
uri2, sec2 = idn.set_password(d2["enroll"], PW)
check("2.3 la semilla nueva es distinta de la anterior (no se reutiliza material)", sec2 != sec)
check("2.4 el contador de intentos de contraseña se conserva (abandonar no regala intentos)", inv(st, "ab_t")["pw_sets"] == 2)
# 3. Dos dispositivos: el segundo canje invalida la sesión del primero
tok3 = idn.invite("admin", "dos_t", "viewer", [], 72); a = idn.redeem2(tok3); _, sa = idn.set_password(a["enroll"], PW); b = idn.redeem2(tok3, a["resume"])
check("3.1 mismo dispositivo recarga (2 pestañas): la sesión de la primera queda invalidada", err(idn.set_password, a["enroll"], PW) is not None and err(idn.confirm, a["enroll"], code(sa)) is not None)
_, sb = idn.set_password(b["enroll"], PW)
check("3.2 solo la última sesión puede terminar el alta", err(idn.confirm, a["enroll"], code(sb)) is not None and idn.confirm(b["enroll"], code(sb)) == ("dos_t", "viewer"))
# 4. Enlace activado: no se reutiliza y el motivo es claro
check("4.1 enlace ya activado: no se puede canjear, mensaje claro", "activada" in (err(idn.redeem2, tok3) or "") and estado(idn, "dos_t") == "consumida")
# 5. Caducidad real de la invitación
tok5 = idn.invite("admin", "cad5_t", "viewer", [], 1); idn.redeem2(tok5); avanza(3601)
check("5.1 invitación caducada con alta en curso: «expirada» y sin secretos", estado(idn, "cad5_t") == "expirada" and inv(st, "cad5_t")["enroll_hash"] is None)
check("5.2 canjear una invitación caducada: motivo claro", "caducó" in (err(idn.redeem2, tok5) or ""))
# 6. Revocación (también concurrente con confirmación)
tok6 = idn.invite("admin", "rv_t", "viewer", [], 72); e6 = idn.redeem2(tok6)["enroll"]; _, s6 = idn.set_password(e6, PW)
idn.revoke_invitation("admin", inv(st, "rv_t")["id"])
check("6.1 revocada: confirm falla y no hay usuario", err(idn.confirm, e6, code(s6)) is not None and st.db.execute("SELECT 1 FROM users WHERE username='rv_t'").fetchone() is None and estado(idn, "rv_t") == "revocada")
check("6.2 enlace revocado: motivo claro, no reanuda", "revocada" in (err(idn.redeem2, tok6) or ""))
viol = 0
for i in range(15):
    u = "cc%d_t" % i; tk = idn.invite("admin", u, "viewer", [], 72); e = idn.redeem2(tk)["enroll"]; _, s = idn.set_password(e, PW); iid = inv(st, u)["id"]; out = []
    ths = [threading.Thread(target=lambda: out.append(err(idn.confirm, e, code(s)))), threading.Thread(target=lambda: out.append(err(idn.revoke_invitation, "admin", iid)))]
    [x.start() for x in ths]; [x.join() for x in ths]
    act = st.db.execute("SELECT 1 FROM users WHERE username=?", (u,)).fetchone() is not None; rev = estado(idn, u) == "revocada"
    if act and rev: viol += 1
    if not act and not rev: viol += 1
check("6.3 revocación concurrente con confirmación (15 rondas): o activa o revocada, nunca ambas ni ninguna", viol == 0, viol)
# 7. Reemisión por el administrador
tok7 = idn.invite("admin", "re_t", "viewer", ["acc1"], 72); idn.redeem2(tok7); old = inv(st, "re_t")["id"]
nt = idn.reissue("admin", old)
check("7.1 reemitir cierra la anterior y crea una NUEVA con token distinto", nt != tok7 and estado(idn, "re_t") == "pendiente" and err(idn.redeem2, tok7, "x" * 43) is not None)
check("7.2 la nueva conserva rol y cuentas", inv(st, "re_t")["role"] == "viewer" and inv(st, "re_t")["accounts"] == '["acc1"]')
check("7.3 no se reemite una invitación ya activada ni inexistente", "activada" in (err(idn.reissue, "admin", inv(st, "dos_t")["id"]) or "") and err(idn.reissue, "admin", 99999) is not None)
caduc = inv(st, "cad5_t")["id"]; nt2 = idn.reissue("admin", caduc)
check("7.4 reemitir una caducada crea una vigente", estado(idn, "cad5_t") == "pendiente" and nt2 != tok5)
# 7b. 014: caducidad ABSOLUTA, concurrencia de reemisión y 012 sin resucitar
tk = idn.invite("admin", "abs_t", "viewer", [], 1); da = idn.redeem2(tk); idn.set_password(da["enroll"], PW); avanza(1800); da = idn.redeem2(tk, da["resume"]); idn.set_password(da["enroll"], PW)
fila = inv(st, "abs_t")
check("7b.1 TTL absoluto: set_password/reanudar nunca extienden la sesión de alta más allá de expires_at de la invitación", fila["enroll_expires"] <= fila["expires_at"] and da["enroll_ttl"] <= 1800)
avanza(1801)
check("7b.2 pasada la caducidad absoluta: expirada, sin secretos, la credencial ni reanuda ni confirma", estado(idn, "abs_t") == "expirada" and err(idn.redeem2, tk, da["resume"]) is not None and inv(st, "abs_t")["resume_hash"] is None and err(idn.confirm, da["enroll"], "000000") is not None)
tk = idn.invite("admin", "rr_t", "viewer", [], 72); idn.redeem2(tk); iid = inv(st, "rr_t")["id"]; out = []
ths = [threading.Thread(target=lambda: out.append(err(idn.reissue, "admin", iid))) for _ in range(4)]
[x.start() for x in ths]; [x.join() for x in ths]
act = st.db.execute("SELECT COUNT(*) FROM invitations WHERE username='rr_t' AND state IN ('pendiente','en_curso')").fetchone()[0]
check("7b.3 reemisión concurrente (4 hilos): exactamente UNA invitación activa", act == 1, act)
tk = idn.invite("admin", "cf_t", "viewer", [], 72); ec = idn.redeem2(tk)["enroll"]; _, sc_ = idn.set_password(ec, PW); idc = inv(st, "cf_t")["id"]; res = []
ths = [threading.Thread(target=lambda: res.append(("c", err(idn.confirm, ec, code(sc_))))), threading.Thread(target=lambda: res.append(("r", err(idn.reissue, "admin", idc)))), threading.Thread(target=lambda: res.append(("v", err(idn.revoke_invitation, "admin", idc))))]
[x.start() for x in ths]; [x.join() for x in ths]
activos = st.db.execute("SELECT COUNT(*) FROM invitations WHERE username='cf_t' AND state IN ('pendiente','en_curso')").fetchone()[0]; usr = st.db.execute("SELECT 1 FROM users WHERE username='cf_t'").fetchone() is not None
check("7b.4 reissue/revoke/confirm concurrentes: nunca usuario activo con invitación abierta, y como mucho una invitación abierta", not (usr and activos) and activos <= 1, (usr, activos, res))
# migración 012: una invitación «expirada» o con la columna ausente no resucita
st2, i2 = nuevo(); t2 = i2.invite("admin", "mg_t", "viewer", [], 1); i2.redeem2(t2); avanza(7200); i2.sweep()
st2.db.execute("ALTER TABLE invitations DROP COLUMN resume_hash"); i2b = ID.Identity(st2, ID.KeyRing(KEY))
check("7b.5 migración: la columna se añade y una invitación 012 expirada no se resucita", estado(i2b, "mg_t") == "expirada" and err(i2b.redeem2, t2) is not None)
# 8. Auditoría sin secretos
au = str(st.audit_list(None, 2000))
check("8.1 la auditoría registra resume/reissue y no contiene tokens, contraseñas ni semillas", "invitation.resume" in au and "invitation.resume" in au and "invitation.reissue" in au and tok not in au and PW not in au and sec2 not in au)
n = sum(R); print("%d/%d comprobaciones OK" % (n, len(R))); sys.exit(0 if n == len(R) else 1)
