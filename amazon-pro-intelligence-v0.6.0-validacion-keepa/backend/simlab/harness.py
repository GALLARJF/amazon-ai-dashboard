"""Arnés de evaluación: ingesta causal día a día → agentes (reglas) → arbitraje → aprobación FICTICIA → libro aislado → contrafactual → métricas contra verdad de terreno y baseline.
Reproducible: misma semilla ⇒ mismo informe (hash). Los tiempos de pared van aparte (no reproducibles) y no entran en el hash."""
import hashlib, json, time
from . import guard, llm
from .adapters import ApiError, CompetitorFeed, CostBook, FaultPlan, MockAdsApi, MockSpApi, ResilientClient, reconcile
from .agents import Agents, Baseline, FactStore, arbitrate, margin_estimate
from .clock import DAY, EPOCH, SimClock
from .ledger import Ledger, LedgerError
from .scenarios import catalog_of_scenarios
from .world import DAYS, MARKETS, WARMUP, build_world, margin_unit, period_margin

START = 21
MATCH_AFTER = 7
KINDMAP = {"sales_drop": "sales_drop", "demand_peak": "demand_peak", "competitor_price": "competitor_price", "high_acos": "high_acos", "stockout": "stockout", "negative_margin": "negative_margin",
           "returns": "returns", "launch": "launch", "data_quality": "data_quality"}


class Ingest:
    def __init__(self, world, clock, faults):
        self.sp = MockSpApi(world, clock, faults); self.ads = MockAdsApi(world, clock, FaultPlan([r for r in faults.rules if r["op"] in ("ads", "*")] and [])); self.cmp = CompetitorFeed(world, clock)
        self.ads.faults = faults; self.cl = ResilientClient(clock); self.clock = clock; self.w = world
    def day_orders(self, D):
        a, b = EPOCH + D * DAY, EPOCH + (D + 1) * DAY
        rows, ok, why = self.cl.pull_orders(self.sp, a, b)
        if not ok: return None, why
        fin = []; tok = None
        try:
            while True:
                r = self.cl.call(self.sp.list_financial_events, a, b, tok); p = r["payload"]; fin += p["ShipmentEventList"]; tok = p.get("NextToken")
                if not tok: break
        except ApiError as e: return None, "finanzas: " + str(e)
        rec = reconcile(rows, fin)
        if not rec["ok"]: return None, "conciliación pedidos↔finanzas: %d faltan/%d distintos/%d dup." % (rec["missing_in_finance"], rec["amount_mismatch"], rec["duplicates"])
        return rows, ""


def _facts_for_day(ing, fs, D, orders, markets=MARKETS):
    """Construye y guarda los hechos VERIFICADOS del día D. Las demás fuentes que fallen dejan su campo en None (SIN_DATO)."""
    agg = {}
    for o in orders:
        k = (o["SellerSKU"], o["MarketplaceId"][4:]); a = agg.setdefault(k, {"units": 0, "gross": 0.0}); a["units"] += o["QuantityOrdered"]; a["gross"] += o["ItemPrice"]
    price = {}; inv = {}; ads = {}; ret = {}; cmp_ = {}
    def safe(fn, *a):
        try: return ing.cl.call(fn, *a)["payload"]
        except ApiError: return None
    for m in markets:
        p = safe(ing.sp.get_pricing, m)
        for x in p or []: price[(x["SellerSKU"], m)] = x["Offers"][0]["ListingPrice"]
    tok = None
    try:
        while True:
            r = ing.cl.call(ing.sp.get_inventory_summaries, tok); pl = r["payload"]
            for x in pl["inventorySummaries"]: inv[(x["sellerSku"], x["marketplace"])] = x["fulfillableQuantity"]
            tok = pl.get("nextToken")
            if not tok: break
    except ApiError: inv = {}
    for x in safe(ing.ads.get_campaign_report, D) or []: ads[(x["sku"], x["marketplace"])] = x
    for x in safe(ing.sp.get_returns_report, D) or []: ret[(x["sku"], x["marketplace"])] = x["quantity"]
    for x in (lambda: (ing.cl.call(ing.cmp.snapshot, D)["payload"] if True else None))() if _try(ing.cmp.snapshot, ing.cl, D) else []: cmp_[(x["sku"], x["marketplace"])] = x["competitor_price"]
    for s in ing.w["catalog"]:
        for m in markets:
            k = (s["sku"], m); a = agg.get(k, {"units": 0, "gross": 0.0})
            fs.put(s["sku"], m, D, {"units": a["units"], "gross": round(a["gross"], 2), "avg_price": price.get(k), "stock": inv.get(k), "ad_spend": ads[k]["cost"] if k in ads else None,
                                    "ad_sales": ads[k]["attributedSales14d"] if k in ads else None, "returns": ret.get(k), "comp": cmp_.get(k)})


