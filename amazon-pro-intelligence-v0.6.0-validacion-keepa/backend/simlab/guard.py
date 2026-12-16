"""Modo SIMULACIÓN fail-closed (AHT-PRO-013). Variable ÚNICA: AMAZON_PRO_SIMULATION=1. Cualquier otro valor no vacío (p. ej. «true», «yes») se rechaza: no se interpreta.
Guardas: (1) ARRANQUE (check_startup: server.py y la CLI se niegan a arrancar con entorno real/STAGING/cloud/claves/IA externa) y
(2) EJECUCIÓN (require_simulation: cada llamada de un adaptador lo vuelve a comprobar; si el entorno cambia después del arranque, falla) + (3) NoNetwork (sockets bloqueados).
Las reglas de STAGING NO se tocan: este modo es independiente y excluyente."""
import os, socket

SIM_VAR = "AMAZON_PRO_SIMULATION"
# Nada de esto puede existir en una ejecución de simulación (nombres; nunca se leen sus valores)
FORBIDDEN_PREFIXES = ("AMAZON_PRO_SPAPI_", "AMAZON_PRO_ADS_", "AMAZON_PRO_LIVE_")
FORBIDDEN_NAMES = ("AMAZON_PRO_STAGING", "AMAZON_PRO_PUBLIC_HOST", "AMAZON_PRO_ONBOARDING", "AMAZON_PRO_CONNECTORS", "AMAZON_PRO_SEED_KEY", "AMAZON_PRO_DB", "AMAZON_PRO_ADMIN_PASSWORD",
                   "AMAZON_PRO_MFA_CONFIG", "RENDER", "RENDER_EXTERNAL_HOSTNAME", "RENDER_SERVICE_ID", "KEEPA_API_KEY", "AMAZON_PRO_KEEPA_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                   "AMAZON_PRO_AI_KEY", "H10_API_KEY", "AMAZON_PRO_SIM_LLM_ENABLE")


class SimulationGuardError(RuntimeError):
    """El entorno no es una simulación segura (mensaje sin valores de variables)."""


def _problems(env):
    v = env.get(SIM_VAR)
    out = []
    if v != "1": out.append("%s debe ser exactamente «1» (valor recibido: %s)" % (SIM_VAR, "ausente" if v is None else "no válido"))
    for k in env:
        if k in FORBIDDEN_NAMES or k.startswith(FORBIDDEN_PREFIXES):
            if env.get(k) not in (None, ""): out.append("variable prohibida en simulación: " + k)
    return out


def check_startup(env=None):
    """Devuelve la lista de problemas (vacía = puede arrancar la simulación). No lanza."""
    return _problems(os.environ if env is None else env)


def server_must_not_start(env=None):
    """Para server.py: si SIMULATION está definida, el SERVICIO web nunca arranca (la simulación es solo CLI/tests, jamás un servicio con sesiones)."""
    e = os.environ if env is None else env
    return e.get(SIM_VAR) not in (None, "")


def require_simulation(env=None):
    """Guarda de EJECUCIÓN: se llama en cada operación de un adaptador."""
    p = _problems(os.environ if env is None else env)
    if p: raise SimulationGuardError("; ".join(p))


class NoNetwork:
    """Bloquea cualquier conexión de red mientras dure el contexto (execution guard). Permite sockets locales de tipo AF_UNIX no usados aquí."""
    def __enter__(self):
        self._c, self._g, self._ai = socket.socket.connect, socket.getaddrinfo, socket.create_connection
        def bloqueado(*a, **k): raise SimulationGuardError("red bloqueada en simulación")
        socket.socket.connect = bloqueado; socket.getaddrinfo = bloqueado; socket.create_connection = bloqueado
        return self
    def __exit__(self, *x):
        socket.socket.connect, socket.getaddrinfo, socket.create_connection = self._c, self._g, self._ai
        return False
