"""Durable alerts derived from the application's security audit."""
import json
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

SCHEMA = """
CREATE INDEX IF NOT EXISTS ix_audit_action_ts ON audit(action,ts);
CREATE TABLE IF NOT EXISTS security_alerts(
    id INTEGER PRIMARY KEY, created REAL NOT NULL, rule TEXT NOT NULL, severity TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS security_delivery(
    alert_id INTEGER NOT NULL, slot INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
    due REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(alert_id,slot)
);
CREATE TABLE IF NOT EXISTS security_channel_failures(
    id INTEGER PRIMARY KEY, created REAL NOT NULL, alert_id INTEGER NOT NULL, slot INTEGER NOT NULL,
    attempt INTEGER NOT NULL, kind TEXT NOT NULL, final INTEGER NOT NULL DEFAULT 0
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
        failure = None
        try:
            state = sender(row)
        except Exception as error:
            state = "failed" if row["attempts"] >= 4 else "retry"
            failure = type(error).__name__[:60]
        with store.lock, store.db:
            store.db.execute("""UPDATE security_delivery SET state=?,due=? WHERE alert_id=? AND slot=? AND attempts=?""",
                             (state, at + 60 * 2 ** row["attempts"], row["alert_id"], row["slot"], row["attempts"] + 1))
            if failure:
                record_channel_failure(store.db, row["alert_id"], row["slot"], row["attempts"] + 1, failure,
                                       final=state == "failed", at=at)
        print(json.dumps({"event": "security.delivery", "id": row["alert_id"], "slot": row["slot"], "state": state}), flush=True)


class ConfigError(ValueError):
    """Invalid SMTP alert configuration. Only a fixed code is kept, never configuration values."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


HOSTED_MARKERS = ("AMAZON_PRO_PUBLIC_HOST", "RENDER_EXTERNAL_HOSTNAME", "RENDER", "RENDER_SERVICE_ID",
                  "RENDER_SERVICE_NAME", "RENDER_EXTERNAL_URL")


def staging_declared(environ=None):
    """The ONE criterion the server uses to know it runs as STAGING."""
    env = os.environ if environ is None else environ
    return env.get("AMAZON_PRO_STAGING") == "1"


def send_forbidden_reason(environ=None):
    """Why a manual real send must be refused here, or None on an operator workstation.

    Deliberately stricter than the server: any STAGING value other than empty/"0", any hosting marker
    (even with STAGING unset or "0") and any host name that mentions staging all refuse.
    """
    env = os.environ if environ is None else environ
    flag = (env.get("AMAZON_PRO_STAGING") or "").strip().lower()
    if staging_declared(env) or flag not in ("", "0"):
        return "staging"
    names = " ".join(str(env.get(k) or "") for k in HOSTED_MARKERS if k != "RENDER").lower()
    if "staging" in names:
        return "staging"
    if any(env.get(k) for k in HOSTED_MARKERS):
        return "hosted"
    return None


def record_channel_failure(db, alert_id, slot, attempt, kind, *, final=False, at=None):
    """Persist a delivery failure in SQLite; it never depends on e-mail to be visible."""
    db.execute("INSERT INTO security_channel_failures(created,alert_id,slot,attempt,kind,final) VALUES(?,?,?,?,?,?)",
               (time.time() if at is None else at, alert_id, slot, attempt, str(kind)[:60], 1 if final else 0))


def channel_failures(db, limit=50):
    rows = db.execute("""SELECT id,created,alert_id,slot,attempt,kind,final FROM security_channel_failures
                         ORDER BY id DESC LIMIT ?""", (int(limit),)).fetchall()
    return [dict(row) for row in rows]


def channel_health(db, *, at=None, window=86400):
    """Counters read only from SQLite, so the channel can be supervised without e-mail."""
    now = time.time() if at is None else at
    failed = db.execute("SELECT COUNT(*) FROM security_delivery WHERE state='failed'").fetchone()[0]
    retry = db.execute("SELECT COUNT(*) FROM security_delivery WHERE state IN ('pending','retry')").fetchone()[0]
    invalid = db.execute("SELECT COUNT(*) FROM security_channel_failures WHERE kind LIKE 'config_invalid%' AND created>?",
                         (now - window,)).fetchone()[0]
    last = db.execute("SELECT MAX(created) FROM security_channel_failures").fetchone()[0]
    return {"ok": failed == 0 and invalid == 0, "failed_deliveries": failed, "pending_deliveries": retry,
            "config_invalid_24h": invalid, "last_failure": last}


