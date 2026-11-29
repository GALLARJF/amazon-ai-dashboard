"""Benchmarking ACTIVCORE V2.0 — generador reproducible (SIN RED, SIN GASTO, SIN KEEPA).
Entrada: datos recogidos de fuentes públicas el 2026-11-29 (URL por fila). Salida: competidores.csv/json, economia_*.csv/json.
Las puntuaciones de equivalencia son HIPÓTESIS del analista a partir de fichas públicas; no son datos de mercado."""
import csv, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from backend import comercial as C
FECHA = "2026-11-29"
PESOS = (("formato_sin_aclarado", .25), ("necesidad_cosmetica", .25), ("publico", .15), ("activos", .15), ("posicionamiento", .10), ("frecuencia_uso", .10))
# país, id, marca, producto, ml, precio €, fuente del precio, url, activos declarados, (6 puntuaciones), cumple_requisitos(tópico, sin aclarado, cuero cabelludo), nota
K = "Kérastase"
FILAS = [
 ("ES","ES-01",K,"Genesis Sérum Anti-Chute Fortifiant",None,28.00,"Sephora.es (formato no indicado en la ficha)","https://www.sephora.es/p/genesis---serum-fortifiant-anti-chute-790012.html","aminexil, jengibre, cafeína (según prensa/ficha)",(95,90,85,85,90,90),True,"Referencia histórica de la infografía. Precio Amazon.es de la infografía (44,40 €) NO verificado hoy."),
 ("ES","ES-02","Caudalie","Sérum Capilar Anticaída",50,None,"","https://farmaciajimenez.com/nuestras-marcas/caudalie/caudalie-serum-capilar-anticaida-50-ml","no detallados en la fuente consultada",(95,85,80,60,85,90),True,"Textura acuosa no grasa, diario, sin aclarado."),
 ("ES","ES-03","L'Oréal Elvive","Full Resist Sérum Anti-caída",None,None,"","https://loreal-paris.es/elvive/full-resist/serum-anti-caida","cafeína (ficha oficial)",(90,85,80,75,40,85),True,"Mass market; aplicación por secciones en raíz, sin aclarar."),
 ("ES","ES-04","Klorane","Sérum Anticaída Quinina (sin aclarado)",None,None,"","https://www.druni.es/serum-anticaida-quinina-klorane-tratamiento-fortalecedor-cabello","quinina",(90,90,80,65,60,85),True,"Claim del fabricante: -67 % caída (no verificado de forma independiente)."),
 ("ES","ES-05","The Inkey List","Caffeine Stimulating Scalp Treatment",150,14.95,"Primor.eu (aparece «no disponible»)","https://www.primor.eu/es_es/the-inkey-list-caffeine-strimulating-scalp-treatment-119612.html","cafeína, Redensyl",(90,85,75,75,25,85),True,"Tratamiento nocturno de bajo precio (≈9,97 €/100 ml)."),
 ("ES","ES-06","Clarins","Le Sérum Hair Therapy Fortificante cuero cabelludo",None,None,"","https://www.druni.es/serum-hair-therapy-clarins","no detallados",(90,85,80,60,85,85),True,"Premium; información limitada."),
 ("ES","ES-07","Pitta","Growth Serum",None,None,"","https://www.sephora.es/p/serum-de-crecimiento-pitta---serum-de-crecimiento-755395.html","no detallados",(85,85,75,50,60,85),True,"Declara test de terceros a 12 semanas (no verificado)."),
 ("FR","FR-01","Uriage","AP-Hair Sérum Intensif Anti-Chute",100,None,"","https://www.redcare-pharmacie.fr/beaute/BE04960357/informations-legales/garantie/","caféine, niacinamide, panthénol, vitaminas",(90,85,80,85,60,85),True,"Spray 1–2 veces/día, sin aclarado (farmacia)."),
 ("FR","FR-02","Lazartigue","Thicker Sérum Cheveux Anti-Chute",None,None,"","https://www.galerieslafayette.com/p/anti-chute-thicker+serum+cheveux+anti-chute-lazartigue/95581573/378","no detallados",(95,85,80,60,75,85),True,"Pipeta, 4 zonas, sin aclarado."),
 ("FR","FR-03","Christophe Robin","Fortifying Scalp Serum Amaranth Peptides",None,None,"","https://www.notino.fr/christophe-robin/fortifying-scalp-serum-with-amaranth-peptides-serum-fortifiant-cheveux-et-cuir-chevelu/p-16385089/","ácido hialurónico, cafeína, péptidos de amaranto",(90,85,80,75,80,85),True,"Spray (7 pulsaciones por lado), diario."),
 ("FR","FR-04","Nioxin","Anti-Hair Loss Serum (sérum de jour)",None,None,"","https://www.notino.fr/nioxin/anti-hair-loss-serum-serum-de-jour-anti-chute/p-16273515/","cafeína, niacinamida",(90,85,80,85,70,85),True,"Posible equivalente actual de «Night Density Rescue» de la infografía: NO verificado."),
 ("FR","FR-05","[My] / Miye","Sérum Cheveux Densifiant Anti-Chute",100,None,"","https://www.easypara.fr/my-serum-cheveux-densifiant-anti-chute-100ml-miye.html","cafeína, péptidos, ginseng rojo",(90,85,75,75,50,85),True,"Un frasco = 1 mes según la ficha."),
 ("FR","FR-06","Biopousse","Sérum Café Pousse",100,None,"","https://www.easypara.fr/biopousse-serum-cafe-pousse-100ml.html","extracto de café, aceites",(85,80,70,60,50,80),True,"Textura oleosa ligera."),
 ("FR","FR-07","The Inkey List","Caffeine Stimulating Scalp Treatment",150,16.00,"Sephora.fr","https://www.sephora.fr/p/caffeine-stimulating-scalp-treatment-P10020758.html","cafeína 1 %, Redensyl 1 %, betaína 1 %",(90,85,75,75,25,85),True,"10,67 €/100 ml."),
 ("DE","DE-01","Hairlust","Grow Perfect Hair Growth Serum",100,None,"","https://lyko.com/de/hairlust/hairlust-grow-perfect-hair-growth-serum-100-ml","cafeína, biotina + 4 activos patentados",(95,85,80,80,60,85),True,"5–15 gotas/día, leave-in."),
 ("DE","DE-02","John Frieda","Scalp Serum PROfiller+ Hair Growth",50,None,"","https://www.dm.de/p/d/3058360/john-frieda-scalp-serum-profiller-hair-growth","Capixyl, biotina, hialurónico, cafeína",(90,85,80,85,55,85),True,"Retail drogería."),
 ("DE","DE-03","Kräutermax","Haarserum Coffein plus",None,None,"","https://www.shop-apotheke.com/beauty/19500260/haarserum-lecithin-coffein.htm","cafeína, lecitina, pantenol, biotina",(95,80,75,65,35,90),True,"Pipeta, 1 vez/día, base hidroalcohólica."),
 ("DE","DE-04","Alpecin","Coffein Liquid / Haar-Tonic Hair Booster",200,None,"","https://www.dm.de/p/d/1040480/","complejo de cafeína",(80,85,70,60,45,90),True,"Tónico leave-on, 1 vez/día; formato y precio muy distintos."),
 ("DE","DE-05","The Inkey List","Caffeine Stimulating Scalp Treatment",150,15.00,"eu.theinkeylist.com (promoción 10,50 € Cyber Weekend)","https://eu.theinkeylist.com/de/products/caffeine-stimulating-scalp-treatment-150ml","cafeína, Redensyl",(90,85,75,75,25,85),True,"Precio habitual 15,00 €."),
 ("IT","IT-01",K,"Genesis Siero Fortificante Anti-Caduta",None,None,"","https://dilei.it/bellezza/kerastase-genesis-siero-fortificante-anti-caduta-offerta-amazon/1795227/amp/","aminexil, jengibre, cafeína",(95,90,85,85,90,90),True,"Medio italiano lo cita en oferta de Amazon.it (precio no verificado)."),
 ("IT","IT-02","Aroma-Zone","Siero Anti-Caduta Peptidi & Estratto di Pisello",None,None,"","https://www.aroma-zone.com/it/product/siero-anti-caduta-per-capelli-peptidi-ed-estratto-di-pisello","péptidos, extracto de guisante, trébol rojo, pantenol",(95,85,80,70,40,90),True,"DTC; 1–2 pipetas/día."),
 ("IT","IT-03","Caudalie","Siero Capelli Anticaduta",50,34.49,"soin-et-nature.com (IVA incl.)","https://www.soin-et-nature.com/it/36011-siero-anticaduta-per-capelli-50-ml-caudalie.html","no detallados",(95,85,80,60,85,90),True,"68,98 €/100 ml."),
 ("IT","IT-04","Annurkap","Advanced Lozione Spray Anticaduta",60,None,"","https://www.tuttofarma.it/trattamenti-anticaduta/228535-annurkap-advanced-lozione-spray-trattamento-anticaduta-con-caffeina-60-ml-8050247802112.html","cafeína, serenoa, ginseng",(85,85,75,75,50,85),True,"Parafarmacia, spray sin aclarado."),
 ("IT","IT-05","The Inkey List","Caffeine Stimulating Scalp Treatment",150,None,"","https://www.sephora.it/p/trattamento-stimolante-del-cuoio-capelluto-alla-caffeina-564546.html","cafeína, Redensyl",(90,85,75,75,25,85),True,"Sin precio en la fuente consultada."),
]
# Nivel C / sustitutivos (solo contexto del consumidor; no entran en medias)
SUST = [("DE","DE-C1","Alpecin","Coffein-Shampoo C1","champú con aclarado","https://www.kaufland.de/product/50722601/"),
        ("IT","IT-C1","Alpecin","Caffeine Shampoo C1","champú con aclarado","https://www.my-personaltrainer.it/bellezza/alpecin-caffeine-shampoo-c1-doppia-confezione-offerta-amazon.html"),
        ("ES","ES-C1","Alpecin","Champú cafeína (n.º 1 anticaída en Amazon.es según contenido patrocinado)","champú con aclarado","https://www.primicias.ec/no-index/shampoo-anticaida-cabello-cafeina-alpecin-130698/"),
        ("FR","FR-C1","Head & Shoulders","DermaXPro soin revitalisant caféine","acondicionador antipelicular sin aclarado (necesidad distinta)","https://www.auchan.fr/head-shoulders-dermaxpro-soin-revitalisant-a-la-cafeine-et-complexe-de-ceramides/pr-C1834666")]
