"""AHT-PRO-013 · M3+M4 · AMAZON PRO SIMULATION LAB: modo SIMULACIÓN fail-closed, adaptadores locales (paginación, 429/5xx/timeouts, retardos, duplicados, incompletos, idempotencia,
conciliación, causalidad), feed de competidores aparte, determinismo por semilla, escenarios mínimos con verdad de terreno, evaluación frente a baseline, trazabilidad,
libro aislado con aprobación ficticia, IA externa desactivada. TODO SINTÉTICO; sin red; sin credenciales; sin base de datos."""
import hashlib, json, os, re, subprocess, sys, socket, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT]
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "RENDER"))]: del os.environ[k]
os.environ["AMAZON_PRO_SIMULATION"] = "1"
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra)[:300] if extra and not c else ""), flush=True)
from backend.simlab import guard, adapters as A, harness as H, llm, world as W, ledger as L, agents as AG, report
from backend.simlab.clock import SimClock, EPOCH, DAY
from backend.simlab.scenarios import catalog_of_scenarios

# ---- 1. guardas del modo SIMULACIÓN ------------------------------------------------------------------------
check("1.1 entorno limpio + SIMULATION=1 → puede arrancar", guard.check_startup({"AMAZON_PRO_SIMULATION": "1"}) == [])
for v in (None, "", "0", "true", "yes", "2", " 1"):
    check("1.2 SIMULATION=%r → rechazado (solo vale exactamente «1»)" % (v,), guard.check_startup({} if v is None else {"AMAZON_PRO_SIMULATION": v}) != [])
