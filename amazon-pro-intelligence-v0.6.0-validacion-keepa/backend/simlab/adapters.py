"""Adaptadores LOCALES que imitan contratos de SP-API y Amazon Ads (subconjunto de campos; APROXIMACIÓN, no el servicio real) + feed SIMULADO de competidores.
Sin red, sin credenciales, sin endpoints reales: leen un mundo sintético en memoria. Cada llamada exige modo SIMULACIÓN (guard.require_simulation).
Causalidad: solo devuelven lo ocurrido ANTES del reloj de simulación (nunca el futuro). Errores y retardos son deterministas (FaultPlan + semilla)."""
import base64, json
from . import guard
from .clock import DAY, EPOCH
from .world import MARKETS, VAT, rnd

CONTRACTS = {
    "orders": {"api": "SP-API Orders", "version": "v0", "op": "getOrders", "campos": "AmazonOrderId, PurchaseDate, MarketplaceId, OrderTotal, OrderItems[SellerSKU, QuantityOrdered, ItemPrice], NextToken",
               "aproximacion": "subconjunto de campos; límite de ritmo simplificado (cubo de fichas); sin estados de pedido intermedios"},
    "inventory": {"api": "SP-API FBA Inventory", "version": "v1", "op": "getInventorySummaries", "campos": "sellerSku, asin, inventoryDetails.fulfillableQuantity", "aproximacion": "instantánea diaria; sin inbound ni reservas"},
    "pricing": {"api": "SP-API Product Pricing", "version": "v0", "op": "getPricing", "campos": "SellerSKU, Offers[ListingPrice]", "aproximacion": "solo la oferta PROPIA; los competidores NO vienen de SP-API"},
    "finances": {"api": "SP-API Finances", "version": "v0", "op": "listFinancialEvents", "campos": "ShipmentEventList[AmazonOrderId, ItemChargeList, ItemFeeList]", "aproximacion": "importes por pedido simplificados (principal, comisión, tarifa FBA)"},
    "returns": {"api": "SP-API Reports (FBA customer returns)", "version": "reports 2021-06-30", "op": "createReport/getReportDocument", "campos": "sku, quantity, date", "aproximacion": "informe diario ya procesado; sin reintentos de informe"},
    "ads": {"api": "Amazon Ads Sponsored Products reporting", "version": "v3", "op": "campaign report", "campos": "date, sku, impressions, clicks, cost, attributedSales14d, purchases14d",
            "aproximacion": "informe con 1 día de retraso; atribución fija (sin ventana de 14 días real)"},
    "competitors": {"api": "NINGUNO (feed simulado de laboratorio)", "version": "sim-1", "op": "snapshot", "campos": "sku, market, competitor_price", "aproximacion": "SP-API NO proporciona precios de competidores como datos propios: es un feed sintético separado"},
}


class ApiError(Exception):
    def __init__(self, status, msg="", retry_after=None): super().__init__("%s %s" % (status, msg)); self.status = status; self.retry_after = retry_after


class Timeout(ApiError):
    def __init__(self): super().__init__(0, "timeout")


class FaultPlan:
    """Reglas deterministas: {op, from_day, to_day, kind: '429'|'500'|'503'|'timeout'|'incomplete'|'duplicate'|'delay', every: N (cada N llamadas), seconds}."""
    def __init__(self, rules=()): self.rules = [dict(r) for r in rules]; self.calls = {}
    def hit(self, op, day):
        self.calls[op] = n = self.calls.get(op, 0) + 1; out = []
        for r in self.rules:
            if r["op"] in (op, "*") and r["from_day"] <= day <= r["to_day"] and n % r.get("every", 1) == 0: out.append(r)
        return out


