"""AHT-PRO-021 · Validación INTEGRAL (sintética) de los siete coworkers + Director IA sobre el inventario PERSISTENTE (PRO-020). Sin red, sin IA, sin escrituras externas.
El expediente de los coworkers se DERIVA del ledger persistido (stock, previsión, plazo); lo que no existe queda como dato ausente (nunca 0 inventado).
Las recomendaciones que comprometen (pedido sugerido) pasan por la cola de operaciones y quedan en ESPERA_APROBACION hasta decisión humana."""
import copy, hashlib, json, re
from . import coworkers as C, fuentes017 as F, inventario019 as I, synthetic as SY

SKU = "SKU-ACT"
_PII = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b\d{8}[A-Za-z]\b|(?<![\d-])(?:\+?\d{2,3} )?\d{3} \d{2,3} \d{2,3}(?![\d-])|(?<![\d-])\+?\d{9,11}(?![\d-])")


def dossier_desde_ledger(ldb, ing, cuenta, corte, today, sku=SKU, base=None):
    """Expediente ACTIVCORE SINTÉTICO: parte del fixture común y SUSTITUYE logística por lo que dice el ledger persistido."""
    d = copy.deepcopy(base) if base is not None else SY.fixture(today)
    d["product"]["name"] = "ACTIVCORE (SINTÉTICO · lanzamiento)"
    ven = list(ing.libro_cuenta(cuenta).libro.reg.values())
    fila = next((x for x in I.planificar(ldb.ledger(cuenta), ven, ldb.catalogo_cfg(cuenta), corte, [cuenta]) if x["sku"] == sku), None)
    L = d["logistics"]
    if fila is None or fila.get("estado") != "ok":
        L["stockAvailable"] = None; L["forecastUnitsMonth"] = None; L["leadTimeDays"] = None            # ausente ≠ 0
    else:
        L["stockAvailable"] = fila["disponible"]; L["forecastUnitsMonth"] = round(fila["demanda_diaria"] * 30, 1); L["leadTimeDays"] = fila["plazos"]["total"]
    d["claims"] = [{"text": "mejora visible del cabello", "evidence": ""}]                          # claim SIN respaldo a propósito: debe quedar para revisión humana
    d["totalSalesMonth"] = 1500.0
    return d, fila


def sanitizar(txt, n=240):
    return _PII.sub("[PII]", str(txt))[:n]


def ejecutar(ldb, ing, cuenta, corte, today, dossier=None):
    """Ejecuta los 7 coworkers en orden + arbitraje del Director. Devuelve resultado y registro SANITIZADO (sin PII ni secretos)."""
    d, fila = (dossier, None) if dossier is not None else dossier_desde_ledger(ldb, ing, cuenta, corte, today)
    bb, log = {}, []
    for co in C.ORDER:
        r = C.run(co, d, today, bb); bb[co] = r
        log.append({"coworker": co, "estado": r["status"], "checks_ok": r["checks_ok"], "hallazgos": len(r["findings"]), "faltan": [sanitizar(x, 120) for x in r["needs"]]})
    arb = F.arbitrar(bb)
    plan = fila["recomendacion"] if fila and fila.get("recomendacion") else None
    pedido = ({"tipo": "pedido_sugerido", "sku": SKU, "unidades": plan["fabricar_uds"], "explicacion": fila["explicacion"], "aprobacion_humana_requerida": True, "accion_automatica": False} if plan else None)
    return {"cuenta": cuenta, "corte": corte, "dossier_sha256": hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest(), "bb": bb, "arbitraje": arb, "pedido_sugerido": pedido,
            "alertas": (fila or {}).get("alertas", []), "log": log, "simulacion": True, "externo": False}


def registrar_en_ops(ops, ldb, ing, cuenta, corte, today):
    """Cada coworker = tarea N1 «calcular»; el pedido sugerido = N3 «compromiso_comercial» ⇒ ESPERA_APROBACION (no se ejecuta sin persona)."""
    res = {}
    for co in C.ORDER:
        ops.register("cw:" + co, lambda t, co=co: {"co": co, "estado": res.setdefault("run", ejecutar(ldb, ing, cuenta, corte, today))["bb"][co]["status"]}, action="calcular")
    ops.register("pedido_sugerido", lambda t: {"registrado": True, "pedido_real": False}, action="compromiso_comercial")
    for co in C.ORDER: ops.add_task("cw:" + co, "ACTIVCORE", "lanzamiento ACTIVCORE: cobertura y plan")
    ops.add_task("pedido_sugerido", "ACTIVCORE", "decidir fabricación/compra de reposición", {"sku": SKU})
    return res
