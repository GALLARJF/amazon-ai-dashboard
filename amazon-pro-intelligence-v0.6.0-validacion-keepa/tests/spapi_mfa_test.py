"""Verify the MFA policy with disposable identities, factors and databases."""
import base64
from concurrent.futures import ThreadPoolExecutor
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import auth_policy as auth
from backend.store import Store

PASSWORD = "Synthetic-Password!42"
REPLACEMENT = "Replace-Test-Password!78"
RFC_SECRET = b"12345678901234567890"


class Authentication(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "temporary.db")
        self.at = 1800000000
        self.key = secrets.token_bytes(20)

    def store(self, path=None, key=None, *, strict=True):
        instance = Store(path or self.path, factors={"auditor": key or self.key},
                         require_mfa=strict, clock=lambda: self.at)
        self.addCleanup(instance.db.close)
        return instance

    def otp(self, key=None):
        return auth.totp(key or self.key, self.at // auth.TOTP_PERIOD)

    def test_rfc_vectors(self):
        self.assertEqual(auth.totp(RFC_SECRET, 59 // 30, 8), "94287082")
        self.assertEqual(auth.totp(RFC_SECRET, 20000000000 // 30, 8), "65353130")
        self.assertIsNone(auth.matching_step(RFC_SECRET, "１２３４５６", self.at))
        encoded = base64.b32encode(self.key).decode("ascii")
        with self.assertRaisesRegex(ValueError, "configuración de factores"):
            auth.load_factors(json.dumps({"auditor": encoded, "other": encoded}))

    def test_factor_required_and_replay_survives_restart(self):
        st = self.store()
        st.create_user("auditor", PASSWORD, "admin", [])
        st.create_user("unconfigured", PASSWORD, "analyst", [])
        self.assertIsNone(st.login("auditor", PASSWORD))
        self.assertIsNone(st.login("unconfigured", PASSWORD, self.otp()))
        self.assertIsNotNone(st.login("auditor", PASSWORD, self.otp()))
        reopened = self.store()
        self.assertIsNone(reopened.login("auditor", PASSWORD, self.otp()))
        self.at += auth.TOTP_PERIOD
        self.assertIsNotNone(reopened.login("auditor", PASSWORD, self.otp()))

    def test_lock_persists_and_recovers(self):
        st = self.store()
        st.create_user("auditor", PASSWORD, "analyst", [])
        for _ in range(auth.FAILURE_LIMIT - 1):
            self.assertIsNone(st.login("auditor", "incorrect"))
        reopened = self.store()
        self.assertIsNone(reopened.login("auditor", PASSWORD, ""))
        self.assertIsNone(reopened.login("auditor", PASSWORD, self.otp()))
        self.assertEqual(reopened.audit_list()[0]["action"], "login.locked")
        self.at += auth.LOCK_SECONDS
        self.assertIsNotNone(reopened.login("auditor", PASSWORD, self.otp()))

    def test_parallel_replay(self):
        st = self.store()
        st.create_user("auditor", PASSWORD, "admin", [])
        other = self.store()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda db: db.login("auditor", PASSWORD, self.otp()), (st, other)))
        self.assertEqual(sum(result is not None for result in results), 1)

    def test_password_policy_and_factor_recovery(self):
        st = self.store()
        with self.assertRaises(ValueError):
            st.create_user("auditor", "Auditor-invalid-42!", "admin", [])
        st.create_user("auditor", PASSWORD, "admin", [])
        session = st.login("auditor", PASSWORD, self.otp())["token"]
        with self.assertRaises(ValueError):
            st.rotate_password("auditor", REPLACEMENT)
        new_key = secrets.token_bytes(20)
        while self.otp(new_key) == self.otp():
            new_key = secrets.token_bytes(20)
        restarted = self.store(key=new_key)
        restarted.revoke_sessions()
        restarted.rotate_password("auditor", REPLACEMENT, recovery=True)
        self.assertIsNone(restarted.session(session))
        self.assertIsNone(restarted.login("auditor", REPLACEMENT, self.otp()))
        self.assertIsNotNone(restarted.login("auditor", REPLACEMENT, self.otp(new_key)))
        with self.assertRaises(ValueError):
            restarted.rotate_password("auditor", PASSWORD, recovery=True)
        self.at += auth.PASSWORD_MAX_AGE
        self.assertIsNone(restarted.login("auditor", REPLACEMENT, self.otp(new_key)))

    def test_legacy_user_requires_rotation(self):
        legacy = self.store(strict=False)
        legacy.create_user("auditor", "legacy-password", "admin", [])
        with legacy.db:
            legacy.db.execute("DELETE FROM password_history")
        strict = self.store()
        self.assertIsNone(strict.login("auditor", "legacy-password", self.otp()))
        strict.rotate_password("auditor", REPLACEMENT)
        self.assertIsNotNone(strict.login("auditor", REPLACEMENT, self.otp()))

    def test_restored_factor_window_and_local_recovery_boundary(self):
        from tools.restablecer_admin import restablecer

        st = self.store()
        st.create_user("auditor", PASSWORD, "admin", [])
        st.protect_restored_factors()
        self.assertIsNone(st.login("auditor", PASSWORD, self.otp()))
        self.at += 2 * auth.TOTP_PERIOD
        self.assertIsNotNone(st.login("auditor", PASSWORD, self.otp()))
        self.assertFalse(restablecer(self.path, REPLACEMENT)[0])
        self.assertFalse((Path(self.tmp.name) / "copias").exists())

    def test_http_without_writing_staging_data(self):
        encoded = base64.b32encode(self.key).decode("ascii")
        os.environ.update(AMAZON_PRO_STAGING="1", AMAZON_PRO_PUBLIC_HOST="mfa-test.example.com",
                          AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_MFA_CONFIG=json.dumps({"admin": encoded}),
                          AMAZON_PRO_SEED_USERS="", AMAZON_PRO_SEED_VIEWERS="", AMAZON_PRO_ROTATE="")
        import server
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured), server.make_server(0, db_path=self.path, admin_password=PASSWORD) as app:
            worker = threading.Thread(target=app.serve_forever)
            worker.start()
            cookie = ""

            def request(path, data=None, csrf=None):
                conn = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=5)
                headers = {"Host": "mfa-test.example.com", "X-Forwarded-Proto": "https", "Cookie": cookie}
                if data is not None:
                    headers["Content-Type"] = "application/json"
                if csrf:
                    headers["X-CSRF-Token"] = csrf
                try:
                    conn.request("GET" if data is None else "POST", path,
                                 None if data is None else json.dumps(data), headers)
                    result = conn.getresponse()
                    return result.status, result.getheader("Set-Cookie"), json.loads(result.read())
                finally:
                    conn.close()

            try:
                body = {"username": "admin", "password": PASSWORD}
                self.assertEqual(request("/api/login", body)[:2], (401, None))
                otp = auth.totp(self.key, int(time.time()) // auth.TOTP_PERIOD)
                status, header, response = request("/api/login", {**body, "otp": otp})
                self.assertEqual(status, 200)
                cookie = header.split(";", 1)[0]
                self.assertEqual(request("/api/accounts")[0], 200)
                self.assertEqual(request("/api/amazon/read")[0], 403)
                self.assertEqual(request("/api/connectors/test", {"name": "sp-api"}, response["csrf"])[0], 403)
                self.assertEqual(request("/api/logout", {}, response["csrf"])[0], 200)
                self.assertEqual(request("/api/accounts")[0], 401)
                self.assertEqual(request("/api/login", {**body, "otp": otp})[:2], (401, None))
            finally:
                app.shutdown()
                worker.join()
                server.APP["store"].db.close()
        for sensitive in (encoded, PASSWORD, otp, cookie):
            self.assertNotIn(sensitive, captured.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
