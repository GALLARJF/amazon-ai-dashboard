"""Agentes del laboratorio = REGLAS DETERMINISTAS (engine «regla-determinista-v1»), no IA. Salida estructurada con evidencia verificada, supuestos y propuesta.
Los datos no verificados (ingesta incompleta/fallida) NO son hechos: las reglas los tratan como SIN_DATO (nunca 0). Existe además un BASELINE ingenuo para comparar."""
from .world import ASSUMPTIONS, MARKETS, VAT, WEEK

ENGINE = "regla-determinista-v1"
COOLDOWN = {"stockout": 14}
DEFAULT_COOLDOWN = 10
MARGIN_FLOOR = 0.05   # margen mínimo (sobre neto) que protege el agente de margen


class FactStore:
    """Hechos VERIFICADOS por SKU×mercado×día. Un día sin verificar no existe (None): no se rellena con ceros."""
    def __init__(self): self.f = {}; self.unverified = {}; self.cost = {}; self.sources = {}
    def put(self, sku, m, d, rec): self.f.setdefault((sku, m), {})[d] = rec; self.unverified.get((sku, m), set()).discard(d)
    def mark_unverified(self, d, why): self.unverified.setdefault("*", {})[d] = why
    def day(self, sku, m, d): return self.f.get((sku, m), {}).get(d)
    def vals(self, sku, m, key, d0, d1):
        out = []
        for d in range(d0, d1 + 1):
            r = self.day(sku, m, d)
            if r is not None and r.get(key) is not None: out.append((d, r[key]))
        return out
    def evidence(self, source, sku, m, d0, d1):
        """Id de evidencia SOLO si todos los días del tramo están verificados; si no, None."""
        if any(self.day(sku, m, d) is None for d in range(d0, d1 + 1)): return None
        return "ev:%s:%s:%s:%d-%d" % (source, sku, m, d0, d1)
    def resolves(self, ev):
        try: _, src, sku, m, rng = ev.split(":"); a, b = (int(x) for x in rng.split("-"))
        except Exception: return False
        return all(self.day(sku, m, d) is not None for d in range(a, b + 1))


def _finding(agent, kind, sku, m, d, severity, diag, evidence, numbers, assumptions=(), proposal=None, confidence="MEDIA"):
    return {"id": "%s:%s:%s:%s:d%03d" % (agent, kind, sku, m, d), "agent": agent, "engine": ENGINE, "kind": kind, "sku": sku, "market": m, "day": d, "severity": severity, "diagnosis": diag,
            "evidence": [e for e in evidence if e], "evidence_missing": sum(1 for e in evidence if not e), "numbers": numbers, "assumptions": list(assumptions), "proposal": proposal, "confidence": confidence, "synthetic": True}


def margin_estimate(fs, sku, m, d0, d1, cost, price_override=None):
    """Margen unitario ESTIMADO con los supuestos declarados (no es el margen real del mundo)."""
    u = fs.vals(sku, m, "units", d0, d1); rev = fs.vals(sku, m, "gross", d0, d1); ads = fs.vals(sku, m, "ad_spend", d0, d1); rets = fs.vals(sku, m, "returns", d0, d1)
    U = sum(v for _, v in u)
    if U <= 0 or len(u) < 2: return None
    price = price_override if price_override is not None else sum(v for _, v in rev) / U; net = price / (1 + VAT[m])
    ret_rate = min(0.6, sum(v for _, v in rets) / U); ads_u = sum(v for _, v in ads) / U
    mu = net - cost["cogs"] - cost["fee"] - net * ASSUMPTIONS["comision_referral"] - ret_rate * net - ads_u
    return {"unit_margin": round(mu, 2), "pct_net": round(mu / net, 4), "price": round(price, 2), "net": round(net, 2), "units": U,
            "assumptions": ["IVA por mercado %s" % VAT[m], "comisión referral 15 %", "devoluciones sin reventa", "publicidad repartida por unidad", "coste unitario de %s (conocido hasta el día %d)" % (cost["provenance"], cost["known_day"])]}


