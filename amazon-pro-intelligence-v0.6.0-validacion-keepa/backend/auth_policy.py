"""Authentication policy and RFC 6238 factor verification."""
import base64
import binascii
import hashlib
import hmac
import json
import re
import string

DAY = 86400
PASSWORD_MIN_AGE = DAY
PASSWORD_MAX_AGE = 365 * DAY
PASSWORD_HISTORY = 11  # contraseña vigente y diez anteriores
FAILURE_LIMIT = 10
LOCK_SECONDS = 30 * 60
TOTP_PERIOD = 30


def password_allowed(username, password):
    return (
        12 <= len(password) <= 1024
        and username.casefold() not in password.casefold()
        and all(any(char in alphabet for char in password)
                for alphabet in (string.ascii_uppercase, string.ascii_lowercase, string.digits, string.punctuation))
    )


def load_factors(raw):
    """Load individual base32 secrets from the deployment's secret configuration."""
    try:
        entries = json.loads(raw or "{}")
        if not isinstance(entries, dict):
            raise ValueError
        factors = {}
        for username, encoded in entries.items():
            if not username.isidentifier() or not isinstance(encoded, str) or not re.fullmatch(r"[A-Z2-7]{32}", encoded):
                raise ValueError
            factors[username] = base64.b32decode(encoded)
        if len(set(factors.values())) != len(factors):
            raise ValueError
        return factors
    except (ValueError, binascii.Error):
        raise ValueError("configuración de factores MFA inválida") from None


def totp(secret, step, digits=6):
    digest = hmac.digest(secret, step.to_bytes(8, "big"), "sha1")
    offset = digest[-1] & 15
    number = int.from_bytes(digest[offset:offset + 4], "big") & 0x7fffffff
    return str(number % (10 ** digits)).zfill(digits)


def matching_step(secret, otp, timestamp):
    if not isinstance(otp, str) or not re.fullmatch(r"[0-9]{6}", otp):
        return None
    step = int(timestamp) // TOTP_PERIOD
    for candidate in (step + 1, step, step - 1):
        if candidate >= 0 and hmac.compare_digest(totp(secret, candidate), otp):
            return candidate
    return None


def factor_id(secret):
    return hashlib.sha256(secret).hexdigest()