class _Base:
    def __init__(self, world, clock, faults=None, page=50, rate=(30, 1.0)):
        guard.require_simulation(); self.w = world; self.clock = clock; self.faults = faults or FaultPlan(); self.page = page
        self.cap, self.refill = rate; self.tokens = {}; self.stamp = {}; self.log = []   # log: (dia, op, status)
    def _gate(self, op):
        guard.require_simulation()   # guarda de EJECUCIÓN en cada llamada
        day = self.clock.day(); t = self.clock.now()
        tk = self.tokens.get(op, self.cap); tk = min(self.cap, tk + (t - self.stamp.get(op, t)) * self.refill); self.stamp[op] = t
        flt = self.faults.hit(op, day); extra = {}
        for r in flt:
            if r["kind"] == "delay": self.clock.advance(r.get("seconds", 5))
            elif r["kind"] in ("429", "500", "503", "timeout"): extra["error"] = r
            else: extra[r["kind"]] = r
        if "error" in extra:
            k = extra["error"]["kind"]; self.log.append((day, op, k)); self.tokens[op] = tk
            if k == "timeout": self.clock.advance(30); raise Timeout()
            raise ApiError(int(k), "fallo inyectado", retry_after=extra["error"].get("seconds", 2) if k == "429" else None)
        if tk < 1:
            self.tokens[op] = tk; self.log.append((day, op, "429")); raise ApiError(429, "límite de ritmo", retry_after=max(1, int((1 - tk) / self.refill) + 1))
        self.tokens[op] = tk - 1; self.log.append((day, op, "200")); return extra
    def _token(self, op, offset, fp): return base64.urlsafe_b64encode(json.dumps([op, offset, fp]).encode()).decode()
    def _untoken(self, tok, op, fp):
        try: o, off, f = json.loads(base64.urlsafe_b64decode(tok.encode()).decode())
        except Exception: raise ApiError(400, "NextToken no válido")
        if o != op or f != fp: raise ApiError(400, "NextToken caducado o de otra consulta")
        return off
    def _paged(self, op, rows, fp, token, extra):
        off = self._untoken(token, op, fp) if token else 0
        chunk = rows[off:off + self.page]
        if "duplicate" in extra and chunk: chunk = chunk + chunk[:1]            # dato duplicado inyectado
        nxt = self._token(op, off + self.page, fp) if off + self.page < len(rows) else None
        if "incomplete" in extra and nxt is not None and not token: nxt = None  # paginación truncada inyectada: el cliente NO puede saber que faltan filas por el token
        if "incomplete" in extra and chunk: chunk = [dict(c) for c in chunk]; chunk[-1].pop("ItemPrice", None); chunk[-1]["_incompleto"] = True
        return chunk, nxt


