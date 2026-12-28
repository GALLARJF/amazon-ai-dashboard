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
CANALES_DEFECTO = {
    "amazon": {"l": "Amazon", "tipo": "marketplace", "sub": ["ES", "FR", "DE", "IT"]},
    "farmacias": {"l": "Farmacias", "tipo": "offline", "sub": []},
    "parafarmacias": {"l": "Parafarmacias", "tipo": "offline", "sub": []},
    "web-propia": {"l": "Web propia", "tipo": "web", "sub": []},
    "distribucion-b2b": {"l": "Distribución B2B", "tipo": "b2b", "sub": []},
}   # EXACTAMENTE cinco canales comerciales (corrección de José 28/12). Sin «Otros» por defecto; las extensiones se decidirán después (configuración, no código).
# IDs de canal de la taxonomía ANTERIOR: NO se reclasifican en silencio ni se suman. Un registro con uno de estos ids queda «sin_asignar» (trazable, fuera de KPI/exportaciones) hasta revisión humana.
# El valor es solo una SUGERENCIA informativa para esa revisión (None = sin equivalente en la taxonomía actual); no se aplica automáticamente.
CANALES_HEREDADOS = {"web-phivital": "web-propia", "distribuidores": "distribucion-b2b", "b2b": "distribucion-b2b",
                     "suplementos-herbolarios": None, "gimnasios": None, "otros": None}
_CACHE = [None, None]


def taxonomia():
    """Taxonomía de canales. Configurable SIN redeploy: si AMAZON_PRO_CANALES_CONFIG apunta a un JSON válido se usa; cualquier error ⇒ se vuelve a la taxonomía por defecto (fail-closed: nunca se amplía por un fichero roto).
    Validación: ids [a-z0-9-]{1,40}, tipo/etiqueta texto corto, subcanales lista de ids; debe seguir incluyendo el canal por defecto (Amazon)."""
    import os
    ruta = os.environ.get("AMAZON_PRO_CANALES_CONFIG")
    if not ruta: return CANALES_DEFECTO
    try:
        raw = open(ruta, "rb").read(65536)  # clave de caché = CONTENIDO (la resolución de mtime en Windows es gruesa)
        mt = hash(raw)
        if _CACHE[0] == (ruta, mt): return _CACHE[1]
        c = json.loads(raw.decode("utf-8"))["canales"]
        if not isinstance(c, dict) or CANAL_DEFECTO not in c or len(c) > 64: raise ValueError
        for k, v in c.items():
            if not isinstance(k, str) or not re.fullmatch(r"[a-z0-9\-]{1,40}", k) or not isinstance(v, dict) or set(v) != {"l", "tipo", "sub"}: raise ValueError
            if not (isinstance(v["l"], str) and isinstance(v["tipo"], str) and len(v["l"]) <= 80 and len(v["tipo"]) <= 20 and isinstance(v["sub"], list) and len(v["sub"]) <= 20 and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_\-]{1,20}", x) for x in v["sub"])): raise ValueError
        _CACHE[0], _CACHE[1] = (ruta, mt), c
        return c
    except Exception: return CANALES_DEFECTO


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
    if not isinstance(r["kind"], str) or r["kind"] not in KINDS: return None, "tipo de documento no válido"
    if not isinstance(r["channel"], str) or r["channel"] not in taxonomia(): return None, "canal fuera de taxonomía"
    sub = r.get("subchannel", "")
    if not isinstance(sub, str) or (sub and sub not in taxonomia()[r["channel"]]["sub"]): return None, "subcanal no válido para el canal"
    if not isinstance(r["division"], str) or r["division"] not in DIVISIONES: return None, "división no válida"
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


def _k(r):
    """Clave INTERNA de unicidad = referencia contractual + CUENTA: dos cuentas con la misma referencia de origen son registros independientes (no colisionan).
    `reverses` conserva la referencia contractual de 4 partes y se resuelve SIEMPRE dentro de la cuenta de la anulación (una anulación no cruza cuentas)."""
    return clave(r) + "|" + r["account"]


