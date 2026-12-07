"""Alert channel: message builder, SMTP against a LOOPBACK fake server, config validation,
persistent channel failures, drill tool and staging (zero SMTP). No external connections."""
import email, email.policy, os, socket, sys, tempfile, threading, unittest, smtplib
from contextlib import closing
from functools import partial
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
for key in list(os.environ):
    if key.startswith(("AMAZON_PRO_ALERT", "AMAZON_PRO_SPAPI", "KEEPA", "OPENAI", "ANTHROPIC")):
        os.environ.pop(key)
EXTERNAL = []
_connect = socket.socket.connect
def guarded(self, address, *a, **k):
    if address[0] not in ("127.0.0.1", "localhost", "::1"):
        EXTERNAL.append(address)
        raise AssertionError("RED EXTERNA PROHIBIDA %r" % (address,))
    return _connect(self, address, *a, **k)
socket.socket.connect = guarded

from backend import security_monitor as mon
from backend.store import Store
from tools import simulacro_alerta as drill


class FakeSMTP:
    """Minimal single-threaded SMTP server bound to 127.0.0.1 (AUTH PLAIN, no TLS)."""
    def __init__(self, reject_auth=False):
        self.messages, self.connections, self.reject_auth = [], 0, reject_auth
        self.server = socket.socket(); self.server.bind(("127.0.0.1", 0)); self.server.listen(5)
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self.session, args=(conn,), daemon=True).start()

    def session(self, conn):
        f = conn.makefile("rwb", buffering=0)
        send = lambda text: f.write((text + "\r\n").encode())
        send("220 fake ESMTP")
        data, buffer = False, []
        while True:
            line = f.readline()
            if not line:
                return
            text = line.decode(errors="replace").rstrip("\r\n")
            if data:
                if text == ".":
                    self.messages.append("\n".join(buffer)); data, buffer = False, []; send("250 queued")
                else:
                    buffer.append(text[1:] if text.startswith("..") else text)
                continue
            cmd = text.upper()
            if cmd.startswith("EHLO"):
                f.write(b"250-fake\r\n250 AUTH PLAIN\r\n")
            elif cmd.startswith("AUTH"):
                send("535 denied" if self.reject_auth else "235 ok")
            elif cmd.startswith(("MAIL", "RCPT")):
                send("250 ok")
            elif cmd == "DATA":
                data = True; send("354 go")
            elif cmd == "QUIT":
                send("221 bye"); conn.close(); return
            else:
                send("250 ok")

    def close(self):
        self.server.close()


def env(port, **extra):
    base = {"AMAZON_PRO_ALERT_MODE": "smtp", "AMAZON_PRO_ALERT_FROM": "alertas@example.test",
            "AMAZON_PRO_ALERT_TO_1": "uno@example.test", "AMAZON_PRO_ALERT_TO_2": "dos@example.test",
            "AMAZON_PRO_ALERT_TO_3": "tres@example.test", "AMAZON_PRO_ALERT_SMTP_HOST": "127.0.0.1",
            "AMAZON_PRO_ALERT_SMTP_USER": "usuario", "AMAZON_PRO_ALERT_SMTP_PASSWORD": "clave-de-prueba",
            "AMAZON_PRO_ALERT_SMTP_PORT": str(port)}
    base.update(extra)
    return base


def plain(host, port, timeout=10):
    return smtplib.SMTP(host, port, timeout=timeout)


