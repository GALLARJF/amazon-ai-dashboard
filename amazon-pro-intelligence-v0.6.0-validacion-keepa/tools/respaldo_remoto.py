#!/usr/bin/env python3
"""Respaldo y restauración REMOTOS de Amazon Pro Intelligence (modo cloud), pensado para ejecutarse en el PC del propietario: guarda el respaldo FUERA del disco del servidor.
  python tools/respaldo_remoto.py descargar https://tu-servicio.onrender.com --usuario admin --carpeta respaldos
  python tools/respaldo_remoto.py subir     https://tu-servicio.onrender.com --usuario admin --archivo respaldos/respaldo_XXXX.db
La contraseña se pide en el terminal (getpass) o se lee de AMAZON_PRO_PASSWORD; nunca se pasa por argumentos ni se imprime. Verifica el certificado TLS (salvo --ca para pruebas).
El respaldo descargado es SQLite EN CLARO: se guarda con permisos 0600 en una carpeta 0700, SIN la tabla de sesiones (se depura EN MEMORIA antes de escribir: las sesiones nunca llegan al disco; la BD del servidor no se toca). En Windows la carpeta se restringe con icacls (ACL) al usuario actual y SYSTEM y se publica de forma atómica (sin ficheros parciales). Para almacenamiento externo NO lo subas tal cual: cífralo antes con tools/copia_externa.py."""
import argparse, base64, getpass, hashlib, http.client, http.cookiejar, json, os, re, sqlite3, ssl, stat, subprocess, sys, tempfile, time, urllib.error, urllib.request, uuid, zlib
from contextlib import closing
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from backend import respaldo100 as RB

class Sesion:
    def __init__(self, base, usuario, password, ca=None, otp=None):
        if not base.startswith("https://"): raise SystemExit("la URL debe ser https://")
        self.base = base.rstrip("/"); ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), urllib.request.HTTPSHandler(context=ctx))
        login = {"username": usuario, "password": password}
        if otp: login["otp"] = otp
        c, d, _ = self.pedir("POST", "/api/login", login)
        if c != 200: raise SystemExit("inicio de sesión rechazado (%s)" % c)
        self.csrf = json.loads(d)["csrf"]
    def pedir(self, m, path, body=None):
        rq = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, method=m, headers={"Content-Type": "application/json", "X-CSRF-Token": getattr(self, "csrf", "")})
        try:
            with self.op.open(rq, timeout=60) as r: return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e: return e.code, e.read(), dict(e.headers)

# ---------- Windows: ACL de mínimo privilegio (los modos POSIX no se aplican en NTFS) ----------
SID_SYSTEM, SID_ADMINS = "S-1-5-18", "S-1-5-32-544"
_ALIAS_SDDL = {"SY": SID_SYSTEM, "BA": SID_ADMINS, "CO": "S-1-3-0", "OW": "S-1-3-4"}   # el resto de alias (WD, BU, AU, IU, NS...) NO son aceptables

def _es_windows(): return os.name == "nt"

def _ejecutar(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=True)

def sid_actual(ejecutar=None):
    """SID del usuario que ejecuta el cliente (whoami /user, independiente del idioma)."""
    try: out = (ejecutar or _ejecutar)(["whoami", "/user", "/fo", "csv", "/nh"]).stdout
    except (OSError, subprocess.SubprocessError) as e: raise SystemExit("Windows: no se pudo obtener el usuario actual (%s): no se guarda nada" % type(e).__name__)
    m = re.search(r"S-1-\d+(?:-\d+)+", out)
    if not m: raise SystemExit("Windows: no se pudo determinar el SID del usuario: no se guarda nada")
    return m.group(0)

# SID que Python 3.12 (os.mkdir/mkdtemp con modo 0o700) y Windows añaden de forma EXPLÍCITA a una carpeta nueva y que los ficheros hijos heredan: Administradores y «Derechos de propietario».
# proteger_acl los retira por SID en la misma orden de icacls; el modo estricto de exigir_acl comprueba después que no queda NADIE más que el usuario actual y SYSTEM.
SID_OWNER_RIGHTS, SID_CREATOR_OWNER = "S-1-3-4", "S-1-3-0"
_RETIRAR_SID = (SID_ADMINS, SID_OWNER_RIGHTS, SID_CREATOR_OWNER, "S-1-5-32-545", "S-1-5-11", "S-1-1-0", "S-1-5-4", "S-1-5-2", "S-1-5-32-546")

