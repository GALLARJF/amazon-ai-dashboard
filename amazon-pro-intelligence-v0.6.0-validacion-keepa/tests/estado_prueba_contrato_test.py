"""CONTRATO del fixture de estado del coordinador (separado del gate de entrega REAL): el fixture es válido, determinista, sintético, no contiene estado privado,
y las pruebas de entrega DETECTAN un estado ausente o inválido (no se ocultan fallos)."""
import copy, json, os, re, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, "tools")); sys.path.insert(0, os.path.join(ROOT, "tests")); os.environ["AHT_PROYECTO"] = ROOT
import coordinador as C, informe_v070 as IV, informe_v100 as I1, _estado_prueba as EP
R = []
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
raw = open(EP.FIX, encoding="utf-8").read(); f = json.loads(raw)
check("fixture sintético declarado como tal y versionado en tests/fixtures", "SINTÉTICO" in f["_aviso"] and EP.FIX.endswith("coordinador_estado_prueba.json"))
check("fixture sin estado operativo privado: sin rutas, correos, URLs ni valores con forma de clave", not re.search(r"(/home/|/root/|@[\w.-]+\.\w+|https?://|(api[_-]?key|secret|token)\w*\W{1,4}[A-Za-z0-9_\-]{12,})", raw, re.I))
claves = {o["clave"] for o in f["objetivos"] if o.get("tipo") == "dev"}
check("fixture: V7-01..V7-07 y V1-01..V1-14", claves == {"V7-%02d" % i for i in range(1, 8)} | {"V1-%02d" % i for i in range(1, 15)})
d = EP.usar(C); e = C.estado(); check("usar(): el coordinador lee el fixture desde un directorio temporal (no AUTONOMIA/ real)", C.F_EST.startswith(d) and len(e["objetivos"]) == len(f["objetivos"]) and d != os.path.join(ROOT, "AUTONOMIA"))
t1 = open(IV.generar(os.path.join(d, "i70.md")), encoding="utf-8").read(); t2 = open(I1.generar(os.path.join(d, "i100.md")), encoding="utf-8").read()
dev = [o for o in e["objetivos"] if o.get("tipo") == "dev" and o["clave"].startswith("V7-")]
check("informes generados desde el fixture reflejan el estado de cada objetivo", all(re.search(r"\| %s \| %s \|" % (o["clave"], o["estado"]), t1) for o in dev))
# estado inválido: un objetivo no HECHO → el informe lo refleja y la comprobación de 'HECHO' lo detectaría
g = copy.deepcopy(f)
for o in g["objetivos"]:
    if o.get("clave") == "V7-03": o["estado"] = "FALLA"
json.dump(g, open(C.F_EST, "w"), ensure_ascii=False); t3 = open(IV.generar(os.path.join(d, "i70b.md")), encoding="utf-8").read()
check("estado inválido (V7-03 = FALLA) NO se oculta: el informe lo refleja y V7-03 deja de constar HECHO", re.search(r"\| V7-03 \| FALLA \|", t3) and not re.search(r"\| V7-03 \| HECHO \|", t3))
# estado ausente: sin fichero el coordinador devuelve estado vacío y las pruebas de entrega fallarían (no inventa objetivos)
os.remove(C.F_EST); e0 = C.estado(); check("estado AUSENTE: el coordinador no inventa objetivos V7/V1 (las pruebas de entrega fallarían, no pasarían en falso)", not [o for o in e0["objetivos"] if str(o.get("clave", "")).startswith(("V7-", "V1-"))])
check("el fixture versionado no se modificó durante la prueba", open(EP.FIX, encoding="utf-8").read() == raw)
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
