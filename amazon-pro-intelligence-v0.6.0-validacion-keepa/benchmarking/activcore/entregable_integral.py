"""Entregable integral ACTIVCORE ES/FR/DE/IT: ranking de mercados con confianza, escenarios 30/90/180/365, economía EFN (motor precios_eu), matriz de cobertura, resumen ejecutivo.
Solo usa datos ya recogidos (Keepa web de lectura 29/11, fabricante/minoristas) y el motor precios_eu del candidato. Sin red, sin gasto. Todo supuesto va rotulado HIPÓTESIS."""
import csv, json, math, os, re, sys
from statistics import median
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import precios_eu_copia as P
PAISES = ("ES", "FR", "DE", "IT"); PVP = 49.90; COSTE = 12.55
cl = list(csv.DictReader(open(os.path.join(HERE, "clasificacion_fichas.csv"), encoding="utf-8")))
kh = json.load(open(os.path.join(HERE, "keepa_historicos_20261129.json"), encoding="utf-8"))["filas"]
def piso(s):
    m = re.match(r"\s*(\d+)\s*([kK]?)\+?", str(s or "")); return (int(m.group(1)) * (1000 if m.group(2) else 1)) if m else None
rows = []
for p in PAISES:
    a = [r for r in cl if r["pais"] == p and r["nivel_provisional"].startswith("A") and r["precio_por_100ml"] not in ("", "None")]
    med = median(float(r["precio_por_100ml"]) for r in a) if a else None
    k = [r for r in kh if r["pais"] == p]; pisos = [piso(r["comprados_mes_pasado_insignia"]) for r in k]; pisos = [x for x in pisos if x]
    an = P.anatomia(p, PVP, COSTE, "EFN_ES", "alta", "alto", 0.10, ventas_mes=100); an_b = P.anatomia(p, PVP, COSTE, "EFN_ES", "alta", "bajo", 0.10, ventas_mes=100)
    rows.append({"pais": p, "fichas_A_con_precio_100ml": len(a), "mediana_eur_100ml_directos": round(med, 2) if med else None, "ratio_activcore_vs_mediana": round(PVP / med, 2) if med else None,
                 "fichas_keepa": len(k), "fichas_con_insignia": len(pisos), "demanda_suelo_insignias_uds_mes": sum(pisos),
                 "contribucion_ud_efn_alto": an["contribucion_ud"], "contribucion_ud_efn_bajo": an_b["contribucion_ud"], "iva": float(P.IVA[p])})
def norm(v, lo, hi): return 0.0 if hi == lo else (v - lo) / (hi - lo)
cs = [r["contribucion_ud_efn_alto"] for r in rows]; ds = [r["demanda_suelo_insignias_uds_mes"] for r in rows]
for r in rows:
    pos = max(0.0, 1 - abs(r["ratio_activcore_vs_mediana"] - 1)) if r["ratio_activcore_vs_mediana"] else 0   # 1 = PVP igual a la mediana de directos
    r["score"] = round(100 * (0.40 * norm(r["contribucion_ud_efn_alto"], min(cs), max(cs)) + 0.30 * norm(r["demanda_suelo_insignias_uds_mes"], min(ds), max(ds)) + 0.30 * pos), 1)
    n = r["fichas_A_con_precio_100ml"] + r["fichas_con_insignia"]
    r["confianza"] = "MEDIA-BAJA" if n >= 20 else "BAJA"; r["pesos"] = "40 % contribución/ud EFN · 30 % demanda (suelo de insignias) · 30 % posición de precio — HIPÓTESIS del analista"
rows.sort(key=lambda r: -r["score"])
for i, r in enumerate(rows, 1): r["rango"] = i
with open(os.path.join(HERE, "ranking_mercados.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
# escenarios (HIPÓTESIS de ventas): uds/mes alcanzadas en régimen, rampa lineal 3 meses, reparto 50/20/20/10 y TACoS
ESC = {"conservador": (30, 0.20), "base": (60, 0.15), "optimista": (120, 0.12)}; PES = {"ES": 5, "FR": 2, "DE": 2, "IT": 1}
def mes(k, U): return U * min(1.0, k / 3.0)
out = []
for nombre, (U, tac) in ESC.items():
    for dias in (30, 90, 180, 365):
        m = max(1, round(dias / 30)); uds = 0.0; contrib = 0.0
        for k in range(1, m + 1):
            u = mes(k, U); uds += u
            if u > 0: contrib += P.reparto_efn(u, PES, PVP, COSTE, tacos=tac)["contribucion_total"]
        stock = math.ceil(uds / 200) * 200
        out.append({"escenario": nombre, "horizonte_dias": dias, "uds_mes_en_regimen": U, "tacos": tac, "uds_acumuladas": round(uds), "contribucion_acumulada_eur": round(contrib),
                    "capital_inventario_acumulado_eur": round(stock * COSTE), "estado": "HIPÓTESIS (ventas, rampa de 3 meses, reparto 50/20/20/10 y TACoS supuestos; tarifas ES/FR/IT locales POR CONFIRMAR)"})
with open(os.path.join(HERE, "escenarios_30_90_180_365.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
json.dump({"ranking": rows, "escenarios": out, "fecha": "2026-11-29"}, open(os.path.join(HERE, "matrices_mercado.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps([(r["pais"], r["score"], r["confianza"], r["demanda_suelo_insignias_uds_mes"], r["ratio_activcore_vs_mediana"], r["contribucion_ud_efn_alto"]) for r in rows], ensure_ascii=False))
for o in out: print(o["escenario"], o["horizonte_dias"], o["uds_acumuladas"], o["contribucion_acumulada_eur"], o["capital_inventario_acumulado_eur"])
