"""Prueba del benchmarking ACTIVCORE: coherencia de datos y economía. Sin red."""
import os, sys, json, subprocess
R = []
def check(n, ok): print(("OK  " if ok else "FAIL"), n); R.append(bool(ok))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
D = os.path.join(ROOT, "benchmarking", "activcore"); sys.path.insert(0, D); sys.path.insert(0, ROOT)
import generar as G
comp = G.competidores()
check("pesos del índice suman 1", abs(sum(w for _, w in G.PESOS) - 1) < 1e-9)
check("índice entre 0 y 100 y nivel A solo con ≥80", all(0 <= c["indice_equivalencia"] <= 100 for c in comp) and all(c["indice_equivalencia"] >= 80 for c in comp if c["nivel"].startswith("A")))
check("cuatro mercados cubiertos y ids únicos", {c["pais"] for c in comp} == {"ES", "FR", "DE", "IT"} and len({c["id"] for c in comp}) == len(comp))
import json as _j
KE = _j.load(open(os.path.join(D, "keepa_busqueda_20261129.json"), encoding="utf-8"))["filas"]; KA = {k["asin"] for k in KE}
check("ASIN solo si procede de la captura de Keepa; BSR y ventas siguen NO DISPONIBLES (la insignia no es venta)", all(set(a.strip() for a in c["asin"].split(",")) <= KA | {"NO DISPONIBLE"} for c in comp) and all(c["bsr"] == "NO DISPONIBLE" and c["ventas_estimadas"] == "NO DISPONIBLE" for c in comp) and any(c["asin"] != "NO DISPONIBLE" for c in comp))
check("captura Keepa: 4 países, ASIN de 10 caracteres, fecha y estado en cada fila, precio/100 ml coherente", {k["pais"] for k in KE} == {"ES", "FR", "DE", "IT"} and all(len(k["asin"]) == 10 and k["fecha_consulta"] and k["estado"].startswith("REAL") for k in KE) and all(k["precio_por_100ml"] is None or abs(k["precio_por_100ml"] - k["precio_ref_eur"] / k["volumen_ml_total"] * 100) < 0.01 for k in KE))
check("cada fila con URL https y fecha de consulta", all(c["url_fuente"].startswith("https://") and c["fecha_consulta"] for c in comp))
check("precio de ficha externa solo con fuente; nunca presentado como precio Amazon", all((c["precio_eur"] is None) or (c["precio_fuente"] and "NO es precio Amazon" in c["precio_estado"]) for c in comp))
e = G.eco("ES", 1, 49.9, 0.0)
check("ES 49,90 € lote 1 TACoS 0: neta 41,24 y contribución 15,40", e["precio_neto_sin_iva"] == 41.24 and e["contribucion_antes_ads_ud"] == 15.40)
check("ES TACoS 10 %: 11,28", G.eco("ES", 1, 49.9, .10)["contribucion_tras_ads_ud"] == 11.28)
ec = G.economia()
check("rejilla completa 4×2×6×6 y FR/DE/IT rotulados como techo, no contribución", len(ec) == 288 and all("TECHO" in x["alcance"] for x in ec if x["pais"] != "ES") and all("COMPLETA" in x["alcance"] for x in ec if x["pais"] == "ES"))
check("IVA por país aplicado (venta neta distinta)", len({x["venta_neta"] for x in ec if x["pvp_con_iva"] == 49.9}) == 4)
mn = [m for m in G.minimos(ec) if m["pais"] == "ES" and m["lote"] == 1 and m["tacos"] == .10]
check("PVP mínimo ES para 10 €/ud con TACoS 10 % = 47,80", [m["pvp_minimo_con_iva"] for m in mn if m["objetivo_contribucion_ud"] == 10] == [47.8])
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