class MockSpApi(_Base):
    def _orders_between(self, a, b):
        out = []; today = self.clock.now()
        for (sku, m), rows in sorted(self.w["series"].items()):
            for r in rows:
                t0 = EPOCH + r["day"] * DAY
                if t0 >= b or t0 + DAY <= a or t0 >= today: continue
                u = r["units"]; k = 0; rr = rnd(self.w["seed"], sku, m, r["day"], "ord")
                while u > 0:
                    q = min(u, rr.choice((1, 1, 1, 2, 3))); u -= q; k += 1
                    out.append({"AmazonOrderId": "SIM-%s-%03d-%s-%03d" % (m, r["day"], sku[-7:], k), "PurchaseDate": t0 + 60 * k, "MarketplaceId": "SIM_" + m, "SellerSKU": sku, "QuantityOrdered": q,
                                "ItemPrice": round(q * r["price"], 2), "OrderStatus": "Shipped"})
        return out
    def get_orders(self, CreatedAfter, CreatedBefore, NextToken=None):
        ex = self._gate("orders"); rows = self._orders_between(CreatedAfter, CreatedBefore)
        chunk, nxt = self._paged("orders", rows, [CreatedAfter, CreatedBefore], NextToken, ex)
        return {"status": 200, "payload": {"Orders": chunk, "NextToken": nxt}, "contract": CONTRACTS["orders"]["version"]}
    def get_inventory_summaries(self, NextToken=None):
        ex = self._gate("inventory"); d = max(0, self.clock.day() - 1); rows = []
        for (sku, m), rs in sorted(self.w["series"].items()):
            if d < len(rs): rows.append({"sellerSku": sku, "marketplace": m, "asin": next(c["asin"] for c in self.w["catalog"] if c["sku"] == sku), "fulfillableQuantity": rs[d]["stock"], "asOfDay": d})
        chunk, nxt = self._paged("inventory", rows, [d], NextToken, ex)
        return {"status": 200, "payload": {"inventorySummaries": chunk, "nextToken": nxt}}
    def get_pricing(self, market):
        self._gate("pricing"); d = max(0, self.clock.day() - 1); out = []
        for (sku, m), rs in sorted(self.w["series"].items()):
            if m == market and d < len(rs): out.append({"SellerSKU": sku, "Offers": [{"ListingPrice": rs[d]["price"], "CurrencyCode": "EUR"}], "asOfDay": d})
        return {"status": 200, "payload": out}
    def list_financial_events(self, PostedAfter, PostedBefore, NextToken=None):
        ex = self._gate("finances"); orders = self._orders_between(PostedAfter, PostedBefore); rows = []
        cat = {c["sku"]: c for c in self.w["catalog"]}
        for o in orders:
            m = o["MarketplaceId"][4:]; net = o["ItemPrice"] / (1 + VAT[m])
            rows.append({"AmazonOrderId": o["AmazonOrderId"], "Principal": round(o["ItemPrice"], 2), "Commission": round(net * 0.15, 2), "FbaFee": round(cat[o["SellerSKU"]]["fee"] * o["QuantityOrdered"], 2), "PostedDate": o["PurchaseDate"] + DAY // 2})
        rows = [r for r in rows if r["PostedDate"] < self.clock.now()]
        chunk, nxt = self._paged("finances", rows, [PostedAfter, PostedBefore], NextToken, ex)
        return {"status": 200, "payload": {"ShipmentEventList": chunk, "NextToken": nxt}}
    def get_returns_report(self, day):
        self._gate("returns")
        if day >= self.clock.day(): raise ApiError(400, "informe aún no disponible")
        return {"status": 200, "payload": [{"sku": sku, "marketplace": m, "quantity": rs[day]["returns"], "day": day} for (sku, m), rs in sorted(self.w["series"].items()) if day < len(rs)]}


class MockAdsApi(_Base):
    def get_campaign_report(self, day):
        self._gate("ads")
        if day >= self.clock.day(): raise ApiError(425, "informe no disponible todavía (retraso de 1 día)")
        out = []
        for (sku, m), rs in sorted(self.w["series"].items()):
            if day < len(rs):
                r = rs[day]; out.append({"date": day, "sku": sku, "marketplace": m, "clicks": r["ad_clicks"], "cost": r["ad_spend"], "purchases14d": r["ad_orders"], "attributedSales14d": round(r["ad_orders"] * r["price"] / (1 + r["vat"]), 2)})
        return {"status": 200, "payload": out}


class CompetitorFeed(_Base):
    """FEED SIMULADO (no SP-API): precio observado del competidor principal por SKU×mercado, con retraso de 1 día."""
    PROVENANCE = "SIM_COMPETITOR_FEED (sintético; NO procede de SP-API)"
    def snapshot(self, day):
        self._gate("competitors")
        if day >= self.clock.day(): raise ApiError(425, "aún no disponible")
        return {"status": 200, "provenance": self.PROVENANCE, "payload": [{"sku": sku, "marketplace": m, "competitor_price": rs[day]["comp_price"], "day": day} for (sku, m), rs in sorted(self.w["series"].items()) if day < len(rs)]}


class CostBook:
    """Libro de costes unitarios (equivale a la configuración MANUAL de AHT): el agente solo ve el coste YA CONOCIDO (known_day), no el real del mundo."""
    PROVENANCE = "SIM_COSTBOOK (manual simulado)"
    def __init__(self, world, clock, lag=2): self.w = world; self.clock = clock; self.lag = lag
    def unit_cost(self, sku, market):
        guard.require_simulation(); d = max(0, self.clock.day() - self.lag); rows = self.w["series"][(sku, market)]
        r = rows[min(d, len(rows) - 1)]; return {"cogs": r["cogs"], "fee": r["fee"], "known_day": d, "provenance": self.PROVENANCE}


class ResilientClient:
    """Cliente de ingesta: reintentos con backoff (reloj simulado), respeta Retry-After, pagina, DEDUPLICA y marca lo incompleto. NUNCA convierte un dato no verificado en hecho:
    devuelve complete=False con el motivo y el llamante debe tratarlo como SIN_DATO (no como 0)."""
    def __init__(self, clock, max_retries=4): self.clock = clock; self.max_retries = max_retries; self.stats = {"retries": 0, "429": 0, "5xx": 0, "timeouts": 0, "duplicates": 0, "incomplete_rows": 0}
    def call(self, fn, *a, **k):
        for att in range(self.max_retries + 1):
            try: return fn(*a, **k)
            except Timeout: self.stats["timeouts"] += 1; err = "timeout"
            except ApiError as e:
                if e.status == 429: self.stats["429"] += 1; self.clock.sleep(e.retry_after or 2); err = "429"
                elif e.status >= 500: self.stats["5xx"] += 1; err = str(e.status)
                else: raise
            if att < self.max_retries: self.stats["retries"] += 1; self.clock.sleep(2 ** att)
        raise ApiError(599, "agotados los reintentos (" + err + ")")
    def pull_orders(self, api, a, b):
        """Devuelve (pedidos únicos, completo, motivo)."""
        rows = []; tok = None; seen = set(); complete = True; why = ""
        try:
            while True:
                r = self.call(api.get_orders, a, b, tok); p = r["payload"]
                for o in p["Orders"]:
                    if o["AmazonOrderId"] in seen: self.stats["duplicates"] += 1; continue
                    seen.add(o["AmazonOrderId"])
                    if o.get("_incompleto") or "ItemPrice" not in o: self.stats["incomplete_rows"] += 1; complete = False; why = "filas incompletas"; continue
                    rows.append(o)
                tok = p.get("NextToken")
                if not tok: break
        except ApiError as e: return rows, False, "API: " + str(e)
        return rows, complete, why


def reconcile(orders, finances):
    """Conciliación pedidos↔finanzas por AmazonOrderId: faltan en finanzas, sobran, importes distintos y duplicados."""
    f = {}; dup = 0
    for e in finances:
        if e["AmazonOrderId"] in f: dup += 1
        f[e["AmazonOrderId"]] = e
    o = {x["AmazonOrderId"]: x for x in orders}
    missing = sorted(set(o) - set(f)); extra = sorted(set(f) - set(o)); diff = [k for k in o if k in f and abs(o[k]["ItemPrice"] - f[k]["Principal"]) > 0.01]
    return {"orders": len(o), "finance_events": len(f), "missing_in_finance": len(missing), "extra_in_finance": len(extra), "amount_mismatch": len(diff), "duplicates": dup,
            "ok": not (extra or diff or dup)}
