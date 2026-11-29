# Estrategia 200 uds centralizadas en España (EFN), anatomía por país, precios y escalabilidad

Motor: `backend/precios_eu.py` (reutilizable por producto; 16/16 en `tests/precios_eu_test.py`). Tablas: esta carpeta (`generar_europa.py` las regenera, sin red). **Ninguna cifra de ventas es real**: las ventas/mes y los pesos por país son HIPÓTESIS parametrizables.

## 1. Tarifas usadas y su estado (`tarifas_estado.json`)
| Concepto | Valor | Estado |
|---|---|---|
| Comisión Belleza | 8 % ≤10 €, 15 % >10 € sobre precio total con IVA; mínimo 0,30 € | VERIFICADO en sell.amazon.es/precios (ES); FR/DE/IT POR CONFIRMAR |
| Plan profesional | 39 €/mes sin IVA | VERIFICADO |
| Almacenamiento (estándar, Belleza) | 27,54 €/m³·mes (ene–sep) · 52,20 (oct–dic) | VERIFICADO (volumen del producto 0,0006 m³ = HIPÓTESIS, medir) |
| Recargo combustible/logística | 2 % sobre tarifa de gestión desde 2/11/2026 (1,5 % desde 17/4/2026) | VERIFICADO en rate card |
| FBA local, paquete estándar ≤400 g | DE 3,42 (baja) / 3,64 (alta) | VERIFICADO (rate card 1/7/2026, «Solo DE») |
| FBA local ≤400 g ES / FR / IT | rangos 3,67–4,70 / 4,03–5,22 / 4,70–4,93 | **POR CONFIRMAR**: la extracción del PDF y una fuente secundaria discrepan; el motor opera siempre bajo/alto |
| EFN ≤400 g (stock en ES) | ES→FR/IT 7,73 (baja) · 8,26 (alta); ES→DE 7,99 · 8,52 | VERIFICADO en rate card (mapeo de columnas POR CONFIRMAR; coincide con soelstocks.com) |
| Pan-EU | 39 €/mes; NIF-IVA en cada país con stock | VERIFICADO |
| Umbral FBA precio bajo | ≤12 € (ES/FR/IT), ≤11 € (DE) | VERIFICADO; la tabla de bajo precio NO se ha leído: el motor avisa y no la calcula |
| Peso/medidas de ACTIVCORE | ≤400 g y ≤45×34×26 cm | **HIPÓTESIS**: medir el producto embalado |

Hoy (29/11) rige la **temporada alta** (15/10/2026–14/1/2027) y el recargo del 2 %.

## 2. Anatomía por país (PVP 49,90 €, TACoS 10 %, lote 1 a 12,55 €, 100 uds/mes; `anatomia_pais_pvp4990.csv`)
Contribución por unidad antes de overhead: **ES 10,24–11,30 €** (27–25 % de la neta) · **FR 6,92 €** · **DE 6,97 €** · **IT 6,31 €**. En FR/DE/IT la logística EFN (8,26–8,52 €) cuesta ≈ 4–5 € más que la local; con esas tarifas **ningún país fuera de España llega a 10 €/ud al PVP de 49,90 €**. Lote 2 (8,99 €, POR CONFIRMAR): ES 13,80–14,86 € · FR 10,48 € · DE 10,53 € · IT 9,87 €.

## 3. PVP mínimo para 10/15/18/20 €/ud (TACoS 10 %, tarifa alta; `pvp_minimo_por_pais.csv`)
| Lote 1 | 10 € | 15 € | 18 € | 20 € |
|---|---|---|---|---|
| ES | 49,5 | 57,9 | 63,0 | 66,4 |
| FR | 55,1 | 63,4 | 68,4 | 71,7 |
| DE | 54,9 | 63,2 | 68,1 | 71,4 |
| IT | 56,2 | 64,7 | 69,8 | 73,2 |
Con lote 2: ES 43,5/52,0/57,0/60,4 · FR 49,1/57,5/62,5/65,8 · DE 49,1/57,3/62,3/65,6 · IT 50,2/58,7/63,8/67,2. (Difiere del 47,80 € del informe anterior porque aquel usaba FBA 3,81 € y 1,5 %; este usa el rango de tarifas de la rate card y el 2 %.) Son precios que *alcanzan* el objetivo, no precios recomendados: no hay curva de demanda.

