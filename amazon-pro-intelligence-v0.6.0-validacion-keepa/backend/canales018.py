"""AHT-PRO-018 · Integración comercial MULTICANAL — contrato V1 (solo MOCK, sin conexión real, sin PII).

Reglas de diseño (no negociables):
  · Canal ≠ marca ≠ tipo de cliente ≠ fuente de adquisición. ACTIVCORE es línea/marca, NO un canal.
  · Amazon PRO sigue acotado a Amazon por defecto (`CANAL_DEFECTO`); el resto de canales es un filtro contextual explícito.
  · Importes NETOS sin IVA, en céntimos (enteros). Coste (COGS) ausente ⇒ «no determinable» (None), NUNCA 0.
  · Ausente ≠ cero: un canal sin fuente es «no_conectado» con valores None; no se inventan ventas.
  · Idempotencia: source_system + legal_entity + source_transaction_id + source_line_id + version.
  · Fail-closed: toda fuente desconocida es NoConectada; la fuente mock está desactivada salvo habilitación EXPLÍCITA y nunca es LIVE.
  · Exportación al SIC: solo agregados, minimizados, sin identificadores de origen ni PII.
  · No sustituye al CRM de Sergio ni crea una cuarta plataforma: el CRM es una fuente más, hoy NO CONECTADA.
Sin red, sin credenciales, sin datos reales."""
import hashlib, json, re, datetime as _dt

SCHEMA_VERSION = "1"
CANAL_DEFECTO = "amazon"
# Taxonomía inicial CONFIGURABLE (canal → subcanales/marketplaces). Añadir canales = añadir entradas, no código.
CANALES = {
    "amazon": {"l": "Amazon", "tipo": "marketplace", "sub": ["ES", "FR", "DE", "IT"]},
    "web-phivital": {"l": "Web propia PhiVital", "tipo": "web", "sub": []},
    "farmacias": {"l": "Farmacias", "tipo": "offline", "sub": []},
    "parafarmacias": {"l": "Parafarmacias", "tipo": "offline", "sub": []},
    "suplementos-herbolarios": {"l": "Tiendas de suplementos / herbolarios", "tipo": "offline", "sub": []},
    "gimnasios": {"l": "Gimnasios", "tipo": "offline", "sub": []},
    "distribuidores": {"l": "Distribuidores", "tipo": "b2b", "sub": []},
    "b2b": {"l": "B2B directo", "tipo": "b2b", "sub": []},
    "otros": {"l": "Otros", "tipo": "otros", "sub": []},
}
DIVISIONES = {"phivital", "cosm", "home", "agri", "tech"}
KINDS = ("order", "delivery_note", "invoice", "payment", "reversal")
_RANK = {"order": 1, "delivery_note": 2, "invoice": 3}          # el ingreso se cuenta UNA vez, con el documento más avanzado
PROHIBIDOS_PII = re.compile(r"(mail|phone|tel|name|nombre|address|direcc|dni|nif|nie|iban|card|tarjeta|passport|customer|cliente_|buyer)", re.I)
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CAMPOS = {"schema_version", "source_system", "legal_entity", "source_transaction_id", "source_line_id", "version", "kind", "doc_chain_id", "reverses",
           "account", "channel", "subchannel", "division", "brand", "sku", "country", "date", "currency", "units", "net_amount_cents", "cogs_cents"}
_OBLIG = {"schema_version", "source_system", "legal_entity", "source_transaction_id", "source_line_id", "version", "kind", "doc_chain_id",
          "account", "channel", "division", "brand", "sku", "country", "date", "currency", "units", "net_amount_cents"}
_MAXC = 10 ** 11


