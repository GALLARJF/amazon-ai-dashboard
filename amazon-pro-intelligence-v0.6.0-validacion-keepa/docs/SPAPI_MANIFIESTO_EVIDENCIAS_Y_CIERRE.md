# Manifiesto de evidencias sanitizado y checklist de cierre — SP-API (respuesta consolidada)

**Fecha:** 29/12/2026 · **Estado:** NO-GO para SP-API real. Documento sin secretos, credenciales, correos reales, NIF ni datos de clientes. No se envía formulario ni se despliega nada. Primera prueba real prevista únicamente: `getCatalogItem` + `includedData=summaries`, ASIN propio, Amazon ES, lectura.

**Tipos de evidencia:** **[V]** verificada por Claude (reproducible en el repositorio/CI) · **[O]** comunicada por el operador (José) mediante captura u otro medio; **no** verificada de forma independiente · **[P]** pendiente (no existe aún) · **[S]** simulada/de ensayo (no es producción).

## 1. Manifiesto de evidencias
| ID | Requisito | Prueba / evidencia | Tipo | Responsable | Estado |
|---|---|---|---|---|---|
| E01 | Alcance cerrado: solo lectura, `getCatalogItem`, `summaries`, ASIN propios ES, sin PII/pedidos/finanzas/inventario/escritura | `spapi_controls_test`, `perimetro_cloud_test` (CI verde); borrador del portal (alcance corregido) | [V] código · [O] borrador del portal | Claude / José | Cumplido en código; borrador del portal sin verificar |
| E02 | Acceso por función (RBAC) y MFA TOTP individual | `rbac_mfa_matriz_test`, `spapi_mfa_test` | [V] | Claude | Cumplido (aplicación) |
| E03 | Contraseñas ≥12, historial 10, vigencia 365 d, bloqueo por fallos | `spapi_mfa_test`, `acceso_010_test` | [V] | Claude | Cumplido (aplicación) |
| E04 | HTTPS obligatorio/HSTS, host permitido, salida limitada | `perimetro_cloud_test` | [V] | Claude | Cumplido (aplicación); TLS del dominio definitivo [P] |
| E05 | Auditoría encadenada y copias consistentes | `ensayo_seguridad` (audit_rows=7, verify_audit) | [V]/[S] | Claude | Cumplido (mecanismo) |
| E06 | Copia externa cifrada AES-256-GCM + RSA-OAEP ≥3072 | `ensayo_seguridad`, `migracion_segura_test` (claves de ensayo) | [V]/[S] | Claude | Cumplido (mecanismo) |
| E07 | **Restauración real con RSA v2** (copia operacional PR28: integridad True, 75 filas de auditoría) | Captura aportada por José | **[O]** | José | **No verificada de forma independiente**; falta SHA-256 del `.aht`, UTC y equipo (ver §3) |
| E08 | **Staging Frankfurt** (región, SHA desplegado) | Verificación independiente de ChatGPT en Render (solo lectura, 30/12/2026) + cotejo propio del SHA con `git ls-remote` | **[V]** | ChatGPT / Claude | **PASS parcial:** servicio `amazon-pro-intelligence-staging-fra`, región Frankfurt, rama `candidate/admin-ui-012`, LIVE 16/12/2026, SHA `b63005372c1add9c7dcb128d2bc2218c03305695` (**coincide con la punta remota** de la rama), autodeploy desactivado, disco 1 GB en `/data`, `/healthz` → `{"ok":true}`. **No es el candidato PR30; no desplegado; no es producción.** |
| E09 | Producción y staging antiguo en Oregón | Confirmado por ChatGPT en Render (solo lectura, 30/12/2026): producción `amazon-pro-intelligence` y `amazon-pro-intelligence-staging-7cna` en Oregón | **[V]** | ChatGPT | **PASS**; ningún servicio modificado; no confundir con E08 |
| E10 | Custodia externa del `.aht` cifrado en Drive | Verificación independiente de ChatGPT en metadatos de Drive (30/12/2026); no se descargó ni abrió el archivo ni se tocaron claves | **[V]** | ChatGPT | **PASS (copia cifrada + cotejo de huella):** `Frankfurt-PR28-2026-12-27-RSA-v2.aht`, 336296 bytes, SHA-256 `ff1227c30b4b1d19b6dea57c3ced64427c95dce6552d8b9159cc2f496968b4e7` idéntico al de creación/restauración local del 27/12; carpeta privada, `shared=false`, único permiso propietario nominal, sin acceso público. La copia anterior `Frankfurt-2026-12-15.aht` (307624 bytes) NO es la RSA v2. Sin identificadores de Drive en el repo. **La custodia de la clave sigue abierta: ver E11** |
| E11 | Custodia independiente de la clave privada RSA v2 y custodio suplente | — | [P] | José | **Abierto** |
| E12 | Plan de respuesta a incidentes V1.0 aprobado y notificación a Amazon ≤24 h documentada | `RESPUESTA_INCIDENTES_SP_API.md` (aprobación escrita 10/12, sin firma) | [V] documento · [O] aprobación | José | Aprobado documentalmente; **aprobación original sin archivar; suplente sin designar** |
| E13 | Ejercicio del plan (simulacro local) | `ensayo_incidente_spapi`: detección→clasificación→contención→comunicación (sin envío)→recuperación = PASS | [V]/[S] | Claude | Realizado en local con datos ficticios (§2); **ensayo con el equipo: pendiente** |
| E14 | Canal de notificación | `simulacro_alerta` en seco (sin conexión) y `ensayo_seguridad` (2 destinatarios, 3 en críticas, reintento aislado, cero SMTP) | [V]/[S] | Claude | Mecanismo probado **en simulado**; **recepción real no verificada** (SMTP real no probado) |
| E15 | RPO/RTO | Ensayo local: RPO ≈0,2 s / RTO ≈0,003 s (última ejecución archivada: 0,211 s / 0,003 s) con 1 registro posterior al snapshot perdido, BD sintética de 7 filas de auditoría | [S] | Claude | **Solo orientativo**; el RPO/RTO real exige restaurar E07 (§3) |
| E16 | Secretos fuera del código y del repo; no existen credenciales SP-API ni app client | CI sin secretos; borrador del portal: «no se creó app ni credencial» | [V] repo · [O] portal | José | Cumplido en repo; portal sin verificar |
| E17 | MFA y rotación de cuentas Seller Central, portal Solution Provider, Render, GitHub, Google | — | [P] | José | **Abierto** (capturas de ajustes sin datos personales) |
| E18 | Proveedor: protecciones de red, cifrado de volumen/snapshots, retención de logs, DPA y subencargados (Render, Google, SMTP) | Documentación pública oficial de Render (DPA, discos, regiones, TLS) revisada por ChatGPT | **[V] parcial** | José / asesoría legal | **PARCIAL:** son declaraciones del proveedor, no auditoría independiente ni prueba de controles concretos. Pendiente: evaluación legal, subencargados, otras cuentas (Google, SMTP) y retención; firewall/IDS-IPS/antimalware/segmentación **no demostrados** |
| E19 | Evaluación de transferencias internacionales | — | [P] | Privacidad/asesoría legal | **Abierto** |
| E20 | Registro de IVA intracomunitario validado por Amazon | Informado como pendiente | [O] | José/Amazon | Pendiente externo |

