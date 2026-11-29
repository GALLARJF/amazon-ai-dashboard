"""Clasificación por ficha (reproducible, sin red). Nivel y segmento = HIPÓTESIS del analista, pendientes de INCI/claims verificados."""
import json, csv, os
D = os.path.dirname(os.path.abspath(__file__))
def L(f):
    d = json.load(open(os.path.join(D, f))); return d.get("filas", d)
# (marca/clave en título) -> (nivel, segmento, justificación)
R = [
 ("Elvive", "B", "masivo", "Gran distribución (6–12 €): mismo formato leave-on pero posicionamiento, público y coste/ml distintos; sin equivalencia funcional probada. NO válido para argumentar bajada de PVP."),
 ("Pantene", "B", "masivo", "Gran distribución (≈10 €): leave-on anticaída de marca masiva; no comparable en posicionamiento/precio. NO válido para argumentar bajada de PVP."),
 ("John Frieda", "B", "masivo", "Gran distribución (≈13 €): serum capilar de volumen/densidad masivo; indirecto."),
 ("ManCave", "B", "masivo", "Nicho masculino low-cost (cafeína): activo comparable pero público/precio distintos; indirecto."),
 ("Alpecin", "B", "masivo", "Tónico con cafeína (leave-on) de gran consumo, formato 2×200 ml; activo afín, posicionamiento masivo; indirecto."),
 ("Plantur", "B", "masivo", "Booster de gran consumo orientado a cabello largo (no caída); indirecto."),
 ("Nutritive 8H", "C", "sustitutivo", "Sérum nutritivo para puntas/cabello (no cuero cabelludo ni caída): sustituto, no competidor."),
 ("Kérastase", "A?", "premium", "Sérum leave-on anticaída premium de salón/farmacia (35–46 €/90 ml): referencia de precio plausible. A confirmar con INCI y público."),
 ("Caudalie", "A?", "premium", "Sérum capilar anticaída premium (≈34 €/50 ml): leave-on cuero cabelludo; A confirmar con INCI."),
 ("Vichy", "A?", "dermo", "Dermocosmética farmacia (Aminexil Clinical, ≈36 €): leave-on anticaída; A confirmar INCI/claims."),
 ("Klorane", "A?", "dermo", "Dermocosmética farmacia (quinina/acelerador, 36–43 €): leave-on anticaída; A confirmar."),
 ("Eucerin", "A?", "dermo", "Dermocosmética (quinina, ≈51 €/100 ml): leave-on anticaída; A confirmar."),
 ("Uriage", "A?", "dermo", "Dermocosmética farmacia (21–23 €/100 ml): leave-on anticaída intensivo; A confirmar."),
 ("Nioxin", "A?", "premium", "Gama profesional P&G (26–53 €): sérums leave-on densidad/anticaída (Night Density Rescue = referencia histórica). A confirmar INCI."),
 ("Aminexil", "A?", "premium", "L'Oréal Pro/Redken Aminexil Advanced (33–41 €): tratamiento anticaída profesional en ampollas/sérum; aclarado y pauta a verificar (ampollas ≠ formato frasco)."),
 ("Redken", "A?", "premium", "Redken Aminexil (≈40 €/60 ml, ampollas): ver Aminexil; formato/pauta distintos a verificar."),
 ("Ordinary", "A?", "premium", "Multi-Peptide Hair Density (20–25 €/60 ml): leave-on cuero cabelludo, posicionamiento 'activo accesible' DTC; A confirmar INCI/evidencia."),
 ("Bio-Pilixin", "A?", "nicho", "Sérum capilar de nicho (40–65 €/100 ml, ES/DE/IT): leave-on; claims y evidencia por verificar; ficha ES con tamaño inconsistente."),
 ("INKEY", "A?", "premium", "Caffeine Stimulating Scalp Treatment: leave-on cafeína, activo más afín a ACTIVCORE; precio no capturado."),
 ("Hair Biolabs", "A?", "nicho", "Sérum anticaída de marca especializada (≈28 €/60 ml): leave-on; A confirmar."),
 ("Panthrix", "A?", "nicho", "Sérum con Redensyl (≈28 €/100 ml): leave-on anticaída; A confirmar."),
 ("Wella", "B", "profesional", "SP Balance Scalp Energy (≈20 €): sérum de cuero cabelludo salón, enfoque equilibrio/energía; indirecto."),
]
def clasif(t):
    for k, n, s, j in R:
        if k.lower() in t.lower(): return n, s, j
    return "POR CLASIFICAR", "", "Sin regla: revisar a mano."
rows = []; seen = set()
for f in ("keepa_busqueda_20261129.json", "keepa_historicos_20261129.json"):
    for r in L(f):
        k = (r["pais"], r["asin"])
        if k in seen: continue
        seen.add(k)
        n, s, j = clasif(r["titulo"])
        rows.append({"pais": r["pais"], "asin": r["asin"], "titulo": r["titulo"], "precio_ref_eur": r.get("precio_ref_eur"), "precio_por_100ml": r.get("precio_por_100ml"),
          "nivel_provisional": n, "segmento": s, "justificacion": j,
          "valido_argumento_precio_premium": "NO" if s in ("masivo", "sustitutivo") else "SOLO tras verificar INCI/claims",
          "estado": "HIPÓTESIS (clasificación del analista; sin INCI verificado)"})
json.dump(rows, open(os.path.join(D, "clasificacion_fichas.json"), "w"), ensure_ascii=False, indent=1)
with open(os.path.join(D, "clasificacion_fichas.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
from collections import Counter
print(len(rows), Counter(r["nivel_provisional"] for r in rows), Counter(r["segmento"] for r in rows))
print([r["titulo"] for r in rows if r["nivel_provisional"] == "POR CLASIFICAR"])
