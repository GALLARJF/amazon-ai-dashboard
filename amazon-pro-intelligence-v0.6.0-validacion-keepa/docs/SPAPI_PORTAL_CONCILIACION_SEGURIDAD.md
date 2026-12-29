# Conciliación del expediente de seguridad (PR #10) con el cuestionario del Solution Provider Portal

**Fecha:** 29/12/2026 · **Estado:** borrador para decisión de José. Documentación solamente: no se envía el formulario, no se crea app ni credencial, no se hacen llamadas a Amazon, no se toca producción. Sin secretos, NIF ni datos personales.
**Base:** PR #10 (`ccc47a96…`, congelado; este documento va en una rama apilada, sin modificarlo). **Hechos de la cuenta** (Seller Central, borrador del portal con alcance `getCatalogItem` / `summaries`, ASIN propios, Amazon ES, rol Product Listing, dos respuestas «No») los aporta José el 29/12; **no están verificados desde este repositorio** y no he visto el portal: la redacción de cada pregunta debe contrastarse con el texto exacto en pantalla.

Leyenda de estado: **VERIFICABLE** (hay código/test/documento en el repo) · **PARCIAL** · **PENDIENTE** (falta evidencia o acción humana) · **NO DEMOSTRADO** (no hay evidencia; no se puede afirmar).

## 1. Matriz por tema del portal

| # | Tema | Evidencia verificable (repo) | Estado | Pendiente | Responsable | Acción exacta |
|---|---|---|---|---|---|---|
| 1 | **Controles de red: firewall, IDS/IPS, antimalware, segmentación** | App: lista blanca de salida (`guarded_request`, solo lectura, un host SP-API EU), rechazo de Host/Origin ajenos, CSP/HSTS, `/healthz` sin datos, perímetro sin sesión (`perimetro_cloud_test`). Servicio sin app: solo salida a SP-API. | **NO DEMOSTRADO** para firewall de red, IDS/IPS, antimalware y segmentación (nada en el repo; los aloja el proveedor) | Evidencia del proveedor (Render) sobre protecciones de red y aislamiento; antimalware/EDR de los equipos de operador (p. ej. el Windows de José): no verificado | José (propietario) | Archivar la documentación de seguridad/SOC 2 del proveedor y captura del estado de protección del equipo del operador. Hasta entonces responder «gestionado por el proveedor / no implementado por AHT» y describir solo los controles de aplicación |
| 2 | **Acceso por función** | RBAC admin/aprobador/viewer, aprobación separada de la propuesta, MFA estricto, ACL por cuenta (`rbac_mfa_matriz_test` 67, `spapi_controls_test`) | **VERIFICABLE** (en staging y modo estricto cloud) | Lista nominal de usuarios y roles reales; alta/baja documentada; miembros del panel del proveedor | José / custodio de accesos (sin designar) | Designar custodio y aprobador; exportar lista de usuarios por rol (sin hashes) |
| 3 | **Cifrado en tránsito** | Cloud exige indicación HTTPS del proxy y Host válido; HSTS; SP-API solo `https` al host EU (`spapi_controls_test`, `perimetro_cloud_test`) | **VERIFICABLE** a nivel de aplicación; TLS lo termina el proveedor | Versión mínima de TLS y certificado del dominio real: no probados | José | Captura de configuración TLS del servicio definitivo (Frankfurt) cuando exista; hasta entonces afirmar «HTTPS obligatorio en la aplicación» |
| 4 | **Plan de incidentes (revisión semestral, aviso a Amazon en 24 h)** | `docs/RESPUESTA_INCIDENTES_SP_API.md` V1.0 aprobado por escrito por José el 10/12/2026; revisión a 6 meses; aviso a `security@amazon.com` ≤24 h; simulacro sintético (`tools/ensayo_incidente_spapi.py`) | **PARCIAL**: plan documentado y aprobado; **implantación NO completa** | Archivar la aprobación original (no consta firma); suplente; recepción real de alertas (SMTP no verificado); ensayo con el equipo; custodia de expedientes en España; canal DPP confirmado por Privacidad; retención de registros | José (responsable único), suplente pendiente | Cerrar los 7 puntos. **Las dos respuestas «No» pueden pasar a «Sí» solo en cuanto a plan documentado y aprobado**; no a «probado/operativo» |
| 5 | **Contraseñas / MFA / rotación anual** | scrypt+sal; ≥12 caracteres, composición, historial de 10, vigencia máxima 365 días, TOTP individual en cloud, bloqueo tras 10 fallos 30 min, TOTP no reutilizable (`spapi_mfa_test`, `rbac_mfa_matriz_test`) | **VERIFICABLE** (código y tests sintéticos) | MFA y rotación de la cuenta de Seller Central/portal y del panel del proveedor: fuera del código, sin evidencia | José | Capturar ajustes de MFA de Seller Central, portal Amazon y panel del proveedor; fecha de última rotación |
| 6 | **Custodia de secretos** | Secretos solo por entorno, nunca en SQLite/repositorio; arranque rechaza credenciales en staging; procedimiento de MFA/rotación en `SP_API_SECURITY.md` | **PARCIAL** | Custodio y aprobador sin designar; clave RSA privada de la copia externa **sin custodio**; no hay secretos de Amazon aún (no existe app ni credencial) | José | Designar custodio/aprobador por escrito; fijar lugar de custodia de la clave privada (fuera del servicio y de Drive) |
| 7 | **Terceros / proveedores** | `docs/MATRIZ_FRANKFURT.md` §4: Render, GitHub/Microsoft, Google Drive, SMTP (por designar), Amazon, Keepa y IA desactivados | **PARCIAL** | DPA y subencargados de Render, Google y SMTP; región de Drive; Privacidad evalúa transferencias | José + asesoría legal | Obtener y archivar DPA y subencargados |
| 8 | **Fuentes externas de datos** | Solo `getCatalogItem` (catálogo propio); Keepa e IA desactivados por defecto; sin pedidos, inventario, finanzas ni PII | **VERIFICABLE** (alcance cerrado por código y test) | — | — | Declarar: «ninguna fuente externa activa; Keepa/IA desactivados y requieren doble activación» |
| 9 | **Copias y restauración** | Copia SQLite consistente + SHA-256; copia externa AES-256-GCM + RSA-OAEP (≥3072) probada con claves de ensayo | **PARCIAL** (ver §2) | Cifrado de volumen/snapshots; custodia externa; RPO/RTO reales | José | Ver §3 |

