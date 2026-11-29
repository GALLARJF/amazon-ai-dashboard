# ACTIVCORE — Benchmarking internacional V2.0 · Entrega 2 (29/11/2026, con Keepa web)

**Estado: PARCIAL.** Cubre identificación/clasificación de competidores, simulación económica por país y, desde la entrega 2, **ASIN y precios reales de Amazon** leídos en la interfaz web de Keepa con la sesión Pro de José (solo lectura, foto del 29/11/2026, 0 llamadas API, sin tokens extra ni gasto). Siguen sin capturarse BSR, histórico 30/90/180/365 d, reseñas, SEO y previsión.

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

Limitaciones: **objetivo de 20–40 candidatos por mercado NO alcanzado** (5–7 con evidencia suficiente hoy). Los precios de la columna `precio_eur` son de otros distribuidores (**no Amazon**); los precios y ASIN de Amazon están en la sección 2 bis. BSR, ventas, reseñas y vendedores NO DISPONIBLES.
Referencias históricas de la infografía **sin verificar hoy**: Redken Aminexil Advanced, The Ordinary Multi-Peptide, Bio-Pilixin, Nioxin Night Density Rescue (Nioxin sí comercializa hoy un «Anti-Hair Loss Serum» con cafeína y niacinamida: equivalencia por confirmar). Sustitutivos (nivel C) en `competidores.json › meta`.

Lectura preliminar (hipótesis, no concluyente): el segmento premium con pipeta/spray, diario y sin aclarado está ocupado por marcas de salón/farmacia con aminexil, cafeína y péptidos; en cuatro de los mercados aparece además un competidor de bajo precio (The Inkey List, ≈ 10–16 € por 150 ml) con cafeína + Redensyl. ACTIVCORE a 49,90 €/100 ml quedaría en la franja alta; la diferenciación defendible hoy es formulación anhidra CaffeineDES™ + luteolina, **sin evidencia clínica del producto terminado** (no asumir ventaja de penetración).

## 2 bis. Evidencia Keepa (31 fichas, `keepa_busqueda_20261129.json`)
Lectura de la búsqueda de Keepa en Amazon.es/.fr/.de/.it. Estado REAL VERIFICADO (pantalla de Keepa, foto puntual). «Comprados el mes pasado» es la insignia de Amazon (suelo redondeado): **no son ventas reales ni estimación**.
- **Precio por 100 ml en Amazon.es**: Kérastase Genesis 90 ml 38,95 € (**43,28 €/100 ml**, 6.000+ compras/mes; en DE 35,98 € con 10.000+); Vichy Aminexil 90 ml 35,99 € (900+); Klorane quinina 100 ml 43,32 € (sin Buy Box); Caudalie 50 ml 34,66 € (69,32 €/100 ml); Eucerin quinina 50,57 €; Hair Biolabs 27,89 €. En la franja baja: Elvive Growth Booster 6,02 € (5.000+), Pantene Grow 9,99 € (2.000+), Elvive Aminexil-R 12,50 €.
- **ACTIVCORE a 49,90 €/100 ml queda por encima de Kérastase Genesis (+15 %/100 ml) y de la mayoría de los sérums anticaída observados en Amazon**; solo Caudalie 50 ml y Eucerin se acercan o superan por 100 ml. Lectura: el precio de lanzamiento de 49,90 € exige una justificación de valor muy clara, o una entrada más baja (la rejilla económica muestra qué ocurre a 34,90–44,90 €).
- **Francia**: Uriage AP-Hair 100 ml 21,37 €; Nioxin Density Defend 42,41 € y Age Defense 43,33 €; Kérastase 41,71–46,85 €; Caudalie 34,50 €. **Alemania**: John Frieda PROfiller+ 50 ml 12,95 €; Wella SP Balance Scalp Energy 100 ml (cafeína) 19,99 €; Panthrix (Redensyl) 27,95 € (400+); Alpecin 2×200 ml 21,49 € (200+). **Italia**: Kérastase Genesis 30 ml 19,67 € (2.000+); Uriage 23,18 € (200+); Plantur 21 125 ml 25,27 €.
- **No encontrados hoy en la búsqueda de Keepa** (no implica que no existan): Lazartigue, Christophe Robin, Clarins, Pitta, Hairlust, Aroma-Zone, Annurkap, Miye, Biopousse. The INKEY List ES (B09K8D3JHK) aparece sin precio ni oferta.
- Pendiente de captura con ficha de producto: BSR y su histórico, precio a 30/90/180/365 d, reseñas, vendedores y FBA/FBM. Las cifras de ventas reales no existen en Keepa; solo se podrán estimar (marcadas ESTIMACIÓN).

## 3. Economía (venta 300 uds/90 días, canal FBA, lote 1 = 12,55 €/ud; lote 2 = 8,99 €/ud pendiente)
- **España (cálculo completo con FBA nacional)**: a 49,90 € la venta neta es 41,24 €; contribución antes de Ads 15,40 € (lote 1) y 18,96 € (lote 2). Con TACoS 10 % queda 11,28 € / 14,84 €; con 20 %, 7,15 € / 10,71 €.
- **TACoS de equilibrio a 49,90 €**: 37,3 % (lote 1) y 46,0 % (lote 2); **a 34,90 € solo 18,2 %** (lote 1). CPA máximo = contribución antes de Ads.
- **Objetivos 10/15/18/20 €/ud con TACoS 10 % (ES, lote 1)**: 10 € exige PVP ≥ 47,80 €; 20 € exige PVP ≥ 64,60 €, por encima de la rejilla pedida. A 49,90 € el objetivo de 15 € solo se alcanza con TACoS < 1 % en lote 1 (contribución antes de Ads 15,40 €).
- **FR/DE/IT**: con su IVA (20/19/22 %) se calcula únicamente un **techo antes de logística local** (la logística EFN/FBA y comisiones locales NO están verificadas): no es contribución y no debe usarse para decidir. Ranking de mercados e índice de atractivo: **NO CALCULABLE** (faltan demanda, CPC y costes).
- Unidades necesarias para objetivos económicos y precio óptimo: NO CALCULABLE sin demanda y objetivo total definido.