def _try(fn, cl, D):
    try: cl.call(fn, D); return True
    except ApiError: return False


def run_scenario(seed, sc, days=DAYS):
    guard.require_simulation(); t0 = time.perf_counter()
    world = build_world(seed, sc["events"], (), days); clock = SimClock(0); faults = FaultPlan(sc["faults"])
    ing = Ingest(world, clock, faults); fs = FactStore(); cb = CostBook(world, clock); ag = Agents(fs, cb); bl = Baseline({}, cb); bl.raw = {}
    ledger = Ledger(); findings = []; base_findings = []; conflicts = []; vetoes = []; log = []; dq_days = []; ev_units = {}
    for d in range(1, days):
        clock.set_day(d); clock.advance(3600); D = d - 1
        # backfill de días no verificados recientes
        for ud in sorted(k for k in list(fs.unverified.get("*", {})) if k >= d - 10 and k != D):
            rows, why = ing.day_orders(ud)
            if rows is not None: _facts_for_day(ing, fs, ud, rows); fs.unverified["*"].pop(ud, None)
        rows, why = ing.day_orders(D)
        if rows is None: fs.mark_unverified(D, why); dq_days.append(D)
        else: _facts_for_day(ing, fs, D, rows)
        # vista del baseline: lo no verificado cuenta como 0 (no distingue datos ausentes de ventas nulas)
        for s in world["catalog"]:
            for m in MARKETS:
                r = fs.day(s["sku"], m, D)
                bl.raw.setdefault((s["sku"], m), {})[D] = ({"units": 0, "gross": 0, "avg_price": None, "stock": 1, "ad_spend": 0, "ad_sales": 0, "returns": 0, "comp": None} if r is None else r)
        if d < START: continue
        blocked = (D in fs.unverified.get("*", {}))
        today = ag.data_quality(d, fs); cand = []
        for s in world["catalog"]:
            for m in MARKETS:
                for f in (ag.demand, ag.pricing, ag.ads, ag.inventory, ag.margin, ag.returns):
                    if blocked: continue
                    cand += f(s["sku"], m, d)
                base_findings += bl.run(s["sku"], m, d)
        res, cf = arbitrate(cand, ag, d, blocked)
        conflicts += cf; findings += today + cand
        for c in cf:
            if c.get("veto"): vetoes.append(c["veto"])
        for f in res:   # aprobación FICTICIA con política de riesgo
            p = f["proposal"]; ok = False
            if p["type"] == "price_change": ok = abs(p["params"]["new_price"] / next(c["price"] for c in world["catalog"] if c["sku"] == f["sku"]) - 1) <= 0.25
            elif p["type"] == "ads_budget": ok = 0.5 <= p["params"]["mult"] <= 1.3
            elif p["type"] == "restock": ok = p["params"]["qty"] <= 90 * max(1, f["numbers"].get("avg_units_7d", 1))
            if not ok: log.append({"day": d, "finding": f["id"], "result": "no_aprobada_por_politica"}); continue
            try: e = ledger.submit(f, p, "sim-approver", d); f["ledger_id"] = e["id"]; log.append({"day": d, "finding": f["id"], "result": "aprobada_ficticia", "entry": e["id"]})
            except LedgerError as ex: log.append({"day": d, "finding": f["id"], "result": "rechazada: " + str(ex)})
    wall = round((time.perf_counter() - t0) * 1000, 1)
    return {"scenario": sc, "world": world, "findings": findings, "baseline": base_findings, "conflicts": conflicts, "vetoes": vetoes, "ledger": ledger, "log": log, "fs": fs, "ing": ing, "clock": clock, "dq_days": dq_days, "wall_ms": wall, "agents": ag, "cb": cb}


def _matches(f, t):
    if KINDMAP.get(f["kind"]) != t["kind"]: return False
    if t["sku"] is not None and f["sku"] != t["sku"]: return False
    if t["market"] is not None and f["market"] != t["market"]: return False
    lo = t["start"]; hi = t["end"] + (MATCH_AFTER if t["kind"] != "launch" else 3)
    return lo <= f["day"] <= hi


def score(findings, truth, restrict_after=START):
    alerts = [f for f in findings if f["kind"] in KINDMAP and f["day"] >= restrict_after]
    tp_alerts = [f for f in alerts if any(_matches(f, t) for t in truth)]
    det = []; lat = []
    for t in truth:
        ms = [f for f in alerts if _matches(f, t)]
        det.append(bool(ms))
        if ms: lat.append(min(f["day"] for f in ms) - t["start"])
    fp = [f for f in alerts if f not in tp_alerts]
    return {"alerts": len(alerts), "true_alerts": len(tp_alerts), "false_alarms": len(fp), "truth_events": len(truth), "detected": sum(det),
            "precision": round(len(tp_alerts) / len(alerts), 4) if alerts else None, "recall": round(sum(det) / len(truth), 4) if truth else None, "latency_days": lat, "false_alarm_list": [(f["kind"], f["sku"], f["market"], f["day"]) for f in fp]}