HIST = [("Redken","Aminexil Advanced"),("The Ordinary","Multi-Peptide Serum for Hair Density"),("Bio-Pilixin","Serum"),("Nioxin","Night Density Rescue")]

def score(r): return round(sum(v * w for v, (_, w) in zip(r, PESOS)), 1)
def nivel(s, ok): return "C (no cumple requisitos de formato)" if not ok else ("A (equivalencia alta)" if s >= 80 else "B (indirecto/moderado)" if s >= 65 else "B/C (<65)")

def _keepa():
    f = os.path.join(HERE, "keepa_busqueda_20261129.json")
    d = json.load(open(f, encoding="utf-8"))["filas"] if os.path.isfile(f) else []
    m = {}
    for r in d:
        if r["id_competidor"]: m.setdefault(r["id_competidor"], []).append(r)
    return d, m

def competidores():
    _, KM = _keepa()
    out = []
    for p, i, m, pr, ml, pv, pf, url, act, rt, ok, nota in FILAS:
        s = score(rt)
        out.append({"id": i, "pais": p, "marca": m, "producto": pr, "nivel": nivel(s, ok), "indice_equivalencia": s, "puntuaciones": dict(zip([k for k, _ in PESOS], rt)),
                    "puntuaciones_estado": "HIPÓTESIS (juicio del analista sobre ficha pública)", "formato_ml": ml, "precio_eur": pv, "precio_fuente": pf or None, "precio_por_100ml": round(pv / ml * 100, 2) if pv and ml else None,
                    "precio_estado": "REAL VERIFICADO en la fuente citada (NO es precio Amazon)" if pv else "NO DISPONIBLE", "activos": act, "asin": ", ".join(k["asin"] for k in KM.get(i, [])) or "NO DISPONIBLE", "listing_amazon": ("PRESENTE en Amazon (Keepa búsqueda 2026-11-29)" if KM.get(i) else "NO ENCONTRADO en la búsqueda de Keepa de hoy (no implica que no exista)"), "keepa": KM.get(i, []),
                    "url_fuente": url, "fecha_consulta": FECHA, "periodo": "foto puntual", "metodo": "búsqueda web + ficha pública", "confianza": "alta para ASIN/precio Amazon (Keepa); media-baja para puntuaciones", "bsr": "NO DISPONIBLE", "ventas_estimadas": "NO DISPONIBLE", "nota": nota})
    return out