class Libro:
    """Libro de registros con deduplicación, reintentos, versionado, CONFLICTOS y anulaciones. En memoria; solo mock.
    Reconciliación por cuenta + entidad + sistema + canal + cadena + SKU: nunca se mezclan ámbitos."""
    def __init__(self): self.reg = {}; self.rechazos = []; self.conflictos = 0; self.sin_asignar = {}

    def ingerir(self, r):
        if isinstance(r, dict) and isinstance(r.get("channel"), str) and r["channel"] in CANALES_HEREDADOS and r["channel"] not in taxonomia():
            ref = "|".join(str(r.get(c)) for c in ("source_system", "legal_entity", "account", "source_transaction_id", "source_line_id"))
            self.sin_asignar[ref] = {"canal_heredado": r["channel"], "sugerencia_no_aplicada": CANALES_HEREDADOS[r["channel"]]}   # sin importes ni datos del registro
            return "sin_asignar"
        o, e = validar(r)
        if e: self.rechazos.append(e); return "rechazado"
        k = _k(o); cur = self.reg.get(k)
        if cur is None: self.reg[k] = o; return "nuevo"
        if o["version"] == cur["version"]:
            if o == cur: return "duplicado"                       # reintento idempotente
            self.conflictos += 1; return "conflicto"             # misma versión con otro contenido: NO se pisa
        if o["version"] < cur["version"]: return "obsoleto"
        self.reg[k] = o; return "actualizado"

    def _ambito(self, x): return (x["source_system"], x["legal_entity"], x["account"], x["channel"], x["sku"])

    def _anulaciones(self):
        """Anulaciones aplicables: el original existe y coincide en sistema, entidad, cuenta, canal y SKU. Devuelve (claves_anuladas, huérfanas)."""
        ok, huerf = set(), 0
        for x in self.reg.values():
            if x["kind"] != "reversal": continue
            ref = x["reverses"]; kk = ref + "|" + x["account"]; o = self.reg.get(kk)
            if o is not None and o["kind"] != "reversal" and clave(o) == ref and self._ambito(o) == self._ambito(x): ok.add(kk)
            else: huerf += 1
        return ok, huerf

    def huerfanas(self): return self._anulaciones()[1]

    def vigentes(self):
        """Ingreso reconocido: por (ámbito, cadena) se toma el NIVEL documental más avanzado (pedido<albarán<factura) entre TODOS los documentos (anulados incluidos) y se SUMAN los no anulados
        de ese nivel (facturas parciales). Si el documento más avanzado se anula, la cadena NO vuelve al pedido: ese pedido no pasa a ser ingreso (queda fuera, sin fallback)."""
        anul, _ = self._anulaciones(); niveles = {}
        for k, x in self.reg.items():
            if x["kind"] in ("reversal", "payment"): continue
            niveles.setdefault(self._ambito(x) + (x["doc_chain_id"],), {}).setdefault(x["kind"], []).append((k, x))
        out = []
        for d in niveles.values():
            top = max(d, key=lambda kd: _RANK[kd]); out.extend(x for k, x in sorted(d[top], key=lambda t: t[0]) if k not in anul)
        return out

    def pedidos(self):
        """Pedidos no anulados (importe de pedido: NO es ingreso)."""
        anul, _ = self._anulaciones()
        return [x for k, x in self.reg.items() if x["kind"] == "order" and k not in anul]

    def pagos(self):
        """Pagos NO anulados (un pago anulado no es cobro)."""
        anul, _ = self._anulaciones()
        return [x for k, x in self.reg.items() if x["kind"] == "payment" and k not in anul]

    def cobrado_cents(self):
        """Cobros por (sistema, entidad, cuenta, cadena): suma de pagos parciales NO anulados; no se cruza entre cuentas."""
        c = {}
        for x in self.pagos(): k = (x["source_system"], x["legal_entity"], x["account"], x["doc_chain_id"]); c[k] = c.get(k, 0) + x["net_amount_cents"]
        return c

    def cobrado(self): return set(self.cobrado_cents())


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
        if canal not in taxonomia() or not isinstance(fuente, FuenteCanal): raise ValueError("canal o fuente no válidos")
        if getattr(fuente, "estado", "") == "real": raise PermissionError("fuentes reales fuera de alcance (NO-GO)")
        self._f[canal] = fuente
    def fuente(self, canal): return self._f.get(canal) or NoConectada()


# ---------------------------------------------------------------------------------------------------- KPI y estados de datos
def _filtro(f):
    f = dict(f or {}); canal = f.get("channel", CANAL_DEFECTO)
    if not isinstance(canal, str) or canal not in taxonomia(): raise ValueError("canal fuera de taxonomía")
    return {"channel": canal, "subchannel": f.get("subchannel", ""), "division": f.get("division", "all"), "brand": f.get("brand", "all"),
            "sku": f.get("sku", "all"), "country": f.get("country", "all"), "account": f.get("account", "all"), "currency": f.get("currency", "all"),
            "from": f.get("from", ""), "to": f.get("to", "")}


