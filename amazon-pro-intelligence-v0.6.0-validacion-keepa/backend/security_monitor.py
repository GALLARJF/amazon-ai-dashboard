"""Durable alerts derived from the application's security audit."""
import json
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import parseaddr

SCHEMA = """
CREATE INDEX IF NOT EXISTS ix_audit_action_ts ON audit(action,ts);
CREATE TABLE IF NOT EXISTS security_alerts(
    id INTEGER PRIMARY KEY, created REAL NOT NULL, rule TEXT NOT NULL, severity TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS security_delivery(
    alert_id INTEGER NOT NULL, slot INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
    due REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(alert_id,slot)
);
"""
RULES = {
    "login.locked": ("account_locked", "warning"),
    "login.fail": ("authentication_burst", "warning"),
    "backup.fail": ("backup_failed", "critical"),
    "backup.stale": ("backup_overdue", "critical"),
    "user.recover_password": ("credential_recovered", "critical"),
    "viewer.write_blocked": ("viewer_write_burst", "warning"),
}
BURSTS = {"login.fail": 12, "viewer.write_blocked": 10}
WINDOW = 300


def register(db, action, at):
    rule, severity = RULES[action]
    minimum = BURSTS.get(action)
    if minimum:
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at - WINDOW))
        count = db.execute("SELECT COUNT(*) FROM audit WHERE action=? AND ts>=?", (action, since)).fetchone()[0]
        if count < minimum:
            return None
    if db.execute("SELECT 1 FROM security_alerts WHERE rule=? AND created>?", (rule, at - WINDOW)).fetchone():
        return None
    alert_id = db.execute("INSERT INTO security_alerts(created,rule,severity) VALUES(?,?,?)",
                          (at, rule, severity)).lastrowid
    slots = (1, 2, 3) if severity == "critical" else (1, 2)
    db.executemany("INSERT INTO security_delivery(alert_id,slot) VALUES(?,?)", ((alert_id, slot) for slot in slots))
    return {"event": "security.alert", "id": alert_id, "rule": rule, "severity": severity}


def summary(db):
    data = db.execute("""SELECT a.id,a.created,a.rule,a.severity,d.slot,d.state,d.attempts
                         FROM security_alerts a JOIN security_delivery d ON a.id=d.alert_id
                         WHERE a.id IN (SELECT id FROM security_alerts ORDER BY id DESC LIMIT 50)
                         ORDER BY a.id DESC,d.slot""").fetchall()
    return [dict(row) for row in data]


def drain(store, sender, *, clock=time.time):
    """Lease each delivery, allowing other destinations to proceed after a failure."""
    at = clock()
    with store.lock:
        rows = store.db.execute("""SELECT d.alert_id,d.slot,d.attempts,a.rule,a.severity
                                   FROM security_delivery d JOIN security_alerts a ON a.id=d.alert_id
                                   WHERE d.state IN ('pending','retry') AND d.due<=?
                                   ORDER BY d.alert_id,d.slot LIMIT 30""", (at,)).fetchall()
    for row in rows:
        with store.lock, store.db:
            claim = store.db.execute("""UPDATE security_delivery SET due=?,attempts=attempts+1
                                        WHERE alert_id=? AND slot=? AND due<=? AND attempts=?
                                        AND state IN ('pending','retry')""",
                                     (at + 120, row["alert_id"], row["slot"], at, row["attempts"]))
        if not claim.rowcount:
            continue
        try:
            state = sender(row)
        except Exception:
            state = "failed" if row["attempts"] >= 4 else "retry"
        with store.lock, store.db:
            store.db.execute("""UPDATE security_delivery SET state=?,due=? WHERE alert_id=? AND slot=? AND attempts=?""",
                             (state, at + 60 * 2 ** row["attempts"], row["alert_id"], row["slot"], row["attempts"] + 1))
        print(json.dumps({"event": "security.delivery", "id": row["alert_id"], "slot": row["slot"], "state": state}), flush=True)


def sender_for(*, staging, environ=None):
    env = os.environ if environ is None else environ
    if staging:
        return lambda row: "simulated"
    if env.get("AMAZON_PRO_ALERT_MODE") != "smtp":
        return None
    sender = env["AMAZON_PRO_ALERT_FROM"]
    recipients = tuple(env[f"AMAZON_PRO_ALERT_TO_{slot}"] for slot in (1, 2, 3))
    addresses = (sender, *recipients)
    if len(set(recipients)) != 3 or any(parseaddr(a)[1] != a or "@" not in a or "\n" in a or "\r" in a for a in addresses):
        raise ValueError("configuración de destinatarios de seguridad inválida")
    host, user, password = (env[f"AMAZON_PRO_ALERT_SMTP_{k}"] for k in ("HOST", "USER", "PASSWORD"))
    if not all((host, user, password)):
        raise ValueError("configuración SMTP incompleta")

    def send(row):
        message = EmailMessage()
        destination = recipients[row["slot"] - 1]
        message["From"], message["To"] = sender, destination
        message["Subject"] = f"AHT seguridad: {row['severity']}"
        message.set_content(f"Alerta {row['alert_id']}: {row['rule']}. Revisar el canal interno de incidentes.")
        with smtplib.SMTP_SSL(host, 465, timeout=10, context=ssl.create_default_context()) as client:
            client.login(user, password)
            client.send_message(message)
        return "accepted"
    return send
