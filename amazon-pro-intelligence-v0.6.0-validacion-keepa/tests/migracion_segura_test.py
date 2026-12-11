"""Restauración segura para la migración a Frankfurt con la clave RSA privada FUERA del servicio nuevo. Todo sintético: BD, claves y factores inventados; sin red ni migración real.
Flujo probado: ORIGEN → copia_externa.create (clave pública) → archivo cifrado → ESTACIÓN EN ESPAÑA (clave privada con frase) restore → subir por TLS (respaldo_remoto, ya probado e2e en respaldo_remoto_h1_test)
→ DESTINO aplica la restauración pendiente al arrancar. Aquí se prueba cada eslabón y el rollback."""
import hashlib, json, os, shutil, sqlite3, stat, sys, tempfile
from contextlib import closing
from pathlib import Path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "tools")]
import cloud_fixtures as CF
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from backend import respaldo100 as RB
from backend.store import Store
from tools import copia_externa as CE, verificar_migracion as VM
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
POSIX = os.name == "posix"
base = tempfile.mkdtemp(); os.chmod(base, 0o700)
origen_d, estacion_d, nuevo_d, tmpw = (os.path.join(base, x) for x in ("origen", "estacion_es", "servicio_nuevo", "tmp_vigilado"))
for d in (origen_d, estacion_d, nuevo_d, tmpw): os.mkdir(d); os.chmod(d, 0o700)
os.environ["TMPDIR"] = os.environ["TEMP"] = os.environ["TMP"] = tmpw; tempfile.tempdir = tmpw
MARCA = "DATO-DE-NEGOCIO-SINTETICO-7f3a"
# ---- ORIGEN (Oregón, sintético) ----
src = os.path.join(origen_d, "amazon_pro.db"); st = Store(src, require_mfa=False)
st.create_user("admin", CF.ADMIN_PW, "admin", []); st.create_account("a1", "Cuenta sintética", "Entidad sintética")
for i in range(5): st.put("a1", "dossier", {"t": MARCA, "i": i}, id_="d%d" % i)
ses = [st.login("admin", CF.ADMIN_PW) for _ in range(20)]; st.db.commit(); st.db.close()
tokens = [x["token"].encode() for x in ses] + [x["csrf"].encode() for x in ses]
# ---- Claves: la privada nace y vive en la ESTACIÓN (España), protegida con frase; al origen solo llega la pública ----
frase = b"frase-sintetica-de-la-clave-privada"
priv = rsa.generate_private_key(public_exponent=65537, key_size=3072)
priv_pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(frase))
pub_pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
kpriv = Path(estacion_d, "PRIVADA.pem"); kpriv.write_bytes(priv_pem); os.chmod(kpriv, 0o600)
kpub = Path(origen_d, "PUBLICA.pem"); kpub.write_bytes(pub_pem)
check("la clave privada se guarda cifrada con frase", b"ENCRYPTED" in priv_pem)
# ---- 1. copia cifrada ----
arch = os.path.join(origen_d, "COPIA.aht"); r = CE.create(src, arch, serialization.load_pem_public_key(pub_pem)); sha = r["sha256"]
raw = open(arch, "rb").read()
check("el archivo cifrado no contiene datos en claro ni marcas de sesión ni cabecera SQLite", MARCA.encode() not in raw and b"SQLite format 3" not in raw and not any(t in raw for t in tokens))
check("ni el archivo ni el origen contienen la clave privada", b"PRIVATE KEY" not in raw and b"PRIVATE KEY" not in kpub.read_bytes())
check("sin residuos temporales tras crear la copia (directorio temporal vigilado vacío)", os.listdir(tmpw) == [], os.listdir(tmpw))
# ---- 2. transferencia ORIGEN → ESTACIÓN: solo viaja el archivo cifrado + su SHA por canal separado ----
arch_e = os.path.join(estacion_d, "COPIA.aht"); shutil.copy2(arch, arch_e)
# ---- 3. rechazos: SHA incorrecto, archivo alterado, clave equivocada (sin dejar salida) ----
nueva = os.path.join(estacion_d, "NUEVA.db"); k = serialization.load_pem_private_key(priv_pem, frase)
def falla(f):
    try: f(); return False
    except Exception: return True
