#!/usr/bin/env python3
"""Respaldo y restauración REMOTOS de Amazon Pro Intelligence (modo cloud), pensado para ejecutarse en el PC del propietario: guarda el respaldo FUERA del disco del servidor.
  python tools/respaldo_remoto.py descargar https://tu-servicio.onrender.com --usuario admin --carpeta respaldos
  python tools/respaldo_remoto.py subir     https://tu-servicio.onrender.com --usuario admin --archivo respaldos/respaldo_XXXX.db
La contraseña se pide en el terminal (getpass) o se lee de AMAZON_PRO_PASSWORD; nunca se pasa por argumentos ni se imprime. Verifica el certificado TLS (salvo --ca para pruebas).
El respaldo descargado es SQLite EN CLARO: se guarda con permisos 0600 en una carpeta 0700, SIN la tabla de sesiones (se depura la copia local; la BD del servidor no se toca) y se publica de forma atómica (sin ficheros parciales). Para almacenamiento externo NO lo subas tal cual: cífralo antes con tools/copia_externa.py."""
import argparse, base64, getpass, hashlib, http.client, http.cookiejar, json, os, sqlite3, ssl, stat, sys, time, urllib.error, urllib.request, uuid, zlib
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

def _preparar_carpeta(carpeta):
    """Carpeta de destino 0700. Si la carpeta final se crea aquí, nace ya con 0700 (mkdir con modo; la umask solo puede restringir). Si ya existía y es accesible a grupo/otros, se rechaza: no se cambian permisos de carpetas ajenas (p. ej. --carpeta .)."""
    carpeta = os.path.abspath(carpeta)
    os.makedirs(os.path.dirname(carpeta), exist_ok=True)
    try: os.mkdir(carpeta, 0o700)
    except FileExistsError:
        st = os.stat(carpeta)
        if not stat.S_ISDIR(st.st_mode): raise SystemExit("la carpeta de destino no es un directorio")
        if os.name != "nt":
            if st.st_uid != os.getuid(): raise SystemExit("la carpeta de destino pertenece a otro usuario")
            if st.st_mode & 0o077: raise SystemExit("la carpeta de destino es accesible a otros usuarios (%o): usa una carpeta nueva o ejecuta chmod 700" % stat.S_IMODE(st.st_mode))
    return carpeta

def purgar_sesiones(ruta):
    """Elimina de la COPIA LOCAL las sesiones autenticadas (token_hash, csrf, caducidad) sin dejar restos en páginas libres (secure_delete + VACUUM), igual que tools/copia_externa.py. Nunca recibe la BD del servidor."""
    with closing(sqlite3.connect(ruta)) as db:
        db.execute("PRAGMA secure_delete=ON")
        with db: db.execute("DELETE FROM sessions")
        db.execute("VACUUM")

def descargar(s, carpeta):
    try: c, d, h = s.pedir("GET", "/api/v07/respaldo")
    except (OSError, http.client.HTTPException, ValueError) as e: raise SystemExit("descarga interrumpida (%s): no se ha guardado nada" % type(e).__name__)
    if c != 200: raise SystemExit("el servidor rechazó la descarga (%s): ¿es administrador?" % c)
    sha = h.get("X-Backup-SHA256", "")
    if hashlib.sha256(d).hexdigest() != sha: raise SystemExit("hash distinto: descarga dañada, no se guarda")
    carpeta = _preparar_carpeta(carpeta)
    nombre = "respaldo_%s_%s.db" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), uuid.uuid4().hex[:8]); final = os.path.join(carpeta, nombre)
    parcial = os.path.join(carpeta, ".%s.parcial" % nombre); parcial_sha = final + ".sha256.parcial"; creados = [parcial, parcial_sha, parcial + "-journal", parcial + "-wal", parcial + "-shm"]
    try:
        fd = os.open(parcial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # nace 0600: nunca existe con permisos más amplios
        with os.fdopen(fd, "wb") as f: f.write(d); f.flush(); os.fsync(f.fileno())
        try: purgar_sesiones(parcial)
        except sqlite3.Error as e: raise SystemExit("el respaldo descargado no es una base SQLite válida o no se pudo depurar (%s): no se guarda" % type(e).__name__)
        v = RB.verificar(parcial)
        if not v["ok"]: raise SystemExit("el respaldo descargado no es íntegro: " + v["motivo"])
        with open(parcial, "rb") as f: sha_local = hashlib.sha256(f.read()).hexdigest()
        fd = os.open(parcial_sha, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f: f.write("%s  %s\n" % (sha_local, nombre))
        os.replace(parcial_sha, final + ".sha256"); os.replace(parcial, final)   # publicación atómica
    except BaseException:   # SystemExit y Ctrl+C incluidos: no quedan parciales ni sidecars huérfanos
        for x in creados:
            try: os.remove(x)
            except OSError: pass
        if not os.path.exists(final):
            try: os.remove(final + ".sha256")
            except OSError: pass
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
