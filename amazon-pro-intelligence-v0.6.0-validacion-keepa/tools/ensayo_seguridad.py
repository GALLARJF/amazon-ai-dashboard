"""Repeatable, synthetic operations drill. Never connects to Amazon, SMTP or Drive."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa

from backend import security_monitor as mon
from backend.store import Store
from tools import copia_externa as copies


def must_reject(call, errors):
    try:
        call()
    except errors:
        return
    raise AssertionError("operación inesperadamente permitida")


def main():
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        db, archive, restored = (root / p for p in ("demo.db", "demo.aht", "restored.db"))
        with closing(Store(db).db) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        store = Store(db)
        with closing(store.db):
            marker = "SURVIVES_SYNTHETIC_9f7d"
            store.create_account("synthetic", "Test", "Test")
            kept = store.put("synthetic", "dataset", {"value": marker})
            durable_at = time.monotonic()
            store.create_user("test_user", "Synthetic-Password!42", "viewer", ["synthetic"])
            session = store.login("test_user", "Synthetic-Password!42")["token"]
            store.audit(None, "system", "login.locked", {})
            store.audit(None, "system", "backup.fail", {})
            store.audit(None, "system", "backup.fail", {})
        store = Store(db)
        with closing(store.db), patch("smtplib.SMTP_SSL", side_effect=AssertionError("SMTP must stay offline")) as smtp:
            assert len(mon.summary(store.db)) == 5
            sender = mon.sender_for(staging=True, environ={"AMAZON_PRO_ALERT_MODE": "smtp"})
            at = time.time()
            seen = []

            def simulated(row):
                seen.append((row["rule"], row["slot"]))
                if row["rule"] == "backup_failed" and row["slot"] == 2:
                    raise OSError("synthetic delivery error")
                return sender(row)

            mon.drain(store, simulated, clock=lambda: at)
            assert len(seen) == 5 and not smtp.called
            assert [r["state"] for r in mon.summary(store.db)].count("retry") == 1
            mon.drain(store, sender, clock=lambda: at + 61)
            deliveries = mon.summary(store.db)
            assert all(r["state"] == "simulated" for r in deliveries)
            assert sorted(r["slot"] for r in deliveries if r["severity"] == "critical") == [1, 2, 3]
        print("ALERTAS PASS: 2 destinatarios, 3 en críticas, reintento aislado, cero SMTP")

        private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        evidence = copies.create(db, archive, private.public_key())
        assert marker.encode() not in archive.read_bytes()
        store = Store(db)
        with closing(store.db):
            lost = store.put("synthetic", "dataset", {"value": "AFTER_SNAPSHOT"})
        failure_at = time.monotonic()
        result = copies.restore(archive, restored, private, expected_sha256=evidence["sha256"])
        store = Store(restored)
        with closing(store.db):
            assert result["ok"] and store.verify_audit()[0]
            assert store.get("synthetic", kept)["data"]["value"] == marker
            assert store.get("synthetic", lost) is None
            assert store.session(session) is None
        recovered_at = time.monotonic()
        tampered = root / "tampered.aht"
        content = bytearray(archive.read_bytes())
        content[-1] ^= 1
        tampered.write_bytes(content)
        must_reject(lambda: copies.restore(tampered, root / "no.db", private,
                                          expected_sha256=evidence["sha256"]), (ValueError,))
        must_reject(lambda: copies.restore(tampered, root / "no.db", private,
                                          expected_sha256=hashlib.sha256(content).hexdigest()), (InvalidTag,))
        must_reject(lambda: copies.restore(archive, restored, private,
                                          expected_sha256=evidence["sha256"]), (FileExistsError,))
        assert not (root / "no.db").exists()
        print(json.dumps({"drill": "PASS", "rpo_seconds": round(failure_at - durable_at, 3),
                          "rto_seconds": round(recovered_at - failure_at, 3),
                          "post_snapshot_records_lost": 1, "audit_rows": result["filas_auditoria"],
                          "archive_bytes": evidence["bytes"]}))


if __name__ == "__main__":
    main()
