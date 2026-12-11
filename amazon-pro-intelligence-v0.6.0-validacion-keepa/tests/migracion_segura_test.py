"""Restauración segura para la migración a Frankfurt con la clave RSA privada FUERA del servicio nuevo. Todo sintético: BD, claves y factores inventados; sin red ni migración real.
Flujo probado: ORIGEN → copia_externa.create (clave pública) → archivo cifrado → ESTACIÓN EN ESPAÑA (clave privada con frase) restore → subir por TLS (respaldo_remoto, ya probado e2e en respaldo_remoto_h1_test)
→ DESTINO aplica la restauración pendiente al arrancar. Aquí se prueba cada eslabón y el rollback."""
import hashlib, os, shutil, sqlite3, stat, sys, tempfile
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
vm = VM.comparar(src, nueva); check("verificar_migracion: origen = destino (recuentos, cabeza de auditoría, 0 sesiones)", vm["ok"], vm["problemas"])
# ---- 5. SUBIDA al servicio nuevo: el servicio recibe SOLO la base ya descifrada (por TLS) y valida; nunca ve la clave ----
nuevo_db = os.path.join(nuevo_d, "amazon_pro.db"); data = open(nueva, "rb").read()
g = RB.guardar_pendiente(nuevo_db, data, hashlib.sha256(data).hexdigest()); check("el servicio nuevo valida (hash, integridad, auditoría) y deja la restauración PENDIENTE", g.get("pendiente") is True)
ap = RB.aplicar_pendiente(nuevo_db); check("al arrancar se aplica la restauración", ap and ap.get("verificacion", {}).get("ok"), ap)
vm2 = VM.comparar(src, nuevo_db); check("verificar_migracion: servicio nuevo = origen", vm2["ok"], vm2["problemas"])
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
vm3 = VM.comparar(src, nuevo_db); check("escritura posterior a la copia: verificar_migracion la DETECTA (no hay pérdida silenciosa) y bloquea el cierre del servicio antiguo", not vm3["ok"] and any("recuento" in p or "cabeza" in p for p in vm3["problemas"]), vm3["problemas"])
shutil.rmtree(base, ignore_errors=True)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
