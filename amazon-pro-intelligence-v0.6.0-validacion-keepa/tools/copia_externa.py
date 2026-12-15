"""Export an authenticated encrypted SQLite snapshot and restore to a fresh path."""
import argparse
from contextlib import closing
from getpass import getpass
import hashlib
import os
from pathlib import Path
import sqlite3
import shutil
import sys
import tempfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend import respaldo100 as backup
from tools import respaldo_remoto as RR

MAGIC = b"AHTBACKUP\x01"
MAX_BYTES = 64 * 1024 * 1024
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=MAGIC)


def _read(path, limit):
    with Path(path).open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("el archivo supera el límite admitido")
    return data


class LimpiezaIncompleta(RuntimeError):
    """La operación terminó pero quedó una carpeta de trabajo sin borrar; el mensaje solo contiene la ruta."""
    def __init__(self, ruta): super().__init__("RESIDUOS: no se pudo borrar %s; bórrala a mano" % ruta); self.ruta = ruta


EJECUTAR_ACL = None   # gancho de pruebas: sustituye a icacls/whoami (ensayo del orden de protección de la ACL sin Windows)


class _DirPrivado:
    """Carpeta de trabajo privada DESDE su creación (antes de escribir ningún dato) y borrada siempre, también ante fallo.
    POSIX: mkdtemp (0700) comprobado. Windows: se restringe la ACL con icacls (solo usuario actual + SYSTEM, sin herencia) y se exige que quede así ANTES de crear ficheros dentro (los ficheros la heredan)."""
    def __init__(self, parent=None, ejecutar=None):
        self.parent, self.ejecutar = parent, ejecutar or EJECUTAR_ACL
    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix="aht_", dir=self.parent)
        try:
            if RR._es_windows():
                RR.proteger_acl(self.path, self.ejecutar); RR.exigir_acl(self.path, self.ejecutar, estricto=True)
            else:
                os.chmod(self.path, 0o700); st = os.stat(self.path)
                if st.st_mode & 0o077 or st.st_uid != os.getuid(): raise ValueError("la carpeta de trabajo no es privada")
        except BaseException:
            shutil.rmtree(self.path, ignore_errors=True); raise
        return self.path
    def __exit__(self, tipo, valor, tb):
        def _forzar(func, ruta, info):   # reintento único con permisos de escritura (p. ej. solo lectura en Windows)
            try: os.chmod(ruta, 0o700); func(ruta)
            except OSError: pass
        shutil.rmtree(self.path, onerror=_forzar)
        if os.path.exists(self.path):    # el fallo de limpieza NO se silencia: puede contener la base descifrada
            if valor is None: raise LimpiezaIncompleta(self.path)
            if hasattr(valor, "add_note"): valor.add_note("RESIDUOS en %s" % self.path)
            sys.stderr.write("AVISO: no se pudo borrar la carpeta de trabajo (puede contener datos descifrados): %s\n" % self.path)
        return False


def _abrir_nuevo(path):
    """Crea el fichero de forma exclusiva y, en POSIX, con 0600 desde el primer byte (sin depender del umask)."""
    if os.name == "nt":
        open(path, "xb").close()   # fichero VACÍO: se verifica su ACL (solo usuario actual + SYSTEM) ANTES de escribir ningún dato
        try: RR.exigir_acl(str(path), EJECUTAR_ACL, estricto=True)
        except BaseException:
            try: os.remove(path)
            except OSError: pass
            raise
        return open(path, "wb")
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")


def _exigir_privado(target):
    """Tras publicar: el resultado debe ser privado; si no, se elimina y se rechaza (nada queda accesible a terceros)."""
    try:
        if RR._es_windows(): RR.exigir_acl(str(target), EJECUTAR_ACL, estricto=True)
        elif os.stat(target).st_mode & 0o077: raise ValueError("el fichero publicado no es privado")
    except BaseException:
        try: os.remove(target)
        except OSError: pass
        raise


def _publish(source, target):
    """Write-once atomic publication on the local operator filesystem."""
    if os.name != "nt":
        os.chmod(source, 0o600)  # la copia y la base restaurada nunca nacen legibles por otros usuarios, con independencia del umask
    if os.name == "nt":
        os.rename(source, target)
    else:
        os.link(source, target)


