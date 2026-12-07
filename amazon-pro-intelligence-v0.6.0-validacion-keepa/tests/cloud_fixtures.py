"""Synthetic credentials and TOTP factors for the cloud-mode (non-staging) suites.

Everything here is invented for the tests: passwords that satisfy the production policy
(12+ characters, upper/lower/digit/symbol, never containing the account name) and RFC 6238
factors derived from fixed labels. Nothing relaxes MFA or the password policy: the suites
log in exactly as an operator would, with a password AND a valid one-time code.
"""
import base64, hashlib, json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from backend import auth_policy as AUTH

PERIOD = AUTH.TOTP_PERIOD
ADMIN_PW = "Clave-Sintetica-9x7Q!"
SERGIO_PW = "Prueba-Sintetica-4k2W!"
for _user, _pw in (("admin", ADMIN_PW), ("sergio", SERGIO_PW)):
    assert AUTH.password_allowed(_user, _pw), _user


def secret_b32(label):
    return base64.b32encode(hashlib.sha256(("fixture-sintetico-" + label).encode()).digest()[:20]).decode()


class Factors:
    """One synthetic factor per user. The server accepts a step only if it is newer than the last
    one used, so codes are issued in ascending order (up to three per 30 s window per user)."""

    def __init__(self, *users):
        self.secrets = {user: secret_b32(user) for user in users}
        self.last = {}

    def config(self):
        return json.dumps(self.secrets)

    def env(self):
        return {"AMAZON_PRO_MFA_CONFIG": self.config()}

    def code(self, user):
        secret = base64.b32decode(self.secrets[user])
        while True:
            current = int(time.time()) // PERIOD
            step = max(self.last.get(user, -1) + 1, current - 1)
            if step <= current:
                break
            time.sleep(0.5)
        self.last[user] = step
        return AUTH.totp(secret, step)

    def restored(self):
        """Mirror of Store.protect_restored_factors: after a restore the server rejects every step up to now+1."""
        cutoff = int(time.time()) // PERIOD + 1
        for user in self.secrets:
            self.last[user] = max(self.last.get(user, -1), cutoff)
