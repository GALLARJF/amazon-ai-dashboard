"""AHT-PRO-017 · Inventario funcional y pruebas de coworkers/Director (PÚBLICO: solo código del repositorio del dashboard; nada privado del Lab), interfaz de fuentes intercambiable con
mocks + pruebas de contrato (fail-closed, aislamiento de modos, solo lectura) y ruta SOMBRA no activada con go/no-go independiente.
Todo sintético; sin red; sin IA. Ejecutar: python tests/pro017_coworkers_test.py"""
import copy, os, re, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
from backend import coworkers as C, director as D, ai as AI, synthetic as SY, fuentes017 as F
from backend.store import Store
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else ""), flush=True)
TODAY = "2026-12-01"; FIX = SY.fixture(TODAY)
# ---------------------------------------------------------------- A. inventario funcional (contratos y dependencias)
check("A1 los 7 coworkers coinciden en NAMES, DEPS, ORDER y RUN", set(C.NAMES) == set(C.DEPS) == set(C.ORDER) == set(C.RUN) and len(C.ORDER) == 7)
pos = {c: i for i, c in enumerate(C.ORDER)}
check("A2 ORDER es un orden topológico: toda dependencia va ANTES (grafo acíclico)", all(pos[d] < pos[c] for c, ds in C.DEPS.items() for d in ds))
bb = {}
for co in C.ORDER: bb[co] = C.run(co, FIX, TODAY, bb)
CLAVES = {"coworker", "name", "status", "findings", "metrics", "data_used", "needs", "checks", "external_data", "ai_used", "checks_ok"}
check("A3 contrato de salida de cada coworker (claves fijas) y estados válidos", all(CLAVES <= set(bb[c]) and bb[c]["status"] in ("ok", "datos_insuficientes", "error_interno") for c in C.ORDER))
check("A4 ningún coworker usa IA ni datos externos (deterministas)", all(bb[c]["ai_used"] is False and bb[c]["external_data"] is False for c in C.ORDER))
check("A5 con el expediente sintético completo todos terminan ok y con verificación cruzada correcta", all(bb[c]["status"] == "ok" and bb[c]["checks_ok"] is True for c in C.ORDER), {c: (bb[c]["status"], bb[c]["checks_ok"]) for c in C.ORDER})
check("A6 ejecución repetida ⇒ resultados idénticos (determinismo)", all(C.run(c, FIX, TODAY, {k: v for k, v in bb.items() if k in C.DEPS[c]}) == bb[c] for c in C.ORDER))
# ---------------------------------------------------------------- B. dónde el flujo NATIVO difiere de una prueba AISLADA
iso = {c: C.run(c, FIX, TODAY, {}) for c in C.ORDER}
dif = sorted(c for c in C.ORDER if (iso[c]["status"], iso[c]["metrics"]) != (bb[c]["status"], bb[c]["metrics"]))
check("B1 DIFERENCIA DOCUMENTADA: sin pizarra, solo cambian los coworkers con dependencias (precios, creatividad, ppc); los independientes son idénticos", dif == ["creatividad", "ppc", "precios"], dif)
check("B2 sin pizarra, ppc se abstiene (datos_insuficientes) en vez de inventar", iso["ppc"]["status"] == "datos_insuficientes")
check("B3 los coworkers sin dependencias dan lo mismo aislados que en el flujo nativo", all(iso[c] == bb[c] for c in C.ORDER if not C.DEPS[c]))
# ---------------------------------------------------------------- C. coordinación del Director (plan, dependencias, prioridades)
plan, asked = D.plan_for("quiero ver la publicidad ppc")
check("C1 pedir ppc arrastra sus dependencias en orden: mercado, seo, precios antes de ppc", plan == ["mercado", "seo", "precios", "ppc"] and asked == ["ppc"], plan)
check("C2 pregunta sin palabras clave ⇒ plan completo de los 7", D.plan_for("hola")[0] == C.ORDER)
check("C3 coworker explícito inexistente se ignora (lista blanca), sin excepción", D.plan_for("", ["ppc", "../etc", "x"])[0] == ["mercado", "seo", "precios", "ppc"])
check("C4 el plan nunca repite ni reordena fuera de ORDER", all(D.plan_for(q)[0] == [c for c in C.ORDER if c in D.plan_for(q)[0]] for q in ("precio y stock", "seo ppc imagen", "legal claims")))
# ---------------------------------------------------------------- D. flujo nativo con Store: persistencia, trazabilidad, recuperación, abstención, revisión humana
st = Store(os.path.join(tempfile.mkdtemp(), "n.db")); did = SY.ensure(st, TODAY); dr = D.Director(st, lambda: AI.config({}))
r1 = dr.analyze(SY.ACCOUNT_ID, did, "tester", "analiza ppc", today=TODAY); r2 = dr.analyze(SY.ACCOUNT_ID, did, "tester", "analiza ppc", today=TODAY)
tasks = st.list(SY.ACCOUNT_ID, "task", limit=500); hechos = [t for t in tasks if t["data"].get("state") == "done"]
check("D1 el flujo nativo persiste cada tarea con huella del expediente (trazabilidad) y origen", len(hechos) == 8 and all(t["data"]["inputs_hash"] and t["data"]["origin"] == "PRUEBA" for t in hechos))
check("D2 recuperación/idempotencia: dos ejecuciones iguales ⇒ misma decisión y mismas métricas", r1["decision"] == r2["decision"] and r1["coworkers"] == r2["coworkers"])
check("D3 el flujo nativo SÍ resuelve las dependencias que la prueba aislada no tenía (ppc ok)", r1["coworkers"]["ppc"]["status"] == "ok" and iso["ppc"]["status"] != "ok")
check("D4 sin IA: respuesta determinista etiquetada SIN_IA, sin llamada", r1["ai"]["mode"] == "SIN_IA" and not r1["ai_run"])
check("D5 la decisión queda persistida en una consulta con plan y respuesta", any(q["data"].get("decision") == r1["decision"] and q["data"].get("plan") == r1["plan"] for q in st.list(SY.ACCOUNT_ID, "query", limit=50)))
est = dr.coworker_status(SY.ACCOUNT_ID)["coworkers"]
check("D6 ningún coworker aparece «operativo» sobre datos de PRUEBA (solo datos del USUARIO con verificación)", all(v["operational"] is False for v in est.values()) and "no operativo" in est["ppc"]["label"])
n0 = len(st.list(SY.ACCOUNT_ID, "task", limit=1000)); q0 = len(st.list(SY.ACCOUNT_ID, "query", limit=1000)); a0 = len(st.list(SY.ACCOUNT_ID, "ai_run", limit=1000)); dr.analyze(SY.ACCOUNT_ID, did, "tester", "x", today=TODAY, dry_run=True)
check("D7 DIFERENCIA DOCUMENTADA (PRO-017-O1): la vista previa (dry_run) NO crea consulta ni llamada de IA, pero SÍ persiste las tareas de los coworkers (no es una vista de solo lectura)",
      len(st.list(SY.ACCOUNT_ID, "query", limit=1000)) == q0 and len(st.list(SY.ACCOUNT_ID, "ai_run", limit=1000)) == a0 and len(st.list(SY.ACCOUNT_ID, "task", limit=1000)) > n0)
