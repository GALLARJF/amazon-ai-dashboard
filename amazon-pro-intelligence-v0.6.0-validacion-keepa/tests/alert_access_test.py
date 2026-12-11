"""Access to alerts and channel failures: 401 without session, 403 viewer, 200 admin;
no HTTP route can change recipients; every attempt by the viewer is denied. Loopback only."""
import http.cookiejar, json, os, socket, sys, tempfile, threading, unittest, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
for key in list(os.environ):
    if key.startswith(("AMAZON_PRO_ALERT", "AMAZON_PRO_SPAPI", "AMAZON_PRO_ADS", "KEEPA", "OPENAI", "ANTHROPIC")):
        os.environ.pop(key)
VPW, APW = "viewer-pass-" + "x7Qk2m", "admin-pass-" + "p9Zt4w"
os.environ.update(AMAZON_PRO_STAGING="1", AMAZON_PRO_SEED_VIEWERS="auditor", AMAZON_PRO_PASSWORD_AUDITOR=VPW)
EXTERNAL = []
_connect = socket.socket.connect
def guarded(self, address, *a, **k):
    if address[0] not in ("127.0.0.1", "localhost", "::1"):
        EXTERNAL.append(address); raise AssertionError("RED EXTERNA PROHIBIDA")
    return _connect(self, address, *a, **k)
socket.socket.connect = guarded

import server as S
from backend import ai as AI, security_monitor as mon


class Access(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = S.make_server(0, admin_token="t", db_path=os.path.join(tempfile.mkdtemp(), "a.db"),
                                cfg_fn=lambda: AI.config({}), admin_password=APW)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.store = S.APP["store"]
        with cls.store.lock, cls.store.db:
            mon.record_channel_failure(cls.store.db, 1, 1, 1, "SMTPAuthenticationError", final=True)
        cls.admin = cls.login("admin", APW); cls.viewer = cls.login("auditor", VPW)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    @classmethod
    def call(cls, opener, method, path, body=None, csrf=""):
        request = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "X-CSRF-Token": csrf or ""})
        try:
            with opener.open(request, timeout=20) as r: return r.status, r.read()
        except urllib.error.HTTPError as e: return e.code, e.read()

    @classmethod
    def login(cls, user, password):
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        status, body = cls.call(opener, "POST", "/api/login", {"username": user, "password": password})
        assert status == 200, status
        return opener, json.loads(body)["csrf"]

    def anon(self):
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def test_401_403_200_alerts_and_failures(self):
        for path in ("/api/security/alerts", "/api/security/channel-failures"):
            self.assertEqual(self.call(self.anon(), "GET", path)[0], 401, path)
            self.assertEqual(self.call(self.viewer[0], "GET", path)[0], 403, path)
            self.assertEqual(self.call(self.admin[0], "GET", path)[0], 200, path)

    def test_admin_sees_persisted_failures_without_secrets(self):
        status, body = self.call(self.admin[0], "GET", "/api/security/channel-failures")
        data = json.loads(body)["failures"]
        self.assertEqual(status, 200); self.assertIn("SMTPAuthenticationError", [f["kind"] for f in data])
        self.assertIn(1, [f["final"] for f in data])
        self.assertNotIn("password", body.decode().lower())

    def test_viewer_cannot_change_recipients_or_trigger_alerts(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for path in ("/api/security/alerts", "/api/security/recipients", "/api/security/alerts/test",
                         "/api/security/channel-failures"):
                status, _ = self.call(self.viewer[0], method, path, {"to": "x@example.com"}, self.viewer[1])
                self.assertEqual(status, 403, (method, path))

    def test_views_are_audited_and_no_recipient_route_exists(self):
        for path in ("/api/security/alerts", "/api/security/channel-failures"):
            self.assertEqual(self.call(self.admin[0], "GET", path)[0], 200)
        rows = self.store.db.execute("SELECT action FROM audit WHERE action LIKE 'security.%view'").fetchall()
        self.assertTrue({r["action"] for r in rows} >= {"security.alerts.view", "security.channel_failures.view"})
        with open(os.path.join(ROOT, "server.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("/api/security/recipients", source)

    def test_invalid_smtp_config_is_visible_to_admin_only(self):
        import contextlib, io
        bad = {"AMAZON_PRO_ALERT_MODE": "smtp", "AMAZON_PRO_ALERT_FROM": "a@example.test",
               "AMAZON_PRO_ALERT_TO_1": "x@example.test", "AMAZON_PRO_ALERT_TO_2": "x@example.test",
               "AMAZON_PRO_ALERT_TO_3": "y@example.test", "AMAZON_PRO_ALERT_SMTP_HOST": "127.0.0.1",
               "AMAZON_PRO_ALERT_SMTP_USER": "u", "AMAZON_PRO_ALERT_SMTP_PASSWORD": "secreto-no-visible"}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(mon.start_sender(self.store, staging=False, environ=bad))
        status, body = self.call(self.admin[0], "GET", "/api/security/channel-failures")
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertIn("config_invalid:duplicate_recipients", [f["kind"] for f in data["failures"]])
        self.assertFalse(data["health"]["ok"]); self.assertGreaterEqual(data["health"]["config_invalid_24h"], 1)
        self.assertNotIn("secreto-no-visible", body.decode())
        self.assertEqual(self.call(self.viewer[0], "GET", "/api/security/channel-failures")[0], 403)
        self.assertEqual(self.call(self.anon(), "GET", "/api/security/channel-failures")[0], 401)

    def test_zz_no_external_connections(self):
        self.assertEqual(EXTERNAL, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
