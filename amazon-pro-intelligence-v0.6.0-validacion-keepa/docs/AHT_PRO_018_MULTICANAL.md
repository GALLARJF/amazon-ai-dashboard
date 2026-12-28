# AHT-PRO-018 · Integración comercial multicanal — inventario, contrato V1 y decisiones para Sergio

**Estado: BORRADOR REVISABLE (contrato NO congelado).** Diseño + vertical **MOCK** (sin datos reales, sin conexión, sin PII). No sustituye al CRM de Sergio ni crea una cuarta plataforma: el CRM es una fuente más, hoy **NO CONECTADA**.
Código: `backend/canales018.py` · Contrato: `contratos/canales_v1.schema.json` · Fixture sintético: `contratos/canales_v1_fixture_sintetico.json` · Pruebas: `tests/pro018_canales_test.py` (80 comprobaciones) y `tests/canal_e2e_018_test.py` (22, escritorio y móvil).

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
Taxonomía (`CANALES_DEFECTO`, corrección de José 28/12): **exactamente cinco canales** — Amazon (ES/FR/DE/IT), Farmacias, Parafarmacias, Web propia (`web-propia`) y Distribución B2B (`distribucion-b2b`); sin «Otros» por defecto (extensiones: configuración, decisión posterior). «Suplementos deportivos» es **familia/producto**, no canal: canal, división, marca y SKU son ejes independientes.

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
| Farmacias / Parafarmacias / Distribución B2B / Web propia (si procede) | CRM de Sergio / ERP | Sergio (por confirmar) | SKU maestro ↔ código cliente | no conectado |
| Distribuidores / B2B | ERP/facturación | por decidir | SKU maestro | mock (fixture) |

## 6. Decisiones pendientes para Sergio
1. ¿Qué sistema es fuente de verdad de facturas y albaranes (ERP/facturación) y con qué `source_system` e identificadores?
2. Mapeo SKU maestro ↔ código por canal (Amazon ASIN, códigos de cliente B2B).
3. Origen verificado del COGS por SKU y política cuando falta.
4. Entidades legales y monedas.
5. Propietario de cada canal y del CRM como fuente (contrato de integración).
6. ~~Filtro de canal en la interfaz~~ → implementado (ver §8).

## 7. Límites
Sin PASS declarado para integración real: todo es sintético. Pendiente: UI del filtro, E2E escritorio/móvil del filtro, conectores reales (NO-GO). `tests/dash7_auth_test.py` tiene un SyntaxError **preexistente en la base** (no está en la CI): hallazgo aparte, sin tocar.

## 8. Revisión del 27/12 (ChatGPT): defectos reproducidos con prueba NEGATIVA previa y corregidos
| # | Defecto reproducido | Corrección | Prueba |
|---|---|---|---|
| 1 | `kpi` sumaba EUR+USD (1500) | KPI por moneda: sin filtro y con varias monedas ⇒ total `None`, estado `multi_moneda` y desglose; filtro `currency`; export agrega por moneda | H1, H1b, H1c |
| 2 | `export` ignoraba cuenta y filtros (exportaba todas las autorizadas) | Ámbito EXPLÍCITO: cuenta seleccionada por defecto; `scope=consolidado` solo si se pide y se etiqueta; sin cuenta ni consolidado ⇒ vacío; respeta fechas/filtros | H2–H2d, F10b–d |
| 3 | `vigentes` mezclaba cuentas (misma cadena = 1 doc), una anulación de OTRA cuenta anulaba el original, facturas parciales colapsaban (600 de 1000), cobros sin aislar | Cadena = sistema+entidad+cuenta+canal+SKU+cadena; anulación solo si coincide el ámbito (si no, «huérfana», contada); se suman los documentos del nivel más avanzado (facturas parciales); pedido ≠ ingreso reconocido ≠ cobro (`pedidos_cents`, `ventas_netas_cents`, `cobrado_cents`, cobros parciales sumados por cuenta) | H3–H3g |
| 4 | Misma versión con otro contenido = «duplicado» silencioso; `channel=[...]`/`{...}` lanzaba `TypeError` | `conflicto` explícito (no se pisa, contador); comprobación de tipo antes de pertenencia; paridad JSON Schema ⇒ validador (el esquema es condición necesaria; canal/subcanal en taxonomía = semántica de configuración) | H4, H4b–H4d |
| 5 | Taxonomía en código | Configurable por fichero (`AMAZON_PRO_CANALES_CONFIG`) sin redeploy, validado y **fail-closed** a la taxonomía por defecto; UI: filtro «Canal» (por defecto Amazon) con estados «no conectado/simulación» y E2E escritorio+móvil | H5–H5c, `canal_e2e_018_test` |
| 6 | «contribución» = neto−COGS | Renombrado a **margen bruto**; declara costes no incluidos (comisiones, logística, publicidad, otros); procedencia (`fuente`), completitud de coste y `actualizado_hasta`; KPI ambiguos no calculados | H6–H6c |
Los **antiguos tests** siguen pasando; la evidencia negativa previa (fallos contra el código anterior) consta en el historial del PR.