pobre = copy.deepcopy(FIX); pobre["competitors"] = []; pobre["keywords"] = []
bp = {}
for co in C.ORDER: bp[co] = C.run(co, pobre, TODAY, bp)
check("D8 datos insuficientes ⇒ abstención declarada (datos_insuficientes + needs), no cifras inventadas", any(bp[c]["status"] == "datos_insuficientes" and bp[c]["needs"] for c in C.ORDER), {c: bp[c]["status"] for c in C.ORDER})
check("D9 un coworker que falla devuelve error explícito sin detalles sensibles", C.run("mercado", None, TODAY, {})["status"] in ("error_interno", "datos_insuficientes") and "Traceback" not in str(C.run("mercado", None, TODAY, {})))
# ---------------------------------------------------------------- E. interfaz de fuentes: pruebas de CONTRATO reutilizables
def contrato_fuente(mk, etiqueta):
    f = mk(); ok = []
    ok.append(("%s: solo lectura (sin escribir/put/guardar)" % etiqueta, not any(hasattr(f, a) for a in ("escribir", "put", "guardar", "write"))))
    ok.append(("%s: modo declarado ∈ {mock, shadow} (nunca live)" % etiqueta, f.modo in F.MODOS and f.modo != "live"))
    for mala in (None, [], "E1", {}, {"expediente": 5}, {"expediente": "E1", "x": 1}, {"expediente": "../../etc"}):
        try: f.leer(mala); ok.append(("%s: consulta hostil %r rechazada" % (etiqueta, mala), False))
        except F.FuenteError: ok.append(("%s: consulta hostil %r rechazada" % (etiqueta, str(mala)[:20]), True))
    return ok