> **Corrección de auditoría (comentario 7255268539):** el plan profesional de 39 €/mes es una cuota de cuenta y se descuenta **una sola vez** en los repartos (antes se prorrateaba por país activo y se duplicaba). TACoS se define sobre **ventas netas sin IVA**, igual que `comercial.py`. Cifras de §4 y §7 regeneradas.

## 4. 200 unidades en EFN (`efn_200_unidades.csv`; capital 200 × 12,55 = 2.510 €)
| Reparto de las 200 uds (HIPÓTESIS) | Contribución total | por € de capital |
|---|---|---|
| Todo España | 2.087–2.299 € | 0,83–0,92 |
| 50 % ES · 20 % FR · 20 % DE · 10 % IT | 1.745–1.851 € | 0,70–0,74 |
| 25 % cada país | 1.561–1.614 € | 0,62–0,64 |
Leer así: EFN permite abrir FR/DE/IT sin NIF-IVA local y con 1 solo stock, pero **cada unidad vendida fuera de España rinde ≈ 4 € menos** al mismo PVP. Sirve como *test de demanda*, no como estructura de márgenes; para fuera de España conviene subir PVP (ver §3) o pasar a stock local cuando el volumen lo justifique.

## 5. Precio óptimo (`precio_optimo_hipotesis.csv`)
Sin elasticidad **no existe óptimo** (la contribución crece con el precio): el motor devuelve la frontera PVP→contribución. Con elasticidad supuesta (HIPÓTESIS, no medida): −1,5 no tiene óptimo interior en 30–80 € (techo de la rejilla); −2,5 → ES 53 €, FR/DE 63 €, IT 64 € (con mínimo 10 €/ud). Se necesita elasticidad real (tests de precio) antes de decidir; 49,90 € sigue como hipótesis.

## 6. EFN vs Pan-EU (`efn_vs_paneu.csv`, `rotacion_capital_200.csv`)
Ahorro por unidad con stock local frente a EFN (PVP 49,90, tarifa alta): **FR 3,10 € · DE 4,98 € · IT 3,40 €**. Equilibrio mensual = coste fijo del país ÷ ahorro; el **coste fijo (alta de IVA, asesoría, EPR) NO DISPONIBLE**: se tabulan 100/300/600 €/mes como escenarios (p. ej. DE: 20/60/120 uds al mes). Pan-EU exige NIF-IVA por país con stock y 39 €/mes; EFN, solo el de origen (OSS, a validar con asesor). Rotación (200 uds, lead time 30 d y seguridad 14 d = HIPÓTESIS): a 30/60/100/200 uds/mes la cobertura es 200/100/60/30 días y el retorno anual sobre capital 1,5×/2,9×/4,9×/9,8×.

## 7. Escalabilidad 1·6·20·40 productos (`escalabilidad.csv`; SIMULACIÓN clonando el perfil ACTIVCORE, 200 uds de stock por producto, reparto 25 % por país)
A 100 uds/mes por producto: contribución 761 / 4.761 / 15.961 / 31.961 € al mes; capital 2.510 / 15.060 / 50.200 / 100.400 €; recuperación 3,3 / 3,2 / 3,2 / 3,1 meses. A 30 uds/mes: 201 / 1.401 / 4.761 / 9.561 € y 12,5 → 10,5 meses. El plan de 39 € se diluye (39 → 0,98 €/producto) pero **el capital circulante crece linealmente y domina**: la escala no mejora el retorno por € invertido, solo el uso del plan fijo. No hay otros productos reales: es una proyección de capacidad financiera, no de demanda.

## 8. Límites
Peso/medidas, ventas por país, elasticidad, costes fijos de IVA/EPR por país, tarifas locales ES/FR/IT exactas y comisión FR/DE/IT son pendientes; el motor los trata como rango/hipótesis. Sin gasto, sin escrituras en Amazon.
