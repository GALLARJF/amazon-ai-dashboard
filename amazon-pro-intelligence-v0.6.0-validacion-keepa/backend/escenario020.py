"""AHT-PRO-020 · Escenario SINTÉTICO reproducible para la capa persistente (550 uds fabricadas, multicanal, devolución parcial, traspaso a FBA, insumo con plazo de compra de 30 días).
Todo es de ejemplo (ids ficticios); el código no depende de ellos. Sin red, sin datos reales, sin PII."""
from backend import inventario019 as I, crm019 as K, ingesta020 as G

CUENTA = "catalogo-aht"
CORTE = "2026-12-28T23:59"
CANALES_CRM = ["farmacias", "parafarmacias", "web-propia", "distribucion-b2b"]


def params_catalogo():
    return {"SKU-ACT": ("terminado", {"nombre": "Producto terminado de ejemplo", "fabricacion_dias": 10, "control_dias": 5, "transporte_dias": 3,
                                      "bom": {"version": "1.0", "items": [{"mat": "MP-LUTEOLINA", "por_unidad": 0.1, "merma_pct": 5}]}}),
            "MP-LUTEOLINA": ("materia_prima", {"nombre": "Insumo de ejemplo", "compra_dias": 30})}


def eventos(cuenta=CUENTA, variante="base"):
    """(eventos_almacen, eventos_amazon, ventas_v1_amazon, snapshots_amazon). Variantes: base | alerta (68 disponibles) | insumo (alerta + insumo con stock insuficiente y compra a 30 días)."""
    L, ventas, _ = I.escenario_sintetico(cuenta, variante="base" if variante == "base" else "alerta")
    alm, amz = [], []
    for i in L.orden:
        e = dict(L.ev[i])
        if e["expiry"] == "": e.pop("expiry")
        if e["event_id"] == "E001": e["origin_ref"] = "OF-001"                                   # los 550 uds proceden de la orden de fabricación OF-001
        (amz if (e["location"].startswith("FBA-")) else alm).append(e)
    alm.append({"schema_version": "1", "event_id": "E-CONS-1", "kind": "consumption", "item": "MP-LUTEOLINA", "lot": "M1", "location": "ALM-GU", "qty": 58, "ts": "2026-11-02", "account": cuenta, "origin_ref": "OF-001"})
    if variante == "insumo":
        alm.append({"schema_version": "1", "event_id": "E-ADJ-MP", "kind": "adjustment", "item": "MP-LUTEOLINA", "lot": "M1", "location": "ALM-GU", "qty": -330, "ts": "2026-12-27", "account": cuenta,
                    "authorized_by": "resp-almacen", "reason": "recuento fisico"})
    v1_amz = [r for r in ventas if r["channel"] == "amazon"]
    snaps = [{"item": "SKU-ACT", "location": "FBA-ES", "qty": 120 if variante == "base" else 20, "ts": CORTE}]
    return alm, amz, v1_amz, snaps


def registros_crm(cuenta=CUENTA, parcial=True):
    rs = K.crm_escenario(cuenta)
    if parcial:   # devolución PARCIAL de 5 uds de la factura W1 (web-propia): coincide con las 5 uds en cuarentena del almacén
        rs.append({"crm_schema_version": K.CRM_VERSION, "crm_system": K.SISTEMA, "legal_entity": "AHT-SL", "pedido_id": "W1-R1", "linea_id": "1", "version": 1, "tipo": "devolucion", "cadena_id": "W1", "cuenta": cuenta,
                   "origen_comercial": "web-propia", "division": "cosm", "marca": "ACTIVCORE", "sku": "SKU-ACT", "pais": "ES", "fecha": "2026-12-15", "moneda": "EUR", "unidades": 5, "importe_neto_cents": 14500,
                   "anula_a": "W1|1", "parcial": True})
    return rs


def cargar(ldb, ing, cuenta=CUENTA, variante="base", por="resp-sistemas"):
    """Registra y AUTORIZA las 3 fuentes mock para la cuenta e ingiere el escenario completo. Devuelve los resúmenes por fuente."""
    alm, amz, v1, snaps = eventos(cuenta, variante)
    for nombre, tipo, canales in (("almacen-mock", "almacen", CANALES_CRM + ["amazon"]), ("amazon-inv-mock", "amazon_inventario", ["amazon"]), ("crm-mock", "crm", CANALES_CRM)):
        ing.registrar_fuente(cuenta, nombre, tipo, canales, por); ing.autorizar(cuenta, nombre, por)
    out = {}
    for f in (G.FuenteMock("almacen-mock", "almacen", cuenta, [{"evento": e} for e in alm]), G.amazon_inv_fuente(cuenta, amz, snaps, v1), G.crm_fuente(cuenta, registros_crm(cuenta))):
        out[f.nombre] = ing.ingerir_todo(cuenta, f)
    return out
