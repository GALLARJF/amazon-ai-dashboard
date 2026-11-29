"""Genera las tablas de la estrategia EFN-200 uds, anatomía por país, PVP mínimo, escalabilidad y distribución. Sin red. Ejecutar desde la raíz de la app."""
import csv, json, os, sys
from decimal import Decimal as D
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))); sys.path.insert(0, ROOT)
from backend import precios_eu as P
OUT = os.path.dirname(os.path.abspath(__file__)); COSTE = {1: 12.55, 2: 8.99}
def w(name, rows):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
an = []
for lote in (1, 2):
    for p in P.PAISES:
        for nivel in ("bajo", "alto"):
            a = P.anatomia(p, 49.90, COSTE[lote], "EFN_ES", "alta", nivel, D("0.10"), 100); a.update(lote=lote); an.append(a)
w("anatomia_pais_pvp4990.csv", an)
mn = []
for lote in (1, 2):
    for p in P.PAISES:
        for t in (0, 0.10, 0.20):
            for nivel in ("bajo", "alto"):
                mn.append({"lote": lote, "pais": p, "tacos": t, "nivel_tarifa": nivel, **{f"pvp_min_{o}": P.pvp_minimo(o, p, COSTE[lote], tacos=D(str(t)), nivel=nivel) for o in (10, 15, 18, 20)}})
w("pvp_minimo_por_pais.csv", mn)
esc = {"ES_solo": {"ES": 1, "FR": 0, "DE": 0, "IT": 0}, "uniforme_25": {"ES": 1, "FR": 1, "DE": 1, "IT": 1}, "ES_50_resto_50": {"ES": 5, "FR": 2, "DE": 2, "IT": 1}}
efn = [{"escenario": k, "nivel_tarifa": n, "lote": 1, **{kk: vv for kk, vv in P.reparto_efn(200, pes, 49.90, 12.55, nivel=n).items() if kk != "paises"}, **{f"{p}_uds": P.reparto_efn(200, pes, 49.90, 12.55, nivel=n)["paises"][p]["unidades"] for p in P.PAISES}} for k, pes in esc.items() for n in ("bajo", "alto")]
w("efn_200_unidades.csv", efn)
dist = []
for p in ("FR", "DE", "IT"):
    for fijo in (100, 300, 600):
        e = P.efn_vs_paneu(p, 49.90, 12.55, cuota_fija_mes=fijo); dist.append({"pais": p, "coste_fijo_mes_ESCENARIO": fijo, "ahorro_ud_bajo": e["bajo"]["ahorro_ud"], "ahorro_ud_alto": e["alto"]["ahorro_ud"], "equilibrio_uds_mes_alto": e["alto"]["equilibrio_uds_mes"], "equilibrio_uds_mes_bajo": e["bajo"]["equilibrio_uds_mes"]})
w("efn_vs_paneu.csv", dist)
rot = [{"ventas_mes": v, "stock": s, **P.rotacion_capital(s, v, 12.55, P.anatomia("ES", 49.9, 12.55)["contribucion_ud"])} for v in (30, 60, 100, 200) for s in (200,)]
w("rotacion_capital_200.csv", rot)
sc = [{"uds_mes_producto": u, **P.escalabilidad(n, u, 49.90, 12.55)} for u in (30, 100) for n in (1, 6, 20, 40)]
w("escalabilidad.csv", sc)
opt = {pais: P.precio_optimo(pais, 12.55, pvps=[D(x) for x in range(30, 81)], elasticidad=e, contrib_min_ud=10) for pais in P.PAISES for e in (-1.5, -2.5)}
json.dump({"tarifas_estado": {k: {kk: (str(vv) if not isinstance(vv, (dict, tuple, list)) else str(vv)) for kk, vv in v.items() if kk in ("estado", "fuente", "nota")} for k, v in P.TARIFAS.items()}}, open(os.path.join(OUT, "tarifas_estado.json"), "w"), ensure_ascii=False, indent=1)
o = [{"pais": k[0] if isinstance(k, tuple) else k, "elasticidad": e, "pvp_optimo": v["optimo"]["pvp"] if v["optimo"] else None, "contrib_ud": v["optimo"]["contribucion_ud"] if v["optimo"] else None, "estado": v["estado"]} for e in (-1.5, -2.5) for k, v in ((pa, P.precio_optimo(pa, 12.55, pvps=[D(x) for x in range(30, 81)], elasticidad=e, contrib_min_ud=10)) for pa in P.PAISES)]
w("precio_optimo_hipotesis.csv", o)
print(len(an), len(mn), len(efn), len(dist), len(rot), len(sc), len(o))
