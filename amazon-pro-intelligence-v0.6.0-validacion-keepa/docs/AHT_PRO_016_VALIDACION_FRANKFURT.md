# AHT-PRO-016 · Checklist de validación autenticada en Frankfurt y plan de activación gradual de SP-API (solo lectura)

**Esto es preparación: no se ha presentado ninguna solicitud, no se han usado datos ni permisos reales, no se ha tocado producción/Frankfurt.** Leyenda: **AUTOMATIZADO** (prueba reproducible en CI) · **MANUAL** (lo hace una persona/proveedor) · **NO PROBADO**.

## 1. Checklist de validación (Frankfurt, sesión autenticada futura)
| # | Control | Cómo se verifica | Evidencia / herramienta | Estado hoy |
|---|---|---|---|---|
| 1 | **Conciliación de SHA** (aprobado = desplegado) | `tools/comprobar_despliegue.py antes` (cabeza de rama reciente = SHA aprobado) y `despues --sha-desplegado` (el que declara el proveedor) | herramienta existente (`plantilla_frankfurt_test` 48/48) | AUTOMATIZADO el cotejo; el SHA desplegado real: **NO PROBADO** |
| 2 | Plantilla Frankfurt estricta (región, autoDeploy off, healthCheck) | `comprobar_despliegue.py` valida estructura | `plantilla_frankfurt_test` | AUTOMATIZADO |
| 3 | **TLS verificable desde una conexión real** (cadena+nombre, ≥TLS 1.2, caducidad ≥14 d, HSTS) | `python tools/validacion_frankfurt_016.py --base-url https://HOST --entorno produccion` (verificación SIEMPRE activa; autofirmado ⇒ FAIL) | `pro016_validacion_remota_test` 9/9 (servidor hostil y autofirmado) | herramienta lista; **ejecución real: NO PROBADO** |
| 4 | Salud / readiness mínimos sin datos | `/healthz` = `{"ok": true}` exacto | misma herramienta | AUTOMATIZADO / real NO PROBADO |
| 5 | Cabeceras (CSP, nosniff, DENY, no-store, HSTS) y sin banner de tecnología | misma herramienta | idem | idem |
| 6 | Denegación sin sesión + sin secretos en respuestas públicas | misma herramienta + `pro015_barrido_rutas_test` (86 rutas) | idem | AUTOMATIZADO / real NO PROBADO |
| 7 | **Separación demo/staging/producción** (producción NO muestra etiqueta STAGING; staging sí) | `--entorno`; `tools/verificar_separacion_demo.py` | idem; `demo_dos_bd_test` | AUTOMATIZADO / real NO PROBADO |
| 8 | **Logs sin secretos** | revisar logs del proveedor tras un flujo de login/alta con valores centinela; `ensayo_seguridad` ya lo cubre en sintético | `ensayo_seguridad` PASS | sintético PASS · **proveedor: NO PROBADO (MANUAL)** |
| 9 | **Restauración cifrada / SQLite** (RPO/RTO) | `tools/ensayo_seguridad.py`, `diagnostico_respaldo_sqlite`, `respaldo_remoto_*`, `migracion_segura_test` | RPO 0,17 s / RTO 0,004 s sintético | sintético PASS · **restauración real en disco Frankfurt: NO PROBADO (MANUAL)** |
| 10 | **Custodia de claves** (maestra, semillas TOTP, secretos SP-API fuera de SQLite; copia de la maestra fuera del servicio) | acta firmada de custodia (MANUAL) + `arranque_failclosed_test` (no arranca sin clave) | — | **NO PROBADO (MANUAL)** |
| 11 | **Respuesta a incidentes** (revocar token SP-API, rotar clave, sesiones) | `tools/ensayo_incidente_spapi.py` + `docs/RESPUESTA_INCIDENTES_SP_API.md` | PASS sintético | sintético PASS · **simulacro con proveedor: NO PROBADO (MANUAL)** |
| 12 | Acceso autenticado MFA de cada rol (admin/approver/viewer) en Frankfurt | persona con dispositivo real | `rbac_mfa_matriz_test` (sintético) | **NO PROBADO (MANUAL)** |
| 13 | **Dispositivo real** (móvil/escritorio del operador; Windows real) | pasos del operador en `VALIDACION_WINDOWS_OPERADOR.md` | CI Windows (no sustituye) | **NO PROBADO (MANUAL)** |

## 2. Plan de activación GRADUAL de SP-API (solo lectura, España) — sin ejecutar nada
Código existente que ya lo impone (verificado ahora con transportes ficticios, sin red: `tests/pro016_spapi_lectura_test.py`, 35 comprobaciones):
- **Doble activación** (`AMAZON_PRO_CONNECTORS` **y** `AMAZON_PRO_LIVE_SPAPI=1`); con una sola, no sale ninguna petición.
- **Deny-by-default**: allowlist de ASIN propios (`AMAZON_PRO_SPAPI_OWN_ASINS`) **vacía ⇒ nada sale**; ASIN fuera de la lista ⇒ bloqueado.
- **Una sola operación** en cloud (`getCatalogItem`); el servidor **fuerza** `marketplaceIds=A1RKKUPIHCS9HS` (España) e `includedData=summaries`: el cliente no puede cambiar mercado ni datos.
- El transporte (defensa en profundidad) deniega pedidos, inventario, finanzas, informes, feeds, listings, notificaciones, participaciones, métodos de escritura, hosts no-UE y HTTP sin TLS. **Ads cerrado**; Keepa fuera de este plan.