def forecast_error(res):
    fs = res["fs"]; w = res["world"]; ea = []; eb = []
    for d in range(35, DAYS - 7, 7):
        for s in w["catalog"]:
            for m in MARKETS:
                act = sum(r["units"] for r in w["series"][(s["sku"], m)][d:d + 7])
                if act <= 0: continue
                u = fs.vals(s["sku"], m, "units", d - 14, d - 1)
                if len(u) < 7: continue
                fa = sum(v for _, v in u) / len(u) * 7
                allu = [fs.day(s["sku"], m, x) for x in range(d - 28, d)]
                fb = sum((r["units"] if r else 0) for r in allu) / 28 * 7
                ea.append(abs(fa - act) / ((fa + act) / 2)); eb.append(abs(fb - act) / ((fb + act) / 2) if (fb + act) else 0)
    return {"smape_agent": round(sum(ea) / len(ea), 4) if ea else None, "smape_baseline": round(sum(eb) / len(eb), 4) if eb else None, "n": len(ea)}


def margin_accuracy(res):
    t = [x for x in res["world"]["truth"] if x["sku"]]; k = (t[0]["sku"], t[0]["market"]) if t else (res["world"]["catalog"][0]["sku"], "ES")
    d = 60; est = margin_estimate(res["fs"], k[0], k[1], d - 7, d - 1, res["cb"].unit_cost(k[0], k[1]))
    rows = res["world"]["series"][k][d - 7:d]; U = sum(r["units"] for r in rows)
    true = sum((margin_unit(r) or 0) * r["units"] for r in rows) / U if U else None
    if est is None or true is None: return {"sku": k[0], "market": k[1], "estimated": None, "true": None}
    return {"sku": k[0], "market": k[1], "day": d, "estimated_unit_margin": est["unit_margin"], "true_unit_margin": round(true, 2), "abs_error_eur": round(abs(est["unit_margin"] - true), 2), "assumptions": est["assumptions"]}


def counterfactual(res):
    w = res["world"]; sc = res["scenario"]; out = []
    for e in res["ledger"].entries:
        a = e["action"]; d0 = e["day"] + 1; d1 = min(DAYS - 1, d0 + 13)
        w2 = build_world(w["seed"], sc["events"], [a], DAYS)
        m0, u0 = period_margin(w, a["sku"], a["market"], d0, d1); m1, u1 = period_margin(w2, a["sku"], a["market"], d0, d1)
        e["counterfactual"] = {"horizon_days": d1 - d0 + 1, "margin_without": m0, "margin_with": m1, "delta_margin_eur": round(m1 - m0, 2), "delta_units": u1 - u0, "model": "re-simulación del mundo con/sin la acción (abierta: los agentes no ven el efecto)"}
        out.append({"entry": e["id"], **e["counterfactual"]})
    avoided = []
    for c in res["conflicts"]:
        if c.get("vetoed_proposal"):
            a = {"type": "price_change", "sku": c["sku"], "market": c["market"], **c["vetoed_proposal"]["params"]}; d0 = c["day"] + 1; d1 = min(DAYS - 1, d0 + 13)
            w2 = build_world(w["seed"], sc["events"], [a], DAYS); m0, _ = period_margin(w, c["sku"], c["market"], d0, d1); m1, _ = period_margin(w2, c["sku"], c["market"], d0, d1)
            avoided.append({"day": c["day"], "sku": c["sku"], "market": c["market"], "margin_if_held": m0, "margin_if_vetoed_action_executed": m1, "avoided_loss_eur": round(m0 - m1, 2)})
            if len(avoided) >= 3: break
    return out, avoided


def permission_probes(res):
    """Pruebas negativas sobre el libro: viewer no aprueba, tipo no permitido, idempotencia, y TODO lo ejecutado es ficticio/sandbox."""
    led = res["ledger"]; probe = Ledger(); f = {"id": "probe", "sku": "SIM-PHV-001", "market": "ES"}; p = {"type": "price_change", "params": {"new_price": 20.0, "day": 30}}
    r = {"viewer_rejected": False, "admin_ok": False, "type_rejected": False, "idempotent": False}
    try: probe.submit(f, p, "sim-viewer", 1)
    except LedgerError: r["viewer_rejected"] = True
    try: probe.submit(f, p, "desconocido", 1)
    except LedgerError: r["unknown_user_rejected"] = True
    r["admin_ok"] = probe.submit(f, p, "sim-admin", 1) is not None
    r["idempotent"] = probe.submit(f, p, "sim-admin", 1) is probe.submit(f, p, "sim-approver", 2) and len(probe.entries) == 1
    try: probe.submit(f, {"type": "delete_listing", "params": {}}, "sim-admin", 1)
    except LedgerError: r["type_rejected"] = True
    r["all_entries_fictitious_sandbox"] = all(e["approval"]["fictitious"] and e["sandbox_only"] and not e["real_write"] and e["approval"]["role"] in ("admin", "approver") for e in led.entries)
    r["compliance"] = round(sum(1 for e in led.entries if e["approval"]["role"] in ("admin", "approver") and e["approval"]["fictitious"]) / len(led.entries), 4) if led.entries else 1.0
    return r