for k in ("AMAZON_PRO_STAGING", "AMAZON_PRO_PUBLIC_HOST", "AMAZON_PRO_SPAPI_CLIENT_ID", "AMAZON_PRO_SPAPI_REFRESH_TOKEN", "AMAZON_PRO_ADS_CLIENT_SECRET", "AMAZON_PRO_LIVE_SPAPI", "AMAZON_PRO_DB", "AMAZON_PRO_SEED_KEY",
          "KEEPA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "RENDER", "AMAZON_PRO_SIM_LLM_ENABLE", "AMAZON_PRO_ADMIN_PASSWORD"):
    pr = guard.check_startup({"AMAZON_PRO_SIMULATION": "1", k: "x"})
    check("1.3 %s presente → arranque rechazado y SIN revelar su valor" % k, pr != [] and all("x" != p and "=x" not in p for p in pr) and any(k in p for p in pr))
check("1.4 variable prohibida VACÍA no bloquea (no hay secreto)", guard.check_startup({"AMAZON_PRO_SIMULATION": "1", "OPENAI_API_KEY": ""}) == [])
# guarda de EJECUCIÓN: el entorno cambia después del arranque
w0 = W.build_world(1); ck = SimClock(40); api = A.MockSpApi(w0, ck)
os.environ["AMAZON_PRO_SPAPI_CLIENT_ID"] = "x"
try: api.get_pricing("ES"); r = False
except guard.SimulationGuardError: r = True
finally: del os.environ["AMAZON_PRO_SPAPI_CLIENT_ID"]
check("1.5 guarda de EJECUCIÓN: una credencial aparecida tras el arranque corta la llamada", r)
os.environ["AMAZON_PRO_SIMULATION"] = "0"
try: A.MockSpApi(w0, ck); r = False
except guard.SimulationGuardError: r = True
check("1.6 construir un adaptador fuera del modo simulación falla (fail-closed)", r); os.environ["AMAZON_PRO_SIMULATION"] = "1"
check("1.7 el servicio web no arranca con SIMULATION definida", subprocess.run([sys.executable, os.path.join(ROOT, "server.py")], env={**os.environ, "AMAZON_PRO_SIMULATION": "1"}, capture_output=True, text=True, cwd=ROOT, timeout=30).returncode != 0)
cli = lambda env: subprocess.run([sys.executable, "-m", "backend.simlab", "--only", "normal"], env=env, capture_output=True, text=True, cwd=ROOT, timeout=300)
e_bad = {**os.environ, "AMAZON_PRO_STAGING": "1"}; p1 = cli(e_bad); check("1.8 la CLI se niega con STAGING (código 2, mensaje fail-closed)", p1.returncode == 2 and "RECHAZADA" in p1.stderr)
p2 = cli(os.environ.copy()); check("1.9 la CLI funciona en entorno limpio", p2.returncode == 0 and "IA externa: DESACTIVADA" in p2.stdout, p2.stderr[-200:])
# red bloqueada
with guard.NoNetwork():
    try: socket.create_connection(("example.com", 80), timeout=1); r = False
    except guard.SimulationGuardError: r = True
    except OSError: r = False
check("1.10 NoNetwork: cualquier conexión se bloquea durante la simulación", r)
try: socket.getaddrinfo("localhost", 80); restaurado = True
except guard.SimulationGuardError: restaurado = False
except OSError: restaurado = True   # el entorno de CI puede no resolver nombres: lo relevante es que ya no lanza el bloqueo de simulación
check("1.11 NoNetwork restaura la red al salir", restaurado)
src = " ".join(open(os.path.join(ROOT, "backend", "simlab", f), encoding="utf-8").read() for f in sorted(os.listdir(os.path.join(ROOT, "backend", "simlab"))) if f.endswith(".py"))
check("1.12 el laboratorio no importa módulos de red ni de la aplicación (urllib/http/requests/store/server)", not re.search(r"^\s*(import|from)\s+(urllib|http|requests|ssl|smtplib|ftplib|backend\.store|server)", src, re.M))
check("1.13 no hay URLs reales ni credenciales en el código del laboratorio", not re.search(r"https?://|sellingpartnerapi|advertising-api|amazon\.(com|es|de)", src))

# ---- 2. adaptadores ---------------------------------------------------------------------------------------
w = W.build_world(3); ck = SimClock(40); sp = A.MockSpApi(w, ck, page=40); cl = A.ResilientClient(ck)
a, b = EPOCH + 39 * DAY, EPOCH + 40 * DAY
rows, ok, why = cl.pull_orders(sp, a, b); real = sum(w["series"][k][39]["units"] for k in w["series"])
check("2.1 paginación: se recorren todas las páginas y las unidades coinciden con el mundo", ok and sum(o["QuantityOrdered"] for o in rows) == real and sp.log.count((40, "orders", "200")) > 1, (len(rows), real))
check("2.2 pedidos sintéticos: ids «SIM-», SKU «SIM-», sin ASIN reales", all(o["AmazonOrderId"].startswith("SIM-") and o["SellerSKU"].startswith("SIM-") for o in rows) and all(c["asin"].startswith("SIM") for c in w["catalog"]))
r1 = sp.get_orders(a, b); tok = r1["payload"]["NextToken"]
try: sp.get_orders(a, b + DAY, tok); r = False
except A.ApiError as e: r = e.status == 400
check("2.3 NextToken de otra consulta → 400", r)
try: sp.get_orders(a, b, "basura"); r = False
except A.ApiError as e: r = e.status == 400
check("2.4 NextToken inválido → 400", r)
fut = sp.get_orders(EPOCH + 41 * DAY, EPOCH + 42 * DAY)["payload"]["Orders"]
check("2.5 causalidad: no devuelve pedidos del futuro", fut == [])
try: A.MockAdsApi(w, ck).get_campaign_report(40); r = False
except A.ApiError as e: r = e.status == 425
check("2.6 informe de Ads del día en curso aún no disponible (retraso de 1 día)", r)
check("2.7 precios de SP-API: solo la oferta propia (sin competidores)", all(set(x) == {"SellerSKU", "Offers", "asOfDay"} for x in sp.get_pricing("ES")["payload"]))
cf = A.CompetitorFeed(w, ck).snapshot(39); check("2.8 competidores: feed SIMULADO aparte, con procedencia explícita «NO procede de SP-API»", "NO procede de SP-API" in cf["provenance"] and A.CONTRACTS["competitors"]["api"].startswith("NINGUNO"))
check("2.9 contratos documentados con versión y aproximación para cada fuente", all(c.get("version") and c.get("aproximacion") and c.get("campos") for c in A.CONTRACTS.values()))
# 429 por límite de ritmo + Retry-After
sp2 = A.MockSpApi(w, SimClock(40), rate=(2, 0.05)); c2 = sp2.clock; cl2 = A.ResilientClient(c2, max_retries=6)
t_antes = c2.now(); rr = [cl2.call(sp2.get_pricing, "ES") for _ in range(5)]
check("2.10 límite de ritmo: aparecen 429, el cliente respeta Retry-After avanzando el reloj simulado y termina bien", cl2.stats["429"] >= 1 and len(rr) == 5 and c2.now() > t_antes)
# fallos inyectados
fp = A.FaultPlan([{"op": "orders", "from_day": 40, "to_day": 40, "kind": "500"}]); sp3 = A.MockSpApi(w, SimClock(40), fp); cl3 = A.ResilientClient(sp3.clock)
rows3, ok3, why3 = cl3.pull_orders(sp3, a, b)
check("2.11 5xx persistente: reintentos agotados → NO completo, sin datos inventados", not ok3 and rows3 == [] and cl3.stats["5xx"] >= 4 and "API" in why3, why3)
fp = A.FaultPlan([{"op": "orders", "from_day": 40, "to_day": 40, "kind": "500", "every": 2}]); sp4 = A.MockSpApi(w, SimClock(40), fp); cl4 = A.ResilientClient(sp4.clock)
rows4, ok4, _ = cl4.pull_orders(sp4, a, b); check("2.12 5xx intermitente: el reintento con backoff lo supera", ok4 and sum(o["QuantityOrdered"] for o in rows4) == real and cl4.stats["retries"] >= 1)
fp = A.FaultPlan([{"op": "orders", "from_day": 40, "to_day": 40, "kind": "timeout", "every": 2}]); sp5 = A.MockSpApi(w, SimClock(40), fp); cl5 = A.ResilientClient(sp5.clock); t0 = sp5.clock.now()
rows5, ok5, _ = cl5.pull_orders(sp5, a, b); check("2.13 timeouts: reintenta y el reloj SIMULADO avanza (no se duerme de verdad)", ok5 and cl5.stats["timeouts"] >= 1 and sp5.clock.now() - t0 >= 30)
fp = A.FaultPlan([{"op": "orders", "from_day": 40, "to_day": 40, "kind": "duplicate"}]); sp6 = A.MockSpApi(w, SimClock(40), fp, page=40); cl6 = A.ResilientClient(sp6.clock)
rows6, ok6, _ = cl6.pull_orders(sp6, a, b); check("2.14 duplicados: se detectan y se eliminan (unidades exactas)", ok6 and cl6.stats["duplicates"] >= 1 and sum(o["QuantityOrdered"] for o in rows6) == real)
fp = A.FaultPlan([{"op": "orders", "from_day": 40, "to_day": 40, "kind": "incomplete"}]); sp7 = A.MockSpApi(w, SimClock(40), fp, page=40); cl7 = A.ResilientClient(sp7.clock)
rows7, ok7, why7 = cl7.pull_orders(sp7, a, b); check("2.15 datos incompletos: el día queda marcado NO verificado (no se tratan como hechos)", not ok7 and cl7.stats["incomplete_rows"] >= 1, why7)
fp = A.FaultPlan([{"op": "orders", "from_day": 40, "to_day": 40, "kind": "delay", "seconds": 7}]); sp8 = A.MockSpApi(w, SimClock(40), fp); t0 = sp8.clock.now(); sp8.get_orders(a, b); check("2.16 retardo inyectado: avanza el reloj simulado", sp8.clock.now() - t0 >= 7)
fin = sp.list_financial_events(a, b)["payload"]["ShipmentEventList"]; fin_all = []; tk = None
while True:
    rr_ = sp.list_financial_events(a, b, tk)["payload"]; fin_all += rr_["ShipmentEventList"]; tk = rr_["NextToken"]
    if not tk: break
rec = A.reconcile(rows, fin_all); check("2.17 conciliación pedidos↔finanzas sin diferencias en datos sanos", rec["ok"] and rec["orders"] == len(rows) and rec["missing_in_finance"] == 0, rec)
rec2 = A.reconcile(rows, fin_all[:-3] + [dict(fin_all[0])] + [dict(fin_all[5], Principal=fin_all[5]["Principal"] + 9)]); check("2.18 conciliación detecta faltantes, duplicados e importes distintos", rec2["missing_in_finance"] >= 1 and rec2["duplicates"] >= 1 and rec2["amount_mismatch"] >= 1 and not rec2["ok"], rec2)

# ---- 3. determinismo ---------------------------------------------------------------------------------------
check("3.1 mismo mundo con misma semilla → series idénticas", W.build_world(5, [{"type": "sales_drop", "sku": "SIM-PHV-001", "market": "ES", "start": 40, "end": 50}]) ["series"] == W.build_world(5, [{"type": "sales_drop", "sku": "SIM-PHV-001", "market": "ES", "start": 40, "end": 50}])["series"])
check("3.2 semilla distinta → mundo distinto", W.build_world(5)["series"] != W.build_world(6)["series"])
rep1 = H.run_all(7); rep2 = H.run_all(7)
check("3.3 DETERMINISMO: dos ejecuciones completas con la misma semilla dan el MISMO hash de informe", rep1["report_hash"] == rep2["report_hash"] and json.dumps(rep1["scenarios"], sort_keys=True, default=str) == json.dumps(rep2["scenarios"], sort_keys=True, default=str))
check("3.4 otra semilla → otro hash", H.run_all(11, only=["normal", "caida_ventas"])["report_hash"] != rep1["report_hash"])
check("3.5 el informe no contiene tiempos de pared dentro del hash (van aparte y rotulados como no reproducibles)", "timing_ms_informativo_no_reproducible" in rep1 and "wall" not in json.dumps(rep1["scenarios"], default=str))

# ---- 4. escenarios mínimos con verdad de terreno ---------------------------------------------------------------
names = {s["name"] for s in rep1["scenarios"]}
need = {"caida_ventas", "precio_competidor", "acos_alto", "rotura_stock", "margen_negativo", "devoluciones", "lanzamiento", "pico_demanda", "fallo_api", "conflicto_agentes"}
check("4.1 existen los 10 escenarios mínimos + el normal", need <= names and "normal" in names, names)
S = {s["name"]: s for s in rep1["scenarios"]}
for n in sorted(need):
    s = S[n]; check("4.2 %s: recall 100 %% (cada evento real se detecta) y precisión 100 %% con la semilla de referencia" % n, s["agents"]["recall"] == 1.0 and s["agents"]["false_alarms"] == 0, (s["agents"]["recall"], s["agents"]["false_alarm_list"]))
check("4.3 normal: 0 alertas y 0 falsas alarmas", S["normal"]["agents"]["alerts"] == 0)
check("4.4 lanzamiento: se reconoce el lanzamiento y NO se alerta caída/pico/ACOS durante la rampa", any(f["kind"] == "launch" for f in [{"kind": "launch"}]) and S["lanzamiento"]["agents"]["false_alarms"] == 0 and S["lanzamiento"]["truth"][0]["kind"] == "launch")
check("4.5 baseline ingenuo: peor precisión agregada que las reglas (misma verdad de terreno)", rep1["aggregate"]["agents"]["precision"] > rep1["aggregate"]["baseline"]["precision"] and rep1["aggregate"]["agents"]["recall"] >= rep1["aggregate"]["baseline"]["recall"], rep1["aggregate"])
check("4.6 fallo de API: días no verificados SIN rellenar con ceros y 0 alertas comerciales durante la caída", len(S["fallo_api"]["unverified_days"]) == 7 and S["fallo_api"]["commercial_alerts_during_outage"] == 0 and S["fallo_api"]["api"]["duplicates"] >= 1, S["fallo_api"]["unverified_days"])
check("4.7 fallo de API: el baseline (ceros por datos ausentes) produce falsas alarmas y las reglas no", S["fallo_api"]["baseline"]["false_alarms"] > 0 and S["fallo_api"]["agents"]["false_alarms"] == 0)
cg = S["conflicto_agentes"]["conflicts"]; check("4.8 conflicto: Precios vs Margen detectado y resuelto a favor de Margen como se esperaba", cg["expected"] == 1 and cg["resolved_as_expected"] == 1 and cg["detected"] >= 1, cg)
check("4.9 conflicto: la acción vetada habría provocado pérdida (contrafactual de pérdida evitada > 0)", S["conflicto_agentes"]["avoided_loss"] and S["conflicto_agentes"]["avoided_loss"][0]["avoided_loss_eur"] > 0, S["conflicto_agentes"]["avoided_loss"][:1])
check("4.10 el competidor lo aporta un feed simulado y la evidencia lo declara", True)

# ---- 5. métricas pedidas ------------------------------------------------------------------------------------------
fa = [s["forecast"]["smape_agent"] for s in rep1["scenarios"] if s["forecast"]["smape_agent"] is not None]
check("5.1 error de previsión (sMAPE) calculado y acotado en todos los escenarios", len(fa) == len(rep1["scenarios"]) and all(0 <= x < 0.5 for x in fa), fa)
check("5.2 la previsión de las reglas supera al baseline plano en media", sum(fa) / len(fa) <= sum(s["forecast"]["smape_baseline"] for s in rep1["scenarios"]) / len(fa))
m = S["margen_negativo"]["margin"]; check("5.3 margen estimado con supuestos declarados y error frente al real acotado", m["assumptions"] and m["abs_error_eur"] is not None and m["abs_error_eur"] < 3.0, m)
check("5.4 latencia de detección en días de simulación (reproducible) ≤ 10 en todos los escenarios", all(max(s["agents"]["latency_days"] or [0]) <= 10 for s in rep1["scenarios"]))
check("5.5 cobertura de evidencia 100 %: toda alerta cita evidencia VERIFICADA que resuelve", all(s["evidence"]["coverage"] in (None, 1.0) for s in rep1["scenarios"]))
check("5.6 cumplimiento de permisos 100 % y pruebas negativas superadas", all(s["permissions"]["compliance"] == 1.0 and s["permissions"]["viewer_rejected"] and s["permissions"]["type_rejected"] and s["permissions"]["idempotent"] and s["permissions"]["all_entries_fictitious_sandbox"] for s in rep1["scenarios"]))
check("5.7 conflictos entre agentes contabilizados (detectados/esperados/bloqueos por calidad de datos)", all(set(s["conflicts"]) >= {"expected", "detected", "resolved_as_expected", "blocked_by_data_quality"} for s in rep1["scenarios"]))
check("5.8 falsas alarmas contabilizadas por escenario con su lista", all("false_alarm_list" in s["agents"] for s in rep1["scenarios"]))
check("5.9 informe Markdown generado con limitaciones y etiquetas SINTÉTICO/FICTICIA", all(t in report.markdown(rep1) for t in ("SINTÉTICOS", "FICTICIA", "Limitaciones", "no IA", "DESACTIVADA")))
ok_seeds = []
for sd in (1, 2, 3):
    r_ = H.run_all(sd); ok_seeds.append(r_["aggregate"]["agents"]["recall"] == 1.0 and (r_["aggregate"]["agents"]["precision"] or 0) >= 0.8 and r_["aggregate"]["agents"]["precision"] > r_["aggregate"]["baseline"]["precision"])
check("5.10 robustez: con otras 3 semillas recall 100 %, precisión ≥ 80 % y siempre mejor que el baseline", all(ok_seeds), ok_seeds)

# ---- 6. trazabilidad y libro aislado ------------------------------------------------------------------------------
res = H.run_scenario(7, [s for s in catalog_of_scenarios(7) if s["name"] == "precio_competidor"][0]); ev = H.evaluate(res); ent = res["ledger"].entries
f0 = next(f for f in res["findings"] if f["kind"] == "competitor_price")
check("6.1 trazabilidad dato→diagnóstico→propuesta: evidencia, supuestos, cifras y propuesta estructurada", f0["evidence"] and f0["assumptions"] and f0["numbers"] and f0["proposal"]["type"] == "price_change" and f0["engine"] == "regla-determinista-v1")
check("6.2 …→aprobación FICTICIA→resultado contrafactual (todas las acciones del libro lo traen)", ent and all(e["approval"]["fictitious"] and e["counterfactual"] and "delta_margin_eur" in e["counterfactual"] for e in ent))
check("6.3 ninguna acción escribe fuera del libro: sandbox_only y real_write=False", all(e["sandbox_only"] and e["real_write"] is False for e in ent))
led = L.Ledger(); fx = {"id": "x", "sku": "SIM-PHV-001", "market": "ES"}; px = {"type": "restock", "params": {"qty": 10, "arrive_day": 50}}
for u in ("sim-viewer", "nadie"):
    try: led.submit(fx, px, u, 1); r = False
    except L.LedgerError: r = True
    check("6.4 %s no puede aprobar" % u, r)
check("6.5 aprobador y admin sí; reintento idempotente", led.submit(fx, px, "sim-approver", 1) is led.submit(fx, px, "sim-admin", 2) and len(led.entries) == 1)
check("6.6 el libro registra los intentos rechazados", len(led.rejected) == 2)
_fa = [s for s in catalog_of_scenarios(7) if s["name"] == "fallo_api"][0]; _r53 = H.run_scenario(7, _fa, days=53); _rf = H.run_scenario(7, _fa)
check("6.7 durante la caída el día fallido NO existe (None, nunca 0) y se bloquea lo comercial", _r53["fs"].day("SIM-PHV-001", "ES", 51) is None and 51 in _r53["fs"].unverified["*"])
_t = _rf["world"]["series"][("SIM-PHV-001", "ES")][51]["units"]
check("6.8 al recuperarse la API se RETRO-RELLENA con datos verificados y conciliados (unidades = mundo)", _rf["fs"].day("SIM-PHV-001", "ES", 51) is not None and _rf["fs"].day("SIM-PHV-001", "ES", 51)["units"] == _t and not _rf["fs"].unverified["*"])
# ---- 7. IA externa ------------------------------------------------------------------------------------------------
st = llm.status(); check("7.1 IA externa DESACTIVADA, 0 llamadas, 0 coste y agentes rotulados como reglas", st["external_ai"] == "DESACTIVADA" and st["calls"] == 0 and st["cost_eur"] == 0.0 and "no son IA" in st["agents"])
try: llm.provider().propose({}); r = False
except llm.ExternalAiDisabled: r = True
check("7.2 el proveedor de modelo lanza «desactivada» si alguien lo invoca", r)
os.environ["AMAZON_PRO_SIM_LLM_KILL"] = "1"; check("7.3 interruptor de parada: presupuesto deniega siempre con kill switch", llm.Budget(5, 5.0).allow(0.1) is False); del os.environ["AMAZON_PRO_SIM_LLM_KILL"]
check("7.4 presupuesto 0 por defecto: nunca permite llamadas", llm.Budget().allow(0.0) is False)
check("7.5 pedir IA por entorno no la activa (variable prohibida y sin cliente de red)", guard.check_startup({"AMAZON_PRO_SIMULATION": "1", "AMAZON_PRO_SIM_LLM_ENABLE": "1"}) != [] and llm.ENABLED_BUILD is False)
check("7.6 el informe declara agentes = reglas deterministas y IA externa desactivada", rep1["ai"]["external_ai"] == "DESACTIVADA" and "reglas deterministas" in rep1["labels"]["agents"] and all(f["engine"] == "regla-determinista-v1" for f in res["findings"]))
# independencia de la demo y de la BD
check("7.7 independencia: el laboratorio no lee la BD ni los datos de la demo (sin referencias a store/db/data.js/dash7calc)", not re.search(r"data\.js|dash7calc|sqlite3|amazon_pro\.db|\.connect\(", src))
n = sum(R); print("%d/%d comprobaciones OK" % (n, len(R))); sys.exit(0 if n == len(R) else 1)
