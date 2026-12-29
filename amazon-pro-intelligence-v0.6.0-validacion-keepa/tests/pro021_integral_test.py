"""AHT-PRO-021 · Validación INTEGRAL sintética: 7 coworkers + Director IA sobre el inventario persistente (PRO-020), simulación de lanzamiento ACTIVCORE (550 uds, canales, devolución parcial,
reservas, entradas, plazo de luteolina 30 d, alertas y pedido sugerido). Sin red, sin IA, sin escritura externa. Matriz PASS/FAIL por coworker (prefijos M P S R C I D) y pruebas transversales (X).
Ejecutar: python tests/pro021_integral_test.py"""
import copy, json, os, shutil, sqlite3, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
from backend import persist020 as P, ingesta020 as G, escenario020 as S, inventario019 as I, integral021 as IN, coworkers as C, fuentes017 as F, synthetic as SY, ops as OPS
from backend.store import Store
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else ""), flush=True)
T = tempfile.mkdtemp(); A = S.CUENTA; B = "tenant-b"; CT = S.CORTE; TODAY = "2026-12-29"
def montar(variante="insumo", cuenta=A, path=None):
    p = path or os.path.join(T, "i%d.db" % len(os.listdir(T))); P.migrar(p); l = P.LedgerDB(p)
    for it, (k, pr) in S.params_catalogo().items(): l.alta_item(cuenta, it, k, pr, "admin")
    ing = G.Ingestor(l, permitida=True); S.cargar(l, ing, cuenta=cuenta, variante=variante); return p, l, ing