def _int(v, lo=-_MAXC, hi=_MAXC): return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def validar(r):
    """Valida un registro del contrato V1. Devuelve (registro_normalizado, None) o (None, motivo). Lista blanca estricta: nada de campos extra ni PII."""
    if not isinstance(r, dict): return None, "registro no es un objeto"
    for k in r:
        if not isinstance(k, str) or PROHIBIDOS_PII.search(k): return None, "campo con apariencia de dato personal"
    if set(r) - _CAMPOS: return None, "campos no permitidos"
    if _OBLIG - set(r): return None, "faltan campos obligatorios"
    if r["schema_version"] != SCHEMA_VERSION: return None, "versión de contrato no soportada"
    for k in ("source_system", "legal_entity", "source_transaction_id", "source_line_id", "doc_chain_id", "account", "brand", "sku"):
        if not isinstance(r[k], str) or not _ID.fullmatch(r[k]): return None, "identificador no válido: " + k
    if r["kind"] not in KINDS: return None, "tipo de documento no válido"
    if r["channel"] not in CANALES: return None, "canal fuera de taxonomía"
    sub = r.get("subchannel", "")
    if not isinstance(sub, str) or (sub and sub not in CANALES[r["channel"]]["sub"]): return None, "subcanal no válido para el canal"
    if r["division"] not in DIVISIONES: return None, "división no válida"
    if not isinstance(r["country"], str) or not re.fullmatch(r"[A-Z]{2}", r["country"]): return None, "país no válido"
    if not isinstance(r["currency"], str) or not re.fullmatch(r"[A-Z]{3}", r["currency"]): return None, "moneda no válida"
    if not isinstance(r["date"], str) or not _DATE.fullmatch(r["date"]): return None, "fecha no válida"
    try: _dt.date.fromisoformat(r["date"])
    except ValueError: return None, "fecha inexistente"
    if not _int(r["version"], 1, 10 ** 6): return None, "versión no válida"
    if not _int(r["units"], -10 ** 7, 10 ** 7): return None, "unidades no válidas"
    if not _int(r["net_amount_cents"]): return None, "importe neto no válido (entero en céntimos, sin IVA)"
    if "cogs_cents" in r and r["cogs_cents"] is not None and not _int(r["cogs_cents"], 0, _MAXC): return None, "coste no válido"
    if r["kind"] == "reversal":
        if not isinstance(r.get("reverses"), str) or "|" not in r["reverses"] or len(r["reverses"]) > 400: return None, "la anulación debe indicar la clave que revierte"
    elif "reverses" in r: return None, "«reverses» solo en anulaciones"
    o = dict(r); o["subchannel"] = sub; o.setdefault("cogs_cents", None)
    return o, None


def clave(r):
    """Clave de idempotencia (sin versión): source_system + legal_entity + source_transaction_id + source_line_id."""
    return "|".join((r["source_system"], r["legal_entity"], r["source_transaction_id"], r["source_line_id"]))


class Libro:
    """Libro de registros con deduplicación, reintentos, versionado y anulaciones. En memoria; solo mock."""
    def __init__(self): self.reg = {}; self.rechazos = []

    def ingerir(self, r):
        o, e = validar(r)
        if e: self.rechazos.append(e); return "rechazado"
        k = clave(o); cur = self.reg.get(k)
        if cur is None: self.reg[k] = o; return "nuevo"
        if o["version"] == cur["version"]: return "duplicado"            # reintento idempotente
        if o["version"] < cur["version"]: return "obsoleto"
        self.reg[k] = o; return "actualizado"

    def vigentes(self):
        """Registros que cuentan: sin los anulados y con UN solo documento por cadena (el más avanzado). Los pagos no suman ingreso."""
        rev = {x["reverses"] for x in self.reg.values() if x["kind"] == "reversal"}
        mejor = {}
        for k, x in self.reg.items():
            if x["kind"] in ("reversal", "payment") or k in rev: continue
            ch = (x["source_system"], x["legal_entity"], x["doc_chain_id"], x["sku"], x["channel"])
            if ch not in mejor or _RANK[x["kind"]] > _RANK[mejor[ch]["kind"]] or (_RANK[x["kind"]] == _RANK[mejor[ch]["kind"]] and k < clave(mejor[ch])): mejor[ch] = x
        return list(mejor.values())

    def cobrado(self):
        """doc_chain_id con pago registrado (conciliación pedido→albarán→factura→cobro, sin doble cómputo)."""
        return {(x["source_system"], x["legal_entity"], x["doc_chain_id"]) for x in self.reg.values() if x["kind"] == "payment"}