| Fase | Qué | Quién autoriza | Criterio de salida |
|---|---|---|---|
| G0 (hoy) | Todo desactivado; pruebas con transportes ficticios | — | `pro016_spapi_lectura_test` verde |
| G1 | Revisión independiente del plan y de permisos mínimos del rol SP-API (solo «Product listing/catálogo», sin pedidos/finanzas/informes) | ChatGPT audita; **José aprueba** | acta |
| G2 | Credenciales reales en el almacén de secretos del proveedor (nunca en repo) + allowlist con **1** ASIN propio | José | custodia firmada (#10) |
| G3 | Una lectura real manual `getCatalogItem` ES de ese ASIN, con alerta y revisión del log | José + independiente | log sin secretos (#8); resultado = resumen |
| G4 | Ampliar allowlist por lotes pequeños con go/no-go independiente cada vez | independiente | sin incidentes |
Revocación inmediata: retirar `AMAZON_PRO_LIVE_SPAPI` ⇒ vuelve a deny (probado en `pro016`, B1–B3); rotación de token según `RESPUESTA_INCIDENTES_SP_API.md`.
**Fuera de alcance (NO-GO):** Ads, Keepa real, escrituras, pedidos/finanzas/informes, otros mercados.

## 3. Decisiones y bloqueos EXTERNOS (no resolubles desde el repositorio)
1. Aprobación independiente de G1 y autorización expresa de José para G2–G4.
2. Credenciales y permisos reales de SP-API (rol mínimo) emitidos desde Seller Central por el titular.
3. Región real: **conciliada en §3-bis** (la mención a Oregón procede de una matriz anterior; ya no se afirma que Frankfurt no exista).
4. Custodia de la clave maestra y titular del acta; persona para el simulacro de incidentes.
5. Dispositivos reales y PC Windows del operador para el punto 12–13.
6. Dominio/certificado definitivo (para el punto 3).

## 4. Límites
Ningún PASS real de Frankfurt: todo lo remoto es **NO PROBADO**. Este PR añade pruebas y una herramienta de solo lectura que **no se ejecuta sola**.

## 3-bis. Conciliación región / inventario de servicios / SHA (revisión 27/12)
La referencia a Oregón de este documento venía de `docs/MATRIZ_FRANKFURT.md` (§0, «a3f00d6+»): evidencia aportada por AHT en una fecha anterior, con dos servicios en Oregón (producción `amazon-pro-intelligence`, staging `amazon-pro-intelligence-staging-7cna`; ids `srv-…` en la matriz). **Esa matriz es anterior** a la evidencia posterior del propio repositorio:

| Fuente en el repo | Qué recoge | Entorno |
|---|---|---|
| `docs/DESPLIEGUE_STAGING_ONBOARDING_005.md` | «staging de Frankfurt **existente**, ya desplegado con `ccc47a9`, disco `/data`, MFA del admin operativo, AUTO-DEPLOY OFF»; no se crea servicio nuevo | **staging Frankfurt** |
| `docs/DESPLIEGUE_STAGING_ONBOARDING_006.md` | histórico: Frankfurt tuvo MFA activo sin `AMAZON_PRO_STAGING=1`; el modo efectivo se verifica en solo lectura, no se supone | **staging Frankfurt** |
| `docs/ALTA_INDIVIDUAL_VIEWER.md` (AHT-FRA-ALTA-001) | procedimiento soportado por `ccc47a9`; pruebas 01–11 sobre «staging Frankfurt» | **staging Frankfurt** |
| `plantilla_frankfurt_test` / `comprobar_despliegue.py` | plantilla con `region: frankfurt`, autoDeploy off, healthCheck `/healthz` | plantilla (no el servicio real) |

**Conciliación (sin tocar Render ni crear servicios):**
- **Staging**: la evidencia posterior indica un servicio staging en Frankfurt con `ccc47a9` y Auto-Deploy OFF. Es la fuente de mayor fecha, pero sigue siendo **evidencia documental aportada por AHT, NO verificada remotamente desde aquí**.
- **Producción**: no hay evidencia posterior de cambio; la última constancia (matriz) es **Oregón**. Se mantiene como «sin verificar», **sin afirmar** que producción esté ya en Frankfurt ni que no exista allí.
- **Los servicios de Oregón** de la matriz pueden seguir existiendo (no hay evidencia de baja): inventario completo = **PENDIENTE de verificación** por el titular desde el panel.
- **SHA**: el staging Frankfurt consta con `ccc47a9`; los candidatos (PR #22–#27) NO están desplegados. La reconciliación SHA real se hace con `tools/comprobar_despliegue.py antes/despues` y `tools/validacion_frankfurt_016.py` (solo lectura) cuando José los ejecute o autorice contra una URL concreta.

**Qué se corrige:** antes se leía «región = Oregón» para todo; ahora: staging = Frankfurt (documentado, no verificado), producción = último dato Oregón (no verificado). Ninguna afirmación se basa en pruebas remotas realizadas en esta sesión (NO PROBADO).

**Actualización 27/12 (consulta de solo lectura al proveedor aportada por ChatGPT, comentario 8117678949):** el staging Frankfurt existente está activo (Auto-Deploy OFF, `/data`, `/healthz`) y su SHA realmente live es **`b63005372c1add9c7dcb128d2bc2218c03305695`** (ONBOARDING-012); sustituye al `ccc47a9` citado arriba. Sigue sin verificarse desde esta sesión (NO PROBADO por Claude).
