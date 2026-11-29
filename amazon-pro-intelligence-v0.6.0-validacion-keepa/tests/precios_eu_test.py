"""Motor de precios EU: comisión por tramos, cascada, EFN vs local, PVP mínimo, frontera/óptimo, reparto 200 uds, escalabilidad."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from decimal import Decimal as D
from backend import precios_eu as P
R = []
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
check("comisión Belleza: ≤10 € → 8 % (mín 0,30); >10 € → 15 % sobre precio con IVA", P.comision(10)[0] == D("0.80") and P.comision(3)[0] == D("0.30") and P.comision(10.01)[1] == D("0.15") and P.comision(49.90)[0] == D("7.49"), (P.comision(10), P.comision(3), P.comision(49.9)))
a = P.anatomia("ES", 49.90, 12.55, "EFN_ES", "alta", "bajo", D("0.10"), 100)
suma = a["venta_neta"] - a["comision_amazon"] - a["fba_o_efn"] - a["recargo_combustible"] - a["almacenamiento"] - a["coste_producto"] - a["entrada_preparacion"] - a["provisiones"] - a["plan_prorrateado"] - a["publicidad"]
check("cascada ES: neta = PVP/1,21 y la contribución cierra con las partidas (±0,02)", abs(a["venta_neta"] - 41.24) < 0.01 and abs(suma - a["contribucion_ud"]) < 0.03, (a, suma))
check("EFN ES→FR/IT = 8,26 y ES→DE = 8,52 (temporada alta); ES→ES usa tarifa local (no EFN)", P.fee_logistica("FR", "EFN_ES", "alta", "bajo") == D("8.26") and P.fee_logistica("DE", "EFN_ES", "alta", "bajo") == D("8.52") and P.fee_logistica("ES", "EFN_ES", "alta", "bajo") == D("3.67"))
check("recargo combustible 2 % de la tarifa logística", abs(a["recargo_combustible"] - round(a["fba_o_efn"] * 0.02, 2)) < 0.011)
check("tarifa alta ≤ tarifa baja en contribución (rango nunca se invierte)", all(P.anatomia(p, 49.9, 12.55, nivel="alto")["contribucion_ud"] <= P.anatomia(p, 49.9, 12.55, nivel="bajo")["contribucion_ud"] for p in P.PAISES))
check("con EFN, FR/IT/DE contribuyen menos que ES al mismo PVP (EFN cuesta más que la local ES)", all(P.anatomia(p, 49.9, 12.55)["contribucion_ud"] < P.anatomia("ES", 49.9, 12.55)["contribucion_ud"] for p in ("FR", "IT", "DE")))
m = [P.pvp_minimo(o, "ES", 12.55, tacos=D("0.10")) for o in (10, 15, 18, 20)]
check("PVP mínimo crece con el objetivo €/ud y alcanza el objetivo", all(m[i] < m[i + 1] for i in range(3)) and P.anatomia("ES", m[0], 12.55)["contribucion_ud"] >= 10, m)
f = P.precio_optimo("ES", 12.55)
check("sin elasticidad NO se declara óptimo (solo frontera creciente)", f["optimo"] is None and f["frontera"][-1]["contribucion_ud"] > f["frontera"][0]["contribucion_ud"] and "FRONTERA" in f["estado"])
g = P.precio_optimo("ES", 12.55, pvps=[D(x) for x in range(30, 81)], elasticidad=-2.0)
check("con elasticidad supuesta (−2) hay óptimo interior y se rotula HIPÓTESIS", g["optimo"] and 30 < g["optimo"]["pvp"] < 80 and "HIPÓTESIS" in g["estado"], g["optimo"])
h = P.precio_optimo("ES", 12.55, pvps=[D(x) for x in range(30, 81)], elasticidad=-2.0, contrib_min_ud=15)
check("restricción de contribución mínima 15 €/ud respetada", h["optimo"] and h["optimo"]["contribucion_ud"] >= 15, h["optimo"])
r = P.reparto_efn(200, {"ES": 1, "FR": 1, "DE": 1, "IT": 1}, 49.90, 12.55)
check("200 uds EFN repartidas 25 % c/u: unidades suman 200, capital = 2.510 €", abs(sum(v["unidades"] for v in r["paises"].values()) - 200) < 0.05 and r["capital_inventario"] == 2510.0, r)
solo = P.reparto_efn(200, {"ES": 1, "FR": 0, "DE": 0, "IT": 0}, 49.90, 12.55)
check("todo a España > reparto uniforme en contribución total (EFN penaliza FR/DE/IT)", solo["contribucion_total"] > r["contribucion_total"])
e = P.efn_vs_paneu("DE", 49.90, 12.55, cuota_fija_mes=300)
check("Pan-EU ahorra por unidad en DE (tarifa local < EFN) y da punto de equilibrio con coste fijo dado", e["alto"]["ahorro_ud"] > 3 and e["alto"]["equilibrio_uds_mes"] and "NO DISPONIBLE" in P.efn_vs_paneu("DE", 49.9, 12.55)["cuota_fija_mes"], e)
rc = P.rotacion_capital(200, 100, 12.55, 8.0)
check("rotación: 200 uds a 100/mes = 60 días de cobertura; capital 2.510 €", rc["cobertura_dias"] == 60.0 and rc["capital_inmovilizado"] == 2510.0 and "HIPÓTESIS" in rc["estado"], rc)
s = [P.escalabilidad(n, 100, 49.90, 12.55) for n in (1, 6, 20, 40)]
check("escalabilidad: plan/producto cae (39→0,98 €), capital lineal (2.510→100.400 €), contribución por producto crece al diluir el plan", [x["plan_por_producto_mes"] for x in s] == sorted([x["plan_por_producto_mes"] for x in s], reverse=True) and s[3]["capital_inventario"] == 100400.0 and s[0]["capital_inventario"] == 2510.0 and s[3]["contribucion_por_producto_mes"] > s[0]["contribucion_por_producto_mes"], s)
check("PVP ≤ umbral FBA bajo precio marca aviso (fuera de alcance de la tabla)", P.anatomia("ES", 11.0, 3)["aviso_precio_bajo"] and not P.anatomia("ES", 49.9, 12.55)["aviso_precio_bajo"])

# --- Correcciones de auditoría 7255268539: plan de cuenta único, TACoS explícito, validación de entradas
check("reparto 4 países: el plan de 39 €/mes se descuenta UNA vez (no 156 €)", abs(r["contribucion_antes_plan"] - r["contribucion_total"] - 39.0) < 0.011 and r["plan_cuenta_mes"] == 39.0, r)
suma = sum(v["contribucion_total_sin_plan"] for v in r["paises"].values()); check("suma de contribuciones por país − plan = total (coherencia de costes)", abs(suma - 39.0 - r["contribucion_total"]) < 0.05)
un = P.reparto_efn(200, {"ES": 1, "FR": 1, "DE": 1, "IT": 1}, 49.90, 12.55, tacos=0.0); con = P.reparto_efn(200, {"ES": 1, "FR": 1, "DE": 1, "IT": 1}, 49.90, 12.55, tacos=0.10)
neto_tot = sum(v["unidades"] * 49.90 / (1 + float(P.IVA[k])) for k, v in con["paises"].items())
check("TACoS = % de ventas NETAS sin IVA: la diferencia 0 % vs 10 % es el 10 % de la venta neta total", abs((un["contribucion_total"] - con["contribucion_total"]) - 0.10 * float(neto_tot)) < 1.5 and con["tacos_base"] == "ventas netas sin IVA")
def falla(f, *a, **k):
    try: f(*a, **k); return False
    except ValueError: return True
W = {"ES": 1, "FR": 1, "DE": 1, "IT": 1}
check("entradas inválidas rechazadas: unidades 0/negativas, pesos negativos o suma 0, país desconocido, PVP ≤ 0, coste negativo, TACoS fuera de [0,1)",
      all([falla(P.reparto_efn, 0, W, 49.9, 12.55), falla(P.reparto_efn, -5, W, 49.9, 12.55), falla(P.reparto_efn, 200, {"ES": -1, "FR": 2, "DE": 0, "IT": 0}, 49.9, 12.55),
           falla(P.reparto_efn, 200, {"ES": 0, "FR": 0, "DE": 0, "IT": 0}, 49.9, 12.55), falla(P.reparto_efn, 200, {"XX": 1}, 49.9, 12.55), falla(P.reparto_efn, 200, W, 0, 12.55),
           falla(P.reparto_efn, 200, W, 49.9, -1), falla(P.reparto_efn, 200, W, 49.9, 12.55, tacos=1.2), falla(P.escalabilidad, 0, 100, 49.9, 12.55), falla(P.escalabilidad, 6, 0, 49.9, 12.55)]))
sc = P.escalabilidad(6, 100, 49.90, 12.55); sc1 = P.escalabilidad(1, 100, 49.90, 12.55)
check("escalabilidad: el plan de 39 € es único para la cuenta (plan/producto = 39/n)", sc["plan_por_producto_mes"] == 6.5 and sc1["plan_por_producto_mes"] == 39.0)
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
