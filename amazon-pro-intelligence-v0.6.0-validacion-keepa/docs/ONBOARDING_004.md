# AHT-PRO-ONBOARDING-004 · Incorporación por invitación, gestión de usuarios y custodia cifrada del segundo factor

Estado: **candidato en PR borrador. No fusionado, no desplegado, Render sin tocar. Todas las pruebas de este documento son SINTÉTICAS (CI, reloj simulado, sin red).**
La validación real en Frankfurt con dispositivos reales está **PENDIENTE / NO PROBADA**. Base: rama integrada #13 (`ecc6ef4` = congelada `ccc47a9` + icono/instalación + alta individual). La rama congelada no se modifica.

## 1. Qué cambia
| Pieza | Fichero | Resumen |
|---|---|---|
| Núcleo de identidad | `backend/identidad.py` | invitaciones, canje atómico, contraseña elegida por el titular, TOTP cifrado, recuperación, suspensión, auditoría |
| Integración | `backend/store.py`, `server.py`, `backend/arranque.py` | el factor se lee del entorno (compatibilidad) o de BD cifrada; rutas `/alta`, `/api/alta/*`, `/api/admin/*`, `/api/me/password`; arranque fail-closed |
| Alta del titular | `alta.html`, `js/alta.js` | página pública; token solo en el fragmento `#`, borrado de la URL antes de enviarlo |
| Panel | `js/usuarios.js`, `index.html`, `js/nav.js` | Administración › Usuarios (solo administrador) y «Mi contraseña» (todos) |
| Perfil ejecutivo | `server.py` (`VIEWER_GET`, `VIEWER_GET_PREFIX`, `VIEWER_GET_DENY`) | el visor **ya no se eleva a administrador**: lista cerrada de lecturas validada en servidor |
| QR | `requirements-ops.txt` → `segno==1.6.6` (wheel `py3-none-any`, sha256 `28c7d081…190c7`, ya en `requirements-ci-hashes.txt`) | generación local, pura Python, sin dependencias; ningún servicio externo |
| Clave maestra | `tools/generar_clave_maestra.py` | solo para el operador; imprime en terminal, no escribe ficheros |
| Pruebas | `tests/onboarding_004_test.py` (106 comprobaciones) + `tests/viewer_test.py` actualizado | ver §6 |

## 2. Perfiles (validados siempre en el servidor)
- **ADMIN** (dirección/administración): único que gestiona usuarios. Nunca se crea por invitación; su alta/recuperación es un procedimiento del operador (variables de entorno).
- **VIEWER** (supervisión ejecutiva): solo lectura por lista cerrada. Rol real `viewer`; no ve auditoría, uso de IA, Keepa, respaldos, registros ni administración.
- **APPROVER** (aprobaciones autorizadas): invitable; en staging sigue sin poder escribir nada comercial (staging es de solo lectura). `analyst` también es invitable.
- Lectura del visor (200): `/api/me, /api/accounts, /api/status, /api/ai/status, /api/amazon/ops, /api/catalog, /api/discovery/last, /api/news, /api/eu/{overview,economics,benchmark,k3,k3/consultas}` y los paneles de lectura `/api/{v06,v07,v08,k4,bench7}/…` (cuyos manejadores siguen exigiendo rol para lo sensible).
- **Cambio de comportamiento documentado**: dejan de ser legibles por el visor `/api/ai/usage`, `/api/ai/calls`, `/api/coworkers/status`, `/api/records`, `/api/audit`, `/api/keepa/*`, `/api/eu/export`, `/api/discovery/plan`, `/api/v06/ai/calls`, `/api/v07/respaldo`. En producción cloud (no staging) el visor sigue denegado salvo `AMAZON_PRO_VIEWER_PRODUCCION=1` (apagado por defecto; no se activa aquí).