## 2. Evidencia Frankfurt, restauración RSA y custodia (conciliación)

- **Frankfurt:** producción y staging están hoy en **Oregón (EE. UU.)** (evidencia de AHT, no verificable desde el repo). Frankfurt es **objetivo**, no estado actual: requiere servicio nuevo y aprobación de costes (`PLAN_MIGRACION_FRANKFURT.md`, no ejecutado). **No debe afirmarse residencia en la UE ni ausencia de transferencias** en el portal. Aun en Frankfurt, el proveedor tiene matriz en EE. UU.
- **Restauración RSA:** `copia_externa` exige RSA ≥3072. Verificado con claves **efímeras de ensayo** en pruebas sintéticas (incluida la repetición local de la rama PRO-020: copia cifrada → restauración → mismo saldo y huella). Eso demuestra el **mecanismo**, no una restauración operativa con clave real ni RPO/RTO.
- **Custodia externa:** clave privada real y copia externa `.aht` **pendientes** (José, en su equipo). Hasta cerrarla, no declarar «copias externas cifradas y custodiadas».

## 3. Sandbox frente a producción; alcance actual frente a fases futuras

| Aspecto | Sandbox (futuro, sin credenciales aún) | Producción | Fases futuras (fuera del alcance actual) |
|---|---|---|---|
| Qué se pide ahora | Crear sandbox del portal es posible; **no existe app client** | Ninguna llamada real | Pedidos, inventario/FBA, finanzas, escritura y roles restringidos: **no solicitados**; cada uno exigirá nueva evaluación y DPP |
| Datos | Respuestas sintéticas del sandbox | ASIN propios, Amazon ES, `summaries` | PII: no en este alcance |
| Condición previa | Puertas cerradas por defecto | Auditoría independiente del SHA exacto + custodia + autorización expresa de José | — |