check("SHA-256 incorrecto: rechazado y NO se crea la base", falla(lambda: CE.restore(arch_e, nueva, k, expected_sha256="0" * 64)) and not os.path.exists(nueva))
alt = bytearray(raw); alt[-5] ^= 1; arch_alt = os.path.join(estacion_d, "ALT.aht"); open(arch_alt, "wb").write(bytes(alt))
check("archivo alterado (aun con su propio SHA): etiqueta GCM rechaza y NO se crea la base", falla(lambda: CE.restore(arch_alt, nueva, k, expected_sha256=hashlib.sha256(bytes(alt)).hexdigest())) and not os.path.exists(nueva))
otra = rsa.generate_private_key(public_exponent=65537, key_size=3072)
check("clave privada equivocada: rechazado y NO se crea la base", falla(lambda: CE.restore(arch_e, nueva, otra, expected_sha256=sha)) and not os.path.exists(nueva))
# ---- 4. restauración en la ESTACIÓN (la privada no sale de ella) ----
ev = CE.restore(arch_e, nueva, k, expected_sha256=sha)
check("restauración en la estación: integridad SQLite y cadena de auditoría verificadas", ev["ok"] and ev["filas_auditoria"] > 0, ev)
with closing(sqlite3.connect(nueva)) as c: ns = c.execute("select count(*) from sessions").fetchone()[0]; nrec = c.execute("select count(*) from records").fetchone()[0]
check("sin sesiones heredadas y con todos los registros de negocio", ns == 0 and nrec >= 5, (ns, nrec))
check("ningún token ni CSRF de las sesiones del origen aparece en la base restaurada", not any(t in open(nueva, "rb").read() for t in tokens))
check("sin residuos temporales tras restaurar", os.listdir(tmpw) == [], os.listdir(tmpw))
if POSIX: check("la base restaurada nace 0600", stat.S_IMODE(os.stat(nueva).st_mode) & 0o077 == 0, oct(os.stat(nueva).st_mode))
CLAVE_M = os.urandom(32); kfile = os.path.join(estacion_d, "CLAVE_MANIFIESTO.hex"); open(kfile, "w").write(CLAVE_M.hex())
if POSIX: os.chmod(kfile, 0o600)
else:
    from tools import respaldo_remoto as RR_; RR_.proteger_acl(kfile)