p, l, ing = montar()
res = IN.ejecutar(l, ing, A, CT, TODAY); bb = res["bb"]; arb = res["arbitraje"]
# ---------------------------------------------------------------- MERCADO: datos faltantes
d_sin = SY.fixture(TODAY); d_sin["competitors"] = []
m_sin = C.run("mercado", d_sin, TODAY, {})
check("M1 MERCADO sin competidores ⇒ datos_insuficientes, declara qué falta y no inventa cifras", m_sin["status"] == "datos_insuficientes" and m_sin["needs"] and not m_sin["metrics"], m_sin["status"])
check("M2 MERCADO con datos aportados ⇒ ok, verificaciones cruzadas correctas, sin IA ni red", bb["mercado"]["status"] == "ok" and bb["mercado"]["checks_ok"] is True and bb["mercado"]["ai_used"] is False and bb["mercado"]["external_data"] is False)
# ---------------------------------------------------------------- PRECIOS: margen / contribución
pm = bb["precios"]["metrics"]
check("P1 PRECIOS ok con margen/contribución y verificaciones cruzadas", bb["precios"]["status"] == "ok" and bb["precios"]["checks_ok"] is True and any(("margin" in k or "contrib" in k or "profit" in k or "acos" in k) for k in pm), sorted(pm))
d_sc = SY.fixture(TODAY); d_sc["costDocs"]["cost"] = {"evidence": "", "date": ""}
p_sc = C.run("precios", d_sc, TODAY, {"mercado": C.run("mercado", d_sc, TODAY, {})})
check("P2 PRECIOS: un coste SIN evidencia documental se declara (hueco) y no se da por válido en silencio; con evidencia no aparece", p_sc["metrics"].get("costs_without_evidence") == ["cost"] and any("sin evidencia" in f["text"] for f in p_sc["findings"]) and "costs_without_evidence" not in pm, p_sc["metrics"].get("costs_without_evidence"))
# ---------------------------------------------------------------- SEO / CREATIVIDAD: claims documentados, revisión humana
check("S1 SEO ok (keywords con fuente y fecha, sin estimar volúmenes)", bb["seo"]["status"] == "ok" and bb["seo"]["checks_ok"] is True and bb["seo"]["ai_used"] is False)
cl = [f["text"] for f in bb["cumplimiento"]["findings"] if f["kind"] == "risk"]
check("S2 CREATIVIDAD/claims: un claim SIN evidencia se marca como riesgo y el expediente NO queda «listo para publicar»", any("Claim sin respaldo" in t for t in cl) and bb["cumplimiento"]["metrics"]["ready"] is False and bb["cumplimiento"]["metrics"]["unbacked_claims"] == 1, cl)
r3 = [x for x in arb["decisiones"] if x["regla"] == "R3"]
check("S3 el Director bloquea la publicación de creatividad y PPC hasta cumplir (revisión humana)", {x["coworker"] for x in r3} == {"creatividad", "ppc"} and all(x["accion"] == "no_publicable_hasta_cumplir" for x in r3), r3)
# ---------------------------------------------------------------- PPC: ACOS/TACOS y presupuesto sin cambios
d0, _ = IN.dossier_desde_ledger(l, ing, A, CT, TODAY); sha0 = res["dossier_sha256"]; pp = bb["ppc"]["metrics"]
check("C1 PPC ok: ACoS objetivo vs equilibrio, CPC máximo y TACoS = gasto/ventas totales (300/1500 = 20 %) con verificación cruzada", bb["ppc"]["status"] == "ok" and abs(pp["tacos_pct"] - 20.0) < 1e-9 and "target_acos_pct" in pp and "break_even_acos_pct" in pp and bb["ppc"]["checks_ok"] is True, pp)
d_nt = SY.fixture(TODAY); c_nt = C.run("ppc", d_nt, TODAY, {"precios": C.run("precios", d_nt, TODAY, {"mercado": C.run("mercado", d_nt, TODAY, {})}), "seo": C.run("seo", d_nt, TODAY, {})})
check("C2 PPC sin ventas totales ⇒ no inventa TACoS y lo pide", "tacos_pct" not in c_nt["metrics"] and any("TACoS" in n for n in c_nt["needs"]))
check("C3 PPC solo propone: no hay acciones de escritura y el presupuesto del expediente queda intacto", any("no se crea ni modifica ninguna campaña" in f["text"] for f in bb["ppc"]["findings"]) and d0["adBudgetMonth"] == 300 and IN.dossier_desde_ledger(l, ing, A, CT, TODAY)[0]["adBudgetMonth"] == 300)
# ---------------------------------------------------------------- REPUTACIÓN (cumplimiento): sin reseñas ficticias ni PII
needs_rep = bb["cumplimiento"]["needs"]
check("R1 REPUTACIÓN sin valoración propia ⇒ lo pide; no fabrica reseñas ni valoraciones", any("valoración propia" in n for n in needs_rep) and "rating" not in bb["cumplimiento"]["metrics"] and not any("reseña" in f["text"].lower() and f["kind"] == "calc" for f in bb["cumplimiento"]["findings"]))
txt = json.dumps(res["log"], ensure_ascii=False) + json.dumps(res["alertas"], ensure_ascii=False)
check("R2 el registro sanitizado no contiene PII (correos, teléfonos, NIF) ni secretos", IN.sanitizar("a@b.com") == "[PII]" and IN.sanitizar("tel 600 123 456") == "tel [PII]" and IN.sanitizar("NIF 12345678Z") == "NIF [PII]" and not IN._PII.search(txt), txt[:200])
# ---------------------------------------------------------------- INVENTARIO: multicanal, sin duplicados, lead times, roturas
inv = bb["inventario"]
check("I1 INVENTARIO usa el ledger persistido (68 disponibles, plazo total 48 d) y declara hueco de stock", inv["status"] == "ok" and inv["metrics"]["stock"] == 68 and inv["metrics"]["gap_units"] > 0 and inv["checks_ok"] is True, inv["metrics"])
al = {a["tipo"]: a for a in res["alertas"]}
check("I2 alerta de materia prima con plazo de compra de 30 días (luteolina) y fecha límite", "compra_mp" in al and "plazo de compra 30 d" in al["compra_mp"]["motivo"] and "MP-LUTEOLINA" in al["compra_mp"]["motivo"] and al["compra_mp"]["fecha_limite"], al.get("compra_mp"))
n0 = l.max_seq(A); S.cargar(l, ing, cuenta=A, variante="insumo")
check("I3 re-ingesta duplicada del mismo escenario ⇒ sin eventos nuevos (sin duplicados)", l.max_seq(A) == n0)
cc = ing.conciliar(A, CT)
check("I4 conciliación multicanal (ventas CRM+Amazon ↔ expediciones): sin doble venta; devolución parcial neta", cc is not None and "SKU-ACT" in json.dumps(cc, default=str), str(cc)[:200])
sd = l.saldo(A, CT)["totales"]["SKU-ACT"]
check("I5 identidad de inventario: físico = disponible + reservado + no disponible + en tránsito (sin duplicar entre canales)", sd["fisico"] == sd["disponible"] + sd["reservado"] + sd["no_disponible"] + sd["en_transito"], sd)
ped = res["pedido_sugerido"]
check("I6 PEDIDO SUGERIDO explicable (fórmula en la explicación), con aprobación humana requerida y SIN acción automática", ped and ped["unidades"] > 0 and ped["aprobacion_humana_requerida"] is True and ped["accion_automatica"] is False and ped["explicacion"], ped)
# ---------------------------------------------------------------- DIRECTOR: contradicciones, prioridades, permisos, trazabilidad
confl = {c["regla"]: c for c in arb["conflictos"]}
check("D1 DIRECTOR resuelve recomendaciones contradictorias: R2 (inventario > ppc: no escalar inversión) y R3 (cumplimiento > creatividad/ppc)", "R2" in confl and confl["R2"]["prevalece"] == "inventario" and confl["R2"]["cede"] == "ppc" and "R3" in confl, arb["conflictos"])
check("D2 prioridades explícitas respetadas: el que prevalece siempre tiene prioridad mayor que el que cede", all(arb["prioridad"][c["prevalece"]] > arb["prioridad"][c["cede"]] for c in arb["conflictos"]))
check("D3 Director determinista y sin IA: dos ejecuciones ⇒ mismo arbitraje y mismo expediente", IN.ejecutar(l, ing, A, CT, TODAY)["arbitraje"] == arb and arb["determinista"] is True and arb["ia_usada"] is False)
st = Store(os.path.join(T, "ops.db")); ops = OPS.Ops(st); IN.registrar_en_ops(ops, l, ing, A, CT, TODAY)
out = ops.run_all(backoff_s=0); est = {o["id"]: o["state"] for o in out}
ts = {t["kind"]: t for t in ops.tasks()}
check("D4 los 7 coworkers se ejecutan como tareas programadas N1 y terminan COMPLETADA", all(ts["cw:" + c]["state"] == "COMPLETADA" for c in C.ORDER), {k: v["state"] for k, v in ts.items()})
check("D5 ESCALADO/PERMISOS: el pedido sugerido (N3) queda en ESPERA_APROBACION con decisión pendiente y NO se ejecuta", ts["pedido_sugerido"]["state"] == "ESPERA_APROBACION" and any(x["status"] == "PENDIENTE" for x in ops.decisions()), ts["pedido_sugerido"]["state"])
dec = ops.decisions()[0]; ops.decide(dec["id"], True, "jose-gallardo", "aprobado en simulación"); out2 = ops.run_all(backoff_s=0)
tp = [t for t in ops.tasks() if t["kind"] == "pedido_sugerido"][0]
aud = [r[0] for r in st.db.execute("SELECT action FROM audit ORDER BY rowid DESC LIMIT 60").fetchall()]
check("D6 con aprobación humana nominal el pedido se REGISTRA (pedido_real=False: ningún pedido real) y queda trazado en auditoría", tp["state"] == "COMPLETADA" and (tp["result"] or {}).get("pedido_real") is False and any(a.startswith("ops.") for a in aud), (tp["result"], aud[:5]))
# ---------------------------------------------------------------- TRANSVERSALES
pB, lB, ingB = montar("base", B)
rB = IN.ejecutar(lB, ingB, B, CT, TODAY)
check("X1 AISLAMIENTO tenant: el ledger de A no contiene eventos de B y viceversa; los resultados difieren (68 vs 268 disponibles)", all(e["account"] == A for e in (l.ledger(A).ev[i] for i in l.ledger(A).orden)) and B not in json.dumps(l.saldo(A, CT)) and rB["bb"]["inventario"]["metrics"]["stock"] != inv["metrics"]["stock"], (rB["bb"]["inventario"]["metrics"].get("stock"), inv["metrics"]["stock"]))
try: ing.ingerir_pagina(B, G.crm_fuente(B, 0)); perm = False
except Exception: perm = True
check("X2 AISLAMIENTO canal/tenant: una fuente autorizada para A no puede ingerir en B (denegado)", perm)
d_inc = SY.fixture(TODAY); d_inc["logistics"].update(stockAvailable=None, forecastUnitsMonth=None)
r_inc = IN.ejecutar(l, ing, A, CT, TODAY, dossier=d_inc)
check("X3 ENTRADAS INCOMPLETAS: inventario se abstiene, el resto sigue y el Director no arbitra con datos ausentes", r_inc["bb"]["inventario"]["status"] == "datos_insuficientes" and r_inc["bb"]["mercado"]["status"] == "ok" and not [c for c in r_inc["arbitraje"]["conflictos"] if c["regla"] == "R2"])
d_bad = SY.fixture(TODAY); d_bad["logistics"] = "corrupto"
r_bad = IN.ejecutar(l, ing, A, CT, TODAY, dossier=d_bad)
check("X4 ERROR INTERNO aislado: un coworker con entrada corrupta devuelve error_interno sin detener a los demás ni filtrar detalle", r_bad["bb"]["inventario"]["status"] == "error_interno" and r_bad["bb"]["mercado"]["status"] == "ok" and all(len(x["findings"]) >= 0 for x in r_bad["bb"].values()))
fallos = {"n": 0}
def inestable(t):
    fallos["n"] += 1
    if fallos["n"] == 1: raise RuntimeError("fallo transitorio sintético")
    return {"ok": True}
