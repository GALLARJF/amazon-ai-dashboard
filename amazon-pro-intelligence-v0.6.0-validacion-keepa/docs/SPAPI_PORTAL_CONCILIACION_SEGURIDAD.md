# Conciliación del expediente de seguridad (PR #10) con el cuestionario del Solution Provider Portal

**Fecha:** 29/12/2026 (v2 tras la revisión de ChatGPT del mismo día) · **Estado:** borrador para decisión de José. Documentación solamente: no se envía el formulario, no se crea app ni credencial, no se hacen llamadas a Amazon, no se toca producción. Sin secretos, NIF ni datos personales.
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

## 7. Ampliación v2 (revisión de ChatGPT, 29/12/2026)

### 7.1 Entornos: evidencias SEPARADAS (no confundir ubicaciones)
| Entorno | Región | Evidencia | Estado | Qué NO se puede afirmar |
|---|---|---|---|---|
| **Producción** `amazon-pro-intelligence` | **Oregón (EE. UU.)** | `MATRIZ_FRANKFURT.md` §0: evidencia del panel aportada por AHT (no verificable desde el repo); falta archivar la captura | Evidencia declarada, **sin captura archivada** | Que esté en la UE; que la infraestructura del proveedor esté verificada |
| **Staging antiguo** `…-staging-7cna` | **Oregón (EE. UU.)** | Ídem | Ídem | Ídem |
| **Staging Frankfurt** (servicio nuevo, probado antes según ChatGPT/José) | Frankfurt (UE) | **Ninguna en este repositorio**: no hay URL, región del panel, SHA desplegado ni resultado de pruebas archivados; yo no lo he visto | **PENDIENTE de archivar** (captura de región, SHA desplegado, `/healthz`, resultado de las pruebas, fecha) | Que producción esté en Frankfurt; que Frankfurt elimine por sí solo las transferencias; que la infraestructura del proveedor (red, cifrado de volumen) esté verificada |
Regla: en el formulario cada afirmación de ubicación se refiere a un entorno concreto con su evidencia. Hasta archivar la prueba de Frankfurt y decidir la migración de producción, no se declara ubicación UE para producción.

### 7.2 Copia operacional con clave RSA v2 (evidencia real) frente a claves de ensayo
| Concepto | Claves de ENSAYO (CI/PRO-020) | Copia operacional PR28 con RSA v2 (José) |
|---|---|---|
| Qué demuestra | Que el mecanismo (AES-GCM + RSA-OAEP ≥3072) cifra, restaura y conserva el saldo/huella | Que **una copia real** se creó y restauró en local: `integridad=True`, **75 filas de auditoría** (según captura aportada por José/ChatGPT) |
| Verificado por mí | Sí (tests reproducibles) | **No**: no he visto la captura, la clave ni el `.aht`; se toma como evidencia declarada |
| Qué NO demuestra | Restauración real, custodia, RPO/RTO | **Custodia externa en Drive, custodia independiente de la clave nueva, cifrado de volumen, RPO/RTO, restauración en el servicio definitivo** |
Para archivar sin secretos: SHA-256 del `.aht`, fecha/hora UTC, tamaño, resultado literal de `verificar`, nº de filas de auditoría (75), equipo donde se restauró y confirmación de que la clave privada no está en el servicio ni en Drive. **Estado de custodia: NO cerrado** hasta confirmación verificable de (a) ubicación del `.aht` cifrado en Drive corporativo y región de la cuenta y (b) custodio y lugar de la clave privada nueva, independientes entre sí.

### 7.3 Controles reales frente a no demostrados (resumen)
| REALES (verificables) | NO DEMOSTRADOS / pendientes |
|---|---|
| Acceso por roles + MFA TOTP + política de contraseñas (código y tests) | Firewall, IDS/IPS, antimalware, segmentación (proveedor / equipos) |
| HTTPS obligatorio y HSTS en la aplicación; salida limitada a `getCatalogItem` | TLS mínimo y certificado del dominio definitivo |
| Auditoría encadenada, copias consistentes, mecanismo de copia cifrada | Cifrado de volumen/snapshots; custodia externa; RPO/RTO reales |
| Alcance cerrado (solo lectura, ASIN propios, sin PII) | Ejercicio operativo del plan de incidentes; SMTP real; suplente |
| Plan de incidentes y notificación a Amazon **aprobados documentalmente** (V1.0, 10/12) | MFA/rotación de cuentas Amazon y proveedor; DPA/subencargados; Frankfurt acreditado |
**Plan aprobado ≠ ejercicio operativo:** la aprobación escrita (sin firma) no equivale a haberlo probado.