def create(db_path, archive, public):
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size < 3072:
        raise ValueError("se requiere RSA de al menos 3072 bits")
    target = Path(archive).resolve()
    with _DirPrivado() as scratch:
        result = backup.respaldar(db_path, scratch)
        snapshot = Path(result["fichero"])
        if snapshot.stat().st_size > MAX_BYTES:
            raise ValueError("la copia supera 64 MiB")
        with closing(sqlite3.connect(snapshot)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM sessions")
        with closing(sqlite3.connect(snapshot)) as db:
            db.execute("VACUUM")
        if not backup.verificar(snapshot)["ok"]:
            raise ValueError("la copia depurada perdió la integridad")
        key, nonce = AESGCM.generate_key(256), os.urandom(12)
        wrapped = public.encrypt(key, OAEP)
        header = MAGIC + len(wrapped).to_bytes(2, "big") + wrapped + nonce
        data = _read(snapshot, MAX_BYTES)
        ciphertext = AESGCM(key).encrypt(nonce, data, header)
        if AESGCM(key).decrypt(nonce, ciphertext, header) != data:
            raise ValueError("la copia cifrada no se pudo verificar")
    with _DirPrivado(target.parent) as publication:
        encrypted = Path(publication) / "snapshot.aht"
        with _abrir_nuevo(encrypted) as out:
            out.write(header)
            out.write(ciphertext)
            out.flush()
            os.fsync(out.fileno())
        _publish(encrypted, target)
    _exigir_privado(target)
    return {"sha256": backup._sha(target), "bytes": target.stat().st_size}


def restore(archive, db_path, private, *, expected_sha256):
    if not isinstance(private, rsa.RSAPrivateKey) or private.key_size < 3072:
        raise ValueError("se requiere RSA de al menos 3072 bits")
    target = Path(db_path).resolve()
    envelope = _read(archive, MAX_BYTES + 2048)
    if hashlib.sha256(envelope).hexdigest() != expected_sha256.lower():
        raise ValueError("el SHA-256 del archivo no coincide")
    offset = len(MAGIC)
    wrapped_size = int.from_bytes(envelope[offset:offset + 2], "big")
    start = offset + 2
    end = start + wrapped_size
    if not envelope.startswith(MAGIC) or wrapped_size != private.key_size // 8 or len(envelope) < end + 28:
        raise ValueError("formato de respaldo inválido")
    key = private.decrypt(envelope[start:end], OAEP)
    data = AESGCM(key).decrypt(envelope[end:end + 12], envelope[end + 12:], envelope[:end + 12])
    with _DirPrivado(target.parent) as scratch:
        candidate = Path(scratch) / "restored.db"
        with _abrir_nuevo(candidate) as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        evidence = backup.verificar(candidate)
        if not evidence["ok"]:
            raise ValueError("el contenido recuperado no supera la verificación")
        _publish(candidate, target)
    _exigir_privado(target)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("create", "restore"))
    parser.add_argument("--db", required=True)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "create":
            key = serialization.load_pem_public_key(Path(args.key).read_bytes())
            print(create(args.db, args.archive, key))
        else:
            if not args.sha256:
                parser.error("restore requiere el SHA-256 conservado fuera del destino")
            password = getpass("Contraseña de la clave privada: ").encode()
            key = serialization.load_pem_private_key(Path(args.key).read_bytes(), password)
            evidence = restore(args.archive, args.db, key, expected_sha256=args.sha256)
            print({"integridad": evidence["ok"], "filas_auditoria": evidence["filas_auditoria"]})
    except LimpiezaIncompleta as error:
        parser.exit(3, f"{error}\nEl resultado pudo publicarse; trátalo como NO FIABLE hasta borrar los residuos.\n")
    except Exception as error:
        notas = "".join(" " + n for n in getattr(error, "__notes__", []))
        parser.exit(1, f"Operación rechazada: {type(error).__name__}{notas}\n")


if __name__ == "__main__":
    main()