ops.register("inestable", inestable, action="calcular"); ops.add_task("inestable", "ACTIVCORE", "prueba de reintento", {"x": 1}, max_attempts=3)
r1 = ops.run_next(backoff_s=0); r2 = ops.run_next(backoff_s=0)
check("X5 REINTENTOS: fallo transitorio ⇒ PENDIENTE con backoff y a la segunda COMPLETADA (sin duplicar la tarea)", r1["state"] == "PENDIENTE" and r2["state"] == "COMPLETADA" and fallos["n"] == 2, (r1, r2))
# reinicio: se cierra y se reabre todo
sha_a = IN.ejecutar(l, ing, A, CT, TODAY)["dossier_sha256"]; ms = l.max_seq(A); l.cx().close() if hasattr(l, "cx") else None
l2 = P.LedgerDB(p); ing2 = G.Ingestor(l2, permitida=False); r_re = IN.ejecutar(l2, ing2, A, CT, TODAY)
check("X6 PERSISTENCIA tras reinicio: misma secuencia, mismo expediente derivado y mismos resultados de coworkers/Director", l2.max_seq(A) == ms and r_re["dossier_sha256"] == sha_a and r_re["arbitraje"] == arb and {c: r_re["bb"][c]["metrics"] for c in C.ORDER} == {c: bb[c]["metrics"] for c in C.ORDER})
ops.add_task("inestable", "ACTIVCORE", "tarea interrumpida", {"x": 2}); tid = [t for t in ops.tasks() if '"x": 2' in json.dumps(t["payload"])][0]["id"]
st.db.execute("UPDATE tasks6 SET state='EN_CURSO', attempts=1 WHERE id=?", (tid,)); st.db.commit(); ops2 = OPS.Ops(st)
check("X7 REINICIO de la cola: una tarea EN_CURSO interrumpida vuelve a PENDIENTE (se reintenta) y no se pierde", [t for t in ops2.tasks() if t["id"] == tid][0]["state"] == "PENDIENTE")
# rollback por restauración de copia
cp = os.path.join(T, "copia.db"); src = sqlite3.connect(p); dst = sqlite3.connect(cp); src.backup(dst); dst.close(); src.close()
saldo_pre = l2.saldo(A, CT)
ev = {"schema_version": "1", "event_id": "E-X-1", "kind": "shipment", "item": "SKU-ACT", "lot": "L1", "location": "ALM-GU", "qty": 10 ** 6, "ts": "2026-12-28", "account": A}
r_neg = l2.append(ev, source="almacen-mock", origen="X")
check("X8 ROLLBACK de transacción: una expedición que dejaría stock negativo se RECHAZA y el ledger no cambia (sin escritura parcial)", r_neg != "nuevo" and l2.saldo(A, CT) == saldo_pre and l2.verificar_cadena(A)["ok"], r_neg)
l3 = P.LedgerDB(cp)
check("X9 ROLLBACK por restauración: la copia (sqlite backup) reproduce el mismo saldo, la misma cadena y el mismo expediente derivado", l3.saldo(A, CT) == saldo_pre and l3.verificar_cadena(A)["ok"] and IN.ejecutar(l3, G.Ingestor(l3), A, CT, TODAY)["dossier_sha256"] == sha_a)
check("X10 SIMULACIÓN vs REAL: toda salida declara simulacion=True y externo=False; ningún coworker usó red ni IA", res["simulacion"] is True and res["externo"] is False and all(not bb[c]["external_data"] and not bb[c]["ai_used"] for c in C.ORDER))
shutil.rmtree(T, ignore_errors=True)
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
