# ACTIVCORE — Benchmarking internacional V2.0 · Entrega 1 (29/11/2026)

**Estado: PARCIAL.** Cubre la identificación y clasificación de competidores funcionalmente equivalentes en ES/FR/DE/IT y la simulación económica por país. NO cubre aún ventas, BSR, histórico de precios, reseñas, SEO ni previsión: requieren Amazon/Keepa/Helium 10/Jungle Scout, que no están autorizados en esta entrega (0 llamadas, 0 gasto, 0 tokens).

## 1. Metodología (reutilizable)
1. **Candidatos**: búsqueda web por mercado, en el idioma local (no traducción literal), sobre fichas de fabricante y distribuidores. Se exige tópico + sin aclarado + cuero cabelludo.
2. **Niveles**: A directo (requisitos cumplidos y índice ≥ 80), B indirecto/moderado (65–79), C sustitutivo (champús, suplementos, medicamentos, etc.; solo contexto, no entra en medias).
3. **Índice de equivalencia 0–100** con los pesos de la orden: formato sin aclarado 25, necesidad cosmética 25, público 15, activos 15, posicionamiento 10, frecuencia 10. Las seis puntuaciones por producto están en `competidores.json` y son **HIPÓTESIS del analista** sobre ficha pública, no dato de mercado.
4. **Trazabilidad por fila**: fuente, URL, país, fecha de consulta, periodo, método y confianza. Estados: REAL VERIFICADO / ESTIMACIÓN / HIPÓTESIS / NO DISPONIBLE.
5. **Economía**: motor `backend/comercial.py` (PR #7), IVA por país, TACoS sobre ventas netas sin IVA, comisión 15 % y FBA 3,81 € ES aún pendientes de verificar.
6. Todo se regenera con `python3 benchmarking/activcore/generar.py` (sin red).

## 2. Competidores (24 candidatos con evidencia; no se rellenan cuotas)
| País | Candidatos | Nivel A | Nivel B |
|---|---:|---:|---:|
| España | 7 | Kérastase Genesis, Caudalie, Klorane, Clarins | Elvive Full Resist, The Inkey List, Pitta |
| Francia | 7 | Uriage AP-Hair, Lazartigue, Christophe Robin, Nioxin Anti-Hair Loss | [My]/Miye, Biopousse, The Inkey List |
| Alemania | 5 | Hairlust, John Frieda PROfiller+ | Kräutermax, Alpecin tónico, The Inkey List |
| Italia | 5 | Kérastase Genesis, Aroma-Zone, Caudalie | Annurkap, The Inkey List |

Limitaciones: **objetivo de 20–40 candidatos por mercado NO alcanzado** (5–7 con evidencia suficiente hoy); precios solo de otros distribuidores (**no son precios Amazon**); ASIN, BSR, ventas, reseñas y vendedores NO DISPONIBLES. Sólo 4 filas tienen precio y se muestran con su fuente.
Referencias históricas de la infografía **sin verificar hoy**: Redken Aminexil Advanced, The Ordinary Multi-Peptide, Bio-Pilixin, Nioxin Night Density Rescue (Nioxin sí comercializa hoy un «Anti-Hair Loss Serum» con cafeína y niacinamida: equivalencia por confirmar). Sustitutivos (nivel C) en `competidores.json › meta`.

Lectura preliminar (hipótesis, no concluyente): el segmento premium con pipeta/spray, diario y sin aclarado está ocupado por marcas de salón/farmacia con aminexil, cafeína y péptidos; en cuatro de los mercados aparece además un competidor de bajo precio (The Inkey List, ≈ 10–16 € por 150 ml) con cafeína + Redensyl. ACTIVCORE a 49,90 €/100 ml quedaría en la franja alta; la diferenciación defendible hoy es formulación anhidra CaffeineDES™ + luteolina, **sin evidencia clínica del producto terminado** (no asumir ventaja de penetración).

## 3. Economía (venta 300 uds/90 días, canal FBA, lote 1 = 12,55 €/ud; lote 2 = 8,99 €/ud pendiente)
- **España (cálculo completo con FBA nacional)**: a 49,90 € la venta neta es 41,24 €; contribución antes de Ads 15,40 € (lote 1) y 18,96 € (lote 2). Con TACoS 10 % queda 11,28 € / 14,84 €; con 20 %, 7,15 € / 10,71 €.
- **TACoS de equilibrio a 49,90 €**: 37,3 % (lote 1) y 46,0 % (lote 2); **a 34,90 € solo 18,2 %** (lote 1). CPA máximo = contribución antes de Ads.
- **Objetivos 10/15/18/20 €/ud con TACoS 10 % (ES, lote 1)**: 10 € exige PVP ≥ 47,80 €; 20 € exige PVP ≥ 64,60 €, por encima de la rejilla pedida. A 49,90 € el objetivo de 15 € solo se alcanza con TACoS < 1 % en lote 1 (contribución antes de Ads 15,40 €).
- **FR/DE/IT**: con su IVA (20/19/22 %) se calcula únicamente un **techo antes de logística local** (la logística EFN/FBA y comisiones locales NO están verificadas): no es contribución y no debe usarse para decidir. Ranking de mercados e índice de atractivo: **NO CALCULABLE** (faltan demanda, CPC y costes).
- Unidades necesarias para objetivos económicos y precio óptimo: NO CALCULABLE sin demanda y objetivo total definido.

Archivos: `competidores.csv/json`, `economia.json`, `economia_rejilla.csv` (288 celdas: 4 países × 2 lotes × 6 precios × 6 TACoS), `economia_pvp_minimo.csv`.

## 4. Próximas acciones (sin gasto hasta autorización)
P0: autorizar consulta de Keepa/otras herramientas de pago o aportar exportaciones (ASIN, BSR, histórico de precios) para los 24 candidatos; confirmar tarifas Amazon (comisión Belleza, FBA 1,5 %, EFN) y IVA con asesor. P1: ampliar candidatos a 20–40 por mercado con Amazon de cada país; reseñas y SEO local. P2: previsión de ventas y atractivo por país con datos reales. Las propuestas no implican autorización para publicar, invertir en publicidad ni enviar inventario.