def _pasa(x, f, cuentas):
    """Filtro ÚNICO aplicado a TODAS las medidas (ingreso, pedidos, cobros): canal, cuenta, subcanal, división, marca, SKU, país, moneda y fechas (fecha del propio documento)."""
    if x["channel"] != f["channel"]: return False
    if cuentas is not None and x["account"] not in cuentas: return False
    if f["account"] != "all" and x["account"] != f["account"]: return False
    if f["subchannel"] and x["subchannel"] != f["subchannel"]: return False
    if any(f[k] not in ("all", x[k]) for k in ("division", "brand", "sku", "country", "currency")): return False
    if (f["from"] and x["date"] < f["from"]) or (f["to"] and x["date"] > f["to"]): return False
    return True


def _filas(lib, f, cuentas): return [x for x in lib.vigentes() if _pasa(x, f, cuentas)]


def _totales(rows, lib, f, cuentas=None):
    """Cobros: solo pagos NO anulados, de la MISMA cadena/cuenta, en la MISMA moneda que las líneas de la cadena y con FECHA DE COBRO dentro del filtro; cada pago se imputa una vez.
    Los pagos de la cadena que quedan fuera (otra moneda o fuera de periodo) se cuentan en `cobros_excluidos` (no se suman ni se ocultan)."""
    mon = {}
    for x in rows: mon.setdefault((x["source_system"], x["legal_entity"], x["account"], x["doc_chain_id"]), set()).add(x["currency"])
    cob = {}; excl = 0
    for p in lib.pagos():
        c = (p["source_system"], p["legal_entity"], p["account"], p["doc_chain_id"])
        if c not in mon: continue
        if p["currency"] in mon[c] and _pasa(dict(p, currency=p["currency"]), dict(f, currency="all"), cuentas): cob[c] = cob.get(c, 0) + p["net_amount_cents"]
        else: excl += 1
    t = {"ventas_netas_cents": sum(x["net_amount_cents"] for x in rows), "unidades": sum(x["units"] for x in rows), "lineas": len(rows), "cobrado_cents": sum(cob.values()),
         "cobradas": sum(1 for v in cob.values() if v > 0), "cobros_excluidos": excl}
    con = [x for x in rows if x["cogs_cents"] is not None]
    t["completitud_coste"] = round(len(con) / len(rows), 4)
    if len(con) == len(rows): t["coste_cents"] = sum(x["cogs_cents"] for x in rows); t["margen_bruto_cents"] = t["ventas_netas_cents"] - t["coste_cents"]
    else: t["coste_cents"] = None; t["margen_bruto_cents"] = None
    return t


def kpi(registro, filtros, cuentas_autorizadas=None):
    """KPI del canal con DEFINICIONES, ESTADOS y PROCEDENCIA. Nunca suma monedas distintas (desglose por moneda). Distingue pedidos, ingreso reconocido y cobro.
    Es MARGEN BRUTO (neto − COGS): NO incluye comisiones, logística, publicidad ni otros costes comerciales (declarados desconocidos)."""
    f = _filtro(filtros); fu = registro.fuente(f["channel"])
    out = {"channel": f["channel"], "filtro": f, "estado": fu.estado, "origen": fu.estado, "fuente": fu.estado, "definiciones": {
        "pedidos": "importe neto de los pedidos (no es ingreso)",
        "ventas_netas": "ingreso reconocido: neto SIN IVA, en céntimos, del documento más avanzado de cada cadena pedido→albarán→factura (facturas parciales se suman); anulaciones restadas",
        "cobrado": "pagos registrados por cadena y cuenta (parciales sumados)",
        "coste": "COGS verificado; si falta en alguna línea es «no determinable» (None), no 0",
        "margen_bruto": "ventas netas − COGS; solo si el COGS es determinable en TODAS las líneas. NO es contribución: excluye comisiones, logística, publicidad y otros costes comerciales"},
        "costes_no_incluidos": ["comisiones", "logística", "publicidad", "otros costes comerciales"],
        "ventas_netas_cents": None, "pedidos_cents": None, "cobrado_cents": None, "unidades": None, "coste_cents": None, "margen_bruto_cents": None, "completitud_coste": None,
        "actualizado_hasta": None, "lineas": 0, "cobradas": 0, "avisos": []}
    if fu.estado == "no_conectado":
        out["avisos"].append("no conectado: sin datos de este canal (no se muestran ventas ficticias)"); return out
    lib = fu.libro(); rows = _filas(lib, f, cuentas_autorizadas)
    if not rows:
        out["estado"] = "sin_datos"; out["avisos"].append("sin datos para el filtro (no es cero)"); return out
    out["actualizado_hasta"] = max(x["date"] for x in rows)
    ped = {}
    for x in lib.pedidos():
        if _pasa(x, f, cuentas_autorizadas): ped[x["currency"]] = ped.get(x["currency"], 0) + x["net_amount_cents"]
    monedas = sorted({x["currency"] for x in rows})
    if len(monedas) > 1:
        out["estado"] = "multi_moneda"; out["por_moneda"] = {m: dict(_totales([x for x in rows if x["currency"] == m], lib, f, cuentas_autorizadas), pedidos_cents=ped.get(m)) for m in monedas}; out["lineas"] = len(rows)
        out["avisos"].append("varias monedas: no se suman; use el filtro de moneda o el desglose"); return out
    t = _totales(rows, lib, f, cuentas_autorizadas); out.update(t); out["moneda"] = monedas[0]; out["pedidos_cents"] = ped.get(monedas[0])
    if t["margen_bruto_cents"] is None:
        out["estado"] = "incompleto"; out["avisos"].append("coste no determinable en %d línea(s): margen bruto no calculado" % sum(1 for x in rows if x["cogs_cents"] is None))
    if out["estado"] == "simulacion": out["avisos"].append("SIMULACIÓN: datos sintéticos")
    out["anulaciones_aplicadas"] = len(lib._anulaciones()[0]); out["anulaciones_huerfanas"] = lib.huerfanas()
    return out


