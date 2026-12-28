# AHT-PRO-019 — Inventario transversal, planificación de suministro y adaptador CRM (SOLO MOCK sintético)

**Estado:** desarrollo aislado, PR borrador apilada sobre `ffd6cf6` (PR #28 congelada). **NO-GO:** merge, Render, despliegue, activación, llamadas externas, credenciales/datos reales, gastos. Todo con datos sintéticos, en memoria, sin red.
Bandera: `AMAZON_PRO_INVENTARIO_MOCK=1` **y** STAGING (si no ⇒ 403). `AMAZON_PRO_INVENTARIO_CUENTA` (opcional, por defecto `catalogo-aht`) indica a qué cuenta pertenecen los datos sintéticos; las demás cuentas no ven nada.

## 1. Qué hay (y dónde)
| Pieza | Fichero | Prueba |
|---|---|---|
| Ledger de inventario, saldo a fecha de corte, tarjeta, planificación, conciliación, escenario | `backend/inventario019.py` | `tests/pro019_inventario_test.py` (A–D) |
| Adaptador CRM mock desacoplado + escenario | `backend/crm019.py`, `contratos/crm_v1.schema.json` | idem (E) |
| Rutas solo lectura `/api/v19/{inventario,inventario/detalle,plan,crm/kpi,crm/estados}` | `server.py` | idem (F) |
| Tarjeta permanente «Unidades en inventario» | `js/dash7.js`, `js/v03.js`, `styles7.css` | `tests/inventario_e2e_019_test.py` (Chrome, escritorio y móvil) |

## 2. Inventario (ledger auditable)
- Eventos: `receipt, shipment, reserve, release, return_pending, return_validate, return_reject, transfer_out, transfer_in, adjustment`, por artículo/lote/caducidad/ubicación (`ALM-*` almacén, `FBA-*`, `TRANSITO`). Idempotente por `event_id`; mismo id con otro contenido ⇒ conflicto (no se pisa).
- **Saldo a fecha de corte** reproduciendo eventos (nunca suma de saldos diarios). Identidad verificada en cada fila: **físico = disponible + reservado + no disponible + en tránsito**.
- Transferencias **no son ventas** y no duplican existencias (la unidad vive en una única ubicación). Devoluciones entran en **cuarentena** (no disponible) y solo pasan a disponible tras validar; una rechazada sale del físico. Ajustes solo con autorizador y motivo. Lote caducado ⇒ no disponible. Un evento imposible (stock insuficiente) se **rechaza** y se lista; no se corrige en silencio.
- **Desconocido ≠ 0**: un artículo sin eventos no aparece; la tarjeta dice «Sin datos». Aislamiento por cuenta (deny-by-default). Sin PII (lista blanca de campos).
- Inventario único compartido; las reservas pueden llevar canal (`reservado_por_canal`) solo si existe. No hay asignaciones por canal inventadas.

## 3. Tarjeta «Unidades en inventario»
Una sola tarjeta permanente junto a los KPI (fuera de su rejilla; **no** hay bloque inferior de distribución de inventario). «Todos» = suma del **disponible** de los productos terminados autorizados (excluye materias primas); con producto = su disponible; producto del catálogo sin datos ⇒ «Sin datos» (no 0). Muestra fecha/hora de corte, SIMULACIÓN, reservado/tránsito/no disponible, alerta de reposición (solo recomendación) y detalle **bajo demanda** por lote/ubicación. No cambia al cambiar de canal (el stock no se reparte ni duplica por canal). Los 6 KPI y filtros aprobados no se tocan.

## 4. Planificación (alertas y recomendaciones; **no ejecuta pedidos**)
Demanda diaria desde las ventas deduplicadas de **todos** los canales (ventana 30 d; cobertura insuficiente ⇒ «no determinable»). Plazo total = compra de la materia prima más larga → fabricación → control/liberación → transporte (falta un plazo ⇒ no determinable). Punto de pedido = demanda × plazo total + seguridad (7 d). Fecha de agotamiento = corte + disponible/demanda; última fecha de fabricación y de compra hacia atrás con los plazos reales. Alerta **anticipada** (disponible ≤ punto de pedido) o **crítica** (la última fecha ya pasó). Recomendación con fórmula, cantidad, BOM versionada con merma, necesidad de materia prima y órdenes abiertas simuladas. `accion_automatica` siempre `False`. Catálogo dinámico: sin SKU ni plazos cableados (vienen de `catalogo_cfg`).
Escenario simulado: 550 uds iniciales, 200 traspasadas a FBA, salidas por 4 canales + Amazon (FBA), reserva 80/liberación 20/expedición 60 contra reserva, devolución 5 (3 validadas, 2 rechazadas), traspaso 50 en tránsito, insumo con 30 d de compra ⇒ físico 318 = 268 disponibles + 50 tránsito.

## 5. CRM (NO conectado; contrato provisional `crm_v1`)
Canal = **origen comercial** de la transacción (`origen_comercial` ∈ farmacias, parafarmacias, web-propia, distribucion-b2b), no vendedor ni familia. Amazon llega por SP-API (rechazado en el CRM). Vendedor/cliente solo como referencias opacas (`VEN-…`, `CLI-…`). Se traduce a V1 de PRO-018 (idempotencia por sistema+entidad+transacción+línea+cuenta, anulaciones, estados pedido→albarán→factura→cobro/devuelto). Filtros combinables por región, provincia, vendedor, cliente y estado de cadena; **no aplicables a Amazon** (se ignoran y se declara); dimensión desconocida no es comodín. Sin PII.
**Devolución parcial (soporte SINTÉTICO):** `tipo=devolucion` con `parcial=true` (unidades e importe devueltos en positivo) se traduce a anulación total + refacturación `<pedido>-REFACT` del resto, con COGS prorrateado; se rechaza si falta el original, si excede lo facturado o es incoherente. Contrato V1 intacto. **Cruces entre canales:** la misma transacción de origen en dos canales ⇒ conflicto (PRO-018), no suma doble.

### Lista única de campos del contrato CRM y preguntas para Sergio
Campos: ver `contratos/crm_v1.schema.json`. Preguntas: (1) ¿ID estable de pedido/línea/cadena y de cobro? (2) ¿Cómo se registra el origen comercial real y quién lo fija? (3) ¿Cómo llegan devoluciones parciales y abonos? (4) ¿Códigos de CCAA/provincia/cliente autorizados y su pseudonimización? (5) ¿Estados y fechas de pedido/albarán/factura/cobro y si hay cobros parciales? (6) ¿Moneda, IVA y coste (COGS) disponibles? (7) ¿Autenticación y límites de la API/exportación, y entorno de pruebas con datos sintéticos? (8) ¿Lotes y caducidad se informan en albarán? (9) ¿Quién es el responsable de ajustes de inventario?

## 6. Seguridad
Deny-by-default, aislamiento por cuenta (solo la cuenta consultada, nunca consolidado de otras), solo lectura (POST/PUT nunca 2xx), filtros con lista blanca de caracteres/longitud, sin PII en respuestas, MFA/ACL/CSRF intactos, bandera apagada por defecto, STAGING/simulador únicamente. **No hay persistencia nueva** (memoria): sin migración ⇒ la evidencia de compatibilidad de BD 6/6 sigue vigente.

## 7. Límites y brechas (no marcar como hecho lo que no lo está)
- Mock en memoria: no hay persistencia del ledger ni ingesta por HTTP (no hay rutas de escritura).
- Conexión real a CRM, SP-API de inventario/FBA: **NO implementada** (NO-GO); la «puerta de integración» es la interfaz `CRMMock`/`Ledger.ingerir` con el contrato versionado.
- Previsión simple (media móvil 30 d, sin estacionalidad); fechas en días naturales; sin calendario laboral; sin MOQ/lotes mínimos.
- Asignaciones por canal y reservas con caducidad: no implementadas (devolución parcial: solo soporte sintético, ver §5).
- La UI de la tarjeta solo actúa con una cuenta seleccionada (en DEMO sin cuenta muestra «Sin datos»).
- `dash_e2e_013_test` falla localmente por el arnés (preexistente); en CI sigue su curso.

## 8. Cierre de brechas del alcance autorizado (orden 8165742979)
**Filtros del dashboard (contextuales, en «Más filtros», cerrado por defecto; no sustituyen a los existentes):** ubicación (CCAA → provincia → localidad INE de 5 dígitos, solo si existe), cliente, comercial y estado para canales CRM (farmacias, parafarmacias, web-propia, distribución B2B); marketplace para Amazon. Valores desde `/api/v19/crm/dimensiones` (con recuento de líneas «sin dato» por dimensión). Combinan con periodo (día 1 d, semana 7 d, mes 30 d, año 365 d relativos al fin de la ventana de datos, o rango personalizado). Panel de canal: ventas netas, unidades y margen bruto responden al filtro. **Dato desconocido ⇒ nunca cero ficticio:** una línea sin la dimensión filtrada se excluye y se cuenta en `lineas_sin_dato_por_filtro`; sin coincidencias ⇒ «sin datos para el filtro». Un filtro no reconocido se informa en `filtros_ignorados`. **El stock compartido no cambia por canal/cliente/comercial** (la tarjeta de inventario no depende de esos filtros).

**Alertas de suministro integradas en «Notificaciones del Director IA»** (sin panel duplicado, más una señal breve en la tarjeta): una fila por alerta con SKU, nivel, fecha estimada de falta, fecha límite de acción y detalle bajo demanda (`<details>`). Tipos: reposición, fabricación, compra de materia prima, caducidad, datos insuficientes. **Nunca ejecuta pedidos/compras** (`accion_automatica=False`). Las notificaciones de decisiones se piden en paralelo y prevalece la última respuesta (regresión de carrera cubierta).

**Consistencia de cálculo:** demanda desde ventas/expediciones **deduplicadas** (misma cadena documental cuenta una vez: pedido<albarán<factura), reversiones restan; devoluciones validadas vuelven a disponible, las pendientes quedan en cuarentena; reservas, caducidad (lote caducado ⇒ no disponible), BOM, plazos y alertas con datos desconocidos ⇒ «no determinable», no cero.

**Pendiente para la fase de persistencia / CRM real (NO activada):** persistencia durable del ledger e ingesta autenticada; ID estable y orden de eventos del CRM real; confirmación de `crm_v1` por Sergio; asignaciones por canal; reservas con caducidad; MOQ/lotes mínimos y calendario laboral; estacionalidad; SP-API de inventario/FBA; auditoría de escritura. **La plataforma NO está operativa mientras el ledger sea en memoria.** Contrato de integración: `docs/AHT_PRO_019_CONTRATO_INTEGRACION_SERGIO.md`.