## 2. Simulacro local de incidentes y recuperación (reproducible, sin red)
Ejecutado el 29/12/2026 sobre el árbol con PR #10 como ancestro; datos y credenciales **ficticios**; ninguna conexión a Amazon, SMTP ni Drive. Salidas sanitizadas archivadas en `docs/evidencias/`.
- `python -m tools.ensayo_incidente_spapi` → **PASS**: aviso ficticio de exposición, clasificación crítica, contención (conector deshabilitado, credencial antigua rechazada), evaluación de comunicación **sin envío**, recuperación con credencial nueva ficticia, cero conexiones externas.
- `python -m tools.ensayo_seguridad` → **PASS**: alertas simuladas (2 destinatarios, 3 en críticas, reintento aislado, **cero SMTP**) y copia cifrada + restauración: `rpo_seconds=0.211`, `rto_seconds=0.003`, 1 registro posterior al snapshot perdido (esperado), 7 filas de auditoría, sesiones anteriores revocadas, manipulación detectada.
- `python -m tools.simulacro_alerta --to <dirección .invalid>` **sin** `--confirmar-envio` → «SIMULACIÓN EN SECO: no se ha enviado ningún correo»; solo asunto y `Message-ID` (configuración con dominios `.invalid`).
Lo que NO demuestra: recepción real de alertas, restauración con clave y copia reales, tiempos reales del entorno de producción/Frankfurt.

