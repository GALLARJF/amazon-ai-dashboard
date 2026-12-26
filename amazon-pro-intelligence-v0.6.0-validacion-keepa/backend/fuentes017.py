"""AHT-PRO-017 · Interfaz INTERCAMBIABLE de fuentes de datos para coworkers/Director + ruta SOMBRA (shadow) de solo lectura.
Sin código ni datos privados; sin red; sin credenciales. NO se activa en producción: no está enganchada a ninguna ruta ni al Director nativo.

Reglas: fail-closed (toda fuente desconocida es NoDisponible), aislamiento TOTAL de modos (mock ≠ shadow ≠ live; `live` no existe en este contrato),
solo lectura (no hay métodos de escritura), tamaño acotado, sin PII, y una abstención explícita cuando los datos no bastan.
No hay aprendizaje autónomo ni entrenamiento de IA: los coworkers son deterministas (backend/coworkers.py)."""
import copy, hashlib, json, re
from . import coworkers as C, pilot as P, engine as E

MODOS = ("mock", "shadow")                # «live» NO existe: añadirlo exige un cambio de contrato con go/no-go independiente
PROHIBIDO_PII = re.compile(r"(mail|phone|tel[_ ]|name_|nombre_|address|direcc|dni|nif|iban|card|passport|customer|buyer)", re.I)
MAX_BYTES = 400_000
SECCIONES = ("product", "econ", "competitors", "keywords", "claims", "regulatory", "content", "logistics", "costDocs", "pvpScenarios", "notes", "listing", "adBudgetMonth", "cvrPct", "ownRating")


class FuenteError(Exception): pass


class FuenteDatos:
    """Contrato de una fuente: `modo`, `leer(consulta)` → {"datos": expediente, "origen": str, "modo": str}. Solo lectura; sin escritura."""
    modo = "mock"; nombre = "abstracta"
    def leer(self, consulta): raise FuenteError("no implementado")


class NoDisponible(FuenteDatos):
    """Valor por defecto fail-closed: nunca devuelve datos."""
    nombre = "no-disponible"
    def leer(self, consulta): raise FuenteError("fuente no disponible (fail-closed)")


class FuenteMock(FuenteDatos):
    """Expedientes sintéticos en memoria. Desactivada salvo habilitación explícita; nunca se presenta como real."""
    modo = "mock"
    def __init__(self, expedientes, nombre="mock", habilitada=False):
        if habilitada is not True: raise PermissionError("fuente mock desactivada (fail-closed)")
        self.nombre = nombre; self._e = {k: copy.deepcopy(v) for k, v in expedientes.items()}
    def leer(self, consulta):
        if not isinstance(consulta, dict) or set(consulta) != {"expediente"} or not isinstance(consulta["expediente"], str): raise FuenteError("consulta no válida")
        if consulta["expediente"] not in self._e: raise FuenteError("expediente inexistente")
        return {"datos": copy.deepcopy(self._e[consulta["expediente"]]), "origen": "mock:" + self.nombre, "modo": "mock"}


class Registro:
    def __init__(self): self._f = {}
    def alta(self, nombre, fuente):
        if not isinstance(fuente, FuenteDatos) or getattr(fuente, "modo", None) not in MODOS: raise PermissionError("modo de fuente no permitido (solo mock/shadow)")
        if hasattr(fuente, "escribir") or hasattr(fuente, "put") or hasattr(fuente, "guardar"): raise PermissionError("las fuentes son de solo lectura")
        self._f[nombre] = fuente
    def fuente(self, nombre): return self._f.get(nombre) or NoDisponible()


def validar_expediente(d):
    """Comprobación del dato antes de que un coworker lo use. Devuelve lista de problemas (vacía = utilizable)."""
    if not isinstance(d, dict): return ["no es un objeto"]
    p = []
    if set(d) - set(SECCIONES): p.append("secciones no permitidas: %s" % sorted(set(d) - set(SECCIONES))[:3])
    try: blob = json.dumps(d, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError): return ["no serializable"]
    if len(blob.encode("utf-8")) > MAX_BYTES: p.append("tamaño excesivo")
    def claves(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield str(k); yield from claves(v)
        elif isinstance(o, list):
            for v in o: yield from claves(v)
    if any(PROHIBIDO_PII.search(k) for k in claves(d)): p.append("campo con apariencia de dato personal")
    return p


def ejecutar_sombra(registro, nombre_fuente, expediente, today, coworkers=None, permisos=("leer",)):
    """Ruta SOMBRA: lee del origen y ejecuta los coworkers EN MEMORIA con la misma coordinación que el Director (dependencias en orden topológico + pizarra).
    No escribe en el Store, no llama a IA, no toca rutas LIVE. Verifica permisos (solo `leer`). Devuelve resultados + abstenciones + huella reproducible."""
    if set(permisos) != {"leer"}: raise PermissionError("la ruta sombra solo admite el permiso «leer»")
    f = registro.fuente(nombre_fuente)
    r = f.leer({"expediente": expediente})
    if r.get("modo") not in MODOS: raise FuenteError("modo de origen no válido")
    prob = validar_expediente(r["datos"])
    if prob: raise FuenteError("expediente no utilizable: " + "; ".join(prob))
    from .director import plan_for
    plan, asked = plan_for("", coworkers)
    bb = {}
    for co in plan: bb[co] = C.run(co, r["datos"], today, bb)
    abst = sorted(c for c in plan if bb[c]["status"] != "ok")
    huella = hashlib.sha256(json.dumps({c: bb[c] for c in plan}, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]
    return {"modo": "sombra", "origen": r["origen"], "plan": plan, "resultados": {c: {"status": bb[c]["status"], "checks_ok": bb[c]["checks_ok"], "metrics": bb[c]["metrics"], "needs": bb[c]["needs"]} for c in plan},
            "abstenciones": abst, "huella": huella, "persistido": False, "ia_usada": False, "revision_humana": True}


def go_no_go(informe_sombra, informe_nativo, aprobacion_independiente=False):
    """Decisión de pase de sombra → siguiente fase. SIEMPRE NO-GO sin aprobación independiente explícita; con ella, solo si no hay divergencias ni abstenciones."""
    if aprobacion_independiente is not True: return {"decision": "NO-GO", "motivo": "falta la aprobación independiente"}
    if informe_sombra.get("abstenciones"): return {"decision": "NO-GO", "motivo": "abstenciones: " + ",".join(informe_sombra["abstenciones"])}
    div = [c for c in informe_sombra["resultados"] if informe_nativo.get(c) != informe_sombra["resultados"][c]["metrics"]]
    if div: return {"decision": "NO-GO", "motivo": "divergencia con el flujo nativo en: " + ",".join(div)}
    return {"decision": "GO-CONDICIONADO", "motivo": "sin divergencias ni abstenciones; sigue sin activarse en producción"}