## 3. Matriz de seguridad
| Requisito | Control | Prueba |
|---|---|---|
| Sin credenciales provisionales | no hay contraseñas intermedias: el titular fija la suya | B/C |
| Token aleatorio, solo hash | `secrets.token_urlsafe(32)`; BD guarda SHA-256 | B13 |
| Caducidad configurable | 3 min…14 días (por defecto 72 h); sesión de alta 15 min | B11, B18, C23 |
| Un solo uso y atómico | `UPDATE … WHERE state='pendiente' AND expires_at>? ` con `rowcount==1` | C6, C21 (12 hilos → 1 éxito) |
| Revocación | admin; también `bloqueada` tras 5 códigos erróneos | B16/B17, C22 |
| Fuerza bruta | limitador por IP en `/api/alta/*` (20/min), por cuenta en login/reauth/cambio, bloqueo por invitación | C24 |
| Contraseña del titular | ≥12, política existente (variedad, no contiene usuario), scrypt+sal, historial 11, antigüedad mínima, caducidad 365 d | C8, E |
| El admin no puede recuperar contraseñas | solo existe el hash; recuperación = nuevo enlace; el titular fija contraseña **y** TOTP nuevos | F10–F14 |
| TOTP por QR + confirmación | cuenta no se crea ni activa hasta confirmar un código válido; el código de confirmación no sirve para login (anti-replay) | C7, C14, C16 |
| Sin fuga del token | solo en fragmento `#`; `history.replaceState` antes del POST; token en cuerpo; `Referrer-Policy: no-referrer`; `no-store`; sin analítica ni recursos externos; registros sin secretos | C2, C3, J2, J3 |
| Custodia TOTP | AES-256-GCM, nonce de 12 B único, AAD = `aht-totp|usuario|versión`, versiones de clave, rotación, fail-closed sin clave | A, C20, G, H |
| Manipulación | etiqueta GCM; texto alterado o trasplantado a otro usuario → factor ilegible → login denegado y auditado | G1, G3, G4 |
| Clave perdida / restauración | clave distinta → titulares no entran (admin de entorno sí); copia + clave correcta → entran | H2–H4 |
| QR local | `segno` fijado con versión y hash; SVG generado en memoria, devuelto en la respuesta y nunca persistido ni registrado; si falla, error (no se usa servicio externo) | C10, C11, H1 |
| Administración | sesión real de admin (no el visor elevado), CSRF, reautenticación (contraseña + TOTP nuevo, válida 5 min) para cada operación; no se puede suspender uno mismo ni al último admin; auditoría sin secretos | B, F, D4 |
| Staging escribe lo mínimo | solo `/api/alta/*`, `/api/admin/*`, `/api/me/password`, login/logout; todo lo comercial/conectores/SP-API/coworkers sigue 403 | I1, I2 |
| Aplicación instalable | icono, manifest, botón de instalar y HTTPS de PR #11 intactos; sin service worker ni caché de datos autenticados | `icono_aht_pro_test` 29/29 |

## 4. Variables nuevas (nombres, sin valores)
- `AMAZON_PRO_ONBOARDING=1` — activa invitaciones y gestión de usuarios. Sin ella el comportamiento es idéntico al de ccc47a9 (las rutas nuevas responden como antes).
- `AMAZON_PRO_SEED_KEY` — clave maestra `v<N>:<base64 de 32 bytes>`; varias separadas por coma (la primera cifra, todas descifran). **Obligatoria si hay ONBOARDING**; si falta o es inválida **no se abre el puerto** (`SEED_KEY_AUSENTE/INVALIDA`, `QR_NO_DISPONIBLE`).
- `AMAZON_PRO_VIEWER_PRODUCCION` — (apagada) permite la lectura ejecutiva en producción cloud.
- Siguen siendo necesarias `AMAZON_PRO_ADMIN_PASSWORD` y `AMAZON_PRO_MFA_CONFIG` con el factor del administrador (también en staging cuando hay ONBOARDING, porque el MFA pasa a ser obligatorio).

## 5. Custodia de la clave maestra y límite honesto
La clave vive **fuera de la BD y de las copias** (solo en el secreto del proveedor y en una copia offline del operador). Sin clave no hay factores legibles (fail-closed).
**Un operador con acceso privilegiado al servidor o al panel del proveedor puede, técnicamente, leer la clave maestra y por tanto descifrar los factores. Esto NO es aislamiento absoluto frente al administrador del proveedor**; reduce el riesgo frente a fugas de BD/copias y obliga a manipulación activa. Custodio principal: operador de AHT. Custodio alterno: **pendiente de aceptación** (no se atribuye a nadie). No se usan servicios externos de claves.

