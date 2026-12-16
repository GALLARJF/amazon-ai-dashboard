"""Mundo SINTÉTICO determinista: catálogo ficticio (SKU «SIM-…», ASIN «SIM…»), demanda, precios, stock, publicidad, devoluciones y costes por SKU×mercado×día.
INDEPENDIENTE de la base de datos real y de la demo del dashboard. Todo se deriva de (semilla, escenario, acciones aprobadas): reproducible bit a bit.
APROXIMACIONES declaradas (ASSUMPTIONS): elasticidad-precio constante, efecto competidor por ratio de precios, estacionalidad semanal fija, conversión publicitaria constante;
no pretenden reproducir el comportamiento real de Amazon."""
import hashlib, json, random

MARKETS = ("ES", "DE", "FR")
VAT = {"ES": 0.21, "DE": 0.19, "FR": 0.20}
WEEK = (1.00, 0.95, 0.95, 1.00, 1.10, 1.20, 1.05)
DAYS = 75
WARMUP = 28
ASSUMPTIONS = {
    "elasticidad_precio": 1.6, "efecto_competidor_gamma": 2.0, "estacionalidad_semanal": list(WEEK), "conversion_publicitaria_base": 0.12, "cpc_eur": 0.45,
    "comision_referral": 0.15, "tasa_devolucion_base": 0.03, "devolucion_sin_reventa": True, "iva_por_mercado": VAT,
    "fuente": "supuestos del laboratorio (SINTÉTICOS); no medidos en Amazon"}


def rnd(*key):
    """Generador independiente del orden de llamada: semilla = hash estable de la clave."""
    return random.Random("|".join(str(k) for k in key))


def catalog(seed):
    lines = ("PHV", "PHV", "COS", "COS", "HOM", "AGR")
    skus = []
    for i, ln in enumerate(lines):
        r = rnd(seed, "sku", i); price = round(r.uniform(14, 52), 2)
        skus.append({"sku": "SIM-%s-%03d" % (ln, i + 1), "asin": "SIM%07d" % (1000 + i), "line": ln, "title": "[SINTÉTICO] Producto simulado %d" % (i + 1), "price": price,
                     "cogs": round(price * r.uniform(0.26, 0.36), 2), "fee": round(2.4 + 0.07 * price, 2), "base_demand": {m: round(r.uniform(6, 28), 1) for m in MARKETS},
                     "comp_ratio": round(r.uniform(0.97, 1.05), 3), "ad_budget": round(r.uniform(6, 14), 2)})
    return skus


def default_events():
    return []