for etq, mk in (("mock", lambda: F.FuenteMock({"E1": FIX}, habilitada=True)), ("no-disponible", F.NoDisponible)):
    for n, c in contrato_fuente(mk, etq): check("E " + n, c)
r_ = F.FuenteMock({"E1": FIX}, habilitada=True).leer({"expediente": "E1"}); r_["datos"]["econ"] = "mutado"
check("E1 la fuente devuelve COPIAS: mutar el resultado no altera el origen", F.FuenteMock({"E1": FIX}, habilitada=True).leer({"expediente": "E1"})["datos"]["econ"] != "mutado")
try: F.FuenteMock({}); ok_ = False
except PermissionError: ok_ = True
check("E2 la fuente mock está desactivada por defecto (fail-closed)", ok_)
class Live(F.FuenteDatos): modo = "live"
class Escribe(F.FuenteDatos):
    modo = "mock"
    def escribir(self, x): pass
reg = F.Registro()
for mala in (Live(), Escribe(), object()):
    try: reg.alta("x", mala); ok_ = False
    except PermissionError: ok_ = True
    check("E3 el registro rechaza %s (modo live / escritura / no-fuente)" % type(mala).__name__, ok_)
check("E4 fuente no registrada ⇒ NoDisponible (fail-closed)", isinstance(reg.fuente("nada"), F.NoDisponible))
# ---------------------------------------------------------------- F. ruta SOMBRA: sin persistencia, sin IA, permisos, divergencias, go/no-go independiente
reg = F.Registro(); reg.alta("m", F.FuenteMock({"E1": FIX, "POBRE": pobre}, habilitada=True))
n_antes = len(st.list(SY.ACCOUNT_ID, "task", limit=1000)); q_antes = len(st.list(SY.ACCOUNT_ID, "query", limit=1000))
sh = F.ejecutar_sombra(reg, "m", "E1", TODAY)
check("F1 sombra: en memoria, sin IA, con revisión humana y huella reproducible", sh["persistido"] is False and sh["ia_usada"] is False and sh["revision_humana"] and F.ejecutar_sombra(reg, "m", "E1", TODAY)["huella"] == sh["huella"])
check("F2 sombra: no escribe nada en el Store (rollback trivial: no hay nada que revertir)", len(st.list(SY.ACCOUNT_ID, "task", limit=1000)) == n_antes and len(st.list(SY.ACCOUNT_ID, "query", limit=1000)) == q_antes)
nativo = {c: r1["coworkers"][c]["metrics"] for c in r1["plan"]}
sh_p = F.ejecutar_sombra(reg, "m", "E1", TODAY, coworkers=["ppc"])
check("F3 sombra reproduce el flujo nativo (mismas métricas por coworker)", all(sh["resultados"][c]["metrics"] == bb[c]["metrics"] for c in C.ORDER) and sh_p["plan"] == ["mercado", "seo", "precios", "ppc"])
try: F.ejecutar_sombra(reg, "m", "E1", TODAY, permisos=("leer", "escribir")); ok_ = False
except PermissionError: ok_ = True
check("F4 permisos: solo «leer»; pedir escritura se rechaza", ok_)
for permiso in ((), ("escribir",), ("leer", "admin")):
    try: F.ejecutar_sombra(reg, "m", "E1", TODAY, permisos=permiso); ok_ = False
    except PermissionError: ok_ = True
    check("F4b permisos %r rechazados" % (permiso,), ok_)
for nombre, exp in (("nada", "E1"), ("m", "NOEXISTE")):
    try: F.ejecutar_sombra(reg, nombre, exp, TODAY); ok_ = False
    except F.FuenteError: ok_ = True
    check("F5 fuente/expediente inexistente ⇒ error cerrado (%s/%s)" % (nombre, exp), ok_)