## 6. Pruebas (sintéticas)
`tests/onboarding_004_test.py` — 106/106: arranque fail-closed (A), administración e invitaciones válidas/caducadas/revocadas (B), alta, reutilización y canje concurrente, bloqueo y límites (C), perfil ejecutivo y escalada de privilegios (D), contraseñas (E), gestión/recuperación/auditoría (F), manipulación y AAD (G), respaldo/restauración/clave perdida/rotación (H), escritura limitada en staging (I), cabeceras y ausencia de secretos en registros (J).
Regresión completa de ccc47a9: perimetro_cloud 22, rbac_mfa_matriz 67, spapi_controls, spapi_mfa, v070_security 23, viewer 32 (actualizada al nuevo contrato), envfile 21, arranque_failclosed 37, plantilla_frankfurt 48, icono 29, alta_individual 35, alertas, v100 persistencia/respaldo, migracion_segura 76, ensayos seguridad/incidente. CI Linux y Windows: ver el PR.
**NO PROBADO (real):** alta con dispositivos reales, apps de autenticación reales, lectura del QR con cámara, instalación/icono en móviles, Frankfurt desplegado con ONBOARDING.

## 7. Procedimiento de despliegue (cuando la dirección lo autorice; NO ejecutado)
1. Operador: `python tools/generar_clave_maestra.py` → guardar en el gestor de secretos del proveedor **y** copia offline separada.
2. En el **staging de Frankfurt** definir `AMAZON_PRO_ONBOARDING=1` y `AMAZON_PRO_SEED_KEY`; conservar el resto. Desplegar el SHA exacto del PR.
3. Arranque: si falla algún control el servidor no abre el puerto (mensaje con códigos, sin valores).
4. Administrador: entrar, **Administración › Usuarios**, reautenticarse, crear invitación (perfil y caducidad), copiar el enlace (se muestra una vez) y enviarlo por un canal privado.
5. Titular: abrir el enlace, elegir contraseña, escanear el QR, escribir el código de 6 cifras.
6. Producción: no se toca. El visor sigue denegado en producción.

## 8. Migración de BD
Automática e idempotente al arrancar con ONBOARDING (`CREATE TABLE IF NOT EXISTS`): tablas `invitations` y `factor_store`. No modifica tablas existentes. Sin ONBOARDING no se crean.

## 9. Rollback
1. Redesplegar el SHA anterior (`ecc6ef4` o `ccc47a9`). Las tablas nuevas son inertes para ese código.
2. Los usuarios creados por invitación **no podrán iniciar sesión** con el código anterior (su factor está en `factor_store`, que no lee): es el comportamiento seguro esperado. Para restaurarles el acceso: volver a la versión nueva o alta por el procedimiento clásico.
3. Quitar `AMAZON_PRO_ONBOARDING`/`SEED_KEY` desactiva las rutas nuevas.

## 10. Respaldo y restauración
- La BD (con `factor_store` cifrado) se respalda con el procedimiento existente. **La clave maestra NO está en la copia**: se respalda aparte.
- Restaurar BD + clave correcta → los titulares entran (H4). BD sin clave correcta → no entran; el admin de entorno sí (H2/H3) y puede reinvitar.
- Rotación: anteponer `v2:…` a `AMAZON_PRO_SEED_KEY` (`v2:…,v1:…`), reiniciar, ejecutar `Identity.rotate_key()` (re-cifra todo con v2; probado H5/H6) y retirar `v1` (H7).

## 11. Manual del administrador
Administración › Usuarios: (1) **Confirmar** con contraseña + código TOTP nuevo (válido 5 min). (2) **Invitar**: usuario, perfil (viewer/analyst/approver) y horas de validez; copiar el enlace una sola vez. (3) Tabla de usuarios: suspender/reactivar, cerrar sesiones, **recuperar acceso** (genera enlace nuevo; el titular fija contraseña y TOTP nuevos). (4) Invitaciones: revocar. (5) Auditoría de acceso: eventos de identidad sin secretos. El administrador nunca ve contraseñas ni semillas. Un código TOTP no puede reutilizarse: si acabas de entrar, espera al siguiente código para confirmar.