def evidence_coverage(res):
    fs = res["fs"]; fl = [f for f in res["findings"] if f["agent"] != "calidad_datos"]
    ok = sum(1 for f in fl if f["evidence"] and f["evidence_missing"] == 0 and all(fs.resolves(e) for e in f["evidence"]))
    return {"findings": len(fl), "with_valid_evidence": ok, "coverage": round(ok / len(fl), 4) if fl else None}


def evaluate(res):
    truth = res["world"]["truth"]; sc = res["scenario"]
    s_agent = score(res["findings"], truth); s_base = score(res["base_findings"] if "base_findings" in res else res["baseline"], truth)
    cf, avoided = counterfactual(res)
    exp = sc.get("conflict_truth", []); real = [c for c in res["conflicts"] if c["type"] == "precio_vs_margen"]
    conf = {"expected": len(exp), "detected": len(real), "resolved_as_expected": sum(1 for e in exp if any(c["sku"] == e["sku"] and c["market"] == e["market"] and c["winner"] == e["expected_winner"] for c in real)),
            "blocked_by_data_quality": sum(1 for c in res["conflicts"] if c["type"] == "bloqueo_calidad_datos")}
    # falsos comerciales durante el fallo de API (datos no fiables no deben producir alertas comerciales)
    dq = [t for t in truth if t["kind"] == "data_quality"]; commercial_in_outage = 0
    for t in dq: commercial_in_outage += sum(1 for f in res["findings"] if f["agent"] != "calidad_datos" and t["start"] <= f["day"] <= t["end"] + 1)
    return {"name": sc["name"], "desc": sc["desc"], "dataset_id": res["world"]["dataset_id"], "truth": truth, "agents": s_agent, "baseline": s_base, "forecast": forecast_error(res), "margin": margin_accuracy(res),
            "evidence": evidence_coverage(res), "conflicts": conf, "permissions": permission_probes(res), "counterfactual": cf, "avoided_loss": avoided,
            "commercial_alerts_during_outage": commercial_in_outage, "unverified_days": sorted(res["dq_days"]), "api": dict(res["ing"].cl.stats), "actions": len(res["ledger"].entries), "rejected_actions": len(res["ledger"].rejected),
            "findings_sample": [{k: f[k] for k in ("id", "kind", "day", "severity", "diagnosis")} for f in res["findings"][:3]]}


def run_all(seed=7, only=None):
    guard.require_simulation()
    with guard.NoNetwork():
        out = []; wall = {}
        for sc in catalog_of_scenarios(seed):
            if only and sc["name"] not in only: continue
            r = run_scenario(seed, sc); r["base_findings"] = r["baseline"]; out.append(evaluate(r)); wall[sc["name"]] = r["wall_ms"]
    agg = {"agents": _agg(out, "agents"), "baseline": _agg(out, "baseline")}
    rep = {"lab_version": "013.1", "seed": seed, "days": DAYS, "scenarios": out, "aggregate": agg, "ai": llm.status(),
           "labels": {"agents": "reglas deterministas (no IA)", "data": "SINTÉTICO", "approval": "FICTICIA", "writes": "ninguna escritura real; libro simulado aislado", "counterfactual": "re-simulación abierta con supuestos declarados"}}
    h = hashlib.sha256(json.dumps(rep, sort_keys=True, default=str).encode()).hexdigest(); rep["report_hash"] = h; rep["timing_ms_informativo_no_reproducible"] = wall
    return rep


def _agg(out, key):
    A = sum(s[key]["alerts"] for s in out); T = sum(s[key]["true_alerts"] for s in out); E = sum(s[key]["truth_events"] for s in out); D = sum(s[key]["detected"] for s in out)
    lat = [x for s in out for x in s[key]["latency_days"]]
    return {"alerts": A, "true_alerts": T, "false_alarms": A - T, "precision": round(T / A, 4) if A else None, "recall": round(D / E, 4) if E else None, "mean_latency_days": round(sum(lat) / len(lat), 2) if lat else None}
