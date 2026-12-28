# AHT-PRO-019 — Contrato de integración CRM → plataforma (para Sergio) · PROVISIONAL `crm_v1`

**Estado:** propuesta; solo mock sintético. Sin PII, sin datos reales, sin credenciales. CRM NO conectado; NO-GO operativo.
Fuente de verdad del esquema: `contratos/crm_v1.schema.json` (lista cerrada de campos; cualquier campo extra se rechaza).

## 1. Qué se pide al CRM
Un registro por **línea de documento** (pedido, albarán, factura, cobro, anulación, devolución). La plataforma calcula el canal a partir de `origen_comercial` (no del vendedor ni de la familia de producto). Amazon NO viene del CRM (llega por SP-API cuando se autorice).

## 2. Campos
| Campo | Obligatorio | Tipo | Notas |
|---|---|---|---|
| `crm_schema_version` | sí | const 1 |  |
| `crm_system` | sí | const CRM-SINTETICO | solo el mock; el CRM real no está conectado |
| `legal_entity` | sí | string |  |
| `pedido_id` | sí | string |  |
| `linea_id` | sí | string |  |
| `version` | sí | integer |  |
| `tipo` | sí | enum: pedido, albaran, factura, cobro, anulacion, devolucion |  |
| `cadena_id` | sí | string | agrupa pedido→albarán→factura→cobro |
| `anula_a` | no | string | pedido_id/linea_id del documento que revierte (solo anulacion/devolucion) |
| `parcial` | no | boolean | solo en tipo=devolucion. true = devolución PARCIAL (soporte sintético): unidades e importe son lo DEVUELTO en positivo; se traduce a anulación + refacturación del resto |
| `cuenta` | sí | string |  |
| `origen_comercial` | sí | enum: farmacias, parafarmacias, web-propia, distribucion-b2b | ORIGEN COMERCIAL de la transacción (no vendedor ni familia). Amazon llega por SP-API |
| `subcanal` | no | string |  |
| `division` | sí | enum: phivital, cosm, home, agri, tech |  |
| `marca` | sí | string |  |
| `sku` | sí | string |  |
| `pais` | sí | string |  |
| `region` | no | string | código CCAA |
| `provincia` | no | string | código INE de provincia |
| `localidad` | no | string | código INE de municipio (opcional) |
| `vendedor_ref` | no | string | referencia OPACA, nunca nombre |
| `cliente_ref` | no | string | referencia OPACA de cliente autorizado, nunca datos personales |
| `fecha` | sí | string |  |
| `moneda` | sí | string |  |
| `unidades` | sí | integer |  |
| `importe_neto_cents` | sí | integer | neto sin IVA en céntimos |
| `coste_cents` | no | ['integer', 'null'] | COGS; ausente = no determinable |

## 3. Reglas que el CRM debe respetar
1. **Idempotencia:** clave `sistema|entidad legal|pedido|línea|cuenta`; reenviar lo mismo no duplica; mismo `version` con otro contenido ⇒ conflicto (no se pisa).
2. **Versiones:** `version` creciente por línea; la plataforma usa la última vigente. Documento vigente = nivel más alto de la cadena (pedido < albarán < factura): **no se suma pedido + factura de la misma cadena** (`cadena_id`).
3. **Cobros** llevan `cadena_id` de su factura y heredan ubicación/cliente/comercial; no cuentan como venta.
4. **Anulación/devolución:** `anula_a = pedido_id|linea_id`; importes y unidades de la reversión en positivo. **Devolución parcial:** `tipo=devolucion`, `parcial=true`, valores = lo devuelto; la plataforma lo traduce a anulación + refacturación `<pedido>-REFACT` (COGS prorrateado). Se rechaza si falta el original o excede lo facturado.
5. **Dimensiones opcionales** (`region` CCAA, `provincia`, `localidad` INE 5 dígitos, `vendedor_ref`, `cliente_ref`): referencias opacas, **nunca** nombres, NIF, direcciones ni correos. Si no se conocen, **omitirlas** (no enviar 0 ni «N/A»): quedan como «sin dato» y se excluyen de los filtros que las usan.
6. Importes en céntimos enteros, sin IVA, moneda ISO; fechas ISO-8601.
7. Solo lectura desde el dashboard: no hay rutas de escritura en esta fase.

## 4. Inventario (referencia)
Eventos del ledger: recepción, expedición (con `ref=reserva` si consume reserva), reserva, liberación, devolución pendiente/validada/rechazada, traspaso (vía `TRANSITO`) y ajuste (exige `authorized_by` y motivo). El inventario es **único y compartido**: ninguna asignación por canal salvo la documentada.

## 5. Preguntas abiertas para Sergio
1. ¿ID estable de pedido/línea/cadena y de cobro?
2. ¿Cómo se registra el origen comercial real y quién puede cambiarlo?
3. ¿Qué ubicación se dispone (CCAA/provincia/localidad) y con qué fiabilidad?
4. ¿Devoluciones parciales: se emiten como documento propio o se rehace la factura?
5. ¿Zona horaria y cierre de día; orden garantizado de eventos?
6. ¿Cómo se expone el estado del documento (borrador, emitido, cobrado)?

## 6. Fuera de alcance (NO activar)
Conexión real al CRM, persistencia del ledger, ingesta HTTP, SP-API/Ads/Keepa, datos de clientes. Requieren autorización expresa posterior de José y aprobación del SHA exacto por ChatGPT.