def build_world(seed, events=(), actions=(), days=DAYS):
    """events: [{type, sku, market, start, end, ...}]; actions: [{type, sku, market, day, ...}] (solo las APROBADAS y ejecutadas en el libro simulado).
    Devuelve {"catalog", "series": {(sku, mkt): [dia...]}, "truth": [...], "events": events, "dataset_id"}."""
    cat = catalog(seed); ev = [dict(e) for e in events]; act = [dict(a) for a in actions]
    series = {}; truth = []
    for s in cat:
        for m in MARKETS:
            base = s["base_demand"][m]; stock = int(base * 100); rows = []
            e_here = [e for e in ev if e["sku"] == s["sku"] and e.get("market") in (None, m)]
            a_here = [a for a in act if a["sku"] == s["sku"] and a["market"] == m]
            if any(e["type"] == "stockout" for e in e_here): stock = int(base * [e for e in e_here if e["type"] == "stockout"][0].get("cover_days", 44))
            inbound = {}
            for e in e_here:
                if e["type"] == "stockout": inbound[e["restock_day"]] = inbound.get(e["restock_day"], 0) + int(base * 60)
            for a in a_here:
                if a["type"] == "restock": inbound[a["arrive_day"]] = inbound.get(a["arrive_day"], 0) + int(a["qty"])
            first_sale = next((e["start"] for e in e_here if e["type"] == "launch"), 0)
            for d in range(days):
                r = rnd(seed, s["sku"], m, d, "w"); mult = {"demand": 1.0, "price": 1.0, "comp": 1.0, "cvr": 1.0, "ret": 1.0, "cogs": 1.0, "budget": 1.0}
                for e in e_here:
                    if e.get("start", 0) <= d <= e.get("end", days):
                        t = e["type"]
                        if t == "sales_drop": mult["demand"] *= e.get("factor", 0.5)
                        elif t == "demand_peak": mult["demand"] *= e.get("factor", 2.5)
                        elif t == "competitor_price": mult["comp"] *= e.get("factor", 0.8)
                        elif t == "high_acos": mult["cvr"] *= e.get("factor", 0.2)
                        elif t == "returns_spike": mult["ret"] = e.get("rate", 0.2) / ASSUMPTIONS["tasa_devolucion_base"]
                    if e["type"] == "negative_margin" and d >= e.get("start", 0): mult["cogs"] *= e.get("factor", 2.2)
                    if e["type"] == "cost_increase" and d >= e.get("start", 0): mult["cogs"] *= e.get("factor", 1.5)
                    if e["type"] == "competitor_price" and d > e.get("end", days) and e.get("persist"): mult["comp"] *= e.get("factor", 0.8)
                price_mult = 1.0
                for a in a_here:
                    if a["type"] == "price_change" and d >= a["day"]: price_mult = a["new_price"] / s["price"]
                    if a["type"] == "ads_budget" and d >= a["day"]: mult["budget"] *= a["mult"]
                price = round(s["price"] * price_mult, 2); comp = round(s["price"] * s["comp_ratio"] * mult["comp"], 2)
                ramp = 1.0
                if any(e["type"] == "launch" for e in e_here):
                    ramp = 0.0 if d < first_sale else min(1.0, 0.12 + (d - first_sale) / 21.0 * 0.88)
                comp_eff = (comp / price) ** ASSUMPTIONS["efecto_competidor_gamma"] if price > comp else 1.0
                exp = base * WEEK[d % 7] * (price / s["price"]) ** (-ASSUMPTIONS["elasticidad_precio"]) * comp_eff * mult["demand"] * ramp
                exp *= max(0.0, r.gauss(1.0, 0.08))
                units = max(0, int(round(exp))); inb = inbound.get(d, 0); stock += inb
                units = min(units, stock); stock -= units
                clicks = (s["ad_budget"] * mult["budget"] * (1 if (ramp > 0 and stock + units > 0) else 0)) / ASSUMPTIONS["cpc_eur"]   # sin stock Amazon deja de servir los anuncios
                spend = round(clicks * ASSUMPTIONS["cpc_eur"], 2)
                ad_orders = min(units, int(round(clicks * ASSUMPTIONS["conversion_publicitaria_base"] * mult["cvr"] * max(0.0, r.gauss(1.0, 0.1)))))
                rr = min(0.6, ASSUMPTIONS["tasa_devolucion_base"] * mult["ret"] * max(0.0, r.gauss(1.0, 0.1)))
                rets = int(round(units * rr)); cogs = round(s["cogs"] * mult["cogs"], 2)
                rows.append({"day": d, "units": units, "price": price, "comp_price": comp, "stock": stock, "ad_spend": spend, "ad_clicks": int(clicks), "ad_orders": ad_orders, "returns": rets,
                             "cogs": cogs, "fee": s["fee"], "launched": ramp > 0, "vat": VAT[m]})
            series[(s["sku"], m)] = rows
    # verdad de terreno derivada del mundo construido (no escrita a mano)
    for e in ev:
        t = e["type"]; k = (e["sku"], e.get("market") or MARKETS[0]); rows = series[k]
        if t == "stockout":
            z = [r["day"] for r in rows if r["stock"] == 0 and r["day"] < e["restock_day"]]
            if z: truth.append({"kind": "stockout", "sku": e["sku"], "market": k[1], "start": min(z) - 14, "end": max(z), "label": "rotura de stock (ventana de aviso de 14 días)"})
        elif t == "launch":
            fs = next((r["day"] for r in rows if r["units"] > 0), None)
            if fs is not None: truth.append({"kind": "launch", "sku": e["sku"], "market": k[1], "start": fs, "end": fs + 3, "label": "lanzamiento"})
        elif t == "api_failure": truth.append({"kind": "data_quality", "sku": None, "market": None, "start": e["start"], "end": e["end"], "label": "fallo de API"})
        elif t in ("sales_drop", "demand_peak", "competitor_price", "high_acos", "returns_spike", "negative_margin"):
            kind = {"sales_drop": "sales_drop", "demand_peak": "demand_peak", "competitor_price": "competitor_price", "high_acos": "high_acos", "returns_spike": "returns", "negative_margin": "negative_margin"}[t]
            truth.append({"kind": kind, "sku": e["sku"], "market": k[1], "start": e["start"], "end": e.get("end", days - 1), "label": t})
            if t == "competitor_price":   # efecto secundario esperable: si el competidor es mucho más barato, nuestras ventas caen (derivado del mismo modelo de demanda)
                cr = next(c["comp_ratio"] for c in cat if c["sku"] == e["sku"]) * e.get("factor", 0.8)
                if min(1.0, cr) ** ASSUMPTIONS["efecto_competidor_gamma"] < 0.65: truth.append({"kind": "sales_drop", "sku": e["sku"], "market": k[1], "start": e["start"] + 2, "end": e.get("end", days - 1), "label": "caída secundaria por precio del competidor"})
    wid = hashlib.sha256(json.dumps([seed, ev, act], sort_keys=True).encode()).hexdigest()[:16]
    return {"seed": seed, "catalog": cat, "series": series, "truth": truth, "events": ev, "actions": act, "dataset_id": wid, "synthetic": True, "days": days}


def margin_unit(row, vat_incl=True):
    """Margen unitario VERDADERO (con los costes reales del mundo): neto de IVA − coste − tarifa − referral − devolución sin reventa − publicidad por unidad."""
    if row["units"] <= 0: return None
    net = row["price"] / (1 + row["vat"]); ref = net * ASSUMPTIONS["comision_referral"]
    ret_cost = (row["returns"] / row["units"]) * (net + 0)
    ads = row["ad_spend"] / row["units"]
    return net - row["cogs"] - row["fee"] - ref - ret_cost - ads


def period_margin(world, sku, mkt, d0, d1):
    tot = 0.0; units = 0
    for r in world["series"][(sku, mkt)][d0:d1 + 1]:
        mu = margin_unit(r)
        if mu is not None: tot += mu * r["units"]; units += r["units"]
    return round(tot, 2), units
