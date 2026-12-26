# AHT-PRO-018 · Integración comercial multicanal — inventario, contrato V1 y decisiones para Sergio

**Estado:** diseño + vertical **MOCK** (sin datos reales, sin conexión, sin PII). No sustituye al CRM de Sergio ni crea una cuarta plataforma: el CRM es una fuente más, hoy **NO CONECTADA**.
Código: `backend/canales018.py` · Contrato: `contratos/canales_v1.schema.json` · Fixture sintético: `contratos/canales_v1_fixture_sintetico.json` · Pruebas: `tests/pro018_canales_test.py` (53 comprobaciones).

## 1. Inventario de código reutilizado (no reescrito)
| Pieza | Dónde | Uso en 018 | Cambio |
|---|---|---|---|
| Catálogo autorizado por cuenta | `server.py` `/api/v13/catalogo` | SKU maestro / división | ninguno |
| Contexto del dashboard | `server.py` `validate_dash_context` | añade `channel` (lista blanca, **defecto `amazon`**) | +1 clave |
| Cálculo puro del dashboard | `js/dash7calc.js`, `js/dash7.js`, `js/v03.js` | UI del filtro de canal | **pendiente** (ver §6) |
| ACL | `store.can_access` / roles | autorización de `/api/v18/*` | ninguno (no se amplía) |

## 2. Dimensiones compartidas (configurables)
entidad legal · cuenta autorizada · **canal transaccional** · subcanal/marketplace · división · marca · SKU maestro · país · periodo · moneda.
**Canal ≠ marca ≠ tipo de cliente ≠ fuente de adquisición.** ACTIVCORE es línea/marca, **no** canal (el contrato lo rechaza como `channel`).
Taxonomía inicial (`CANALES`, ampliable por configuración): Amazon (ES/FR/DE/IT), Web propia PhiVital, Farmacias, Parafarmacias, Tiendas de suplementos/herbolarios, Gimnasios, Distribuidores, B2B directo, Otros.

## 3. Contrato V1 (versionado, mock)
- **Idempotencia:** `source_system|legal_entity|source_transaction_id|source_line_id` + `version`. Mismo `version` = reintento (ignorado); mayor = actualiza; menor = obsoleto.
- **Importes:** netos **sin IVA**, enteros en céntimos. **Coste (COGS) ausente ⇒ `null` = «no determinable»**, nunca 0; la contribución no se calcula si falta en alguna línea.
- **Conciliación:** `doc_chain_id` une pedido→albarán→factura→cobro; el ingreso se cuenta **una vez** (documento más avanzado); el cobro es estado, no ingreso. Cada documento lleva su propio `source_transaction_id`.
- **Anulaciones:** `kind=reversal` + `reverses` = clave del original; el original deja de contar.
- **Estados de datos:** `no_conectado` · `sin_datos` · `incompleto` · `simulacion` (+ campo `origen`). Sin fuente ⇒ valores `null` (no ceros, sin ventas ficticias en vistas reales).
- **Exportación al SIC:** solo agregados mensuales (canal/subcanal/división/marca/SKU/país/moneda); sin ids de origen ni PII. Campos con apariencia de dato personal se rechazan en la entrada.
- **SP-API real permitido:** ÚNICAMENTE `getCatalogItem` (resúmenes ES, con allowlist). Todo lo demás es NO-GO. **Este PR no hace ninguna llamada real.**

## 4. Seguridad / aislamiento
Rutas de **solo lectura** `/api/v18/{canales,kpi,export,caso}`: **deshabilitadas por defecto** (403) y solo con `AMAZON_PRO_CANALES_MOCK=1` **y** STAGING; mock separado de LIVE (una fuente `real` no se puede registrar). Acceso por cuenta (ACL existente); sin POST/PUT. Caso de coworker: regla determinista, **abstención** con datos insuficientes/coste no determinable/canal no conectado, revisión humana siempre, sin acción automática, traza reproducible. No es aprendizaje autónomo ni entrenamiento de IA.

## 5. Tabla de propietarios / canales / mapeos (PROPUESTA — pendiente de Sergio)
| Canal | Fuente prevista | Propietario | Clave de SKU | Estado |
|---|---|---|---|---|
| Amazon ES/FR/DE/IT | Seller Central (solo getCatalogItem real permitido) | por decidir | SKU maestro ↔ ASIN | mock |
| Web propia PhiVital | tienda online AHT | por decidir | SKU maestro | no conectado |
| Farmacias / Parafarmacias / Herbolarios / Gimnasios | CRM de Sergio / ERP | Sergio (por confirmar) | SKU maestro ↔ código cliente | no conectado |
| Distribuidores / B2B | ERP/facturación | por decidir | SKU maestro | mock (fixture) |

## 6. Decisiones pendientes para Sergio
1. ¿Qué sistema es fuente de verdad de facturas y albaranes (ERP/facturación) y con qué `source_system` e identificadores?
2. Mapeo SKU maestro ↔ código por canal (Amazon ASIN, códigos de cliente B2B).
3. Origen verificado del COGS por SKU y política cuando falta.
4. Entidades legales y monedas.
5. Propietario de cada canal y del CRM como fuente (contrato de integración).
6. Filtro de canal en la interfaz (`dash7*.js`): **no implementado aquí**; el servidor ya acepta `channel` en el contexto. Si se aprueba el contrato, se añade a la UI con E2E.

## 7. Límites
Sin PASS declarado para integración real: todo es sintético. Pendiente: UI del filtro, E2E escritorio/móvil del filtro, conectores reales (NO-GO). `tests/dash7_auth_test.py` tiene un SyntaxError **preexistente en la base** (no está en la CI): hallazgo aparte, sin tocar.
