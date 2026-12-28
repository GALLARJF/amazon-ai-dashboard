"""AHT-PRO-019 · Adaptador CRM (MOCK, desacoplado, versionado). El CRM de Sergio NO está conectado: este módulo fija el CONTRATO provisional (crm_v1) y lo traduce al contrato multicanal V1 de PRO-018.
Reglas: el canal es el ORIGEN COMERCIAL de cada transacción (`origen_comercial`), no el vendedor ni la familia del producto. Amazon NO llega por el CRM (SP-API, por país/marketplace).
Vendedor y cliente solo como referencias OPACAS (VEN-…/CLI-…), nunca nombres. Sin PII, sin red, sin credenciales. Idempotencia, anulaciones y conciliación se reutilizan de `canales018.Libro`.
Devolución PARCIAL no soportada en V1: el CRM debe enviar anulación de la línea + refacturación del resto (brecha declarada)."""
import re
from backend import canales018 as C

CRM_VERSION = "1"
SISTEMA = "CRM-SINTETICO"
CANALES_CRM = ("farmacias", "parafarmacias", "web-propia", "distribucion-b2b")
TIPOS = {"pedido": "order", "albaran": "delivery_note", "factura": "invoice", "cobro": "payment", "anulacion": "reversal", "devolucion": "reversal"}
_OBL = {"crm_schema_version", "crm_system", "legal_entity", "pedido_id", "linea_id", "version", "tipo", "cadena_id", "cuenta", "origen_comercial", "division", "marca", "sku", "pais", "fecha", "moneda", "unidades", "importe_neto_cents"}
_OPC = {"subcanal", "anula_a", "parcial", "region", "provincia", "vendedor_ref", "cliente_ref", "coste_cents"}
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_REF = re.compile(r"^(VEN|CLI)-[A-Z0-9]{1,16}$")
_DIMS = ("region", "provincia", "vendedor_ref", "cliente_ref")
# Filtros geográficos/comerciales que SOLO aplican a canales alimentados por el CRM; en Amazon se ignoran y se declara (no se inventan dimensiones).
FILTROS_CRM = ("region", "provincia", "vendedor_ref", "cliente_ref", "estado")


def a_v1(r):
    """Traduce un registro CRM → (registro V1, dims) o (None, motivo)."""
    if not isinstance(r, dict): return None, "registro no es un objeto"
    if set(r) - _OBL - _OPC: return None, "campos no permitidos"
    if _OBL - set(r): return None, "faltan campos obligatorios"
    if r["crm_schema_version"] != CRM_VERSION: return None, "versión del contrato CRM no soportada"
    if r["crm_system"] != SISTEMA: return None, "sistema CRM no reconocido (solo el mock sintético)"
    if r["origen_comercial"] not in CANALES_CRM: return None, "origen comercial no alimentado por el CRM (Amazon llega por SP-API)"
    if r["tipo"] not in TIPOS: return None, "tipo de documento CRM no válido"
    if r.get("parcial") is True: return None, "devolución parcial no soportada: enviar anulación + refacturación"
    for k in ("region", "provincia"):
        if k in r and not (isinstance(r[k], str) and re.fullmatch(r"[A-Z0-9]{1,3}", r[k])): return None, "código geográfico no válido: " + k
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
    return v, {k: r.get(k) for k in _DIMS}


class CRMMock:
    """Fuente CRM sintética. Desactivada por defecto (fail-closed). Mantiene el libro V1 y las dimensiones por registro; NO es una fuente LIVE."""
    estado = "simulacion"

    def __init__(self, habilitado=False):
        if habilitado is not True: raise PermissionError("CRM mock desactivado (fail-closed)")
        self.libro = C.Libro(); self.dims = {}; self.rechazos = []

    def ingerir(self, r):
        v, d = a_v1(r)
        if v is None: self.rechazos.append(d); return "rechazado"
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
    return out


def crm_escenario(cuenta="catalogo-aht"):
    """Registros CRM SINTÉTICOS coherentes con `inventario019.escenario_sintetico` (mismas unidades por canal). Incluye dimensiones, un cobro parcial y una devolución total con refacturación."""
    def r(tipo, ped, canal, fecha, u, cents, **k):
        o = {"crm_schema_version": CRM_VERSION, "crm_system": SISTEMA, "legal_entity": "AHT-SL", "pedido_id": ped, "linea_id": "1", "version": 1, "tipo": tipo, "cadena_id": ped, "cuenta": cuenta,
             "origen_comercial": canal, "division": "cosm", "marca": "ACTIVCORE", "sku": "SKU-ACT", "pais": "ES", "fecha": fecha, "moneda": "EUR", "unidades": u, "importe_neto_cents": cents}
        o.update(k); return o
    return [r("factura", "F1", "farmacias", "2026-11-12", 40, 100000, region="MD", provincia="28", vendedor_ref="VEN-01", cliente_ref="CLI-001", coste_cents=33000),
            r("cobro", "F1-C1", "farmacias", "2026-12-05", 0, 60000, cadena_id="F1", region="MD", provincia="28", vendedor_ref="VEN-01", cliente_ref="CLI-001"),
            r("factura", "P1", "parafarmacias", "2026-11-14", 30, 78000, region="AN", provincia="41", vendedor_ref="VEN-02", cliente_ref="CLI-002", coste_cents=26000),
            r("factura", "W1", "web-propia", "2026-11-20", 25, 72500, region="CM", provincia="19", coste_cents=24000),
            r("factura", "B1", "distribucion-b2b", "2026-12-02", 60, 108000, region="MD", provincia="28", vendedor_ref="VEN-01", cliente_ref="CLI-003", coste_cents=60000),
            r("pedido", "B2", "distribucion-b2b", "2026-12-20", 100, 180000, region="CT", provincia="08", vendedor_ref="VEN-02", cliente_ref="CLI-004")]
