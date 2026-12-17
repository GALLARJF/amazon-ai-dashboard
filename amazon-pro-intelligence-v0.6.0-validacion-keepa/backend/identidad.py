"""ONBOARDING-004: incorporación individual por invitación, custodia cifrada del factor TOTP y gestión de usuarios.

Principios (ver docs/ONBOARDING_004_*.md):
 - El token de invitación es aleatorio (256 bits), se entrega UNA vez al administrador y solo se guarda su SHA-256.
 - Canje atómico y de un solo uso (UPDATE condicional con rowcount==1). Tras canjear, la invitación solo sirve para la sesión de alta que crea.
 - La contraseña la fija el titular; el administrador nunca la ve ni puede recuperarla. Solo se guarda scrypt+sal.
 - El factor TOTP se genera en el servidor, se cifra con AES-256-GCM (nonce único, AAD = usuario+versión de clave) y se muestra al titular
   como QR generado LOCALMENTE (segno, sin servicios externos). El QR/semilla en claro no se persiste ni se escribe en registros.
 - La cuenta NO se activa hasta que el titular confirma un código TOTP válido.
 - La clave maestra (AMAZON_PRO_SEED_KEY) vive fuera de la BD y de las copias de seguridad; sin ella el arranque se rechaza (fail-closed).
 - LÍMITE DOCUMENTADO: un operador con acceso privilegiado al servidor/proveedor podría, técnicamente, acceder a la clave maestra. No es aislamiento absoluto.
"""
import base64, binascii, hashlib, hmac, json, os, re, secrets, threading, time
from . import auth_policy as AUTH

INVITATION_ROLES = ("viewer", "analyst", "approver")   # nunca admin por invitación
STATES = ("pendiente", "en_curso", "consumida", "revocada", "expirada", "bloqueada")
DEFAULT_TTL_H = 72
MAX_TTL_H = 24 * 14
ENROLL_TTL = 30 * 60   # ONBOARDING-013: ventana de una sesión de alta (canje → activación); se renueva al fijar la contraseña. Su caducidad NO quema la invitación: la reanuda solo el mismo dispositivo (ver _expire)
MAX_CONFIRM_FAILURES = 5
MAX_PASSWORD_SETS = 5   # intentos costosos (scrypt) por sesión de alta
REAUTH_TTL = 5 * 60
USER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{2,63}$")
KEY_RE = re.compile(r"^(v[0-9]{1,4}):([A-Za-z0-9+/]{43}=)$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS invitations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE, username TEXT NOT NULL, role TEXT NOT NULL, accounts TEXT NOT NULL,
  kind TEXT NOT NULL, state TEXT NOT NULL, created_by TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL,
  enroll_hash TEXT, enroll_expires REAL, pw_salt BLOB, pw_hash BLOB, seed_ver TEXT, seed_nonce BLOB, seed_ct BLOB,
  failures INTEGER NOT NULL DEFAULT 0, pw_sets INTEGER NOT NULL DEFAULT 0, closed_at REAL);
CREATE TABLE IF NOT EXISTS factor_store(
  username TEXT PRIMARY KEY, key_version TEXT NOT NULL, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL, updated_at REAL NOT NULL);