Regla: las pruebas sandbox nunca usan credenciales de producción ni se mezclan con el expediente de producción.

## 4. Propuesta de redacción veraz (para contrastar con las preguntas reales)

- **Red:** «La aplicación solo permite una operación de lectura (`getCatalogItem`) hacia un único host de SP-API de la UE, rechaza Host/Origin ajenos y exige HTTPS. La infraestructura de red del alojamiento la gestiona el proveedor; AHT no opera por sí misma firewall, IDS/IPS ni antimalware de red y no los declara como implantados.» *(No afirmar antimalware ni segmentación sin evidencia.)*
- **Acceso por función:** «Acceso nominal con roles administrador, aprobador y lector; quien propone no aprueba; MFA TOTP individual en entorno cloud.»
- **Cifrado en tránsito:** «HTTPS obligatorio en la aplicación (HSTS); conexiones salientes solo por HTTPS al host autorizado.»
- **Plan de incidentes:** «AHT dispone de un plan documentado (V1.0, aprobado por la dirección el 10/12/2026) con clasificación, contención, preservación, aviso a Amazon en un máximo de 24 h y revisión semestral. Su implantación (suplente, ensayo con el equipo, verificación de alertas) está en curso.»
- **Contraseñas/MFA:** «≥12 caracteres, historial de 10, vigencia máxima 365 días, TOTP individual y bloqueo por intentos fallidos.» *(Aplica a la aplicación; la cuenta de Amazon y el panel del proveedor se declaran por separado cuando haya evidencia.)*
- **Secretos:** «Secretos solo en variables de entorno del proveedor; no se almacenan en base de datos ni en el repositorio. No existen credenciales de SP-API creadas.» *(No declarar custodia designada hasta designarla.)*
- **Terceros:** relación de proveedores de `MATRIZ_FRANKFURT.md` §4; indicar «DPA en obtención».
- **Fuentes externas:** «Ninguna activa salvo SP-API catálogo propio.»

## 5. Lista única de cierres (orden recomendado)

1. Designar por escrito responsable de incidentes suplente, custodio de accesos/secretos, aprobador y responsable de privacidad. (José)
2. Archivar la aprobación original del plan de incidentes y fijar ubicación de custodia de expedientes en España. (José)
3. Ensayo del plan con el equipo y confirmación real de recepción de alertas (SMTP real aún no verificado). (José / Sergio)
4. Cerrar la custodia externa de la clave RSA y de la copia `.aht`; ensayo de restauración con clave real y medición de RPO/RTO. (José, en su portátil)
5. Evidencia del proveedor: protecciones de red, cifrado de volumen/snapshots, retención de logs, DPA y subencargados (Render, Google, SMTP). (José)
6. Evidencia de MFA y rotación de las cuentas de Seller Central, portal y panel del proveedor. (José)
7. Decidir Frankfurt (servicio nuevo, coste) y aceptación posterior; hasta entonces no afirmar ubicación UE. (José)
8. Evaluación de transferencias por Privacidad/asesoría legal. (Legal)
9. Validación del registro de IVA intracomunitario por Amazon (informado como pendiente; no depende de este expediente).
10. Contrastar las preguntas reales del portal con §4 y responder; **no enviar** hasta GO.

## 6. Criterios GO / NO-GO

**GO para enviar el registro de desarrollador (alcance `getCatalogItem`, solo lectura):** cierres 1–3 y 5–6 completos con evidencia archivada; redacción de §4 revisada por José y sin afirmaciones no demostradas; auditoría independiente del SHA exacto; autorización expresa de José.
**GO para crear credenciales/app:** lo anterior + aprobación del registro por Amazon + custodio de secretos designado + `preflight_primera_llamada` en limpio + autorización expresa. Primera llamada real solo con las puertas abiertas una a una.
**GO para producción:** cierre 4 (restauración real), 7 (Frankfurt aceptado) y 8, despliegue del SHA exacto aprobado, rollback acordado.
**NO-GO vigente** mientras falte cualquiera de los anteriores. Sin merge, despliegue, gasto ni acceso real en esta fase.