# ---------------------------------------------------------------------------------------------------- fuentes intercambiables
class FuenteCanal:
    """Interfaz de fuente de datos. `estado` ∈ {no_conectado, simulacion, real}; las fuentes reales NO existen en este contrato (NO-GO)."""
    estado = "no_conectado"
    def libro(self): return None


class NoConectada(FuenteCanal):
    """Valor por defecto para todo canal sin fuente (incluye el CRM): devuelve None, nunca ceros."""


class FuenteMock(FuenteCanal):
    """Fuente SINTÉTICA. Desactivada por defecto: hay que habilitarla de forma explícita; nunca se registra como LIVE."""
    estado = "simulacion"
    def __init__(self, registros, habilitada=False):
        if habilitada is not True: raise PermissionError("fuente mock desactivada (fail-closed)")
        self._l = Libro()
        for r in registros: self._l.ingerir(r)
    def libro(self): return self._l


class Registro:
    """canal → fuente. Cualquier canal no registrado (o con fuente no válida) es NoConectada."""
    def __init__(self): self._f = {}
    def alta(self, canal, fuente):
        if canal not in CANALES or not isinstance(fuente, FuenteCanal): raise ValueError("canal o fuente no válidos")
        if getattr(fuente, "estado", "") == "real": raise PermissionError("fuentes reales fuera de alcance (NO-GO)")
        self._f[canal] = fuente
    def fuente(self, canal): return self._f.get(canal) or NoConectada()


# ---------------------------------------------------------------------------------------------------- KPI y estados de datos
def _filtro(f):
    f = dict(f or {}); canal = f.get("channel", CANAL_DEFECTO)
    if canal not in CANALES: raise ValueError("canal fuera de taxonomía")
    return {"channel": canal, "subchannel": f.get("subchannel", ""), "division": f.get("division", "all"), "brand": f.get("brand", "all"),
            "sku": f.get("sku", "all"), "country": f.get("country", "all"), "account": f.get("account", "all"),
            "from": f.get("from", ""), "to": f.get("to", "")}


def kpi(registro, filtros, cuentas_autorizadas=None):
    """KPI del canal con DEFINICIONES y ESTADOS de datos. cuentas_autorizadas=None ⇒ sin restricción (admin); lista ⇒ solo esas cuentas."""
    f = _filtro(filtros); fu = registro.fuente(f["channel"])
    out = {"channel": f["channel"], "filtro": f, "estado": fu.estado, "origen": fu.estado, "definiciones": {
        "ventas_netas": "suma de importes netos SIN IVA, en céntimos, del documento más avanzado de cada cadena pedido→albarán→factura; anulaciones restadas",
        "coste": "COGS verificado; si falta en alguna línea es «no determinable» (None), no 0",
        "contribucion": "ventas netas − coste; solo si el coste es determinable en TODAS las líneas"},
        "ventas_netas_cents": None, "unidades": None, "coste_cents": None, "contribucion_cents": None, "lineas": 0, "cobradas": 0, "avisos": []}
    if fu.estado == "no_conectado":
        out["avisos"].append("no conectado: sin datos de este canal (no se muestran ventas ficticias)"); return out
    lib = fu.libro(); rows = []
    for x in lib.vigentes():
        if x["channel"] != f["channel"]: continue
        if cuentas_autorizadas is not None and x["account"] not in cuentas_autorizadas: continue
        if f["account"] != "all" and x["account"] != f["account"]: continue
        if f["subchannel"] and x["subchannel"] != f["subchannel"]: continue
        if any(f[k] not in ("all", x[k]) for k in ("division", "brand", "sku", "country")): continue
        if (f["from"] and x["date"] < f["from"]) or (f["to"] and x["date"] > f["to"]): continue
        rows.append(x)
    rev = {x["reverses"]: x for x in lib.reg.values() if x["kind"] == "reversal"}
    if not rows:
        out["estado"] = "sin_datos"; out["avisos"].append("sin datos para el filtro (no es cero)"); return out
    out["lineas"] = len(rows); out["ventas_netas_cents"] = sum(x["net_amount_cents"] for x in rows); out["unidades"] = sum(x["units"] for x in rows)
    falta = [x for x in rows if x["cogs_cents"] is None]
    if falta:
        out["estado"] = "incompleto"; out["avisos"].append("coste no determinable en %d línea(s): contribución no calculada" % len(falta))
    else:
        out["coste_cents"] = sum(x["cogs_cents"] for x in rows); out["contribucion_cents"] = out["ventas_netas_cents"] - out["coste_cents"]
    cob = lib.cobrado(); out["cobradas"] = sum(1 for x in rows if (x["source_system"], x["legal_entity"], x["doc_chain_id"]) in cob)
    if out["estado"] == "simulacion": out["avisos"].append("SIMULACIÓN: datos sintéticos")
    out["anulaciones_aplicadas"] = len(rev)
    return out


