# AHT-PRO-020 — Persistencia, sincronización segura y preparación operativa

**Estado:** desarrollo local + CI con datos SINTÉTICOS. NO-GO operativo. Sin llamadas externas, sin credenciales, sin PII. Sin merge ni despliegue.
PR apilado sobre #29 (`a281e22`, congelado) sin modificarlo; #28 (`ffd6cf6`) congelado.

## 1. Auditoría de la BD y reutilización
- SQLite (`backend/store.py` → cuentas, usuarios, sesiones, registros, cadena de auditoría). `backend/k4_store.py` ya añade tablas de forma aditiva (`CREATE TABLE IF NOT EXISTS`).
- Respaldo: `backend/respaldo100.py` (API de backup de SQLite + sidecar sha256; `verificar` exige la tabla `audit`) y `tools/copia_externa.py` (AES-GCM + RSA-OAEP).
- Se **reutiliza** el mismo fichero/arquitectura: PRO-020 solo añade tablas nuevas; no altera ninguna tabla previa.

## 2. Migraciones (`backend/persist020.py`, registro `mig020` con sha256 de cada una)
| Versión | Nombre | Tablas |
|---|---|---|
| 1 | `inventario_persistente_base` | `inv_event` (append-only; triggers BEFORE UPDATE/DELETE; UNIQUE(account,event_id) y UNIQUE(dedupe_key); cadena `prev_hash/hash`; `origin_ref`; `reserve_until`), `inv_conflict`, `inv_cursor`, `inv_source`, `inv_batch` |
| 2 | `catalogo_versionado_registros_snapshots` | `cat_item` (versionado append-only: nombre, plazos fabricación/control/transporte/compra, BOM, MOQ, múltiplo, seguridad, estacionalidad, calendario, vida útil), `ing_registro` (append-only), `inv_snapshot` |

Propiedades verificadas por test: solo sentencias aditivas; cada migración en `BEGIN IMMEDIATE`; copia previa verificada; huella de las tablas preexistentes antes/después (si cambia ⇒ ROLLBACK); una migración ya aplicada y modificada se rechaza (`MigracionError`); nunca se borran columnas ni datos.
**Reversibilidad:** por restauración probada de la copia previa (`respaldar`/`restaurar`) y de la copia externa cifrada con claves EFÍMERAS de ensayo (RSA-3072); no se usan claves reales.

## 3. Libro mayor durable
Eventos por cuenta/entidad/SKU/lote/caducidad/ubicación/evento; idempotencia persistente (`event_id` y `dedupe_key = fuente|entidad|transacción|línea|cuenta`); saldo reproducible a fecha de corte (reproducción del ledger); transacciones atómicas con SAVEPOINT por evento; comprobación de factibilidad por repetición completa (sin stock negativo, sin duplicación) y cola de conflictos `stock_insuficiente`; reservas con caducidad; consumo de materias primas; saldo ausente ≠ 0 (“Sin datos”).

## 4. Ingesta y sincronización (SOLO MOCK; `backend/ingesta020.py`, interfaz v1)
- Fuentes `crm | amazon_inventario | almacen`, todas mock; **deshabilitadas por defecto**; exigen indicador + autorización explícita por cuenta/fuente (`autorizar`, responsable y motivo). Lectura y escritura separadas: el servidor HTTP **no escribe** (todos los POST denegados en STAGING); la ingesta es una herramienta offline: `tools/ingesta_mock020.py` (exige `AMAZON_PRO_INGESTA_MOCK=1` y `AMAZON_PRO_STAGING=1`).
- Dedupe estable, versiones, eventos fuera de orden (cola `fuera_de_orden` y reprocesado automático), reintentos, anulaciones, devoluciones parciales; reentrega de un lote = no-op.
- Checkpoints/cursor durables por transacción con el lote; reanudación tras fallo simulado; importación incremental.
- Conciliación pedido/albarán/factura/cobro/expedición sin doble venta; discrepancias de stock → conflicto `discrepancia_stock` (revisión humana; `resolver` solo marca con responsable y motivo).
- Fuentes no autorizadas, canales o identidades no permitidos → rechazados a la cola. Límites: 1000 registros/página, 4096 B/elemento. Sin PII, sin secretos, sin red.

## 5. Planificación y UX
Cinco canales, seis KPI, tarjeta única «Unidades en inventario», filtros contextuales y notificaciones del Director IA se mantienen. Novedades: saldo persistente por ámbito/SKU/corte, línea `#inv7f` con frescura y estado de fuente, “no conectada” explícito (CRM real y SP-API inventario FBA), alertas explicables (p. ej. materia prima con plazo de 30 días), MOQ/múltiplo/seguridad/estacionalidad/calendario configurables (la estacionalidad solo se aplica si todos los meses del horizonte están definidos; no se inventan previsiones). Sin compras/fabricación/pedidos automáticos.

## 6. Flags (todos apagados por defecto)
`AMAZON_PRO_INVENTARIO_PERSISTENTE=1` (+ STAGING), `AMAZON_PRO_INVENTARIO_DB=<ruta>`, `AMAZON_PRO_INVENTARIO_CORTE=<AAAA-MM-DDTHH:MM>`, `AMAZON_PRO_INGESTA_MOCK=1` (solo herramienta offline). Rutas `/api/v20/fuentes|conflictos|conciliacion`: solo GET, 403 si la persistencia no está activa, sin payloads.

## 7. Pruebas
`tests/pro020_persistencia_test.py` (74 comprobaciones: migraciones, restauración, copia cifrada, concurrencia, ledger, catálogo, ingesta, escenario 550 uds/reinicio/doble entrega/alerta insumo 30 d, HTTP/ACL/solo lectura, herramienta offline) y `tests/inventario_e2e_020_test.py` (15, escritorio y móvil). Red denegada (`tools/ci_sin_red.sh`).

## 8. Fallos conocidos del arnés (investigados; expectativas NO alteradas)
1. **`dash_e2e_013_test`** (local): `KeyError: 'enlace'` porque `/api/admin/invitar` responde 401 vía `ctx.request` con Playwright **1.63.0** local; CI fija **1.66.0**. Con 1.66.0 en un venv aparte el test pasa 46/46. Causa: versión local del arnés, no el producto.
2. **`dash7_test`** (local): 
   - 3 fallos «filtros: línea, región, país y periodo» ya existían en #28 (listas de divisiones/regiones obsoletas tras el catálogo dinámico PRO-013).
   - 3 fallos «el filtro cambia las cifras (PHIVITAL·Suplementos ≠ consolidado)» desde PRO-019: la aserción exige que «Sin datos» no aparezca en todo `#dash7`, y la tarjeta de inventario muestra legítimamente «Sin datos» en DEMO sin cuenta (aserción demasiado amplia; pendiente de decisión).
   - «16:9 sin desplazamiento vertical» a 1440×900: regresión REAL de PRO-019 (scrollHeight 979 vs 900; 900 sin `#inv7`). En PRO-020 se aplica una corrección CSS acotada (`max-height:960px`), tras la cual la prueba pasa (92/98 con los 6 fallos anteriores).
   No se declara verde lo que no lo está.