## 12. Guía del usuario
1. Abre el enlace que te enviaron (es personal, de un solo uso y caduca). 2. Elige una contraseña de al menos 12 caracteres, que no contenga tu usuario. 3. Escanea el QR con una app de autenticación (o usa la clave manual). 4. Escribe el código de 6 cifras: tu cuenta queda activa. 5. Entra con usuario + contraseña + código. «Administración › Usuarios › Mi contraseña» permite cambiarla (cierra tus sesiones). Si pierdes el móvil o la contraseña, pide al administrador un enlace de recuperación. Instalación como app: botón «Instalar» del encabezado (HTTPS, modo standalone, sin caché offline de información autenticada).

## 13. Cierre 005 (auditoría previa al despliegue)
- `Identity.confirm()` se ejecuta ahora en **una sola transacción** `BEGIN IMMEDIATE`: estado de la invitación, semilla vigente, validación del código y activación se leen y escriben bajo el mismo bloqueo; `matching_step=None` nunca activa; la recuperación no reactiva a un suspendido; revocación, caducidad y `set_password` concurrentes quedan serializados (pruebas `onboarding_005_test` §1–2).
- Secretos cifrados de invitaciones caducadas, bloqueadas, revocadas o consumidas se borran (`_purge`, también al arrancar). La rotación de clave re-cifra además las semillas de incorporaciones pendientes.
- scrypt: calculado fuera del bloqueo de la BD y limitado a 5 contraseñas por sesión de alta; límites por IP/cuenta en los endpoints públicos.
- Suspender a un usuario revoca sus invitaciones en curso; recuperar a un suspendido exige reactivarlo antes.
- Dockerfile: instalación con `--require-hashes` desde `requirements-ci-hashes.txt` (cryptography, cffi, pycparser, segno). No se pudo construir la imagen en este entorno (sin demonio Docker): se verificó la misma instalación con hashes en un venv limpio Python 3.12 y las pruebas pasan con ese entorno. **Pendiente: build real de la imagen en el proveedor.**
- Procedimiento exacto de despliegue/rollback: `docs/DESPLIEGUE_STAGING_ONBOARDING_005.md`.

## 14. Cierre ONBOARDING-006
- `set_password` reserva el presupuesto (`pw_sets`) de forma **atómica** (`UPDATE … WHERE pw_sets < MAX`) en una transacción corta **antes de cualquier scrypt**, incluido el cotejo con el historial en recuperación; las solicitudes rechazadas por política/historial consumen presupuesto; las que exceden el límite se rechazan **sin coste**.
- Concurrencia global de scrypt acotada: `SCRYPT_PARALELO = 4` (≈64 MiB de los 512 MB), semáforo en `Store._hash`.
- `_enrolling` es de solo lectura; la caducidad se aplica con `sweep()` en su propia transacción con commit, al inicio de `set_password`/`confirm`/`current_enrollment`; no queda transacción implícita abierta.
- Procedimiento de despliegue: ver `DESPLIEGUE_STAGING_ONBOARDING_006.md`.

## 15. Cierre ONBOARDING-007 (ACL de copia_externa / respaldo_remoto en Windows)
Causa: Python 3.12 crea las carpetas con modo 0o700 en Windows con ACE **explícitas** para Administradores y Derechos de propietario; `icacls /inheritance:r` solo retira las heredadas, los ficheros hijos las heredaban y `exigir_acl` las toleraba. Corrección mínima: `proteger_acl` retira por SID esas ACE en la misma orden; `exigir_acl(estricto=True)` (solo usuario actual + SYSTEM) en carpetas de trabajo, ficheros (comprobados **vacíos, antes de escribir datos**) y resultado publicado; las carpetas preexistentes elegidas por el usuario mantienen el criterio tolerante documentado. Pruebas: `tests/acl_estricta_test.py` (SDDL sintéticos + Windows real con reproducción, SID efectivos, create/restore y negativo). Evaluación del visor: `VISOR_DEMOSTRACION_007.md`.