def exportar_agregado(registro, canal, cuentas_autorizadas=None):
    """Exportación al SIC: SOLO agregados por canal/subcanal/división/marca/sku/país/mes/moneda. Sin ids de origen, sin documentos, sin PII."""
    if canal not in CANALES: raise ValueError("canal fuera de taxonomía")
    fu = registro.fuente(canal)
    res = {"schema_version": SCHEMA_VERSION, "channel": canal, "estado": fu.estado, "filas": []}
    if fu.estado == "no_conectado": return res
    g = {}
    for x in fu.libro().vigentes():
        if x["channel"] != canal or (cuentas_autorizadas is not None and x["account"] not in cuentas_autorizadas): continue
        k = (x["subchannel"], x["division"], x["brand"], x["sku"], x["country"], x["date"][:7], x["currency"])
        a = g.setdefault(k, [0, 0, 0, 0]); a[0] += x["net_amount_cents"]; a[1] += x["units"]
        if x["cogs_cents"] is None: a[3] += 1
        else: a[2] += x["cogs_cents"]
    for k in sorted(g):
        a = g[k]
        res["filas"].append({"subchannel": k[0], "division": k[1], "brand": k[2], "sku": k[3], "country": k[4], "month": k[5], "currency": k[6],
                             "net_sales_cents": a[0], "units": a[1], "cogs_cents": None if a[3] else a[2], "lines_missing_cogs": a[3]})
    return res


# ---------------------------------------------------------------------------------------------------- caso de coworker con trazabilidad
def caso_coworker(registro, filtros, minimo_lineas=3, cuentas_autorizadas=None):
    """Caso de coworker sobre el KPI: regla explícita, ABSTENCIÓN con datos insuficientes, revisión humana obligatoria y traza reproducible.
    No es aprendizaje autónomo ni entrenamiento de IA: es una regla determinista y auditable."""
    k = kpi(registro, filtros, cuentas_autorizadas)
    traza = hashlib.sha256(json.dumps(k, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    caso = {"regla": "margen>=umbral", "entrada": {"canal": k["channel"], "estado": k["estado"], "lineas": k["lineas"]}, "traza": traza,
            "revision_humana": True, "accion_automatica": False, "recomendacion": None, "motivo": None}
    if k["estado"] in ("no_conectado", "sin_datos"): caso["motivo"] = "abstención: " + k["estado"]; return caso
    if k["lineas"] < minimo_lineas: caso["motivo"] = "abstención: datos insuficientes (<%d líneas)" % minimo_lineas; return caso
    if k["contribucion_cents"] is None: caso["motivo"] = "abstención: coste no determinable"; return caso
    m = k["contribucion_cents"] / k["ventas_netas_cents"] if k["ventas_netas_cents"] > 0 else None
    if m is None: caso["motivo"] = "abstención: ventas netas no positivas"; return caso
    caso["entrada"]["margen"] = round(m, 4)
    caso["recomendacion"] = "revisar_precio_o_coste" if m < 0.30 else "mantener"
    caso["motivo"] = "margen %.1f%% %s umbral 30%%" % (m * 100, "<" if m < 0.30 else "≥"); return caso
