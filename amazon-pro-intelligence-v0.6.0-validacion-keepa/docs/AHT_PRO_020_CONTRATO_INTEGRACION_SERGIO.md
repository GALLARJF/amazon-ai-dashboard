# AHT-PRO-020 — Contrato de integración para Sergio (actualización del PRO-019)

**Estado:** propuesta provisional; solo mock. No se inventa el contrato real del CRM ni los requisitos de SP-API. Sin PII ni credenciales.

## 1. Lo que ya existe (mock)
- CRM: `crm_v1` (ver `AHT_PRO_019_CONTRATO_INTEGRACION_SERGIO.md` y `contratos/crm_v1.schema.json`).
- Interfaz de ingesta v1 (`INTERFAZ="1"`): páginas con cursor opaco; cada registro lleva fuente, entidad, transacción, línea, cuenta y versión; clave de dedupe `fuente|entidad|transacción|línea|cuenta`.

## 2. Información mínima que se necesita de Sergio (PENDIENTE)
1. Sistema CRM real, versión y método de exportación (API/fichero), frecuencia y ventana de retención.
2. Identificador estable de pedido/línea/albarán/factura/cobro y su relación (cadena); cómo se informan anulaciones y devoluciones parciales.
3. Zona horaria y formato de fecha; moneda; si el importe incluye IVA.
4. Mapa de `origen_comercial` a los 4 canales propios; cómo se distingue el canal Amazon (llega por SP-API, nunca por CRM).
5. Datos de almacén: lotes, caducidades, ubicaciones y unidades en tránsito; quién es la fuente de verdad del stock físico.
6. Plazos reales por SKU/materia prima: fabricación, control, transporte, compra; MOQ y múltiplos; BOM vigente.
7. Quién autoriza cada fuente por cuenta (responsable nominal) y política de resolución de conflictos.

## 3. Bloqueos (no se resuelven en esta fase)
- CRM real NO conectado; SP-API inventario/FBA NO conectado (cero llamadas externas, incluido `getCatalogItem`).
- Sin credenciales, cuentas ni clientes reales; sin alta de infraestructura ni permisos nuevos.
- Custodia de la copia externa cifrada, aceptación Frankfurt y autorización de despliegue: pendientes de José.

## 4. Puertas de conexión (todas cerradas por defecto)
Indicador de ingesta + autorización por cuenta/fuente + separación lectura/escritura + ACL/MFA/RBAC intactos + aprobación independiente del SHA exacto + autorización expresa de José.