## 3. Verificaciones que faltan al operador (mínimas y exactas)
1. **Frankfurt (E08):** de la captura del panel, anotar **región**, nombre de servicio, **SHA de commit desplegado** y rama; yo cotejo el SHA con `git ls-remote` (sin acceso directo al panel). Indicar la URL del servicio para comprobar `/healthz` (solo estado) cuando se autorice una consulta.
2. **Restauración real (E07/E15):** en la estación de confianza, con `Measure-Command` (PowerShell) ejecutar `python -m tools.copia_externa restore --db NUEVA.db --archive COPIA.aht --key PRIVADA.pem --sha256 HASH` y anotar: SHA-256 del `.aht`, fecha/hora UTC de creación de la copia (RPO = ahora − creación), duración del comando (RTO), `integridad=True`, filas de auditoría (esperadas 75). **No pegar claves ni rutas privadas.**
3. **Custodia externa (E10/E11):** confirmar nombre del `.aht` en Drive, su SHA-256 (debe coincidir), cuenta/región de Drive, que el acceso es nominal y **no** público, y que la clave privada **no** está en Drive. Designar **custodio suplente** y lugar de custodia independiente de la clave.
4. **MFA y rotación (E17):** captura de ajustes de MFA de Seller Central, portal Solution Provider, Render, GitHub y Google (sin datos personales) y fecha de última rotación.
5. **Proveedor (E18/E19):** DPA y subencargados de Render y Google; documentación de cifrado de volumen y de protecciones de red; retención de logs.
6. **Canal de notificación real (E14):** con autorización expresa, **una** ejecución de `simulacro_alerta … --confirmar-envio` a una dirección interna ya configurada y confirmación de recepción por el destinatario y el suplente.
7. **Plan de incidentes (E12):** archivar la aprobación original y designar suplente; programar el ensayo con el equipo.

## 4. Formulario SP-API (veraz)
Se mantiene la tabla de §7.5 de `SPAPI_PORTAL_CONCILIACION_SEGURIDAD.md`: **solo se responde lo demostrado**; red (firewall/IDS-IPS/antimalware/segmentación), custodia de secretos, cuentas externas y DPA quedan **pendientes**; el plan de incidentes se declara como «documentado y aprobado», no como «operativo/probado». **No se envía ningún formulario.**

## 5. Checklist de cierre y GO/NO-GO
- [ ] E07 restauración real verificada con RPO/RTO medidos (§3.2)
- [x] E08 Frankfurt cotejado (región, SHA, `/healthz`) y separado de producción (PASS parcial: staging, no candidato PR30)
- [x] E10 copia cifrada RSA v2 en Drive privado con SHA-256 coincidente
- [ ] E11 custodia independiente de la clave RSA v2 + custodio suplente
- [ ] E12 aprobación archivada, suplente, ensayo con el equipo
- [ ] E14 canal de notificación real confirmado (con autorización)
- [ ] E17 MFA/rotación de cuentas · E18 (parcial) / E19 proveedor y transferencias · E20 IVA: verificar directamente en Seller Central, sin presuponer estado
- [ ] Respuestas del formulario contrastadas con el texto exacto del portal; las no acreditadas, pendientes
- [ ] Autorización de Amazon al registro · **doble revisión** (Claude y ChatGPT) · autorización expresa de José
**GO:** todos los puntos marcados. **NO-GO vigente** (sin SP-API real, sin credenciales, sin despliegue, sin merge).
