# AMAZON PRO SIMULATION LAB (AHT-PRO-013 · M3 + M4)

Laboratorio **local y sintético** para probar reglas y agentes sin tocar Amazon. No es un servicio web, no tiene endpoints y no usa la base de datos de la aplicación ni los datos de la demo del dashboard.

## 1. Modo SIMULACIÓN (fail-closed, separado de STAGING)
| Guarda | Dónde | Qué hace |
|---|---|---|
| Valor exacto | `guard.check_startup` | `AMAZON_PRO_SIMULATION` debe valer exactamente `1`; `true`, `yes`, vacío o cualquier otro valor **se rechaza** (no se interpreta) |
| Entorno excluyente | `guard.check_startup` | Rechaza si hay `AMAZON_PRO_STAGING`, `AMAZON_PRO_PUBLIC_HOST`, `RENDER*`, `AMAZON_PRO_SPAPI_*`, `AMAZON_PRO_ADS_*`, `AMAZON_PRO_LIVE_*`, `AMAZON_PRO_DB`, `AMAZON_PRO_SEED_KEY`, claves de Keepa/OpenAI/Anthropic/H10, `AMAZON_PRO_SIM_LLM_ENABLE`… (solo se nombran, **nunca se lee ni muestra el valor**) |
| Arranque | `python -m backend.simlab` | Sale con código 2 y mensaje fail-closed |
| Servicio web | `server.py` | **Se niega a arrancar** si `AMAZON_PRO_SIMULATION` está definida: la simulación no convive con sesiones |
| Ejecución | `guard.require_simulation` | Cada adaptador lo comprueba **en cada llamada**: una credencial que aparezca después del arranque corta la ejecución |
| Red | `guard.NoNetwork` | Durante `run_all` se bloquean `connect`, `getaddrinfo` y `create_connection` |
| Estático | test 1.12/1.13 | El código del laboratorio no importa `urllib/http/requests/ssl/smtplib` ni la app y no contiene URLs |
Las reglas de STAGING **no cambian** (`staging_guard` intacto); el modo simulación es independiente y excluyente.

## 2. Qué simula (y qué NO es Amazon real)
Contratos en `adapters.CONTRACTS` (versión, campos, **aproximación**):
| Fuente | Contrato imitado | Aproximación declarada |
|---|---|---|
| Pedidos | SP-API Orders v0 `getOrders` | subconjunto de campos; cubo de fichas simplificado; sin estados intermedios |
| Inventario | SP-API FBA Inventory v1 | instantánea diaria; sin inbound ni reservas |
| Precios propios | SP-API Product Pricing v0 | **solo la oferta propia** |
| Finanzas | SP-API Finances v0 | importes por pedido simplificados |
| Devoluciones | SP-API Reports (FBA returns) | informe diario ya procesado |
| Publicidad | Amazon Ads Sponsored Products v3 (reporting) | 1 día de retraso; atribución fija |
| **Competidores** | **NINGUNO: feed simulado `SIM_COMPETITOR_FEED`** | SP-API **no** proporciona precios de competidores como dato propio; aquí es un feed sintético aparte con su procedencia en cada respuesta |
Comportamientos: paginación con `NextToken` (verificado: token de otra consulta/inválido → 400), límite de ritmo → **429 con Retry-After**, **5xx**, **timeouts**, retardos, filas **incompletas**, **duplicados**, causalidad (nunca devuelve el futuro), idempotencia del libro, conciliación pedidos↔finanzas, **reloj controlable** (`SimClock`; los reintentos avanzan el reloj, no duermen).
Dataset: 6 SKU «SIM-…» (ASIN «SIM…»), 3 mercados (ES/DE/FR), 75 días, determinista por semilla; demanda con estacionalidad semanal, elasticidad-precio, efecto competidor, stock, publicidad (ACOS), devoluciones y costes. Supuestos en `world.ASSUMPTIONS` (no medidos en Amazon).

## 3. Agentes: existentes vs simulados
| Agente | Estado | Naturaleza |
|---|---|---|
| Director IA (`backend/director7.py`, `director.py`) y 7 coworkers (`coworkers.py`) | **EXISTEN en la app** | deterministas; la IA solo narra y está **desactivada** en STAGING |
| K4 Director/Consejero (`k4_director.py`, `k4c_*`) | **EXISTEN** | deterministas con proveedores **simulados** (`k4c_mock`); no prueban razonamiento de un modelo real |
| Demanda, Precios, Publicidad, Inventario, Margen, Devoluciones, Calidad de datos (+ Arbitraje) | **NUEVOS en 013, solo en el laboratorio** | **reglas deterministas** `regla-determinista-v1`; **no son IA** |
| Baseline ingenuo | NUEVO, solo laboratorio | umbrales de un día, sin verificación (un día sin datos = 0), sin lanzamiento/stock/conciliación |
| Modelo externo (LLM) | **DESACTIVADO** | `llm.py`: interfaz + presupuesto 0 + interruptor `AMAZON_PRO_SIM_LLM_KILL`; sin cliente de red; 0 llamadas, 0 coste. Una evaluación con LLM real exige autorización **separada** |

## 4. Cadena de trazabilidad
dato verificado (`FactStore`, id `ev:fuente:sku:mercado:d0-d1`) → diagnóstico (cifras + supuestos) → propuesta estructurada → arbitraje (veto de Margen, bloqueo por calidad de datos) → **aprobación FICTICIA** con rol (`sim-approver`/`sim-admin` aprueban; `sim-viewer` no) → **libro aislado** (`sandbox_only`, `real_write=False`, idempotente) → **contrafactual** (re-simulación del mundo con/sin la acción a 14 días; para propuestas vetadas, la pérdida evitada).
Un día cuya ingesta falla o no concilia queda **sin verificar** (`None`, nunca 0): se bloquean las propuestas comerciales, se emite «calidad de datos» y, al recuperarse la API, se **retro-rellena** con datos conciliados.

## 5. Métricas (todas reproducibles; mismo seed ⇒ mismo hash)
Precisión y recall de alertas contra verdad de terreno derivada del mundo construido; falsas alarmas (con lista); latencia de detección en **días de simulación**; error de previsión a 7 días (sMAPE) frente a baseline plano; margen estimado frente al real con supuestos; cobertura de evidencia; conflictos entre agentes (esperados/detectados/resueltos); cumplimiento de permisos con pruebas negativas. Los tiempos de pared van aparte y rotulados como no reproducibles.

## 6. Ejecución
```
AMAZON_PRO_SIMULATION=1 python -m backend.simlab --seed 7 --out /tmp/simlab      # informe .json + .md
AMAZON_PRO_SIMULATION=1 python -m backend.simlab --only caida_ventas,fallo_api
python tests/simlab_013_test.py                                                    # 100 comprobaciones (Linux y Windows)
```
## 7. Limitaciones (declaradas)
- Escenarios y reglas comparten supuestos de modelo: una puntuación alta **valida el motor sobre datos sintéticos, no el rendimiento en Amazon real** ni de un LLM.
- Contrafactual **abierto**: los agentes no ven el efecto de sus acciones (no hay bucle cerrado).
- Con otras semillas aparecen alertas «falsas» que son consecuencias legítimas (p. ej. devoluciones que llevan el margen a negativo); la prueba de robustez exige recall 100 % y precisión ≥ 80 %.
- Sin atribución real de Ads a 14 días, sin estados de pedido intermedios, sin límites de ritmo reales de Amazon.
