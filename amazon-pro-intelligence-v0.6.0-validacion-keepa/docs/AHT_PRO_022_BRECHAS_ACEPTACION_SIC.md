# AHT-PRO-022 — Inventario de brechas y plan de aceptación pos-DEMO para SIC

**Estado: PLAN; nada ejecutado.** Clasificación: **REAL-PROBADO** (mecanismo probado en el candidato con pruebas sintéticas) · **MOCK** (datos/adaptador simulados) · **PENDIENTE-REAL** (requiere conexión, credencial o dato real que hoy no existe) · **NO IMPLEMENTADO**. No se asume ningún conector habilitado ni credencial disponible: SP-API, Ads, Keepa y CRM están **cerrados** y sin credenciales (`CONNECTORS` vacío, `STAGING=1`). Fuente: `docs/AHT_PRO_018…021` del candidato `364aaabf` (referenciadas, no duplicadas). «SIC»: se usa el término como en las órdenes; su expansión no consta en el repo.

## 1. Inventario de brechas
| Capacidad SIC | Qué hay hoy (candidato `364aaabf`) | Clase | Brecha / dependencia |
|---|---|---|---|
| Dashboard multicanal | Canales/subcanales/división con filtros cruzados; agregados mensuales exportables al SIC sin PII (PRO-018); E2E 1440×900 | MOCK sobre datos sintéticos | Datos reales por canal; SP-API (Amazon) y CRM para el resto de canales |
| CRM de Sergio | Adaptador `crm_v1` desacoplado + escenario; contrato provisional con preguntas abiertas a Sergio (PRO-019) | MOCK · CRM NO conectado | Respuestas de Sergio, sistema real, autenticación, PII y base legal; decisión de integración |
| Ventas por país/producto/fecha | Filtros país/producto/periodo sobre datos sintéticos y dossier derivado del ledger (PRO-021) | MOCK | Origen real: SP-API Reports/Orders (Amazon) y CRM; conciliación con facturación |
| Inventario único agregado/filtrado por SKU | Ledger persistente append-only con cadena de hash, tarjeta única «Unidades en inventario», desglose sin duplicar entre canales, filtros SKU/ubicación/periodo (PRO-019/020) | REAL-PROBADO como mecanismo; datos MOCK | Catálogo real inicial NO cargado; ingesta real FBA (SP-API Inventory) y almacén AHT; la ingesta es solo offline por herramienta |
| Reposición y lead times | Planificación con alertas y recomendación sin ejecutar pedidos; media móvil 30 d sin estacionalidad; alerta de materia prima a 30 d (PRO-019/020) | MOCK · NO IMPLEMENTADO: MOQ, estacionalidad, calendario laboral, reservas/asignaciones por canal | Lead times reales por proveedor, MOQ, costes; decisión de política |
| Rentabilidad | Coworkers Precios y PPC: margen con coste prorrateado, aviso si un coste no tiene evidencia, TACoS desde ventas del mes (PRO-021); dato ausente ≠ 0 | MOCK | Costes reales documentados, comisiones/FBA fees, impuestos |
| Métricas Ads | Coworker PPC sobre dossier sintético; sin conector | MOCK · Ads NO conectada | Amazon Ads API (credenciales, autorización de perfil); atribución; coste publicitario real |
| Trazabilidad y aprobación | Coworkers como tareas N1; compromiso comercial N3 en ESPERA_APROBACION; auditoría (PRO-021) | REAL-PROBADO (sintético) | Aprobador real y separación de funciones en producción |

## 2. Dependencias externas (no asumidas)
| Dependencia | Estado | Se necesita para |
|---|---|---|
| SP-API (ventas, inventario FBA, fees) | NO-GO: controles E07/E11/E17/E19/E20 abiertos y Amazon no ha autorizado; primera prueba prevista solo `getCatalogItem` `summaries`, ASIN propio ES, lectura | ventas reales, inventario FBA, catálogo |
| Amazon Ads API | sin solicitud ni credenciales | métricas Ads, TACoS real |
| Keepa | cerrado en el servicio (`KEEPA_ENABLE=0`, sin clave) | benchmarking, histórico de precios |
| CRM de Sergio | sin integración | clientes, ubicación, comerciales |
| Catálogo real inicial | NO cargado | todo lo anterior con datos reales |

## 3. Plan de aceptación pos-DEMO (PASS/FAIL/PENDIENTE/NO PROBADO por criterio)
Precondición: aceptación DEMO Frankfurt cerrada (S1–S10) y autorización expresa de José para cada fase; cada fase con SHA exacto, CI 4/4 y revisión de ChatGPT.
| Fase | Prueba | Criterio de aceptación | Bloqueada por |
|---|---|---|---|
| A (sin conexiones) | Catálogo real inicial cargado **offline** con la herramienta autorizada, sin PII | Físico = disponible + reservado + no disponible + tránsito; sin duplicados tras reingesta y reinicio | Decisión de José y datos sanitizados |
| A | Filtros cruzados canal/producto/ubicación/país/periodo con datos del catálogo | Mismas cifras por HTTP y por UI; «ausente» ≠ 0 | Fase A anterior |
| A | Reposición con lead time largo y stock compartido entre canales | Alerta con la anticipación configurada; el stock compartido no cambia con filtros de canal | Política de reposición |
| B (CRM) | Contrato `crm_v1` con Sergio en sandbox con datos sintéticos | Sin PII en agregados; campos con apariencia personal rechazados | Respuestas de Sergio; base legal |
| C (SP-API lectura) | `getCatalogItem summaries`, ASIN propio ES, una llamada | Sin PII, sin escritura, registrada; ninguna otra ruta | Cierre de controles + autorización de Amazon + GO de Claude y ChatGPT |
| D (Ads/Keepa) | Solo lectura; presupuesto de tokens/coste aprobado antes | TACoS real coincide con el informe de Ads del periodo | Credenciales/solicitudes; coste |
| E | Rentabilidad real por SKU | Margen = ventas − costes documentados − fees; costes sin evidencia marcados | Costes reales |
| F | Operación continua | Demostración previa antes de cualquier promesa «24/7» | Monitorización y alertas reales |

## 4. Reglas
Sin conectores ni credenciales asumidos; ninguna fase sin autorización expresa; los datos simulados no se presentan como observados; el NO-GO operativo se mantiene.