class Agents:
    def __init__(self, fs, costbook): self.fs = fs; self.cb = costbook; self.last = {}; self.launch = {}; self.drop_until = {}
    def _ok(self, kind, sku, m, d):
        k = (kind, sku, m); cd = COOLDOWN.get(kind, DEFAULT_COOLDOWN)
        if k in self.last and d - self.last[k] < cd: return False
        self.last[k] = d; return True

    def demand(self, sku, m, d):
        fs = self.fs; out = []
        hist = fs.vals(sku, m, "units", d - 24, d - 4); rec = fs.vals(sku, m, "units", d - 3, d - 1)
        allprev = fs.vals(sku, m, "units", 0, d - 1); first = next((dd for dd, v in allprev if v > 0), None)
        if first is not None and d - 1 >= first and first >= 10 and (d - first) <= 28:      # LANZAMIENTO: producto sin ventas antes y primera venta reciente
            if (sku, m) not in self.launch:
                self.launch[(sku, m)] = first
                ev = fs.evidence("orders", sku, m, first, min(d - 1, first + 2)) if first + 2 <= d - 1 else fs.evidence("orders", sku, m, first, d - 1)
                out.append(_finding("demanda", "launch", sku, m, d, "info", "Primera venta el día %d tras %d días sin ventas: producto en lanzamiento; se suspenden las alertas de caída/pico durante la rampa." % (first, first), [ev], {"first_sale_day": first},
                                    ["lanzamiento = primera venta tras ≥10 días de historial sin ventas"], None, "MEDIA"))
            return out
        if (sku, m) in self.launch and d - self.launch[(sku, m)] <= 28: return out
        if len(hist) < 12 or len(rec) < 2: return out
        vs = sorted(v for _, v in hist); base = vs[len(vs) // 2]; cur = sum(v for _, v in rec) / len(rec)   # mediana: robusta ante un pico o una rotura previos
        if min([v for _, v in fs.vals(sku, m, "stock", d - 24, d - 1)] or [1]) == 0: return out   # la ventana de referencia contiene una rotura de stock: no es comparable
        if base < 4: return out
        # No se declara caída si el stock acaba de llegar a 0: lo explica la rotura (agente de inventario)
        stk = fs.vals(sku, m, "stock", d - 3, d - 1)
        if stk and min(v for _, v in stk) == 0: return out
        r = cur / base; ev = [fs.evidence("orders", sku, m, d - 24, d - 1)]
        if r < 0.65 and self._ok("sales_drop", sku, m, d):
            self.drop_until[(sku, m)] = d + 25   # tras una caída, la recuperación no se confunde con un pico (la referencia sigue contaminada)
            out.append(_finding("demanda", "sales_drop", sku, m, d, "alta", "Ventas de los últimos días %.0f %% por debajo de su nivel previo." % ((1 - r) * 100), ev, {"ratio": round(r, 3), "base": round(base, 1), "actual": round(cur, 1)},
                                ["nivel previo = media de 21 días (d-24..d-4)", "sin estacionalidad semanal explícita (ruido ±10 %)"], {"type": "ads_budget", "params": {"mult": 1.2, "day": d + 1}, "expected_effect": "recuperar visibilidad"}, "MEDIA"))
        elif r > 1.8 and d >= self.drop_until.get((sku, m), 0) and self._ok("demand_peak", sku, m, d):
            out.append(_finding("demanda", "demand_peak", sku, m, d, "media", "Pico de demanda ×%.1f respecto a su nivel previo: revisar stock." % r, ev, {"ratio": round(r, 3), "base": round(base, 1), "actual": round(cur, 1)}, ["nivel previo = media de 21 días"], None, "MEDIA"))
        return out

    def pricing(self, sku, m, d):
        fs = self.fs; rows = [(fs.day(sku, m, x), x) for x in (d - 2, d - 1)]
        if any(r is None or r.get("comp") is None or r.get("avg_price") is None for r, _ in rows): return []
        if not all(r["comp"] < r["avg_price"] * 0.92 for r, _ in rows): return []
        if not self._ok("competitor_price", sku, m, d): return []
        r = rows[-1][0]; comp = r["comp"]; cost = self.cb.unit_cost(sku, m)
        ev = [fs.evidence("orders", sku, m, d - 2, d - 1), fs.evidence("competitor_feed", sku, m, d - 2, d - 1)]
        floor_cost = (cost["cogs"] + cost["fee"]) * (1 + VAT[m])   # suelo MÍNIMO de cobertura de costes directos (no la política de margen)
        new_price = round(max(comp, floor_cost), 2)
        return [_finding("precios", "competitor_price", sku, m, d, "alta", "El competidor está a %.2f € (%.0f %% por debajo de nuestro precio %.2f €)." % (comp, (1 - comp / r["avg_price"]) * 100, r["avg_price"]), ev,
                         {"competitor": comp, "our_price": r["avg_price"]}, ["precio del competidor: %s" % "SIM_COMPETITOR_FEED (sintético, no SP-API)", "suelo = coste + tarifa con IVA"],
                         {"type": "price_change", "params": {"new_price": new_price, "day": d + 1}, "expected_effect": "recuperar cuota igualando al competidor"}, "MEDIA")]

    def ads(self, sku, m, d):
        if (sku, m) in self.launch and d - self.launch[(sku, m)] <= 14: return []   # política de lanzamiento: se tolera ACOS alto las 2 primeras semanas
        fs = self.fs; sp = fs.vals(sku, m, "ad_spend", d - 3, d - 1); sa = fs.vals(sku, m, "ad_sales", d - 3, d - 1)
        if len(sp) < 3 or len(sa) < 3: return []
        S = sum(v for _, v in sp); A = sum(v for _, v in sa)
        if S < 15: return []
        acos = S / A if A > 0 else 9.99
        if acos > 0.45 and self._ok("high_acos", sku, m, d):
            return [_finding("publicidad", "high_acos", sku, m, d, "alta", "ACOS de los últimos 3 días = %.0f %% (límite 45 %%)." % (acos * 100), [fs.evidence("ads", sku, m, d - 3, d - 1)], {"acos": round(acos, 3), "spend": round(S, 2), "sales_net": round(A, 2)},
                             ["ACOS = coste / ventas atribuidas netas de IVA", "atribución del informe simulado (sin ventana de 14 días real)"], {"type": "ads_budget", "params": {"mult": 0.7, "day": d + 1}, "expected_effect": "reducir gasto ineficiente"}, "MEDIA")]
        return []

    def inventory(self, sku, m, d):
        fs = self.fs; st = fs.vals(sku, m, "stock", d - 1, d - 1)
        if not st: return []
        stock = st[0][1]; u = fs.vals(sku, m, "units", d - 7, d - 1)
        if len(u) < 4: return []
        avg = sum(v for _, v in u) / len(u)
        if stock == 0 and avg > 0 and self._ok("stockout", sku, m, d): kind, diag, sev = "stockout", "Stock FBA = 0: rotura de stock.", "critica"
        elif stock == 0: return []
        elif avg > 0 and stock / avg < 10 and self._ok("stockout", sku, m, d): kind, diag, sev = "stockout", "Riesgo de rotura: cobertura %.1f días (plazo de reposición supuesto: 14 días)." % (stock / avg), "alta"
        else: return []
        return [_finding("inventario", kind, sku, m, d, sev, diag, [fs.evidence("inventory", sku, m, d - 1, d - 1), fs.evidence("orders", sku, m, d - 7, d - 1)], {"stock": stock, "avg_units_7d": round(avg, 1)},
                         ["plazo de reposición supuesto 14 días"], {"type": "restock", "params": {"qty": int(max(1, avg) * 30), "arrive_day": d + 14}, "expected_effect": "cubrir 30 días de demanda"}, "ALTA")]

    def margin(self, sku, m, d):
        if (sku, m) in self.launch and d - self.launch[(sku, m)] <= 14: return []
        fs = self.fs; cost = self.cb.unit_cost(sku, m); est = margin_estimate(fs, sku, m, d - 3, d - 1, cost)
        if est is None or est["unit_margin"] >= 0 or not self._ok("negative_margin", sku, m, d): return []
        return [_finding("margen", "negative_margin", sku, m, d, "critica", "Margen unitario estimado %.2f € (%.1f %% del neto) en los últimos 3 días." % (est["unit_margin"], est["pct_net"] * 100), [fs.evidence("orders", sku, m, d - 3, d - 1), fs.evidence("ads", sku, m, d - 3, d - 1)],
                         {k: est[k] for k in ("unit_margin", "pct_net", "price", "net", "units")}, est["assumptions"],
                         {"type": "price_change", "params": {"new_price": round(est["price"] * 1.15, 2), "day": d + 1}, "expected_effect": "recuperar margen subiendo precio un 15 %"}, "MEDIA")]

    def margin_review(self, sku, m, d, proposal):
        """Veto del agente de margen sobre una propuesta de precio: ¿deja un margen < 5 % del neto con el precio propuesto?"""
        if proposal is None or proposal["type"] != "price_change": return None
        cost = self.cb.unit_cost(sku, m); est = margin_estimate(self.fs, sku, m, d - 7, d - 1, cost, price_override=proposal["params"]["new_price"])
        if est is None or est["pct_net"] >= MARGIN_FLOOR: return None
        return _finding("margen", "margin_veto", sku, m, d, "alta", "Con el precio propuesto %.2f € el margen estimado sería %.2f € (%.1f %% del neto), por debajo del %d %% mínimo." % (proposal["params"]["new_price"], est["unit_margin"], est["pct_net"] * 100, MARGIN_FLOOR * 100),
                        [self.fs.evidence("orders", sku, m, d - 7, d - 1)], {k: est[k] for k in ("unit_margin", "pct_net", "price")}, est["assumptions"], {"type": "hold", "params": {}, "expected_effect": "mantener precio y revisar costes"}, "MEDIA")

    def returns(self, sku, m, d):
        fs = self.fs; u = fs.vals(sku, m, "units", d - 7, d - 1); r = fs.vals(sku, m, "returns", d - 7, d - 1)
        if len(u) < 5 or len(r) < 5: return []
        U = sum(v for _, v in u); R = sum(v for _, v in r)
        bu = fs.vals(sku, m, "units", d - 35, d - 8); br = fs.vals(sku, m, "returns", d - 35, d - 8)
        base = (sum(v for _, v in br) / max(1, sum(v for _, v in bu))) if bu else 0.03
        rate = R / U if U else 0
        if R >= 5 and rate > max(0.10, 2.5 * base) and self._ok("returns", sku, m, d):
            return [_finding("devoluciones", "returns", sku, m, d, "alta", "Tasa de devoluciones de 7 días %.1f %% (referencia %.1f %%)." % (rate * 100, base * 100), [fs.evidence("orders", sku, m, d - 7, d - 1), fs.evidence("returns", sku, m, d - 7, d - 1)],
                             {"rate": round(rate, 4), "baseline": round(base, 4), "returned": R}, ["referencia = tasa de los 28 días previos"], None, "MEDIA")]
        return []

    def data_quality(self, d, fs):
        out = []
        bad = fs.unverified.get("*", {})
        if (d - 1) in bad and self._ok("data_quality", "*", "*", d):
            out.append(_finding("calidad_datos", "data_quality", None, None, d, "alta", "Ingesta de pedidos del día %d NO verificada (%s): se excluye de los cálculos y se bloquean propuestas comerciales." % (d - 1, bad[d - 1]), [], {"day": d - 1, "motivo": bad[d - 1]}, ["día no verificado = SIN_DATO (no 0)"], None, "ALTA"))
        return out


PRIORITY = ("calidad_datos", "margen", "inventario", "precios", "publicidad", "demanda", "devoluciones")


def arbitrate(findings, agents, d, blocked):
    """Reúne propuestas por SKU×mercado, aplica el veto de margen y el bloqueo por calidad de datos. Devuelve (propuestas_resueltas, conflictos)."""
    conflicts = []; resolved = []
    for f in findings:
        p = f.get("proposal")
        if not p: continue
        if blocked and f["agent"] != "calidad_datos": conflicts.append({"day": d, "sku": f["sku"], "market": f["market"], "type": "bloqueo_calidad_datos", "blocked": f["agent"], "winner": "calidad_datos", "loser": f["agent"]}); continue
        if f["agent"] == "precios":
            v = agents.margin_review(f["sku"], f["market"], d, p)
            if v is not None:
                conflicts.append({"day": d, "sku": f["sku"], "market": f["market"], "type": "precio_vs_margen", "winner": "margen", "loser": "precios", "veto": v, "vetoed_proposal": p}); continue
        resolved.append(f)
    # margen vs precios en el mismo SKU/mercado/día con acciones de precio opuestas: prevalece margen (prioridad)
    byk = {}
    for f in resolved:
        if f["proposal"]["type"] == "price_change": byk.setdefault((f["sku"], f["market"]), []).append(f)
    drop = set()
    for k, fl in byk.items():
        if len(fl) > 1:
            fl.sort(key=lambda x: PRIORITY.index(x["agent"])); drop.update(x["id"] for x in fl[1:])
            conflicts.append({"day": d, "sku": k[0], "market": k[1], "type": "precio_vs_precio", "winner": fl[0]["agent"], "loser": fl[1]["agent"]})
    return [f for f in resolved if f["id"] not in drop], conflicts


class Baseline:
    """Baseline INGENUO: sin verificación (un día sin datos cuenta como 0), sin lanzamiento, sin stock, sin conciliación, umbrales de un solo día."""
    ENGINE = "baseline-ingenuo-v1"
    def __init__(self, raw, costbook): self.raw = raw; self.cb = costbook; self.last = {}
    def run(self, sku, m, d):
        out = []; r = self.raw.get((sku, m), {}); g = lambda x, k, dv=0: dv if (r.get(x) or {}).get(k) is None else (r.get(x) or {}).get(k)
        def emit(kind, diag):
            k = (kind, sku, m)
            if k in self.last and d - self.last[k] < DEFAULT_COOLDOWN: return
            self.last[k] = d
            out.append({"id": "baseline:%s:%s:%s:d%03d" % (kind, sku, m, d), "agent": "baseline", "engine": self.ENGINE, "kind": kind, "sku": sku, "market": m, "day": d, "severity": "media", "diagnosis": diag, "evidence": [], "evidence_missing": 0,
                        "numbers": {}, "assumptions": [], "proposal": None, "confidence": "BAJA", "synthetic": True})
        prev = [g(x, "units") for x in range(max(0, d - 28), d - 1)]
        if len(prev) >= 14:
            mu = sum(prev) / len(prev)
            if mu >= 4 and g(d - 1, "units") < 0.5 * mu: emit("sales_drop", "ventas de ayer < 50 % de la media")
            if mu >= 4 and g(d - 1, "units") > 2.0 * mu: emit("demand_peak", "ventas de ayer > 2× la media")
        if g(d - 1, "comp", None) is not None and g(d - 1, "avg_price", None) and g(d - 1, "comp") < 0.92 * g(d - 1, "avg_price"): emit("competitor_price", "competidor >8 % por debajo de nuestro precio (un solo día)")
        if g(d - 1, "ad_sales") > 0 and g(d - 1, "ad_spend") / g(d - 1, "ad_sales") > 0.45: emit("high_acos", "ACOS de ayer > 45 % (un solo día)")
        if g(d - 1, "stock", 1) == 0 and mu_ok(prev): emit("stockout", "stock 0")
        c = self.cb.unit_cost(sku, m)
        if g(d - 1, "avg_price", 0) / (1 + VAT[m]) - c["cogs"] - c["fee"] < 0: emit("negative_margin", "precio neto menor que coste+tarifa")
        if g(d - 1, "units") > 0 and g(d - 1, "returns") / g(d - 1, "units") > 0.08: emit("returns", "devoluciones > 8 % ayer")
        return out


def mu_ok(prev): return bool(prev) and sum(prev) / len(prev) > 0