def start_sender(store, *, staging, environ=None, smtp_factory=None):
    """Build the sender at start-up. An invalid configuration never stops the service: it is
    persisted for the administrator, logged as a fixed event and the channel stays off."""
    try:
        return sender_for(staging=staging, environ=environ, smtp_factory=smtp_factory)
    except ConfigError as error:
        with store.lock, store.db:
            record_channel_failure(store.db, 0, 0, 0, "config_invalid:" + error.code, final=True)
        print(json.dumps({"event": "security.config_invalid", "code": error.code}), flush=True)
        return None


def _valid_address(value):
    return bool(value) and parseaddr(value)[1] == value and value.count("@") == 1 \
        and "\n" not in value and "\r" not in value and " " not in value


def smtp_config(environ=None):
    """Return the validated SMTP settings, or None while the channel is disabled."""
    env = os.environ if environ is None else environ
    if env.get("AMAZON_PRO_ALERT_MODE") != "smtp":
        return None
    sender = env.get("AMAZON_PRO_ALERT_FROM", "")
    recipients = tuple(env.get(f"AMAZON_PRO_ALERT_TO_{slot}", "") for slot in (1, 2, 3))
    if not all(_valid_address(a) for a in (sender, *recipients)):
        raise ConfigError("addresses")
    if len(set(recipients)) != 3:
        raise ConfigError("duplicate_recipients")
    host, user, password = (env.get(f"AMAZON_PRO_ALERT_SMTP_{k}", "") for k in ("HOST", "USER", "PASSWORD"))
    if not all((host, user, password)) or any(c in host + user for c in "\r\n /"):
        raise ConfigError("smtp_incomplete")
    try:
        port = int(env.get("AMAZON_PRO_ALERT_SMTP_PORT") or 465)
    except ValueError:
        raise ConfigError("port") from None
    if not 1 <= port <= 65535:
        raise ConfigError("port")
    return {"sender": sender, "recipients": recipients, "host": host, "user": user,
            "password": password, "port": port}


def build_message(*, sender, destination, alert_id, rule, severity, simulacro=False, now=None):
    """Alert e-mail with a unique Message-ID. A drill is always marked [SIMULACRO]."""
    at = time.time() if now is None else now
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
    message = EmailMessage()
    message["From"], message["To"] = sender, destination
    message["Date"] = formatdate(at, usegmt=True)
    message["Message-ID"] = make_msgid(idstring=f"alerta{alert_id}", domain=sender.rsplit("@", 1)[1])
    prefix = "[SIMULACRO] " if simulacro else ""
    message["Subject"] = f"{prefix}AHT seguridad · {severity} · alerta #{alert_id} · {stamp}"
    if simulacro:
        message.set_content(f"SIMULACRO de alerta #{alert_id} ({stamp}). Es una prueba de recepción: "
                            "no hay incidente ni acción requerida. No contiene datos comerciales.")
    else:
        message.set_content(f"Alerta {alert_id}: {rule} ({stamp}). Revisar el canal interno de incidentes.")
    return message


def deliver(message, config, *, smtp_factory=None, context=None):
    """Send one message. The factory is injectable so tests never leave the machine."""
    if smtp_factory is None:
        context = context or ssl.create_default_context()
        client = smtplib.SMTP_SSL(config["host"], config["port"], timeout=10, context=context)
    else:
        client = smtp_factory(config["host"], config["port"], timeout=10)
    with client:
        client.login(config["user"], config["password"])
        client.send_message(message)


def sender_for(*, staging, environ=None, smtp_factory=None):
    if staging:
        return lambda row: "simulated"
    config = smtp_config(environ)
    if config is None:
        return None

    def send(row):
        message = build_message(sender=config["sender"], destination=config["recipients"][row["slot"] - 1],
                                alert_id=row["alert_id"], rule=row["rule"], severity=row["severity"])
        deliver(message, config, smtp_factory=smtp_factory)
        return "accepted"
    return send