PVPS = (34.90, 39.90, 44.90, 49.90, 54.90, 59.90); TACOS = (0.0, .05, .10, .15, .20, .25); IVA = {"ES": .21, "FR": .20, "DE": .19, "IT": .22}
SIN_LOG = {"fba_tarifa": 0, "fba_entrada": 0, "fba_preparacion": 0, "fba_almacen": 0}
def eco(pais, lote, pvp, tacos, ventas=300):
    ov = {"iva": IVA[pais]}
    if pais != "ES": ov.update(SIN_LOG)
    e = C.economia_unitaria("FBA", lote, pvp, ventas, 90, tacos, overrides=ov)
    return e
def economia():
    filas = []
    for pais in IVA:
        for lote in (1, 2):
            for pvp in PVPS:
                for t in TACOS:
                    e = eco(pais, lote, pvp, t)
                    filas.append({"pais": pais, "iva": IVA[pais], "lote": lote, "pvp_con_iva": pvp, "tacos": t, "venta_neta": e["precio_neto_sin_iva"], "contribucion_antes_ads_ud": e["contribucion_antes_ads_ud"],
                                  "ads_ud": e["ads_ud"], "contribucion_tras_ads_ud": e["contribucion_tras_ads_ud"], "contribucion_pct_neta": e["contribucion_tras_ads_pct_neto"],
                                  "alcance": "CONTRIBUCIÓN COMPLETA (FBA nacional ES, parámetros estimados/pendientes)" if pais == "ES" else "TECHO ANTES DE LOGÍSTICA/ALMACÉN LOCAL (logística EFN/FBA de este país NO CALCULABLE: no es contribución)",
                                  "estado_parametros": e["estado_parametros"]})
    return filas