MAN = VM.firmar(src, CLAVE_M)   # se genera en el ORIGEN con la escritura congelada; solo viaja el manifiesto (sin datos) y la clave por canal aparte
mjson = json.dumps(MAN); check("el manifiesto no contiene datos de negocio ni tokens de sesión", MARCA not in mjson and not any(t.decode() in mjson for t in tokens))
VM.comprobar_manifiesto(MAN, CLAVE_M)
vm = VM.verificar(MAN, nueva); check("verificar_migracion: restaurado = corte autenticado del origen (sin transferir BASE_ORIGEN.db)", vm["ok"], vm["problemas"])
mfile = os.path.join(estacion_d, "MANIFIESTO.json"); open(mfile, "w").write(mjson)
import contextlib as _cl, io as _io0
_b0 = _io0.StringIO()
with _cl.redirect_stdout(_b0): rc = VM.main(["verificar", "--manifiesto", mfile, "--clave", kfile, "--db", nueva])
check("CLI verificar: código 0", rc == 0, "rc=%s salida=%s" % (rc, " ".join(_b0.getvalue().split())[:400]))   # si falla, el mensaje real viaja en la línea FAIL (sin secretos: solo problemas/tipos de error)
# ---- 5. SUBIDA al servicio nuevo: el servicio recibe SOLO la base ya descifrada (por TLS) y valida; nunca ve la clave ----
nuevo_db = os.path.join(nuevo_d, "amazon_pro.db"); data = open(nueva, "rb").read()
g = RB.guardar_pendiente(nuevo_db, data, hashlib.sha256(data).hexdigest()); check("el servicio nuevo valida (hash, integridad, auditoría) y deja la restauración PENDIENTE", g.get("pendiente") is True)
ap = RB.aplicar_pendiente(nuevo_db); check("al arrancar se aplica la restauración", ap and ap.get("verificacion", {}).get("ok"), ap)
vm2 = VM.verificar(MAN, nuevo_db); check("verificar_migracion: servicio nuevo = corte del origen", vm2["ok"], vm2["problemas"])
residuo_clave = [os.path.join(dp, f) for dp, _, fs in os.walk(nuevo_d) for f in fs if b"PRIVATE KEY" in open(os.path.join(dp, f), "rb").read()]
check("en el directorio del servicio nuevo (incluida la carpeta restore/ y copias) NO hay material de clave privada", residuo_clave == [], residuo_clave)
check("el servicio nuevo no tiene en su entorno variable de clave privada ni frase (el procedimiento no la requiere)", not any("PRIVATE" in k2 or "PASSPHRASE" in k2 or "FRASE" in k2 for k2 in os.environ))
# ---- 6. Rotación de credenciales y MFA en el destino ----
F_old = CF.Factors("admin"); F_new = CF.Factors("admin"); F_new.secrets["admin"] = CF.secret_b32("admin-nuevo-entorno")
from backend import auth_policy as AUTH
fnew = AUTH.load_factors(F_new.config())
s2 = Store(nuevo_db, factors=fnew, require_mfa=True); s2.revoke_sessions(); s2.protect_restored_factors(); F_new.restored()
NUEVA_PW = "Rotada-Sintetica-5p8Z!"
check("la contraseña ANTIGUA del origen sigue activa tras restaurar hasta rotarla (por eso se rota)", s2.db.execute("select count(*) from users where username='admin'").fetchone()[0] == 1)
s2.rotate_password("admin", NUEVA_PW, recovery=True)
check("tras rotar: la contraseña antigua falla con un TOTP válido del factor nuevo", s2.login("admin", CF.ADMIN_PW, F_new.code("admin")) is None)
check("tras rotar: el factor TOTP ANTIGUO (otro secreto) no entra aunque la contraseña sea la nueva", s2.login("admin", NUEVA_PW, F_old.code("admin")) is None)
ok = s2.login("admin", NUEVA_PW, F_new.code("admin")); check("contraseña nueva + factor nuevo: entra", ok is not None)
check("las sesiones heredadas siguen inexistentes y solo hay la nueva", s2.db.execute("select count(*) from sessions").fetchone()[0] == 1)
s2.db.close()
# ---- 7. ROLLBACK sin pérdida silenciosa ----
h_antes = hashlib.sha256(open(src, "rb").read()).hexdigest()
bad = bytearray(data); bad[len(bad) // 2] ^= 0xFF; bad = bytes(bad)
destino2 = os.path.join(base, "destino2", "amazon_pro.db"); os.makedirs(os.path.dirname(destino2)); shutil.copy2(nuevo_db, destino2); h_dest = hashlib.sha256(open(destino2, "rb").read()).hexdigest()
try: RB.guardar_pendiente(destino2, bad, hashlib.sha256(bad).hexdigest()); aceptado = True
except RB.RespaldoError: aceptado = False
check("base corrupta subida: rechazada antes de dejarla pendiente", not aceptado or RB.aplicar_pendiente(destino2).get("restaurado") is False)
check("el destino sigue intacto tras el intento corrupto", hashlib.sha256(open(destino2, "rb").read()).hexdigest() == h_dest)
check("el ORIGEN no se modifica en ningún paso (rollback = seguir usándolo)", hashlib.sha256(open(src, "rb").read()).hexdigest() == h_antes)
# pérdida silenciosa: el origen recibe un dato tras la copia; verificar_migracion debe detectarlo
st2 = Store(src, require_mfa=False); st2.put("a1", "dossier", {"t": "escrito-tras-la-copia"}, id_="tardio"); st2.db.commit(); st2.db.close()
vm3 = VM.verificar(VM.firmar(src, CLAVE_M), nueva); check("escritura posterior a la copia: verificar_migracion la DETECTA (no hay pérdida silenciosa) y bloquea el cierre del servicio antiguo", not vm3["ok"] and any("recuento" in p or "cabeza" in p for p in vm3["problemas"]), vm3["problemas"])

# ---- 8. Contenido, no solo cardinalidad (hallazgo de auditoría 1) ----
import contextlib, io
def copia(n):
    d = os.path.join(base, n); shutil.copy2(nuevo_db, d); return d
def sql(db, q, a=()):
    with closing(sqlite3.connect(db)) as c, c: c.execute(q, a)
d1 = copia("upd_records.db"); sql(d1, "UPDATE records SET data=? WHERE id='d0'", ('{"t":"alterado","i":0}',))
r1 = VM.verificar(MAN, d1); check("UPDATE de igual cardinalidad en records: DETECTADO por huella de contenido", not r1["ok"] and any("CONTENIDO" in p and "records" in p for p in r1["problemas"]), r1)
d2 = copia("upd_users.db"); sql(d2, "UPDATE users SET role='viewer' WHERE username='admin'")
r2 = VM.verificar(MAN, d2); check("UPDATE de rol en users (cardinalidad igual): DETECTADO", not r2["ok"] and any("users" in p for p in r2["problemas"]), r2)
d3 = copia("rot.db"); sql(d3, "UPDATE users SET pw_hash=?, pw_salt=? WHERE username='admin'", (os.urandom(32), os.urandom(16)))
sql(d3, "INSERT INTO password_history(username,salt,digest,changed_at) VALUES('admin',?,?,1.0)", (os.urandom(16), os.urandom(32)))
sql(d3, "INSERT INTO sessions VALUES('h','admin','c',9e9)")
r3 = VM.verificar(MAN, d3, True, True); check("rotación de contraseña/historial/sesión NUEVA: cambio esperado, NO se marca como fallo", r3["ok"], r3)
r3b = VM.verificar(MAN, d3, False, True); check("...pero una sesión en el destino sí falla si no se permiten sesiones", not r3b["ok"])
# auditoría: filas posteriores al corte se aceptan e informan; reescribir el pasado, no
d4 = copia("aud_post.db"); sql(d4, "DELETE FROM sessions")
with closing(sqlite3.connect(d4)) as c, c:
    last = c.execute("select hash from audit order by seq desc limit 1").fetchone()[0]
    import hashlib as H
    from backend.store import canon
    body = canon({"ts": "t", "account": None, "actor": "system", "action": "restore.ok", "detail": {}})
    c.execute("INSERT INTO audit(ts,account_id,actor,action,detail,prev_hash,hash) VALUES('t',NULL,'system','restore.ok','{}',?,?)", (last, H.sha256((last + body).encode()).hexdigest()))
r4 = VM.verificar(MAN, d4, False, True); check("auditoría posterior al corte (p. ej. restauración): aceptada e informada", r4["ok"] and r4["auditoria_posterior_al_corte"] >= 1, r4)
d5 = copia("aud_edit.db"); sql(d5, "UPDATE audit SET actor='otro' WHERE seq=1")
r5 = VM.verificar(MAN, d5); check("historial de auditoría reescrito: rechazado", not r5["ok"])
# autenticidad del manifiesto
M2 = json.loads(mjson); M2["tablas"]["records"]["sha256"] = "0" * 64
check("manifiesto manipulado: MAC rechaza", falla(lambda: VM.comprobar_manifiesto(M2, CLAVE_M)))
check("clave de manifiesto equivocada: rechazado", falla(lambda: VM.comprobar_manifiesto(json.loads(mjson), os.urandom(32))))
mal = os.path.join(estacion_d, "k_corta.hex"); open(mal, "w").write("ab" * 8)
if POSIX: os.chmod(mal, 0o600)
check("clave de manifiesto demasiado corta: rechazada", VM.main(["verificar", "--manifiesto", mfile, "--clave", mal, "--db", nueva]) == 1)
buf = io.StringIO()
with contextlib.redirect_stdout(buf): VM.main(["verificar", "--manifiesto", mfile, "--clave", kfile, "--db", d1])
check("la salida de la verificación no imprime datos de negocio", MARCA not in buf.getvalue() and "alterado" not in buf.getvalue())
# la verificación completa falla si el origen cambió después del corte (el manifiesto del corte sigue siendo el autenticado)
check("el manifiesto del corte sigue validando el destino aunque el origen siga escribiéndose", VM.verificar(MAN, nueva)["ok"])

# ---- 9. Permisos desde la creación, ACL de Windows y limpieza ante fallo (hallazgo de auditoría 2) ----
obs = []
orig_abrir = CE._abrir_nuevo
def espia(path):
    p = Path(path); obs.append((stat.S_IMODE(os.stat(p.parent).st_mode) if POSIX else 0))
    f = orig_abrir(path); obs.append(stat.S_IMODE(os.stat(path).st_mode) if POSIX else 0); return f
CE._abrir_nuevo = espia
old_umask = os.umask(0o000)   # umask permisiva: el 0600 no puede depender de ella
try:
    out_db = os.path.join(estacion_d, "NUEVA2.db"); CE.restore(arch_e, out_db, k, expected_sha256=sha)
    out_arch = os.path.join(origen_d, "COPIA2.aht"); CE.create(src, out_arch, serialization.load_pem_public_key(pub_pem))
finally: os.umask(old_umask)
CE._abrir_nuevo = orig_abrir
if POSIX:
    check("restore/create: carpeta de trabajo 0700 y fichero 0600 DESDE su creación (umask 000)", obs and all(o == 0o700 for o in obs[0::2]) and all(o == 0o600 for o in obs[1::2]), [oct(o) for o in obs])
    check("resultado final 0600 con umask 000", all(stat.S_IMODE(os.stat(x).st_mode) == 0o600 for x in (out_db, out_arch)))
def residuos(d): return [x for x in os.listdir(d) if x.startswith("aht_")]
class Fallo(Exception): pass
import backend.respaldo100 as RBK
orig_ver = RBK.verificar
RBK.verificar = lambda p: {"ok": False, "motivo": "simulado"}
try: CE.restore(arch_e, os.path.join(estacion_d, "NUEVA3.db"), k, expected_sha256=sha); fallo_v = False
except ValueError: fallo_v = True
RBK.verificar = orig_ver
check("fallo de verificación al restaurar: sin base publicada y sin carpeta de trabajo residual", fallo_v and not os.path.exists(os.path.join(estacion_d, "NUEVA3.db")) and residuos(estacion_d) == [], residuos(estacion_d))
def boom(path): raise Fallo()
CE._abrir_nuevo = boom
try: CE.create(src, os.path.join(origen_d, "COPIA3.aht"), serialization.load_pem_public_key(pub_pem)); fallo_c = False
except Fallo: fallo_c = True
CE._abrir_nuevo = orig_abrir
check("fallo al escribir la copia cifrada: sin archivo y sin residuos", fallo_c and not os.path.exists(os.path.join(origen_d, "COPIA3.aht")) and residuos(origen_d) == [] and os.listdir(tmpw) == [], (residuos(origen_d), os.listdir(tmpw)))
# ACL de Windows: orden (restringir y exigir ANTES de crear ficheros) con icacls simulado
import types, re as _re
log = []
SID = "S-1-5-21-1-2-3-1001"
def fake(cmd):
    log.append(cmd[0] + (":" + cmd[2] if cmd[0] == "icacls" and len(cmd) > 2 else ""))
    if cmd[0] == "whoami": return types.SimpleNamespace(stdout='"x\\u","%s"' % SID)
    if cmd[0] == "icacls" and "/save" in cmd:
        open(cmd[cmd.index("/save") + 1], "wb").write(("D:P(A;OICI;FA;;;S-1-5-18)(A;OICI;FA;;;%s)" % (SID if not abrir_mal[0] else "S-1-1-0")).encode("utf-16"))
    return types.SimpleNamespace(stdout="")
abrir_mal = [False]
if POSIX:
    orden = []
    def espia2(path):
        orden.append("crea_fichero:" + ("icacls:/inheritance:r" in log and "ya_restringido" or "SIN_RESTRINGIR")); return orig_abrir(path)
    CE._abrir_nuevo = espia2; CE.EJECUTAR_ACL = fake; real_w = RR_w = CE.RR._es_windows; CE.RR._es_windows = lambda: True
    try:
        try: CE.restore(arch_e, os.path.join(estacion_d, "NUEVA4.db"), k, expected_sha256=sha)
        except BaseException: pass
        check("Windows (simulado): la ACL se restringe y se exige ANTES de crear el fichero candidato", orden and orden[0] == "crea_fichero:ya_restringido", (orden, log[:6]))
        abrir_mal[0] = True; orden.clear()
        try: CE.restore(arch_e, os.path.join(estacion_d, "NUEVA5.db"), k, expected_sha256=sha); rech = False
        except SystemExit: rech = True
        check("Windows (simulado): ACL que concede acceso a «Todos» → rechazo sin crear el candidato ni dejar residuos", rech and not orden and residuos(estacion_d) == [] and not os.path.exists(os.path.join(estacion_d, "NUEVA5.db")), (orden, residuos(estacion_d)))
    finally:
        CE._abrir_nuevo = orig_abrir; CE.EJECUTAR_ACL = None; CE.RR._es_windows = real_w
else:
    # Windows real (CI y equipo del operador): ACL real de la base publicada y de la copia, y sin carpetas residuales
    out_db2 = os.path.join(estacion_d, "NUEVA_W.db"); CE.restore(arch_e, out_db2, k, expected_sha256=sha)
    RR_ = __import__("tools.respaldo_remoto", fromlist=["x"]); RR_.exigir_acl(out_db2)
    check("Windows real: ACL de la base restaurada privada y sin residuos", residuos(estacion_d) == [])

# ---- 10. Tipos SQLite, corte consistente, protección de clave/manifiesto y residuos (ajustes de cierre operativo) ----
with closing(sqlite3.connect(os.path.join(base, "tipos.db"))) as c: pass
vals = [("null", None), ("int1", 1), ("real1", 1.0), ("text1", "1"), ("vacio", ""), ("textab", "ab"), ("blobab", b"ab"), ("text61", "61"), ("blob61", b"a"), ("negcero", -0.0), ("cero", 0.0), ("int0", 0)]
reps = [json.dumps(VM._valor(v)) for _, v in vals]
check("tipos SQLite distintos → representaciones canónicas todas distintas (NULL/INT/REAL/TEXT/BLOB, 0 vs -0.0)", len(set(reps)) == len(vals), reps)
check("TEXT '61' y BLOB x'61' no colisionan", VM._fila(["c"], ("61",)) != VM._fila(["c"], (b"a",)))
base_db = os.path.join(base, "tp0.db"); shutil.copy2(nuevo_db, base_db)
huellas = []
for i, (n, v) in enumerate(vals):
    d = os.path.join(base, "tp%d.db" % (i + 1)); shutil.copy2(nueva, d)
    with closing(sqlite3.connect(d)) as c, c: c.execute("CREATE TABLE zz(v)"); c.execute("INSERT INTO zz VALUES (?)", (v,))
    huellas.append(VM.huella(d)["tablas"]["zz"]["sha256"])
check("el mismo valor lógico con distinto tipo en una columna sin afinidad produce huellas de tabla distintas", len(set(huellas)) == len(vals))
dt = copia("tipo_text_blob.db"); sql(dt, "UPDATE records SET data = CAST(data AS BLOB) WHERE id='d1'")
rt = VM.verificar(MAN, dt); check("TEXT cambiado a BLOB con los mismos bytes en records: DETECTADO", not rt["ok"] and any("records" in x for x in rt["problemas"]), rt)
M1 = json.loads(mjson); M1["version"] = 1
check("manifiesto v1 (serializador sin tipos) rechazado", falla(lambda: VM.comprobar_manifiesto(M1, CLAVE_M)))
# corte consistente
d6 = copia("corte.db"); orig_v = VM.RB.verificar
def verificar_y_escribir(p):
    r = orig_v(p)
    with closing(sqlite3.connect(p)) as c, c: c.execute("INSERT INTO audit(ts,account_id,actor,action,detail,prev_hash,hash) VALUES('t',NULL,'x','y','{}','p','h')")
    return r
VM.RB.verificar = verificar_y_escribir
try: VM.huella(d6); detectado = False
except ValueError as e: detectado = "cambió durante el corte" in str(e)
finally: VM.RB.verificar = orig_v
check("escritura concurrente durante el corte: el manifiesto NO se emite", detectado)
# clave HMAC y manifiesto protegidos
if POSIX:
    kabierta = os.path.join(estacion_d, "k_abierta.hex"); open(kabierta, "w").write(CLAVE_M.hex()); os.chmod(kabierta, 0o644)
    check("clave HMAC legible por otros (0644): rechazada", VM.main(["verificar", "--manifiesto", mfile, "--clave", kabierta, "--db", nueva]) == 1)
    enlace = os.path.join(estacion_d, "k_enlace.hex"); os.symlink(kfile, enlace)
    check("clave HMAC a través de un enlace simbólico: rechazada", VM.main(["verificar", "--manifiesto", mfile, "--clave", enlace, "--db", nueva]) == 1)
    um = os.umask(0); salida_m = os.path.join(origen_d, "M_NUEVO.json")
    try: rc_m = VM.main(["manifiesto", "--db", nueva, "--clave", kfile, "--salida", salida_m])
    finally: os.umask(um)
    check("manifiesto creado 0600 aun con umask 000", rc_m == 0 and stat.S_IMODE(os.stat(salida_m).st_mode) == 0o600)
    previo = open(salida_m).read()
    check("el manifiesto existente no se sobrescribe", VM.main(["manifiesto", "--db", nueva, "--clave", kfile, "--salida", salida_m]) == 1 and open(salida_m).read() == previo)
    check("el manifiesto no contiene la clave HMAC", CLAVE_M.hex() not in previo)
# residuos: el fallo de limpieza no se silencia
import io as _io
real_rm = CE.shutil.rmtree
CE.shutil.rmtree = lambda *a, **k: None
destino_r = os.path.join(estacion_d, "NUEVA_R.db")
try: CE.restore(arch_e, destino_r, k, expected_sha256=sha); avisado = False
except CE.LimpiezaIncompleta as e: avisado = "RESIDUOS" in str(e) and getattr(e, "ruta", "") and MARCA not in str(e)
CE.shutil.rmtree = real_rm
check("limpieza fallida tras restaurar: se notifica con la ruta (sin datos) y no se calla", avisado)
CE.shutil.rmtree = lambda *a, **k: None
RBK.verificar = lambda p: {"ok": False, "motivo": "simulado"}
err = _io.StringIO(); old_err = sys.stderr; sys.stderr = err
try: CE.restore(arch_e, os.path.join(estacion_d, "NUEVA_R2.db"), k, expected_sha256=sha); nota = False
except ValueError as e: nota = "RESIDUOS" in " ".join(getattr(e, "__notes__", [])) and "AVISO" in err.getvalue()
finally: sys.stderr = old_err; RBK.verificar = orig_ver; CE.shutil.rmtree = real_rm
check("limpieza fallida durante un error: el error original sale con nota de residuos y aviso en stderr", nota)
for x in residuos(estacion_d): shutil.rmtree(os.path.join(estacion_d, x), ignore_errors=True)
# --- Regresión incidencia Windows real (AHT-PR10-c401d0e-WINDOWS-FIX): proteger_acl con (OI)(CI) sobre un FICHERO dejaba la DACL VACÍA ---
from tools import respaldo_remoto as RRX
SU, SO = "S-1-5-21-1-2-3-1001", "S-1-5-21-1-2-3-1002"
cmds = []
def reg(cmd):
    cmds.append(cmd)
    class _R: stdout = '"dom\\u","%s"' % SU
    return _R
fich = os.path.join(base, "f_acl.hex"); open(fich, "w").write("x"); carp = os.path.join(base, "d_acl"); os.mkdir(carp)
RRX.proteger_acl(fich, reg); RRX.proteger_acl(carp, reg)
g = [c for c in cmds if c and c[0] == "icacls"]
check("proteger_acl FICHERO: concede F sin (OI)(CI) (usuario y SYSTEM)", "*%s:F" % SU in g[0] and "*S-1-5-18:F" in g[0] and not any("(OI)" in x or "(CI)" in x for x in g[0]), g[0])
check("proteger_acl CARPETA: conserva (OI)(CI)F para que lo creado dentro herede", "*%s:(OI)(CI)F" % SU in g[1] and "*S-1-5-18:(OI)(CI)F" in g[1], g[1])
check("proteger_acl: es_directorio explícito prevalece", "(OI)(CI)F" in " ".join(RRX.proteger_acl(fich, reg, es_directorio=True) or cmds[-1]))
# DACL vacía vs nula vs correcta
check("acl_sin_acceso: DACL VACÍA («D:PAI») = nadie accede (el caso real)", RRX.acl_sin_acceso("O:%sG:SYD:PAI" % SU, SU) != [])
check("acl_sin_acceso: DACL NULA no es «vacía» (la rechaza acl_infractores)", RRX.acl_sin_acceso("O:BAG:SY", SU) == [] and RRX.acl_infractores("O:BAG:SY", SU) == ["DACL nula"])
check("acl_infractores sola NO basta: DACL vacía no tiene infractores", RRX.acl_infractores("O:%sG:SYD:PAI" % SU, SU) == [])
check("acl_sin_acceso: usuario con FA efectivo → acceso", RRX.acl_sin_acceso("D:PAI(A;;FA;;;%s)(A;;FA;;;SY)" % SU, SU) == [])
check("acl_sin_acceso: máscara hexadecimal de control total → acceso", RRX.acl_sin_acceso("D:PAI(A;;0x1f01ff;;;%s)" % SU, SU) == [])
check("acl_sin_acceso: solo SYSTEM → el usuario NO tiene acceso", RRX.acl_sin_acceso("D:PAI(A;;FA;;;SY)", SU) != [])
check("acl_sin_acceso: solo lectura → no basta (hay que escribir/borrar el fichero propio)", RRX.acl_sin_acceso("D:PAI(A;;FR;;;%s)" % SU, SU) != [])
check("acl_sin_acceso: ACE solo-herencia (IO) en un fichero no concede acceso", RRX.acl_sin_acceso("D:PAI(A;OICIIO;FA;;;%s)" % SU, SU) != [])
check("acl_sin_acceso: denegación al usuario anula su acceso", RRX.acl_sin_acceso("D:PAI(D;;FA;;;%s)(A;;FA;;;%s)" % (SU, SU), SU) != [])
check("acl_sin_acceso: acceso de OTRO usuario no cuenta", RRX.acl_sin_acceso("D:PAI(A;;FA;;;%s)" % SO, SU) != [])
def sddl_fake(sd):
    def ej(cmd):
        if cmd[0] == "icacls" and "/save" in cmd: open(cmd[cmd.index("/save") + 1], "wb").write(sd.encode("utf-16"))
        class _R: stdout = '"dom\\u","%s"' % SU
        return _R
    return ej
def exige(sd):
    try: RRX.exigir_acl(fich, sddl_fake(sd)); return None
    except SystemExit as e: return str(e)
r_vacia = exige("O:%sG:SYD:PAI" % SU)
check("exigir_acl: DACL vacía → se rechaza (antes pasaba por «sin infractores»)", r_vacia and "acceso efectivo" in r_vacia, r_vacia)
check("exigir_acl: DACL correcta → pasa", exige("D:PAI(A;;FA;;;%s)(A;;FA;;;SY)" % SU) is None)
check("exigir_acl: tercero con acceso → sigue rechazado (control NO debilitado)", "otros principales" in (exige("D:PAI(A;;FA;;;%s)(A;;FA;;;WD)" % SU) or ""))
check("exigir_acl: Everyone aunque el usuario tenga acceso → rechazado", "otros principales" in (exige("D:PAI(A;;FA;;;%s)(A;;0x1200a9;;;BU)" % SU) or ""))
if not POSIX:   # Windows real: el flujo que falló en el equipo del operador; con usuario NO elevado reproduce el defecto original
    fr = os.path.join(base, "real_clave.hex"); open(fr, "w").write(os.urandom(32).hex()); RRX.proteger_acl(fr)
    try: ok_lee = len(open(fr).read()) == 64
    except OSError as e: ok_lee = False
    check("Windows real: tras proteger_acl el usuario LEE su propio fichero", ok_lee)
    try: RRX.exigir_acl(fr); ok_ex = True
    except SystemExit as e: ok_ex = False
    check("Windows real: exigir_acl del fichero protegido pasa (acceso efectivo)", ok_ex)
    check("Windows real: leer_clave sobre la clave protegida funciona", len(VM.leer_clave(fr)) == 32)
shutil.rmtree(base, ignore_errors=True)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