def exportar_agregado(registro, canal, cuentas_autorizadas=None, filtros=None, consolidado=False):
    """Exportación al SIC: SOLO agregados (canal/subcanal/división/marca/SKU/país/mes/MONEDA). Respeta cuenta y filtros: SIN cuenta concreta y sin `consolidado=True` no exporta nada;
    `consolidado` agrega las cuentas AUTORIZADAS y se etiqueta. Sin ids de origen ni PII."""
    f = _filtro(dict(filtros or {}, channel=canal)); fu = registro.fuente(canal)
    res = {"schema_version": SCHEMA_VERSION, "channel": canal, "estado": fu.estado, "ambito": "consolidado" if consolidado else ("cuenta:" + f["account"] if f["account"] != "all" else "sin_ambito"), "filas": []}
    if fu.estado == "no_conectado" or (f["account"] == "all" and not consolidado): return res
    if consolidado: f["account"] = "all"
    g = {}
    for x in _filas(fu.libro(), f, cuentas_autorizadas):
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
    """Caso de coworker sobre el KPI: regla explícita, ABSTENCIÓN con datos insuficientes/ambiguos, revisión humana obligatoria y traza reproducible.
    Usa MARGEN BRUTO (no contribución). No es aprendizaje autónomo ni entrenamiento de IA: es una regla determinista y auditable."""
    k = kpi(registro, filtros, cuentas_autorizadas)
    traza = hashlib.sha256(json.dumps(k, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    caso = {"regla": "margen_bruto>=umbral", "entrada": {"canal": k["channel"], "estado": k["estado"], "lineas": k["lineas"]}, "traza": traza,
            "revision_humana": True, "accion_automatica": False, "recomendacion": None, "motivo": None}
    if k["estado"] in ("no_conectado", "sin_datos"): caso["motivo"] = "abstención: " + k["estado"]; return caso
    if k["estado"] == "multi_moneda": caso["motivo"] = "abstención: varias monedas (KPI ambiguo)"; return caso
    if k["lineas"] < minimo_lineas: caso["motivo"] = "abstención: datos insuficientes (<%d líneas)" % minimo_lineas; return caso
    if k["margen_bruto_cents"] is None: caso["motivo"] = "abstención: coste no determinable"; return caso
    m = k["margen_bruto_cents"] / k["ventas_netas_cents"] if k["ventas_netas_cents"] > 0 else None
    if m is None: caso["motivo"] = "abstención: ventas netas no positivas"; return caso
    caso["entrada"]["margen_bruto"] = round(m, 4)
    caso["recomendacion"] = "revisar_precio_o_coste" if m < 0.30 else "mantener"
    caso["motivo"] = "margen bruto %.1f%% %s umbral 30%% (sin costes comerciales: no es contribución)" % (m * 100, "<" if m < 0.30 else "≥"); return caso