def acl_infractores(sddl, sid_usuario, estricto=False):
    """Principales con acceso PERMITIDO que no son el usuario actual, SYSTEM o Administradores (SDDL de icacls /save). Una DACL ausente (NULL) = acceso total para todos.
    estricto=True (rutas creadas por la herramienta): SOLO el usuario actual y SYSTEM; Administradores, Derechos de propietario y Creador-propietario también son infractores."""
    i = sddl.find("D:")
    if i < 0: return ["DACL nula"]
    dacl = sddl[i + 2:]; j = dacl.find("S:"); dacl = dacl if j < 0 else dacl[:j]
    permitidos = {sid_usuario, SID_SYSTEM} if estricto else {sid_usuario, SID_SYSTEM, SID_ADMINS, "S-1-3-0", "S-1-3-4"}; malos = []
    for ace in re.findall(r"\(([^)]*)\)", dacl):
        campos = ace.split(";")
        if len(campos) < 6 or campos[0] not in ("A", "OA", "XA"): continue   # solo ACE de permiso; las de denegación no amplían acceso
        sid = _ALIAS_SDDL.get(campos[5], campos[5])
        if sid == "LA" and sid_usuario.endswith("-500"): continue   # «LA» = cuenta Administrador integrada (RID 500): SDDL la abrevia; si ES el usuario actual, es él mismo (no un tercero)
        if sid not in permitidos and campos[2] != "": malos.append(sid)
    return malos

def acl_ruta(ruta, ejecutar=None):
    """Lee el SDDL de una ruta con icacls /save."""
    ejecutar = ejecutar or _ejecutar
    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, "acl.txt")
        try: ejecutar(["icacls", ruta, "/save", f, "/c"])
        except (OSError, subprocess.SubprocessError) as e: raise SystemExit("Windows: icacls no pudo leer la ACL (%s): no se guarda nada" % type(e).__name__)
        raw = open(f, "rb").read()
    for cod in ("utf-16", "utf-8", "mbcs"):
        try: return raw.decode(cod)
        except (UnicodeError, LookupError): continue
    return raw.decode("latin-1")

def _dacl_aces(sddl):
    """(dacl_presente, [campos de cada ACE]) del SDDL. Distingue DACL NULA (sin «D:»: acceso total a todos) de DACL VACÍA («D:PAI» sin ACE: acceso a nadie)."""
    i = sddl.find("D:")
    if i < 0: return False, []
    dacl = sddl[i + 2:]; j = dacl.find("S:"); dacl = dacl if j < 0 else dacl[:j]
    return True, [ace.split(";") for ace in re.findall(r"\(([^)]*)\)", dacl)]

def _derechos_completos(r):
    """¿Los derechos de la ACE incluyen lectura y escritura de datos? (FA/GA, FR+FW/GR+GW o máscara hexadecimal con control total o lectura+escritura)."""
    if r.lower().startswith("0x"):
        try: m = int(r, 16)
        except ValueError: return False
        return (m & 0x1f01ff) == 0x1f01ff or (m & 0x10000000) != 0 or (m & 0x120089) == 0x120089 and (m & 0x100116) == 0x100116
    t = set(re.findall(r"[A-Z]{2}", r))
    return bool(t & {"FA", "GA"}) or {"FR", "FW"} <= t or {"GR", "GW"} <= t

def acl_sin_acceso(sddl, sid_usuario, es_directorio=False):
    """Motivos por los que el usuario actual NO tendría acceso efectivo (leer y escribir) al objeto; [] = lo tiene. Una lista vacía de infractores NO basta: una DACL VACÍA no deja entrar a nadie (ni al propietario). Se ignoran las ACE «solo herencia» (IO) en un fichero, y una ACE de DENEGACIÓN al usuario anula su acceso."""
    presente, aces = _dacl_aces(sddl)
    if not presente: return []   # DACL NULA: acceso total; la detecta acl_infractores, no es «sin acceso»
    if not aces: return ["DACL vacía: nadie, ni el usuario autorizado, puede acceder"]
    yo = {sid_usuario} | ({"LA"} if sid_usuario.endswith("-500") else set())
    for c in aces:
        if len(c) < 6 or c[0] not in ("D", "OD") or c[5] not in yo: continue
        if "IO" in c[1] and not es_directorio: continue
        return ["ACE de denegación al usuario autorizado"]
    for c in aces:
        if len(c) < 6 or c[0] not in ("A", "OA"): continue
        if c[5] not in yo: continue
        if "IO" in c[1]: continue   # solo se hereda a hijos: no concede acceso al propio objeto
        if _derechos_completos(c[2]): return []
    return ["el usuario autorizado no tiene una ACE efectiva de lectura/escritura sobre el objeto"]