class AlertChannel(unittest.TestCase):
    def setUp(self):
        self.smtp = FakeSMTP(); self.addCleanup(self.smtp.close)
        self.tmp = tempfile.mkdtemp()

    def store(self):
        store = Store(os.path.join(self.tmp, "a.db")); self.addCleanup(store.db.close); return store

    def test_message_builder(self):
        m = mon.build_message(sender="a@example.test", destination="b@example.test", alert_id=7,
                              rule="backup_failed", severity="critical", simulacro=True, now=0)
        self.assertEqual(m["Subject"], "[SIMULACRO] AHT seguridad · critical · alerta #7 · 1970-01-01T00:00:00Z")
        self.assertTrue(m["Message-ID"].startswith("<") and "alerta7" in m["Message-ID"] and m["Message-ID"].endswith("@example.test>"))
        self.assertIn("Date", m); self.assertIn("SIMULACRO", m.get_content())
        real = mon.build_message(sender="a@example.test", destination="b@example.test", alert_id=7,
                                 rule="backup_failed", severity="critical", now=0)
        self.assertNotIn("SIMULACRO", real["Subject"])
        ids = {mon.build_message(sender="a@example.test", destination="b@example.test", alert_id=7,
                                 rule="r", severity="warning")["Message-ID"] for _ in range(5)}
        self.assertEqual(len(ids), 5)

    def test_real_sender_delivers_to_loopback_server(self):
        sender = mon.sender_for(staging=False, environ=env(self.smtp.port), smtp_factory=plain)
        self.assertEqual(sender({"alert_id": 3, "slot": 2, "rule": "account_locked", "severity": "warning"}), "accepted")
        self.assertEqual(len(self.smtp.messages), 1)
        body = self.smtp.messages[0]
        parsed = email.message_from_string(body, policy=email.policy.default)
        self.assertEqual(parsed["To"], "dos@example.test"); self.assertIn("alerta #3", parsed["Subject"])
        self.assertNotIn("SIMULACRO", parsed["Subject"])
        self.assertNotIn("clave-de-prueba", body)

    def test_config_validation_and_disabled_channel(self):
        self.assertIsNone(mon.sender_for(staging=False, environ={}))
        self.assertIsNone(mon.sender_for(staging=False, environ={"AMAZON_PRO_ALERT_MODE": "off"}))
        bad = [env(1, AMAZON_PRO_ALERT_TO_3="uno@example.test"), env(1, AMAZON_PRO_ALERT_FROM="x\r\nBcc: z@e.test"),
               env(1, AMAZON_PRO_ALERT_SMTP_PASSWORD=""), env(1, AMAZON_PRO_ALERT_SMTP_PORT="abc"),
               env(1, AMAZON_PRO_ALERT_SMTP_PORT="70000"), env(1, AMAZON_PRO_ALERT_TO_1="no-es-correo")]
        for config in bad:
            with self.assertRaises(mon.ConfigError) as ctx:
                mon.smtp_config(config)
            self.assertNotIn("clave-de-prueba", str(ctx.exception))
        missing = env(1); missing.pop("AMAZON_PRO_ALERT_TO_2")
        with self.assertRaises(mon.ConfigError): mon.smtp_config(missing)

    def test_staging_never_opens_smtp(self):
        before = self.smtp.connections
        with patch("smtplib.SMTP_SSL", side_effect=AssertionError("SMTP en staging")), \
             patch("smtplib.SMTP", side_effect=AssertionError("SMTP en staging")):
            sender = mon.sender_for(staging=True, environ=env(self.smtp.port))
            self.assertEqual(sender({"alert_id": 1, "slot": 1, "rule": "r", "severity": "critical"}), "simulated")
        self.assertEqual(self.smtp.connections, before)

    def test_failures_are_persisted_and_retried_without_email(self):
        store = self.store()
        for _ in range(12): store.audit(None, "system", "backup.fail", {})
        def broken(row): raise smtplib.SMTPAuthenticationError(535, b"secreto-no-debe-guardarse")
        t = 1_000_000.0
        for i in range(6):
            mon.drain(store, broken, clock=lambda i=i: t + i * 3000)
        failures = mon.channel_failures(store.db)
        self.assertTrue(failures)
        self.assertTrue(all(f["kind"] == "SMTPAuthenticationError" for f in failures))
        self.assertGreaterEqual(sum(f["final"] for f in failures), 1)
        self.assertNotIn("secreto", repr(failures))
        states = {r["state"] for r in mon.summary(store.db)}
        self.assertIn("failed", states)
        with patch("smtplib.SMTP_SSL", side_effect=AssertionError("no debe usar correo")):
            mon.channel_failures(store.db)  # consulta persistente: no depende del canal

    def test_one_failing_recipient_does_not_block_others(self):
        store = self.store(); store.audit(None, "system", "login.locked", {})
        def partial_fail(row):
            if row["slot"] == 1: raise OSError("x")
            return "accepted"
        mon.drain(store, partial_fail, clock=lambda: 2_000_000.0)
        got = {(r["slot"], r["state"]) for r in mon.summary(store.db)}
        self.assertEqual(got, {(1, "retry"), (2, "accepted")})
        self.assertEqual(len(mon.channel_failures(store.db)), 1)

    def test_drill_tool_dry_run_sends_nothing(self):
        lines = []
        result = drill.run(["--to", "uno@example.test"], environ=env(self.smtp.port), smtp_factory=plain, out=lines.append)
        self.assertFalse(result["sent"]); self.assertEqual(self.smtp.connections, 0)
        self.assertTrue(any("[SIMULACRO]" in l for l in lines))

    def test_drill_tool_sends_exactly_one_marked_message(self):
        result = drill.run(["--to", "dos@example.test", "--confirmar-envio"], environ=env(self.smtp.port),
                           smtp_factory=plain, out=lambda *_: None)
        self.assertTrue(result["sent"])
        self.assertEqual(len(self.smtp.messages), 1); self.assertEqual(self.smtp.connections, 1)
        m = self.smtp.messages[0]
        self.assertIn("Subject: [SIMULACRO]", m); self.assertIn("To: dos@example.test", m)
        self.assertIn(result["message_id"], m)

    def test_drill_tool_rejections(self):
        e = env(self.smtp.port)
        for argv in (["--to", "otro@example.test", "--confirmar-envio"],
                     ["--to", "uno@example.test,dos@example.test", "--confirmar-envio"]):
            with self.assertRaises(SystemExit): drill.run(argv, environ=e, smtp_factory=plain, out=lambda *_: None)
        with self.assertRaises(SystemExit):
            drill.run(["--to", "uno@example.test", "--confirmar-envio"], environ=dict(e, AMAZON_PRO_STAGING="1"),
                      smtp_factory=plain, out=lambda *_: None)
        with self.assertRaises(SystemExit):
            drill.run(["--to", "uno@example.test", "--confirmar-envio"], environ=dict(e, AMAZON_PRO_ALERT_SMTP_PASSWORD=""),
                      smtp_factory=plain, out=lambda *_: None)
        self.assertEqual(self.smtp.connections, 0)

    def test_auth_rejection_raises(self):
        bad = FakeSMTP(reject_auth=True); self.addCleanup(bad.close)
        sender = mon.sender_for(staging=False, environ=env(bad.port), smtp_factory=plain)
        with self.assertRaises(smtplib.SMTPAuthenticationError):
            sender({"alert_id": 1, "slot": 1, "rule": "r", "severity": "warning"})
        self.assertEqual(bad.messages, [])

    def test_drill_refuses_staging_or_hosted_whatever_the_rest_of_the_environment(self):
        valid = env(self.smtp.port)
        cases = {
            "staging+config válida": dict(valid, AMAZON_PRO_STAGING="1"),
            "staging+sin config": {"AMAZON_PRO_STAGING": "1"},
            "staging+config incompleta": {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_ALERT_FROM": "a@example.test"},
            "staging+modo apagado": {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_ALERT_MODE": "off"},
            "staging con otro valor": dict(valid, AMAZON_PRO_STAGING="true"),
            "staging=0 pero host público": dict(valid, AMAZON_PRO_STAGING="0", AMAZON_PRO_PUBLIC_HOST="x.onrender.com"),
            "sin staging pero Render": dict(valid, RENDER_EXTERNAL_HOSTNAME="algo.onrender.com"),
            "sin staging pero RENDER": dict(valid, RENDER="true"),
            "nombre de host staging": dict(valid, AMAZON_PRO_PUBLIC_HOST="amazon-pro-intelligence-staging-7cna.onrender.com"),
        }
        for name, environ in cases.items():
            for argv in (["--to", "uno@example.test", "--confirmar-envio"], ["--to", "uno@example.test"], []):
                with self.assertRaises(SystemExit, msg=name) as ctx:
                    drill.run(argv, environ=environ, smtp_factory=plain, out=lambda *_: None)
                self.assertIn("rechazado", str(ctx.exception), name)
        self.assertEqual(self.smtp.connections, 0)
        self.assertIsNone(mon.send_forbidden_reason({}))
        self.assertIsNone(mon.send_forbidden_reason({"AMAZON_PRO_STAGING": "0"}))

    def test_one_staging_criterion_shared_by_server_and_tool(self):
        self.assertTrue(mon.staging_declared({"AMAZON_PRO_STAGING": "1"}))
        for value in ("0", "", "true", "yes", None):
            environ = {} if value is None else {"AMAZON_PRO_STAGING": value}
            self.assertFalse(mon.staging_declared(environ))
        with open(os.path.join(ROOT, "server.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("STAGING = MON.staging_declared()", source)
        self.assertNotIn('os.environ.get("AMAZON_PRO_STAGING") == "1"', source)

    def test_invalid_config_is_persisted_and_service_keeps_running(self):
        import io, contextlib, json as _json
        store = self.store()
        bad = env(self.smtp.port, AMAZON_PRO_ALERT_TO_3="uno@example.test", AMAZON_PRO_ALERT_SMTP_PASSWORD="clave-de-prueba")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(mon.start_sender(store, staging=False, environ=bad))
        event = _json.loads(out.getvalue().strip().splitlines()[-1])
        self.assertEqual(event, {"event": "security.config_invalid", "code": "duplicate_recipients"})
        self.assertNotIn("clave-de-prueba", out.getvalue())
        reopened = Store(os.path.join(self.tmp, "a.db")); self.addCleanup(reopened.db.close)
        rows = mon.channel_failures(reopened.db)
        self.assertEqual([(r["kind"], r["final"]) for r in rows], [("config_invalid:duplicate_recipients", 1)])
        health = mon.channel_health(reopened.db)
        self.assertFalse(health["ok"]); self.assertEqual(health["config_invalid_24h"], 1)
        self.assertEqual(self.smtp.connections, 0)

    def test_disabled_or_staging_does_not_register_config_failures(self):
        store = self.store()
        self.assertIsNone(mon.start_sender(store, staging=False, environ={}))
        self.assertIsNone(mon.start_sender(store, staging=False, environ={"AMAZON_PRO_ALERT_MODE": "off"}))
        sender = mon.start_sender(store, staging=True, environ=env(1, AMAZON_PRO_ALERT_TO_3="uno@example.test"))
        self.assertEqual(sender({"alert_id": 1, "slot": 1, "rule": "r", "severity": "warning"}), "simulated")
        self.assertEqual(mon.channel_failures(store.db), [])
        self.assertTrue(mon.channel_health(store.db)["ok"])

    def test_health_reflects_failed_deliveries(self):
        store = self.store()
        for _ in range(12): store.audit(None, "system", "backup.fail", {})
        def broken(row): raise OSError("x")
        for i in range(6): mon.drain(store, broken, clock=lambda i=i: 3_000_000.0 + i * 3000)
        health = mon.channel_health(store.db, at=3_000_000.0)
        self.assertFalse(health["ok"]); self.assertEqual(health["failed_deliveries"], 3)

    def test_zz_no_external_connections(self):
        self.assertEqual(EXTERNAL, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