Archivos: `competidores.csv/json`, `economia.json`, `economia_rejilla.csv` (288 celdas: 4 países × 2 lotes × 6 precios × 6 TACoS), `economia_pvp_minimo.csv`.

## 4. Próximas acciones (sin gasto hasta autorización)
P0: capturar en Keepa BSR e histórico de precios (30/90/180/365 d) de los ASIN identificados y buscar los no encontrados con otros términos; confirmar tarifas Amazon (comisión Belleza, FBA 1,5 %, EFN) y IVA con asesor. P1: ampliar candidatos a 20–40 por mercado con Amazon de cada país; reseñas y SEO local. P2: previsión de ventas y atractivo por país con datos reales. Las propuestas no implican autorización para publicar, invertir en publicidad ni enviar inventario.

## 2 ter. Respuesta a la auditoría ChatGPT (PR #9, comentario 7252762460) — estado 29/11/2026

**Alcance:** fase EXPLORATORIA. Nada de esto valida un premium de precio. 49,90 € sigue siendo HIPÓTESIS.

- **Referencias históricas buscadas activamente (Keepa web, solo lectura, ES/FR/DE/IT):** Nioxin Night Density Rescue, Redken/L'Oréal Pro Aminexil Advanced, The Ordinary Multi-Peptide Hair Density, Bio-Pilixin. Las cuatro existen en Amazon en los mercados buscados (`keepa_historicos_20261129.json`, 30 fichas). Registro de búsquedas, incluidas las que no devolvieron resultado (Night Density Rescue en ES; en FR la ausencia inicial fue por consulta combinada y se repitió por separado): `busquedas_registro.json`.
- **Clasificación ficha a ficha (61 fichas únicas país+ASIN):** `clasificacion_fichas.csv/json` con nivel provisional, segmento (premium/dermo/profesional/nicho/masivo/sustitutivo), justificación y si vale como argumento de precio premium.
  - Masivos (Elvive, Pantene, John Frieda, ManCave, Alpecin, Plantur) → nivel B; **no válidos** para argumentar bajada de PVP.
  - Sustituto: Kérastase Nutritive 8H → nivel C.
  - El resto queda "A?" = candidato a directo, **pendiente de INCI/claims verificados**; no se confirma A sin ellos.
- **Datos que siguen NO DISPONIBLES (no inventados):** BSR por categoría, históricos 30/90/180/365 d, reseñas, vendedores/Buy Box ganador, INCI, dosis oficial. La insignia "comprados el mes pasado" es un suelo redondeado, no ventas.
- **Pendiente:** ampliar a 10–15 directos por país si la evidencia lo permite, SEO local, análisis de reseñas, ranking de mercados y previsiones justificadas.

## 2 quater. Verificación con fabricante y coste diario (29/11, respuesta a comentario 7252846573)

Fuente: web del fabricante/minoristas (búsqueda web, sin coste) → `fichas_fabricante_20261129.json`. **Equivalencia funcional ≠ segmento de precio**: un masivo puede ser funcionalmente directo y se analiza como **estrato aparte**, no se excluye por precio.

| Producto (ES, Keepa 29/11) | Uso/dosis oficial | €/día | €/30 días | Estado |
|---|---|---|---|---|
| **ACTIVCORE** 100 ml a 49,90 € (hipótesis) | 2 ml/día → 50 días | 1,00 | 29,94 | formulación propia |
| Elvive Growth Booster 100 ml a 6,02 € | 6 ml/día (≈16,7 dosis/frasco) | 0,36 | 10,84 | REAL VERIFICADO (dosis) · estrato masivo, funcionalmente directo |
| Elvive Full Resist Aminexil-R 102 ml a 12,50 € | 6 ml/día (17 dosis) | 0,74 | 22,06 | REAL VERIFICADO (dosis) · estrato masivo |
| Kérastase Genesis 90 ml · Nioxin Night Density 70 ml · The Ordinary 60 ml | gotas/pulsaciones sin ml oficial | NO DISPONIBLE | NO DISPONIBLE | no se inventa la conversión a ml |

Lectura honesta: el coste/día de ACTIVCORE (1,00 €) es ≈ 2,8× el del Elvive Growth Booster y ≈ 1,4× el del Full Resist, **pero** esos productos usan 6 ml/día (3× la dosis de ACTIVCORE) y su eficacia comparada NO está probada: no se concluye ni prima ni rebaja. 49,90 € sigue como hipótesis.

Hallazgos de equivalencia: The Ordinary Multi-Peptide contiene cafeína (INCI parcial del fabricante); Elvive Growth Booster comparte propilenglicol y ácido láctico con ACTIVCORE; Kérastase Nutritive 8H **confirmado NO equivalente** (se aplica en largos y puntas, cabello seco): nivel C.