def proteger_acl(ruta, ejecutar=None, es_directorio=None):
    """Deja la ruta solo para el usuario actual (+SYSTEM), sin herencia. CARPETA: (OI)(CI)F, para que lo que se cree dentro la herede y nazca protegido. FICHERO: F a secas: los indicadores (OI)(CI) son de contenedores y en un fichero icacls deja la DACL VACÍA (nadie accede; incidencia real en Windows 11)."""
    ejecutar = ejecutar or _ejecutar; sid = sid_actual(ejecutar)
    if es_directorio is None: es_directorio = os.path.isdir(ruta)
    herencia = "(OI)(CI)F" if es_directorio else "F"
    quitar = [x for x in _RETIRAR_SID if x != sid]   # ACE explícitas que Python/Windows añaden al crear la carpeta con 0o700 (BA, OW...): /inheritance:r solo retira las HEREDADAS
    try: ejecutar(["icacls", ruta, "/inheritance:r", "/grant:r", "*%s:%s" % (sid, herencia), "/grant:r", "*%s:%s" % (SID_SYSTEM, herencia), "/remove:g"] + ["*" + x for x in quitar])
    except (OSError, subprocess.SubprocessError) as e: raise SystemExit("Windows: icacls no pudo restringir la ruta (%s): no se guarda nada" % type(e).__name__)

def exigir_acl(ruta, ejecutar=None, estricto=False):
    sddl = acl_ruta(ruta, ejecutar); sid = sid_actual(ejecutar)
    malos = acl_infractores(sddl, sid, estricto)
    if malos: raise SystemExit("Windows: la ruta es accesible a otros principales (%s): no se guarda nada" % ", ".join(sorted(set(malos))))
    sin = acl_sin_acceso(sddl, sid, os.path.isdir(ruta))
    if sin: raise SystemExit("Windows: la ACL no deja acceso efectivo al usuario autorizado (%s): no se guarda nada" % "; ".join(sin))

def _preparar_carpeta(carpeta, ejecutar=None):
    """Carpeta de destino privada. POSIX: nace 0700; una existente accesible a grupo/otros o de otro usuario se rechaza (no se cambian permisos ajenos, p. ej. --carpeta .). Windows: si se crea aquí, se restringe con icacls ANTES de escribir nada y se verifica la ACL; si ya existía, se exige que su ACL solo permita al usuario actual, SYSTEM y Administradores."""
    carpeta = os.path.abspath(carpeta)
    os.makedirs(os.path.dirname(carpeta), exist_ok=True)
    nueva = True
    try: os.mkdir(carpeta, 0o700)
    except FileExistsError:
        nueva = False; st = os.stat(carpeta)
        if not stat.S_ISDIR(st.st_mode): raise SystemExit("la carpeta de destino no es un directorio")
        if not _es_windows():
            if st.st_uid != os.getuid(): raise SystemExit("la carpeta de destino pertenece a otro usuario")
            if st.st_mode & 0o077: raise SystemExit("la carpeta de destino es accesible a otros usuarios (%o): usa una carpeta nueva o ejecuta chmod 700" % stat.S_IMODE(st.st_mode))
    if _es_windows():
        if nueva:
            try: proteger_acl(carpeta, ejecutar); exigir_acl(carpeta, ejecutar, estricto=True)
            except BaseException:
                try: os.rmdir(carpeta)
                except OSError: pass
                raise
        else: exigir_acl(carpeta, ejecutar)
    return carpeta

def depurar_en_memoria(datos):
    """Elimina las sesiones autenticadas (token_hash, csrf, caducidad) del respaldo EN MEMORIA y devuelve los bytes depurados: las sesiones no se escriben nunca en el disco del cliente (ni fichero parcial, ni journal, ni WAL; temp_store=MEMORY). La BD del servidor no interviene: solo se recibe una copia por TLS. Una imagen en modo WAL (cabecera 2/2, completa porque la crea la API de copia de SQLite) se normaliza a rollback-journal para que no queden -wal/-shm."""
    if not hasattr(sqlite3.Connection, "deserialize"): raise SystemExit("este cliente requiere Python 3.11+ para depurar el respaldo en memoria; no se guarda nada")
    if len(datos) < 512 or not datos.startswith(b"SQLite format 3\x00"): raise SystemExit("el respaldo descargado no es una base SQLite válida: no se guarda")
    if datos[18:20] != b"\x01\x01": datos = datos[:18] + b"\x01\x01" + datos[20:]
    con = sqlite3.connect(":memory:")
    try:
        con.execute("PRAGMA temp_store=MEMORY"); con.deserialize(datos)
        con.execute("PRAGMA secure_delete=ON")
        with con: con.execute("DELETE FROM sessions")
        con.execute("VACUUM")
        return con.serialize()
    except sqlite3.Error as e: raise SystemExit("el respaldo descargado no es una base SQLite válida o no se pudo depurar (%s): no se guarda" % type(e).__name__)
    finally: con.close()

def _reintentar(fn, *a):
    """En Windows un antivirus o el indexador pueden bloquear un fichero unos instantes (PermissionError): se reintenta brevemente."""
    for i in range(6):
        try: return fn(*a)
        except PermissionError:
            if not _es_windows() or i == 5: raise
            time.sleep(0.25 * (i + 1))