def minimos(filas):
    """PVP mínimo (paso 0,10 €) para contribución tras Ads ≥ objetivo €/ud, por país/lote/TACoS (ES completo; resto = techo)."""
    out = []
    for pais in IVA:
        for lote in (1, 2):
            for t in (0.0, .10, .15, .25):
                for obj in (0, 10, 15, 18, 20):
                    pv = None
                    for c in range(2000, 12001, 10):
                        if eco(pais, lote, c / 100, t)["contribucion_tras_ads_ud"] >= obj: pv = c / 100; break
                    out.append({"pais": pais, "lote": lote, "tacos": t, "objetivo_contribucion_ud": obj, "pvp_minimo_con_iva": pv, "alcance": "completa" if pais == "ES" else "techo antes de logística local"})
    return out
def tacos_max(pais, lote, pvp):
    e = eco(pais, lote, pvp, 0.0); return {"cpa_maximo_ud": e["contribucion_antes_ads_ud"], "tacos_equilibrio": round(e["contribucion_antes_ads_ud"] / e["precio_neto_sin_iva"], 4)}

def csvw(path, rows):
    flat = [{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in r.items()} for r in rows]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(flat[0])); w.writeheader(); w.writerows(flat)
def main():
    comp = competidores(); ec = economia(); mn = minimos(ec)
    eq = {f"{p}_L{l}_{pv}": tacos_max(p, l, pv) for p in IVA for l in (1, 2) for pv in PVPS}
    meta = {"proyecto": "ACTIVCORE benchmarking V2.0", "fecha": FECHA, "aviso": "Datos de fuentes públicas no-Amazon; sin Keepa, sin Amazon, sin gasto. Puntuaciones = HIPÓTESIS. Ventas/BSR NO DISPONIBLES.",
            "pesos_indice": dict(PESOS), "sustitutivos_nivel_C": [dict(zip(("pais", "id", "marca", "producto", "motivo", "url"), s)) for s in SUST],
            "historicos_por_verificar": [{"marca": a, "producto": b, "estado": "NO VERIFICADO hoy (disponibilidad/precio/equivalencia pendientes)"} for a, b in HIST]}
    json.dump({"meta": meta, "competidores": comp}, open(os.path.join(HERE, "competidores.json"), "w"), ensure_ascii=False, indent=1)
    csvw(os.path.join(HERE, "competidores.csv"), comp)
    json.dump({"meta": {"iva": IVA, "nota": "IVA estándar por país POR CONFIRMAR con asesor fiscal; comisión 15 % y FBA 3,81 € ES pendientes; ventas 300 uds/90 d"}, "rejilla": ec, "pvp_minimo": mn, "tacos_equilibrio": eq}, open(os.path.join(HERE, "economia.json"), "w"), ensure_ascii=False, indent=1)
    csvw(os.path.join(HERE, "economia_rejilla.csv"), ec); csvw(os.path.join(HERE, "economia_pvp_minimo.csv"), mn)
    print(len(comp), "competidores;", len(ec), "celdas;", len(mn), "mínimos")
if __name__ == "__main__": main()