### 7.4 Ensayo INOCUO propuesto (incidente, recuperación y canal de notificación)
Todo con datos y entorno desechables; **nada se envía a Amazon** (`security@amazon.com` no se usa en el ensayo: solo se redacta el borrador) y no se revela ningún secreto.
1. **Simulacro de incidente (sin red):** `python -m tools.ensayo_incidente_spapi` con aviso FICTICIO. Medir tiempo de clasificación y decisión de comunicación (decidir «notificaría», sin enviar). Archivar: hora UTC, gravedad asignada, decisión, tiempo.
2. **Canal de notificación:** `python -m tools.simulacro_alerta --to DIRECCION_INTERNA` **sin** `--confirmar-envio` (solo muestra asunto y `Message-ID`, sin conexión). Con autorización expresa de José, una única ejecución con `--confirmar-envio` a una dirección interna ya configurada (mensaje `[SIMULACRO]`). Éxito = recepción confirmada por el destinatario nominal y el suplente. Si falla, queda como pendiente; no se declara el canal operativo.
3. **Recuperación:** en estación de confianza, restaurar la copia RSA v2 en una BD **nueva** (`copia_externa restore … --sha256`), comprobar `integridad=True` y 75 filas de auditoría, revocación de sesiones previas, y registrar hora de inicio/fin (RTO) y antigüedad de la copia (RPO). Ninguna clave se pega en el chat ni en el repo.
4. **Cierre:** acta con fecha, participantes (responsable y suplente), resultados y acciones; solo entonces la respuesta del formulario puede decir «ensayado».
Criterio de éxito común: todos los pasos reproducibles, sin secretos en logs, y fallos registrados como acciones correctivas.

### 7.5 Respuestas del formulario: conciliación con evidencia (no se envía nada)
| Tema | Respuesta propuesta | Evidencia | Decisión |
|---|---|---|---|
| Firewall / IDS-IPS / antimalware / segmentación | **Pendiente**; no responder «Sí» | Ninguna | PENDIENTE |
| Acceso por función | Sí (roles y MFA en la aplicación) | tests RBAC/MFA | RESPONDER tras listar usuarios reales |
| Cifrado en tránsito | Sí a nivel de aplicación; TLS del dominio definitivo pendiente | tests perímetro | RESPONDER acotado |
| Plan de incidentes | «Sí» **solo si la pregunta pide existencia/documentación**; si pide «probado/operativo» ⇒ pendiente | Plan V1.0 aprobado; sin ejercicio | PENDIENTE de ensayo (7.4) para cualquier redacción de «operativo» |
| Notificación a Amazon en 24 h | Política documentada; **no ejercitada** | Plan §5 | Igual que el anterior |
| Contraseñas/MFA/rotación 365 d | Sí para la aplicación; cuentas Amazon/proveedor pendientes de evidencia | tests + capturas pendientes | RESPONDER solo la parte demostrada |
| Custodia de secretos | Pendiente (custodio sin designar; no existen secretos Amazon) | — | PENDIENTE |
| Terceros / fuentes externas | Lista de proveedores; DPA pendientes; fuentes externas: ninguna activa | `MATRIZ_FRANKFURT.md` | RESPONDER lo documental; DPA pendiente |
Regla de oro: **ninguna respuesta se envía sin evidencia archivada; las no acreditadas quedan pendientes; no hay envío de declaraciones inexactas.**

### 7.6 Coordinación con el candidato integrado (PR #30)
La validación integral de coworkers y Director está en PR #30 (`AHT_PRO_021_VALIDACION_INTEGRAL.md`). El perfil privado Product Listing (borrador) cubre solo `getCatalogItem`/`summaries`, ASIN propios ES. No se crean credenciales, no se activa API real y no se despliega hasta autorización de Amazon, cierre de este PR y **GO explícito de Claude y de ChatGPT**.

### 7.7 Recomendación actual
**NO-GO** para enviar el registro, crear credenciales o conectar Amazon. Pendientes mínimos para GO de registro: custodia externa y de clave verificables (7.2), evidencia de Frankfurt archivada (7.1), ensayo 7.4 completado, evidencia del proveedor y de MFA de cuentas, y revisión de las respuestas de 7.5 contra el formulario real.
