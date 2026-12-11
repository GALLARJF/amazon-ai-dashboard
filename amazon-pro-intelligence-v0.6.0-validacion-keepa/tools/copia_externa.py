"""Export an authenticated encrypted SQLite snapshot and restore to a fresh path."""
import argparse
from contextlib import closing
from getpass import getpass
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend import respaldo100 as backup

MAGIC = b"AHTBACKUP\x01"
MAX_BYTES = 64 * 1024 * 1024
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=MAGIC)


def _read(path, limit):
    with Path(path).open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError("el archivo supera el límite admitido")
    return data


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
    with tempfile.TemporaryDirectory() as scratch:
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
    with tempfile.TemporaryDirectory(dir=target.parent) as publication:
        encrypted = Path(publication) / "snapshot.aht"
        with encrypted.open("xb") as out:
            out.write(header)
            out.write(ciphertext)
            out.flush()
            os.fsync(out.fileno())
        _publish(encrypted, target)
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
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        candidate = Path(scratch) / "restored.db"
        with candidate.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        evidence = backup.verificar(candidate)
        if not evidence["ok"]:
            raise ValueError("el contenido recuperado no supera la verificación")
        _publish(candidate, target)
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
    except Exception as error:
        parser.exit(1, f"Operación rechazada: {type(error).__name__}\n")


if __name__ == "__main__":
    main()
