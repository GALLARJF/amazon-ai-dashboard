"""AHT-PRO-019 · Adaptador CRM (MOCK, desacoplado, versionado). El CRM de Sergio NO está conectado: este módulo fija el CONTRATO provisional (crm_v1) y lo traduce al contrato multicanal V1 de PRO-018.
Reglas: el canal es el ORIGEN COMERCIAL de cada transacción (`origen_comercial`), no el vendedor ni la familia del producto. Amazon NO llega por el CRM (SP-API, por país/marketplace).
Vendedor y cliente solo como referencias OPACAS (VEN-…/CLI-…), nunca nombres. Sin PII, sin red, sin credenciales. Idempotencia, anulaciones y conciliación se reutilizan de `canales018.Libro`.
Devolución PARCIAL: soporte SINTÉTICO sin romper V1 (anulación total de la línea + refacturación del resto; ver `_parcial`); el contrato real con Sergio sigue pendiente."""
import re
from backend import canales018 as C

CRM_VERSION = "1"
SISTEMA = "CRM-SINTETICO"
CANALES_CRM = ("farmacias", "parafarmacias", "web-propia", "distribucion-b2b")
TIPOS = {"pedido": "order", "albaran": "delivery_note", "factura": "invoice", "cobro": "payment", "anulacion": "reversal", "devolucion": "reversal"}
_OBL = {"crm_schema_version", "crm_system", "legal_entity", "pedido_id", "linea_id", "version", "tipo", "cadena_id", "cuenta", "origen_comercial", "division", "marca", "sku", "pais", "fecha", "moneda", "unidades", "importe_neto_cents"}
_OPC = {"subcanal", "anula_a", "parcial", "region", "provincia", "localidad", "vendedor_ref", "cliente_ref", "coste_cents"}
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_REF = re.compile(r"^(VEN|CLI)-[A-Z0-9]{1,16}$")
_DIMS = ("region", "provincia", "localidad", "vendedor_ref", "cliente_ref")
# Filtros geográficos/comerciales que SOLO aplican a canales alimentados por el CRM; en Amazon se ignoran y se declara (no se inventan dimensiones).
FILTROS_CRM = ("region", "provincia", "localidad", "vendedor_ref", "cliente_ref", "estado")


def a_v1(r):
    """Traduce un registro CRM → (registro V1, dims) o (None, motivo)."""
    if not isinstance(r, dict): return None, "registro no es un objeto"
    if set(r) - _OBL - _OPC: return None, "campos no permitidos"
    if _OBL - set(r): return None, "faltan campos obligatorios"
    if r["crm_schema_version"] != CRM_VERSION: return None, "versión del contrato CRM no soportada"
    if r["crm_system"] != SISTEMA: return None, "sistema CRM no reconocido (solo el mock sintético)"
    if r["origen_comercial"] not in CANALES_CRM: return None, "origen comercial no alimentado por el CRM (Amazon llega por SP-API)"
    if r["tipo"] not in TIPOS: return None, "tipo de documento CRM no válido"
    for k in ("region", "provincia"):
        if k in r and not (isinstance(r[k], str) and re.fullmatch(r"[A-Z0-9]{1,3}", r[k])): return None, "código geográfico no válido: " + k
    if "localidad" in r and not (isinstance(r["localidad"], str) and re.fullmatch(r"[0-9]{5}", r["localidad"])): return None, "código de localidad no válido (INE, 5 dígitos)"
    if "parcial" in r and not isinstance(r["parcial"], bool): return None, "«parcial» debe ser booleano"
    if r.get("parcial") is True and r["tipo"] != "devolucion": return None, "«parcial» solo en devoluciones"
    for k in ("vendedor_ref", "cliente_ref"):
        if k in r and not (isinstance(r[k], str) and _REF.fullmatch(r[k])): return None, "referencia opaca no válida: " + k
    v = {"schema_version": C.SCHEMA_VERSION, "source_system": r["crm_system"], "legal_entity": r["legal_entity"], "source_transaction_id": r["pedido_id"], "source_line_id": r["linea_id"],
         "version": r["version"], "kind": TIPOS[r["tipo"]], "doc_chain_id": r["cadena_id"], "account": r["cuenta"], "channel": r["origen_comercial"], "subchannel": r.get("subcanal", ""),
         "division": r["division"], "brand": r["marca"], "sku": r["sku"], "country": r["pais"], "date": r["fecha"], "currency": r["moneda"], "units": r["unidades"], "net_amount_cents": r["importe_neto_cents"]}
    if "coste_cents" in r: v["cogs_cents"] = r["coste_cents"]
    if TIPOS[r["tipo"]] == "reversal":
        if not isinstance(r.get("anula_a"), str) or "|" not in r["anula_a"]: return None, "la anulación/devolución debe indicar «anula_a» (pedido_id|linea_id)"
        v["reverses"] = "|".join((r["crm_system"], r["legal_entity"], r["anula_a"]))
    elif "anula_a" in r: return None, "«anula_a» solo en anulaciones/devoluciones"
    return v, {k: r[k] for k in _DIMS if r.get(k)}