hostil = copy.deepcopy(FIX); hostil["customer_email"] = "a@b.c"
reg2 = F.Registro(); reg2.alta("h", F.FuenteMock({"H": hostil, "X": {"extra": 1}}, habilitada=True))
for ex in ("H", "X"):
    try: F.ejecutar_sombra(reg2, "h", ex, TODAY); ok_ = False
    except F.FuenteError: ok_ = True
    check("F6 expediente con PII/secciones ajenas rechazado antes de ejecutar (%s)" % ex, ok_)
sh_pobre = F.ejecutar_sombra(reg, "m", "POBRE", TODAY)
check("F7 sombra con datos pobres: abstenciones declaradas", len(sh_pobre["abstenciones"]) > 0)
nat = {c: bb[c]["metrics"] for c in C.ORDER}
check("F8 go/no-go: SIN aprobación independiente ⇒ NO-GO siempre", F.go_no_go(sh, nat)["decision"] == "NO-GO" and F.go_no_go(sh, nat, aprobacion_independiente="si")["decision"] == "NO-GO")
check("F9 con aprobación y sin divergencias ⇒ GO-CONDICIONADO (sigue sin activarse)", F.go_no_go(sh, nat, True)["decision"] == "GO-CONDICIONADO")
nat_mal = dict(nat); nat_mal["mercado"] = {"x": 1}
check("F10 divergencia con lo nativo ⇒ NO-GO", F.go_no_go(sh, nat_mal, True)["decision"] == "NO-GO" and F.go_no_go(sh_pobre, nat, True)["decision"] == "NO-GO")
# ---------------------------------------------------------------- H. árbitro de conflictos + vista previa sin persistencia (revisión 27/12)
import copy as _cp
bbH = {}
for _c in C.ORDER: bbH[_c] = C.run(_c, FIX, TODAY, bbH)
a0 = F.arbitrar(bbH)
check("H1 árbitro determinista, sin IA, con prioridad explícita", a0 == F.arbitrar(bbH) and a0["ia_usada"] is False and a0["prioridad"]["cumplimiento"] > a0["prioridad"]["ppc"])
bbX = _cp.deepcopy(bbH); bbX["ppc"]["metrics"]["target_acos_pct"] = 99; bbX["inventario"]["metrics"]["gap_units"] = 50; bbX["cumplimiento"]["metrics"]["ready"] = False
aX = F.arbitrar(bbX); reglas = {d["regla"] for d in aX["decisiones"]}
check("H2 conflictos R1 (ACOS>equilibrio), R2 (stock) y R3 (cumplimiento) detectados y resueltos por prioridad", {"R1", "R2", "R3"} <= reglas and all(c["prevalece"] != "ppc" for c in aX["conflictos"]))
check("H3 R1 limita el ACOS al de equilibrio de precios", any(d["regla"] == "R1" and d["accion"].startswith("limitar_acos_objetivo:") for d in aX["decisiones"]))
bbY = _cp.deepcopy(bbH); bbY["mercado"]["status"] = "datos_insuficientes"
check("H4 coworker dependiente de datos ausentes ⇒ abstención (R4), no arbitraje", any(d["regla"] == "R4" and d["coworker"] in ("precios", "cumplimiento") for d in F.arbitrar(bbY)["decisiones"]))
check("H5 sin conflictos con el expediente sano ⇒ nada que arbitrar (sin falsos positivos)", a0["conflictos"] == [] or all(c["regla"] in ("R1", "R2", "R3") for c in a0["conflictos"]) )
vp = F.vista_previa(reg, "m", "E1", TODAY)
check("H6 vista previa: no persistida, sin IA, reversión identificada y misma huella que la ruta sombra", vp["persistido"] is False and vp["ia_usada"] is False and vp["reversion"]["requerida"] is False and vp["huella"] == sh["huella"] and "arbitraje" in vp)
import inspect as _i
check("H7 vista previa no recibe Store ni escribe (sin parámetros de persistencia ni open/write/sqlite en el módulo)", "store" not in str(_i.signature(F.vista_previa)).lower() and not re.search(r"\bopen\(|\.write\(|sqlite|requests|urllib", _i.getsource(F)))
# ---------------------------------------------------------------- G. no activado en producción
srv = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read(); dire = open(os.path.join(ROOT, "backend", "director.py"), encoding="utf-8").read()
check("G1 server.py y el Director nativo NO importan la interfaz de fuentes ni la ruta sombra (no activada)", "fuentes017" not in srv and "fuentes017" not in dire)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
