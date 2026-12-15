"""Comprobación de arranque FAIL-CLOSED: una configuración pública incompleta o insegura NO abre el puerto (ni se degrada a modo local).
Función pura sobre un mapa de entorno; no imprime valores (solo códigos de problema). La usa server.py antes de make_server()."""
import re

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
RENDER_MARCAS = ("RENDER", "RENDER_SERVICE_ID", "RENDER_SERVICE_NAME", "RENDER_EXTERNAL_URL", "RENDER_EXTERNAL_HOSTNAME", "RENDER_INSTANCE_ID")
_HOST_RE = re.compile(r"^(?=.{4,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
MENSAJES = {
    "ADMIN_PASSWORD_AUSENTE": "modo cloud: define el secreto AMAZON_PRO_ADMIN_PASSWORD (mínimo 12 caracteres) en el panel del proveedor",
    "BIND_PUBLICO_SIN_HOST": "el servidor escucha en una interfaz no local (AMAZON_PRO_BIND) pero no hay nombre público válido (AMAZON_PRO_PUBLIC_HOST): se rechaza para no exponer el modo local",
    "RENDER_SIN_HOSTNAME": "hay marcas del entorno de alojamiento (Render) pero no hay un nombre público válido: se rechaza en lugar de arrancar en modo local",
    "HOSTNAME_INVALIDO": "el nombre público no es un nombre de dominio válido (sin esquema, puerto, ruta, espacios ni mayúsculas inválidas)",
    "HOSTNAME_VACIO_DEFINIDO": "AMAZON_PRO_PUBLIC_HOST está definida pero vacía",
    "STAGING_SIN_CLOUD": "AMAZON_PRO_STAGING=1 exige la configuración cloud (AMAZON_PRO_PUBLIC_HOST válido)",
    "MFA_AUSENTE": "producción cloud sin AMAZON_PRO_MFA_CONFIG: nadie podría iniciar sesión y no se admite arrancar sin MFA",
    "MFA_VACIO": "AMAZON_PRO_MFA_CONFIG no contiene ningún factor",
    "MFA_INVALIDO": "AMAZON_PRO_MFA_CONFIG no es válida (JSON usuario→factor Base32 de 32 caracteres, sin repetidos)",
    "SEED_KEY_AUSENTE": "AMAZON_PRO_ONBOARDING=1 exige AMAZON_PRO_SEED_KEY (clave maestra de custodia de factores TOTP, fuera de la base de datos y de las copias)",
    "SEED_KEY_INVALIDA": "AMAZON_PRO_SEED_KEY no es válida (formato v<N>:<base64 de 32 bytes>, versiones no repetidas)",
    "QR_NO_DISPONIBLE": "AMAZON_PRO_ONBOARDING=1 exige las librerías 'segno' (QR local) y 'cryptography' instaladas desde requirements-ops.txt",
    "MFA_SIN_ADMIN": "AMAZON_PRO_MFA_CONFIG no incluye un factor para el administrador",
}


def host_publico(env):
    """Mismo criterio que server.py: AMAZON_PRO_PUBLIC_HOST o, si falta, RENDER_EXTERNAL_HOSTNAME (minúsculas, sin espacios)."""
    return (env.get("AMAZON_PRO_PUBLIC_HOST") or env.get("RENDER_EXTERNAL_HOSTNAME") or "").strip().lower()


def evaluar(env, load_factors=None):
    """Lista de códigos de problema (vacía = configuración aceptable). Modo local legítimo: bind loopback, sin marcas de alojamiento, sin staging."""
    p = []
    host = host_publico(env); cloud = bool(host)
    bind = (env.get("AMAZON_PRO_BIND") or "127.0.0.1").strip().lower()
    if "AMAZON_PRO_PUBLIC_HOST" in env and not (env.get("AMAZON_PRO_PUBLIC_HOST") or "").strip(): p.append("HOSTNAME_VACIO_DEFINIDO")
    if cloud and not _HOST_RE.match(host): p.append("HOSTNAME_INVALIDO")
    valido = cloud and bool(_HOST_RE.match(host))
    if not valido:
        if bind not in LOOPBACK: p.append("BIND_PUBLICO_SIN_HOST")
        if any((env.get(k) or "").strip() for k in RENDER_MARCAS) and not cloud: p.append("RENDER_SIN_HOSTNAME")
        if env.get("AMAZON_PRO_STAGING") == "1": p.append("STAGING_SIN_CLOUD")
    if env.get("AMAZON_PRO_ONBOARDING") == "1":   # ONBOARDING-004: custodia cifrada de factores + QR local; fail-closed
        import importlib.util
        raw = env.get("AMAZON_PRO_SEED_KEY")
        if raw is None or not raw.strip(): p.append("SEED_KEY_AUSENTE")
        else:
            try:
                from backend.identidad import KeyRing
                KeyRing(raw)
            except ValueError: p.append("SEED_KEY_INVALIDA")
        if not (importlib.util.find_spec("segno") and importlib.util.find_spec("cryptography")): p.append("QR_NO_DISPONIBLE")
    if valido and (env.get("AMAZON_PRO_STAGING") != "1" or env.get("AMAZON_PRO_ONBOARDING") == "1"):   # producción cloud (y staging con alta por invitación): MFA obligatorio del administrador
        raw = env.get("AMAZON_PRO_MFA_CONFIG")
        if raw is None: p.append("MFA_AUSENTE")
        elif not raw.strip() or raw.strip() == "{}": p.append("MFA_VACIO")
        else:
            try:
                if load_factors is None:
                    from backend.auth_policy import load_factors
                f = load_factors(raw)
                if not f: p.append("MFA_VACIO")
                elif "admin" not in f: p.append("MFA_SIN_ADMIN")
            except ValueError: p.append("MFA_INVALIDO")
    return sorted(set(p))


def exigir(env):
    """Devuelve None si es aceptable o el mensaje de rechazo (sin valores de variables)."""
    p = evaluar(env)
    if host_publico(env) and len(env.get("AMAZON_PRO_ADMIN_PASSWORD") or "") < 12: p = sorted(set(p) | {"ADMIN_PASSWORD_AUSENTE"})   # server.py ya lo exigía; se unifica aquí para un único mensaje
    if not p: return None
    return "ARRANQUE RECHAZADO (no se abre el puerto): " + "; ".join("%s: %s" % (c, MENSAJES[c]) for c in p)