def _borrar(x):
    try: _reintentar(os.remove, x)
    except OSError: pass

_BIN = getattr(os, "O_BINARY", 0)

def descargar(s, carpeta):
    try: c, d, h = s.pedir("GET", "/api/v07/respaldo")
    except (OSError, http.client.HTTPException, ValueError) as e: raise SystemExit("descarga interrumpida (%s): no se ha guardado nada" % type(e).__name__)
    if c != 200: raise SystemExit("el servidor rechazó la descarga (%s): ¿es administrador?" % c)
    # Los nombres de cabecera HTTP no distinguen mayúsculas (RFC 9110) y un proxy/HTTP2 los reenvía en minúscula: búsqueda insensible, SIN relajar la comprobación
    sha = next((v for k, v in h.items() if k.lower() == "x-backup-sha256"), "").strip().lower()
    diag = "[diagnóstico sin datos: %d bytes; cabeceras recibidas (solo nombres): %s; content-encoding=%s]" % (len(d), ",".join(sorted(k.lower() for k in h)), next((v for k, v in h.items() if k.lower() == "content-encoding"), "-"))
    if not sha: raise SystemExit("falta la cabecera X-Backup-SHA256 en la respuesta: no se puede verificar la descarga, no se guarda " + diag)
    if not re.fullmatch(r"[0-9a-f]{64}", sha) or hashlib.sha256(d).hexdigest() != sha: raise SystemExit("hash distinto: descarga dañada, no se guarda " + diag)
    limpio = depurar_en_memoria(d); del d   # ANTES de tocar el disco: en el disco solo entra la copia ya depurada
    carpeta = _preparar_carpeta(carpeta)
    nombre = "respaldo_%s_%s.db" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), uuid.uuid4().hex[:8]); final = os.path.join(carpeta, nombre)
    parcial = os.path.join(carpeta, ".%s.parcial" % nombre); parcial_sha = final + ".sha256.parcial"; creados = [parcial, parcial_sha, parcial + "-journal", parcial + "-wal", parcial + "-shm"]
    try:
        fd = os.open(parcial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _BIN, 0o600)   # nace 0600 (POSIX) / hereda la ACL privada de la carpeta (Windows)
        with os.fdopen(fd, "wb") as f: f.write(limpio); f.flush(); os.fsync(f.fileno())
        if _es_windows(): exigir_acl(parcial)
        v = RB.verificar(parcial)
        if not v["ok"]: raise SystemExit("el respaldo descargado no es íntegro: " + v["motivo"])
        sha_local = hashlib.sha256(limpio).hexdigest()
        fd = os.open(parcial_sha, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _BIN, 0o600)
        with os.fdopen(fd, "wb") as f: f.write(("%s  %s\n" % (sha_local, nombre)).encode())   # binario: sin CRLF en Windows
        _reintentar(os.replace, parcial_sha, final + ".sha256"); _reintentar(os.replace, parcial, final)   # publicación atómica
    except BaseException:   # SystemExit y Ctrl+C incluidos. Tras SIGTERM/SIGKILL no se ejecuta código: por eso en disco nunca hay sesiones
        for x in creados: _borrar(x)
        if not os.path.exists(final): _borrar(final + ".sha256")
        raise
    return {"fichero": final, "sha256": sha_local, "sha256_servidor": sha, "filas_auditoria": v["filas_auditoria"], "sesiones_purgadas": True}

def subir(s, archivo):
    raw = open(archivo, "rb").read(); sha = hashlib.sha256(raw).hexdigest()
    c, d, _ = s.pedir("POST", "/api/v07/respaldo/subir", {"content_b64_zlib": base64.b64encode(zlib.compress(raw)).decode(), "sha256": sha})
    if c != 200: raise SystemExit("el servidor rechazó el respaldo (%s): %s" % (c, d.decode("utf-8", "replace")[:200]))
    return json.loads(d)

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("accion", choices=["descargar", "subir"]); a.add_argument("url"); a.add_argument("--usuario", default="admin"); a.add_argument("--carpeta", default="respaldos"); a.add_argument("--archivo"); a.add_argument("--ca")
    x = a.parse_args(); pw = os.environ.get("AMAZON_PRO_PASSWORD") or getpass.getpass("Contraseña de %s: " % x.usuario); otp = os.environ.get("AMAZON_PRO_OTP") or getpass.getpass("Código TOTP de %s (vacío si el servicio no exige MFA): " % x.usuario) or None; s = Sesion(x.url, x.usuario, pw, x.ca, otp)
    print(json.dumps(descargar(s, x.carpeta) if x.accion == "descargar" else subir(s, x.archivo), indent=1, ensure_ascii=False))