"""


class IdentityError(Exception):
    """Mensaje seguro para el cliente (sin detalle interno)."""


# ---- custodia de la clave maestra -------------------------------------------------------------------
class KeyRing:
    """AMAZON_PRO_SEED_KEY = "v2:<base64 de 32 bytes>[,v1:<base64>...]": la primera es la vigente; las demás solo descifran (rotación)."""

    def __init__(self, raw):
        self.keys = {}; self.order = []
        for part in [p.strip() for p in (raw or "").split(",") if p.strip()]:
            m = KEY_RE.match(part)
            if not m: raise ValueError("SEED_KEY_INVALIDA")
            ver, b64 = m.group(1), m.group(2)
            try: key = base64.b64decode(b64, validate=True)
            except (binascii.Error, ValueError): raise ValueError("SEED_KEY_INVALIDA")
            if len(key) != 32 or ver in self.keys: raise ValueError("SEED_KEY_INVALIDA")
            self.keys[ver] = key; self.order.append(ver)
        if not self.order: raise ValueError("SEED_KEY_AUSENTE")

    @property
    def current(self): return self.order[0]

    @staticmethod
    def _aad(username, ver): return ("aht-totp|%s|%s" % (username, ver)).encode()

    def seal(self, username, plaintext):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        ver = self.current; nonce = os.urandom(12)
        return ver, nonce, AESGCM(self.keys[ver]).encrypt(nonce, plaintext, self._aad(username, ver))

    def open(self, username, ver, nonce, ct):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        key = self.keys.get(ver)
        if key is None: raise IdentityError("clave de versión desconocida")
        try: return AESGCM(key).decrypt(bytes(nonce), bytes(ct), self._aad(username, ver))
        except Exception: raise IdentityError("factor alterado o clave incorrecta")   # InvalidTag → detección de manipulación


def generar_clave():
    """Clave maestra nueva para el operador (se muestra en su terminal; nunca va al repositorio)."""
    return "v1:" + base64.b64encode(os.urandom(32)).decode()


def validar_clave_entorno(env):
    """Para arranque.py: lista de códigos de problema (sin valores)."""
    try: KeyRing(env.get("AMAZON_PRO_SEED_KEY"))
    except ValueError as e: return [str(e)]
    return []


def sha(s): return hashlib.sha256(s.encode()).hexdigest()


def qr_svg(uri):
    """QR local (segno, puro Python). Se devuelve como texto SVG en la respuesta; no se escribe en disco ni en registros."""
    import segno, io
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=5, border=2, xmldecl=False, svgns=True, nl=False, omitsize=False)
    return buf.getvalue().decode()


class Identity:
    def __init__(self, store, keyring, clock=None):
        self.st = store; self.keys = keyring; self.clock = clock or (lambda: store.clock())
        self.lock = store.lock
        self._reauth = {}   # token_hash de sesión -> expira (solo memoria)
        with self.lock, store.db:
            store.db.executescript(SCHEMA)
            if "resume_hash" not in [c[1] for c in store.db.execute("PRAGMA table_info(invitations)")]:
                store.db.execute("ALTER TABLE invitations ADD COLUMN resume_hash TEXT")   # 014: credencial de reanudación del dispositivo (solo su hash)
            self._expire()   # al arrancar: limpia secretos de invitaciones ya cerradas

    # ---- factor TOTP: lectura cifrada ---------------------------------------------------------------
    def secret_for(self, username):
        row = self.st.db.execute("SELECT key_version,nonce,ciphertext FROM factor_store WHERE username=?", (username,)).fetchone()
        if not row: return None
        return base64.b32decode(self.keys.open(username, row["key_version"], row["nonce"], row["ciphertext"]))   # bytes, como los factores de entorno

    def has_factor(self, username):
        return bool(self.st.db.execute("SELECT 1 FROM factor_store WHERE username=?", (username,)).fetchone())

    def factor_ok(self, username):
        """True si el factor existe y se puede descifrar (manipulación o clave perdida → False, fail-closed)."""
        try: return bool(self.secret_for(username))
        except IdentityError: return False

    def rotate_key(self, actor="operador"):
        """Re-cifra todos los factores con la clave vigente (tras añadir una versión nueva al principio de AMAZON_PRO_SEED_KEY)."""
        n = 0
        with self.lock, self.st.db:
            for r in self.st.db.execute("SELECT username,key_version,nonce,ciphertext FROM factor_store").fetchall():
                pt = self.keys.open(r["username"], r["key_version"], r["nonce"], r["ciphertext"])
                ver, nonce, ct = self.keys.seal(r["username"], pt)
                self.st.db.execute("UPDATE factor_store SET key_version=?,nonce=?,ciphertext=?,updated_at=? WHERE username=?", (ver, nonce, ct, self.clock(), r["username"]))
                n += 1
            for r in self.st.db.execute("SELECT id,username,seed_ver,seed_nonce,seed_ct FROM invitations WHERE state='en_curso' AND seed_ct IS NOT NULL").fetchall():   # incorporaciones pendientes
                pt = self.keys.open(r["username"], r["seed_ver"], r["seed_nonce"], r["seed_ct"])
                ver, nonce, ct = self.keys.seal(r["username"], pt)
                self.st.db.execute("UPDATE invitations SET seed_ver=?,seed_nonce=?,seed_ct=? WHERE id=?", (ver, nonce, ct, r["id"]))
                n += 1
            self.st.audit(None, actor, "identity.key_rotated", {"factors": n, "version": self.keys.current})
        return n

    # ---- invitaciones (administración) --------------------------------------------------------------
    def _expire(self):
        t = self.clock()
        self.st.db.execute("UPDATE invitations SET state='expirada', closed_at=? WHERE state='pendiente' AND expires_at<=?", (t, t))
        # 014: un alta ABANDONADA sigue «canjeada» (en_curso): NO vuelve a «pendiente» (el enlace ya canjeado no se reactiva). La sesión de alta caducada se borra
        # (contraseña/semilla provisionales); solo el MISMO dispositivo (credencial privada de reanudación) puede retomarla, o el admin reemite. Caduca de forma ABSOLUTA con la invitación.
        self.st.db.execute("""UPDATE invitations SET enroll_hash=NULL, pw_salt=NULL, pw_hash=NULL, seed_ver=NULL, seed_nonce=NULL, seed_ct=NULL
                              WHERE state='en_curso' AND enroll_expires<=? AND (enroll_hash IS NOT NULL OR pw_hash IS NOT NULL OR seed_ct IS NOT NULL)""", (t,))
        self.st.db.execute("UPDATE invitations SET state='expirada', closed_at=? WHERE state='en_curso' AND expires_at<=?", (t, t))
        self._purge()

    def sweep(self):
        """Aplica caducidades y purga de secretos en una transacción PROPIA y confirmada. Se llama al inicio de cada operación pública, nunca dentro de otra."""
        with self.lock, self.st.db:
            self.st.db.execute("BEGIN IMMEDIATE") if not self.st.db.in_transaction else None
            self._expire()

    def _purge(self):
        """Toda invitación cerrada (caducada, bloqueada, revocada o consumida) pierde sus secretos cifrados y su sesión de alta."""
        self.st.db.execute("""UPDATE invitations SET enroll_hash=NULL, pw_salt=NULL, pw_hash=NULL, seed_ver=NULL, seed_nonce=NULL, seed_ct=NULL
                              WHERE state IN ('expirada','bloqueada','revocada','consumida') AND (seed_ct IS NOT NULL OR pw_hash IS NOT NULL OR enroll_hash IS NOT NULL)""")
        self.st.db.execute("UPDATE invitations SET resume_hash=NULL WHERE state IN ('expirada','bloqueada','revocada','consumida') AND resume_hash IS NOT NULL")

    def invite(self, admin, username, role, accounts, ttl_hours=DEFAULT_TTL_H, kind="alta"):
        if kind not in ("alta", "recuperacion"): raise IdentityError("tipo inválido")
        if not isinstance(username, str) or not USER_RE.match(username): raise IdentityError("nombre de usuario inválido (3-64, letras, números y _; empieza por letra)")
        if kind == "alta" and role not in INVITATION_ROLES: raise IdentityError("rol no invitable")
        if not isinstance(accounts, list) or not all(isinstance(a, str) and len(a) < 80 for a in accounts) or len(accounts) > 20: raise IdentityError("cuentas inválidas")
        try: ttl = float(ttl_hours)
        except (TypeError, ValueError): raise IdentityError("caducidad inválida")
        if not (0.05 <= ttl <= MAX_TTL_H): raise IdentityError("caducidad fuera de rango (máx. %d h)" % MAX_TTL_H)
        token = secrets.token_urlsafe(32); t = self.clock()
        with self.lock, self.st.db:
            self._expire()
            u = self.st.db.execute("SELECT role,accounts FROM users WHERE username=?", (username,)).fetchone()
            if kind == "alta" and u: raise IdentityError("el usuario ya existe")
            if kind == "recuperacion":
                if not u: raise IdentityError("usuario inexistente")
                if u["role"] == "admin": raise IdentityError("la recuperación del administrador es un procedimiento del operador")
                if not self.st.db.execute("SELECT active FROM users WHERE username=?", (username,)).fetchone()["active"]: raise IdentityError("usuario suspendido: reactívalo antes de recuperar su acceso")
                role, accounts = u["role"], json.loads(u["accounts"])
            if self.st.db.execute("SELECT 1 FROM invitations WHERE username=? AND state IN ('pendiente','en_curso')", (username,)).fetchone():
                raise IdentityError("ya hay una invitación activa para ese usuario; revócala antes")
            self.st.db.execute("INSERT INTO invitations(token_hash,username,role,accounts,kind,state,created_by,created_at,expires_at) VALUES(?,?,?,?,?,'pendiente',?,?,?)",
                               (sha(token), username, role, json.dumps(accounts), kind, admin, t, t + ttl * 3600))
            self.st.audit(None, admin, "invitation.create", {"username": username, "role": role, "kind": kind, "ttl_h": ttl})
        return token

    def list_invitations(self):
        with self.lock, self.st.db:
            self._expire()
            rows = self.st.db.execute("SELECT id,username,role,kind,state,created_by,created_at,expires_at,enroll_expires,failures,pw_sets FROM invitations ORDER BY id DESC LIMIT 200").fetchall()
        t = self.clock(); out = []
        for r in rows:
            d = dict(r); d["interrumpida"] = bool(d["state"] == "en_curso" and (d["enroll_expires"] or 0) <= t); out.append(d)
        return out

    def revoke_invitation(self, admin, inv_id):
        with self.lock, self.st.db:
            self._expire()
            cur = self.st.db.execute("UPDATE invitations SET state='revocada', closed_at=? WHERE id=? AND state IN ('pendiente','en_curso')", (self.clock(), inv_id))
            if cur.rowcount != 1: raise IdentityError("invitación no revocable")
            self._purge()
            self.st.audit(None, admin, "invitation.revoke", {"id": inv_id})

    # ---- alta pública (sin sesión) ------------------------------------------------------------------
    REDEEM_MSG = {"consumida": "Esta invitación ya se usó: tu cuenta está activada. Entra desde la pantalla de acceso.", "expirada": "La invitación caducó. Pide al administrador que la reemita.",
                  "revocada": "La invitación fue revocada. Pide al administrador una nueva.", "bloqueada": "La invitación se bloqueó por demasiados intentos. Pide al administrador que la reemita."}

    def redeem2(self, token, resume=None):
        """Canje atómico. pendiente→en_curso (se emite una CREDENCIAL PRIVADA DE REANUDACIÓN que el navegador guarda; el servidor solo guarda su hash).
        Una invitación en_curso (alta interrumpida/recarga) solo se REANUDA con esa credencial (mismo dispositivo): rota la sesión de alta, borra la contraseña/semilla
        provisionales y conserva los contadores. Quien solo posee el enlace ya canjeado NO obtiene acceso: debe pedir una reemisión al administrador.
        Enlace activado/revocado/bloqueado/caducado: no se reutiliza (motivo claro). La caducidad es ABSOLUTA (expires_at de la invitación)."""
        if not isinstance(token, str) or not (20 <= len(token) <= 128): raise IdentityError("invitación no válida")
        if resume is not None and (not isinstance(resume, str) or not (20 <= len(resume) <= 128)): resume = None
        enroll = secrets.token_urlsafe(32); t = self.clock(); th = sha(token); newres = secrets.token_urlsafe(32)
        self.sweep()
        with self.lock, self.st.db:
            self.st.db.execute("BEGIN IMMEDIATE") if not self.st.db.in_transaction else None
            pre = self.st.db.execute("SELECT state,pw_sets,failures,resume_hash FROM invitations WHERE token_hash=? AND expires_at>?", (th, t)).fetchone()
            r = None; resumed = False; reason = None; res_out = None
            if pre and pre["state"] == "pendiente":
                cur = self.st.db.execute("UPDATE invitations SET state='en_curso', enroll_hash=?, enroll_expires=?, resume_hash=?, pw_salt=NULL, pw_hash=NULL, seed_ver=NULL, seed_nonce=NULL, seed_ct=NULL "
                                         "WHERE token_hash=? AND state='pendiente' AND expires_at>?", (sha(enroll), t + ENROLL_TTL, sha(newres), th, t))
                if cur.rowcount == 1: res_out = newres
            elif pre and pre["state"] == "en_curso":
                ok = bool(resume and pre["resume_hash"] and hmac.compare_digest(sha(resume), pre["resume_hash"]))
                if ok:
                    cur = self.st.db.execute("UPDATE invitations SET enroll_hash=?, enroll_expires=?, pw_salt=NULL, pw_hash=NULL, seed_ver=NULL, seed_nonce=NULL, seed_ct=NULL "
                                             "WHERE token_hash=? AND state='en_curso' AND resume_hash=? AND expires_at>?", (sha(enroll), t + ENROLL_TTL, th, sha(resume), t))
                    if cur.rowcount == 1: resumed = True; res_out = resume
                else:
                    reason = "Esta invitación ya se canjeó en otro dispositivo o navegador. Pide al administrador que la reemita."
            if res_out:
                r = self.st.db.execute("SELECT username,role,kind,expires_at FROM invitations WHERE token_hash=?", (th,)).fetchone()
                self.st.db.execute("UPDATE invitations SET enroll_expires=MIN(enroll_expires, expires_at) WHERE token_hash=?", (th,))
                self.st.audit(None, r["username"], "invitation.resume" if resumed else "invitation.redeem", {"kind": r["kind"]})
            else:
                row = self.st.db.execute("SELECT state FROM invitations WHERE token_hash=?", (th,)).fetchone()
                reason = reason or (self.REDEEM_MSG.get(row["state"]) if row else None) or ("La invitación caducó. Pide al administrador que la reemita." if row else None)
                self.st.audit(None, "anonymous", "invitation.redeem_fail", {})
        if r is None: raise IdentityError(reason or "invitación no válida")
        ttl = max(0, min(ENROLL_TTL, r["expires_at"] - t))
        return {"enroll": enroll, "username": r["username"], "role": r["role"], "kind": r["kind"], "resumed": resumed, "enroll_ttl": ttl, "resume": res_out}

    def redeem(self, token):
        d = self.redeem2(token); return d["enroll"], d["username"], d["role"], d["kind"]

    def reissue(self, admin, inv_id):
        """Reemisión por el administrador: cierra la invitación (si sigue abierta) y crea otra NUEVA para el mismo usuario/rol/cuentas. El token antiguo nunca se reutiliza.
        No aplica a invitaciones ya activadas (consumida) ni a usuarios ya existentes."""
        with self.lock:   # 014: revocar+crear es UNA sección crítica (la reemisión concurrente de la misma invitación no crea dos activas; el lock es reentrante)
            with self.st.db:
                self._expire()
                r = self.st.db.execute("SELECT * FROM invitations WHERE id=?", (inv_id,)).fetchone()
            if not r: raise IdentityError("invitación inexistente")
            if r["state"] == "consumida": raise IdentityError("la invitación ya está activada: no hay nada que reemitir")
            if r["state"] in ("pendiente", "en_curso"): self.revoke_invitation(admin, inv_id)
            tok = self.invite(admin, r["username"], r["role"], json.loads(r["accounts"]), DEFAULT_TTL_H, r["kind"])
            self.st.audit(None, admin, "invitation.reissue", {"from": inv_id, "username": r["username"]})
            return tok

    def _enrolling(self, enroll):
        if not isinstance(enroll, str) or not (20 <= len(enroll) <= 128): raise IdentityError("sesión de alta no válida")
        # SOLO LECTURA: no escribe ni abre transacción (las caducidades se aplican en sweep(), con su propio commit)
        r = self.st.db.execute("SELECT * FROM invitations WHERE enroll_hash=? AND state='en_curso'", (sha(enroll),)).fetchone()
        if not r or r["enroll_expires"] <= self.clock() or r["expires_at"] <= self.clock(): raise IdentityError("sesión de alta caducada o sustituida por otro dispositivo; vuelve a abrir tu enlace de invitación")
        return r

    def set_password(self, enroll, password):
        """Fija la contraseña elegida por el titular (solo se guarda su hash) y genera el factor TOTP cifrado. Devuelve (otpauth_uri, secreto_base32) para el QR.
        PRESUPUESTO ATÓMICO: antes de CUALQUIER scrypt (incluido el cotejo con el historial de una recuperación) se reserva un intento en una transacción
        BEGIN IMMEDIATE (UPDATE condicional pw_sets<MAX). Solo quien lo obtiene calcula; el resto recibe error sin coste. Las contraseñas rechazadas también consumen presupuesto."""
        if not isinstance(password, str) or len(password) < 12 or len(password) > 256: raise IdentityError("la contraseña debe tener al menos 12 caracteres")
        self.sweep()
        with self.lock, self.st.db:
            self.st.db.execute("BEGIN IMMEDIATE") if not self.st.db.in_transaction else None
            r = self._enrolling(enroll)
            cur = self.st.db.execute("UPDATE invitations SET pw_sets=pw_sets+1 WHERE id=? AND state='en_curso' AND pw_sets<?", (r["id"], MAX_PASSWORD_SETS))
            if cur.rowcount != 1: bad = "demasiados intentos en esta sesión de alta; pide una invitación nueva"
            else:
                bad = None; user, kind = r["username"], r["kind"]
                hist = self.st.db.execute("SELECT salt,digest FROM password_history WHERE username=?", (user,)).fetchall() if kind == "recuperacion" else []
        if bad: raise IdentityError(bad)   # tras el commit
        if not AUTH.password_allowed(user, password): raise IdentityError("la contraseña no cumple la política (longitud, variedad y no contener el usuario)")
        if any(hmac.compare_digest(self.st._hash(password, h["salt"]), h["digest"]) for h in hist): raise IdentityError("no se puede reutilizar una contraseña reciente")
        salt = os.urandom(16); digest = self.st._hash(password, salt)
        secret = base64.b32encode(os.urandom(20)).decode()
        with self.lock, self.st.db:
            self.st.db.execute("BEGIN IMMEDIATE") if not self.st.db.in_transaction else None
            r = self._enrolling(enroll)   # se revalida el estado en la misma transacción (revocación/caducidad concurrentes)
            ver, nonce, ct = self.keys.seal(user, secret.encode())
            cur = self.st.db.execute("UPDATE invitations SET pw_salt=?,pw_hash=?,seed_ver=?,seed_nonce=?,seed_ct=?,enroll_expires=? WHERE id=? AND state='en_curso'", (salt, digest, ver, nonce, ct, min(max(r["enroll_expires"] or 0, self.clock() + ENROLL_TTL), r["expires_at"]), r["id"]))   # ventana completa para escanear el QR
            if cur.rowcount != 1: raise IdentityError("sesión de alta no válida")
        from urllib.parse import quote
        uri = "otpauth://totp/%s:%s?secret=%s&issuer=%s&period=30&digits=6" % (quote("AHT PRO"), quote(user), secret, quote("AHT PRO"))
        return uri, secret

    def current_enrollment(self, enroll):
        """Vuelve a mostrar el QR mientras la sesión de alta esté viva (descifra la semilla pendiente)."""
        self.sweep()
        with self.lock:
            r = self._enrolling(enroll)
            if not r["seed_ct"]: raise IdentityError("falta fijar la contraseña")
            secret = self.keys.open(r["username"], r["seed_ver"], r["seed_nonce"], r["seed_ct"]).decode()
        from urllib.parse import quote
        return "otpauth://totp/%s:%s?secret=%s&issuer=%s&period=30&digits=6" % (quote("AHT PRO"), quote(r["username"]), secret, quote("AHT PRO"))

    def confirm(self, enroll, code):
        """Confirma el segundo factor y activa la cuenta en UNA SOLA transacción (BEGIN IMMEDIATE): el estado de la invitación, la semilla vigente,
        la validación del código y la creación/activación se leen y escriben bajo el mismo bloqueo. Si matching_step devuelve None nunca se activa nada."""
        t = self.clock(); bad = None; out = None
        self.sweep()
        with self.lock, self.st.db:
            self.st.db.execute("BEGIN IMMEDIATE") if not self.st.db.in_transaction else None
            r = self._enrolling(enroll)   # estado en_curso, no caducada, no revocada ni bloqueada (releído dentro de la transacción)
            if not r["seed_ct"] or not r["pw_hash"]: raise IdentityError("falta fijar la contraseña")
            secret_txt = self.keys.open(r["username"], r["seed_ver"], r["seed_nonce"], r["seed_ct"]).decode(); secret = base64.b32decode(secret_txt)
            step = AUTH.matching_step(secret, code if isinstance(code, str) else "", t)
            if step is None:
                n = r["failures"] + 1
                self.st.db.execute("UPDATE invitations SET failures=?, state=?, closed_at=? WHERE id=?", (n, "bloqueada" if n >= MAX_CONFIRM_FAILURES else "en_curso", t if n >= MAX_CONFIRM_FAILURES else None, r["id"]))
                self.st.audit(None, r["username"], "invitation.confirm_fail", {"n": n})
                self._purge()
                bad = "código incorrecto" if n < MAX_CONFIRM_FAILURES else "demasiados intentos; invitación bloqueada"
            else:
                u = self.st.db.execute("SELECT active FROM users WHERE username=?", (r["username"],)).fetchone()
                if r["kind"] == "alta" and u: bad = "el usuario ya existe"
                elif r["kind"] == "recuperacion" and (not u or not u["active"]): bad = "usuario inexistente o suspendido"
                if not bad:
                    ver, nonce, ct = self.keys.seal(r["username"], secret_txt.encode())   # re-sellado con la clave vigente
                    if r["kind"] == "alta":
                        self.st.db.execute("INSERT INTO users VALUES(?,?,?,?,?,1)", (r["username"], r["pw_salt"], r["pw_hash"], r["role"], r["accounts"]))
                    else:   # la recuperación NO cambia el estado activo/suspendido
                        self.st.db.execute("UPDATE users SET pw_salt=?, pw_hash=? WHERE username=?", (r["pw_salt"], r["pw_hash"], r["username"]))
                    self.st.db.execute("DELETE FROM sessions WHERE username=?", (r["username"],))
                    self.st.db.execute("DELETE FROM auth_attempts WHERE username=?", (r["username"],))
                    # contraseña inicial: sin espera de antigüedad mínima (la eligió el titular ahora); el historial evita reutilizarla
                    self.st.db.execute("INSERT INTO password_history(username,salt,digest,changed_at) VALUES(?,?,?,?)", (r["username"], r["pw_salt"], r["pw_hash"], t - AUTH.PASSWORD_MIN_AGE))
                    self.st.db.execute("DELETE FROM password_history WHERE username=? AND id NOT IN (SELECT id FROM password_history WHERE username=? ORDER BY id DESC LIMIT ?)", (r["username"], r["username"], AUTH.PASSWORD_HISTORY))
                    self.st.db.execute("INSERT OR REPLACE INTO factor_store VALUES(?,?,?,?,?)", (r["username"], ver, nonce, ct, t))
                    self.st.db.execute("DELETE FROM auth_factors WHERE username=?", (r["username"],))
                    self.st.db.execute("INSERT INTO auth_factors VALUES(?,?,?)", (r["username"], AUTH.factor_id(secret), step))   # el código de confirmación no se reutiliza para entrar
                    cur = self.st.db.execute("UPDATE invitations SET state='consumida', closed_at=? WHERE id=? AND state='en_curso'", (t, r["id"]))
                    if cur.rowcount != 1: raise IdentityError("sesión de alta no válida")   # rollback de todo lo anterior
                    self._purge()
                    self.st.audit(None, r["username"], "user.activate" if r["kind"] == "alta" else "user.recovered", {"role": r["role"], "mfa": True})
                    out = (r["username"], r["role"])
        if bad: raise IdentityError(bad)   # tras el commit: el contador de fallos persiste
        return out

    # ---- gestión de usuarios (administración) --------------------------------------------------------
    def users(self):
        rows = self.st.db.execute("SELECT username,role,accounts,active FROM users ORDER BY username").fetchall()
        out = []
        for r in rows:
            last = self.st.db.execute("SELECT ts FROM audit WHERE actor=? AND action='login.ok' ORDER BY seq DESC LIMIT 1", (r["username"],)).fetchone()
            out.append({"username": r["username"], "role": r["role"], "accounts": json.loads(r["accounts"]), "active": bool(r["active"]),
                        "mfa": r["username"] in self.st.factors or self.has_factor(r["username"]), "last_login": last["ts"] if last else None,
                        "origin": "invitacion" if self.has_factor(r["username"]) else "configuracion"})
        return out

    def set_active(self, admin, username, active):
        with self.lock, self.st.db:
            u = self.st.db.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()
            if not u: raise IdentityError("usuario inexistente")
            if username == admin: raise IdentityError("no puedes suspenderte a ti mismo")
            if not active and u["role"] == "admin":
                n = self.st.db.execute("SELECT COUNT(*) c FROM users WHERE role='admin' AND active=1 AND username<>?", (username,)).fetchone()["c"]
                if n < 1: raise IdentityError("no se puede suspender al último administrador activo")
            self.st.db.execute("UPDATE users SET active=? WHERE username=?", (1 if active else 0, username))
            if not active:
                self.st.db.execute("DELETE FROM sessions WHERE username=?", (username,))
                self.st.db.execute("UPDATE invitations SET state='revocada', closed_at=? WHERE username=? AND state IN ('pendiente','en_curso')", (self.clock(), username))
                self._purge()
            self.st.audit(None, admin, "user.reactivate" if active else "user.suspend", {"username": username})

    def revoke_user_sessions(self, admin, username):
        with self.lock, self.st.db:
            if not self.st.db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone(): raise IdentityError("usuario inexistente")
            n = self.st.db.execute("DELETE FROM sessions WHERE username=?", (username,)).rowcount
            self.st.audit(None, admin, "user.sessions_revoked", {"username": username, "n": n})
        return n

    def audit_view(self, limit=200):
        acts = ("invitation.%", "user.%", "identity.%", "login.ok", "login.fail", "login.locked", "admin.%", "password.%")
        q = "SELECT seq,ts,actor,action,detail FROM audit WHERE " + " OR ".join("action LIKE ?" for _ in acts) + " ORDER BY seq DESC LIMIT ?"
        return [{"seq": r["seq"], "ts": r["ts"], "actor": r["actor"], "action": r["action"], "detail": json.loads(r["detail"]) if r["detail"] else {}}
                for r in self.st.db.execute(q, (*acts, int(limit))).fetchall()]

    # ---- reautenticación y cambio de contraseña ------------------------------------------------------
    def verify_credentials(self, username, password, otp):
        """Contraseña + TOTP (con antirreplay) de un usuario ya autenticado. No crea sesión."""
        with self.lock, self.st.db:
            self.st.db.execute("BEGIN IMMEDIATE") if not self.st.db.in_transaction else None
            t = self.clock()
            u = self.st.db.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
            ok = bool(u) and hmac.compare_digest(self.st._hash(password if isinstance(password, str) else "", u["pw_salt"]), u["pw_hash"])
            if not ok:
                self.st._login_failure(u, t, "reauth_password"); return False
            lk = self.st.db.execute("SELECT locked_until FROM auth_attempts WHERE username=?", (username,)).fetchone()
            if lk and lk["locked_until"] > t: return False
            if not self.st._check_factor(username, otp if isinstance(otp, str) else "", t):
                self.st._login_failure(u, t, "reauth_factor"); return False
            self.st.db.execute("DELETE FROM auth_attempts WHERE username=?", (username,))
            return True

    def reauth(self, token, username, password, otp):
        if not self.verify_credentials(username, password, otp): return False
        with self.lock:
            self._reauth[sha(token)] = self.clock() + REAUTH_TTL
            for k in [k for k, v in self._reauth.items() if v <= self.clock()]: self._reauth.pop(k, None)
        self.st.audit(None, username, "admin.reauth", {})
        return True

    def recently_reauthed(self, token):
        return self._reauth.get(sha(token or ""), 0) > self.clock()

    def change_password(self, username, current, otp, new):
        if not isinstance(new, str) or len(new) < 12 or len(new) > 256: raise IdentityError("la contraseña nueva debe tener al menos 12 caracteres")
        if not self.verify_credentials(username, current, otp): raise IdentityError("credenciales incorrectas")
        try: self.st.rotate_password(username, new)   # aplica política, antigüedad e historial; revoca TODAS las sesiones del usuario
        except ValueError as e: raise IdentityError(str(e))
        self.st.audit(None, username, "password.change", {})