class CRMMock:
    """Fuente CRM sintética. Desactivada por defecto (fail-closed). Mantiene el libro V1 y las dimensiones por registro; NO es una fuente LIVE."""
    estado = "simulacion"

    def __init__(self, habilitado=False):
        if habilitado is not True: raise PermissionError("CRM mock desactivado (fail-closed)")
        self.libro = C.Libro(); self.dims = {}; self.rechazos = []

    def _parcial(self, r, v, d):
        """Devolución PARCIAL (soporte sintético sin romper V1): se traduce a anulación TOTAL de la línea original + una línea de REFACTURACIÓN por el resto (id derivado y determinista ⇒ idempotente).
        Convención del contrato: en una devolución parcial `unidades` e `importe_neto_cents` son lo DEVUELTO, en positivo. Sin el original, o devolviendo más de lo facturado ⇒ rechazo."""
        ref = v["reverses"]; kk = ref + "|" + v["account"]; o = self.libro.reg.get(kk)
        if o is None or o["kind"] != "invoice" or C.clave(o) != ref: return "rechazado", "devolución parcial: la factura original no existe en este ámbito"
        du, di = abs(r["unidades"]), abs(r["importe_neto_cents"])
        if du <= 0 or du > o["units"] or di > o["net_amount_cents"] or (du == o["units"]) != (di == o["net_amount_cents"]): return "rechazado", "devolución parcial incoherente con la factura original (unidades/importe)"
        rev = dict(v, units=-o["units"], net_amount_cents=-o["net_amount_cents"]); res1 = self.libro.ingerir(rev)
        if res1 in ("nuevo", "actualizado"): self.dims[C._k(self.libro.reg[C._k(rev)])] = d
        resto_u, resto_i = o["units"] - du, o["net_amount_cents"] - di
        if resto_u == 0: return res1, None
        nf = dict(o, source_transaction_id=v["source_transaction_id"] + "-REFACT", source_line_id=v["source_line_id"], version=1, units=resto_u, net_amount_cents=resto_i,
                  cogs_cents=None if o["cogs_cents"] is None else (o["cogs_cents"] * resto_u) // o["units"], date=v["date"])
        nf.pop("reverses", None); res2 = self.libro.ingerir(nf)
        if res2 in ("nuevo", "actualizado"): self.dims[C._k(self.libro.reg[C._k(nf)])] = self.dims.get(kk, d)
        return ("nuevo" if "nuevo" in (res1, res2) else res1), None

    def ingerir(self, r):
        v, d = a_v1(r)
        if v is None: self.rechazos.append(d); return "rechazado"
        if isinstance(r, dict) and r.get("parcial") is True:
            res, err = self._parcial(r, v, d)
            if err: self.rechazos.append(err)
            return res
        res = self.libro.ingerir(v)
        if res in ("nuevo", "actualizado"): self.dims[C._k(self.libro.reg[C._k(v)])] = d
        return res

    def _dims_cadena(self):
        """Dimensiones de la cadena: cobros y anulaciones sin dimensiones heredan las del primer documento de la cadena (el CRM no está obligado a repetirlas)."""
        base = {}
        for k, x in self.libro.reg.items():
            if x["kind"] in ("payment", "reversal"): continue
            base.setdefault((x["account"], x["doc_chain_id"]), self.dims.get(k, {}))
        return base

    def estados(self, cuentas=None):
        """Estado por cadena: pedido → entregado → facturado → cobrado/cobro_parcial; «devuelto» si la factura fue anulada. Sin datos ⇒ vacío (no 0)."""
        anul, _ = self.libro._anulaciones(); cob = self.libro.cobrado_cents(); out = {}
        niv = {}
        for k, x in self.libro.reg.items():
            if cuentas is not None and x["account"] not in cuentas: continue
            if x["kind"] in ("reversal", "payment"): continue
            niv.setdefault((x["account"], x["doc_chain_id"]), []).append((k, x))
        for ch, docs in niv.items():
            top = max(docs, key=lambda kx: C._RANK[kx[1]["kind"]]); k, x = top
            if k in anul: est = "devuelto"
            elif x["kind"] == "invoice":
                pag = cob.get((x["source_system"], x["legal_entity"], x["account"], x["doc_chain_id"]), 0)
                tot = sum(d["net_amount_cents"] for kk, d in docs if d["kind"] == "invoice" and kk not in anul)
                est = "cobrado" if pag >= tot > 0 else ("cobro_parcial" if pag > 0 else "facturado")
            else: est = "entregado" if x["kind"] == "delivery_note" else "pedido"
            out[ch] = est
        return out

    def dimensiones(self, canal, cuentas=None):
        """Valores presentes por dimensión para un canal (para los selectores) + nº de líneas SIN dato en cada una (desconocido explícito). Solo cuentas autorizadas; referencias opacas, sin PII."""
        base = self._dims_cadena(); vals = {a: set() for a in _DIMS}; sin = {a: 0 for a in _DIMS}; n = 0
        for k, x in self.libro.reg.items():
            if x["channel"] != canal or (cuentas is not None and x["account"] not in cuentas) or x["kind"] in ("payment", "reversal"): continue
            d = self.dims.get(k) or base.get((x["account"], x["doc_chain_id"]), {}); n += 1
            for a in _DIMS:
                if d.get(a): vals[a].add(d[a])
                else: sin[a] += 1
        return {"channel": canal, "lineas": n, "valores": {a: sorted(v) for a, v in vals.items()}, "sin_dato": sin, "estados": sorted(set(self.estados(cuentas).values()))}

    def registros_filtrados(self, f, cuentas=None):
        """Registros V1 que cumplen las dimensiones CRM (región, provincia, vendedor, cliente) y el estado de cadena. Los registros SIN la dimensión pedida NO coinciden (desconocido ≠ comodín)."""
        base = self._dims_cadena(); est = self.estados(cuentas) if f.get("estado") else {}; out = []
        for k, x in self.libro.reg.items():
            d = self.dims.get(k) or base.get((x["account"], x["doc_chain_id"]), {})
            if any(f.get(a) and (d.get(a) or None) != f[a] for a in _DIMS): continue
            if f.get("estado") and est.get((x["account"], x["doc_chain_id"])) != f["estado"]: continue
            out.append(x)
        return out


def consultar(crm, filtros, cuentas_autorizadas=None):
    """KPI de un canal alimentado por el CRM con filtros combinables. Devuelve el KPI de PRO-018 + `filtros_ignorados` (filtros CRM pedidos en un canal que no los admite) y la procedencia."""
    f = dict(filtros or {}); ch = f.get("channel", "web-propia")
    if ch not in CANALES_CRM:
        ign = sorted(k for k in FILTROS_CRM if f.pop(k, None)); out = {"channel": ch, "estado": "no_aplicable", "avisos": ["el CRM no alimenta este canal"], "filtros_ignorados": ign, "ventas_netas_cents": None}; return out
    fcrm = {k: f.pop(k) for k in FILTROS_CRM if k in f and f[k] not in (None, "", "all")}
    rows = crm.registros_filtrados(fcrm, cuentas_autorizadas)
    reg = C.Registro(); reg.alta(ch, C.FuenteMock(rows, habilitada=True))
    out = C.kpi(reg, dict(f, channel=ch), cuentas_autorizadas); out["filtros_crm"] = fcrm; out["filtros_ignorados"] = []; out["fuente_detalle"] = "crm_mock"
    # filtros incompletos: líneas del canal SIN la dimensión pedida quedan fuera y se DECLARAN (desconocido ≠ cero)
    dm = crm.dimensiones(ch, cuentas_autorizadas)["sin_dato"]; out["lineas_sin_dato_por_filtro"] = {a: dm[a] for a in _DIMS if a in fcrm}
    return out


def crm_escenario(cuenta="catalogo-aht"):
    """Registros CRM SINTÉTICOS coherentes con `inventario019.escenario_sintetico` (mismas unidades por canal). Incluye dimensiones, un cobro parcial y una devolución total con refacturación."""
    def r(tipo, ped, canal, fecha, u, cents, **k):
        o = {"crm_schema_version": CRM_VERSION, "crm_system": SISTEMA, "legal_entity": "AHT-SL", "pedido_id": ped, "linea_id": "1", "version": 1, "tipo": tipo, "cadena_id": ped, "cuenta": cuenta,
             "origen_comercial": canal, "division": "cosm", "marca": "ACTIVCORE", "sku": "SKU-ACT", "pais": "ES", "fecha": fecha, "moneda": "EUR", "unidades": u, "importe_neto_cents": cents}
        o.update(k); return o
    return [r("factura", "F1", "farmacias", "2026-11-12", 40, 100000, region="MD", provincia="28", localidad="28079", vendedor_ref="VEN-01", cliente_ref="CLI-001", coste_cents=33000),
            r("cobro", "F1-C1", "farmacias", "2026-12-05", 0, 60000, cadena_id="F1"),
            r("factura", "P1", "parafarmacias", "2026-11-14", 30, 78000, region="AN", provincia="41", localidad="41091", vendedor_ref="VEN-02", cliente_ref="CLI-002", coste_cents=26000),
            r("factura", "W1", "web-propia", "2026-11-20", 25, 72500, region="CM", provincia="19", coste_cents=24000),
            r("factura", "B1", "distribucion-b2b", "2026-12-02", 60, 108000, region="MD", provincia="28", localidad="28079", vendedor_ref="VEN-01", cliente_ref="CLI-003", coste_cents=60000),
            r("pedido", "B2", "distribucion-b2b", "2026-12-20", 100, 180000, region="CT", provincia="08", localidad="08019", vendedor_ref="VEN-02", cliente_ref="CLI-004")]