## 9. Solicitud de confirmación a Sergio (borrador revisable)
Identificadores y claves por documento; fuente de facturación y de COGS (y su fecha de actualización); autenticación del origen; eventos que emite (pedido, albarán, factura, cobro, anulación parcial) y su frecuencia; moneda(s) y tipo de cambio; si las anulaciones son totales o parciales (hoy solo totales); quién administra la taxonomía de canales. **No se conecta el CRM real.**

## 10. Revisión independiente del 27/12 (5 casos bloqueantes del contrato comercial) — corregidos y con prueba negativa previa
Evidencia negativa (código anterior, `/tmp/pro015/neg018b.txt`): fallan I1, I1b, I1c, I2, I2b, I3, I4 (y I5 por el mismo motivo). Tras la corrección: `pro018_canales_test` **91/91**.
| # | Caso | Decisión |
|---|---|---|
| 1 | Misma clave de origen en dos cuentas legítimas ⇒ línea perdida | **Unicidad contractual = sistema+entidad+transacción+línea+CUENTA** (clave interna `_k`). La referencia `reverses` conserva 4 partes y se resuelve SIEMPRE en la cuenta de la anulación (una anulación no cruza cuentas). **A confirmar con Sergio** (¿la cuenta forma parte de la identidad en origen?). Migración: al ser mock en memoria no hay datos que migrar; con datos reales habría que re-indexar |
| 2 | `pedidos_cents` ignoraba fecha y otros filtros | Un **único filtro** (`_pasa`) para ingreso, pedidos y cobros; ausente = `None`, nunca 0 |
| 3 | Factura anulada ⇒ el ingreso volvía al pedido | El nivel documental se decide entre TODOS los documentos; anulado el más avanzado, la cadena no vuelve al pedido (el pedido no se convierte en ingreso). Factura parcial anulada ⇒ quedan las demás |
| 4 | Cobro USD de otro periodo imputado a factura EUR | El cobro cuenta solo si coincide **moneda** con la cadena, **fecha de cobro** dentro del filtro, misma cuenta y cadena; cada pago se imputa una vez. Los excluidos se declaran (`cobros_excluidos`) |
| 5 | Pago anulado seguía como cobro | Pagos anulados excluidos |
**Sigue fuera de alcance:** anulaciones parciales (solo totales); asignación de cobro a nivel de línea (hoy por cadena/cuenta); compensaciones. El contrato continúa **revisable, no congelado**. Esto no cambia el estado de v18: apagado por defecto (403) y sin regresión de las rutas de Amazon (`catalogo_013`, `barrido`, `rbac_mfa_matriz`, E2E).

## 11. Suite legacy `tests/dash7_test.py` / `dash7_auth_test.py`
Tenían un `SyntaxError` (comentarios `#` insertados en mitad de una expresión, desde 013/014). **Corregida la sintaxis**: `dash7_auth_test` 13/13 OK. `dash7_test` ahora ejecuta 95/98: los 3 fallos (filtros de línea/región por viewport) son **preexistentes** (idénticos en `candidate/pro-015`): la prueba es anterior a la UI actual. **Exclusión justificada del CI** (sin cambios): esos aspectos los cubren `dash_e2e_013_test` y `canal_e2e_018_test` en CI; actualizar sus expectativas legacy queda como deuda declarada. Nota: esta prueba reescribe `docs/rediseno/capturas/*.png` al ejecutarse (no se versionan cambios).

## 12. Taxonomía de cinco canales (28/12) — IDs heredados
| ID anterior | Tratamiento | Sugerencia (NO aplicada) |
|---|---|---|
| `web-phivital` | «sin_asignar» | `web-propia` |
| `distribuidores`, `b2b` | «sin_asignar» (evita B2B doble) | `distribucion-b2b` |
| `suplementos-herbolarios`, `gimnasios`, `otros` | «sin_asignar» | sin equivalente: decide el titular |
Un registro con id heredado **no se reclasifica, no entra en KPI/export ni se suma**: se anota en `Libro.sin_asignar` (id heredado + sugerencia, sin importes ni datos) para revisión humana; ids desconocidos distintos de estos siguen siendo rechazo. Sin migración destructiva (el libro es mock en memoria; sin cambios de BD ni de persistencia ⇒ no se repite la prueba de compatibilidad 6/6). Pruebas J1–J7 (`pro018_canales_test` 98/98) y E2E 22/22 con las etiquetas nuevas. Los requisitos de CRM, inventario y UX posteriores son **diseño futuro**, no implementados aquí.
