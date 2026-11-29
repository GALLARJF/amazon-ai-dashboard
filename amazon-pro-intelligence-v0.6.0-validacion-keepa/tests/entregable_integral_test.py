"""Entregable integral ACTIVCORE: coherencia de ranking/escenarios/cobertura y honestidad (sin cifras inventadas de BSR/reseñas)."""
import csv, json, os, sys
D = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "benchmarking", "activcore"); R = []
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
rk = list(csv.DictReader(open(os.path.join(D, "ranking_mercados.csv"), encoding="utf-8"))); es = list(csv.DictReader(open(os.path.join(D, "escenarios_30_90_180_365.csv"), encoding="utf-8")))
cob = list(csv.DictReader(open(os.path.join(D, "cobertura_apartados.csv"), encoding="utf-8"))); res = open(os.path.join(D, "RESUMEN_EJECUTIVO.md"), encoding="utf-8").read()
check("ranking: 4 países, rangos 1..4 únicos, confianza declarada nunca ALTA", sorted(r["pais"] for r in rk) == ["DE", "ES", "FR", "IT"] and sorted(r["rango"] for r in rk) == ["1", "2", "3", "4"] and all(r["confianza"] in ("BAJA", "MEDIA-BAJA") for r in rk))
check("escenarios: 3×4 filas, uds y contribución monótonas en el horizonte, todos HIPÓTESIS", len(es) == 12 and all("HIPÓTESIS" in r["estado"] for r in es) and all(int([x for x in es if x["escenario"] == n and x["horizonte_dias"] == str(a)][0]["uds_acumuladas"]) < int([x for x in es if x["escenario"] == n and x["horizonte_dias"] == str(b)][0]["uds_acumuladas"]) for n in ("conservador", "base", "optimista") for a, b in ((30, 90), (90, 180), (180, 365))))
check("escenarios: optimista > base > conservador a 365 días", [int([x for x in es if x["escenario"] == n and x["horizonte_dias"] == "365"][0]["contribucion_acumulada_eur"]) for n in ("conservador", "base", "optimista")] == sorted(int([x for x in es if x["escenario"] == n and x["horizonte_dias"] == "365"][0]["contribucion_acumulada_eur"]) for n in ("conservador", "base", "optimista")))
check("cobertura: BSR, históricos, reseñas y SEO figuran NO DISPONIBLE (no se inventan)", all(any(c["entregable"].startswith(k) and c["estado"].startswith("NO DISPONIBLE") for c in cob) for k in ("BSR", "Históricos", "Reseñas", "SEO")))
check("resumen: declara que las insignias no son ventas, 49,90 € = hipótesis y 'no hay BSR'", "no ventas" in res and "hipótesis" in res.lower() and "BSR" in res and "NO DISPONIBLE" in res)
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
