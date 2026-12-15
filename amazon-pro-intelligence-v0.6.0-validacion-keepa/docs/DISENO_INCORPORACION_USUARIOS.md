# AHT-PRO-ONBOARDING-003 — Diseño de incorporación de usuarios (propuesta; NO implementada)

Estado: diseño y plan para aprobación. Sobre `ccc47a9` (congelado). Sin código de servidor, sin datos reales, sin datos personales ni secretos.

## A. Evaluación del diseño
**Hoy (verificado):** usuarios y factores salen de variables de entorno al arrancar; no hay alta, cambio de contraseña ni enrolamiento por la aplicación. Consecuencia: el administrador conoce contraseña y semilla TOTP de cada usuario. Eso no cumple el objetivo (ni Python, ni entregar secretos al administrador).

**Propuesta (flujo):**
1. **Invitación** (admin, rol admin + MFA, CSRF): elige usuario, rol/perfil y caducidad (por defecto 24 h, máx. 72 h). El servidor genera un token de 256 bits (`secrets`), guarda **solo su SHA-256**, estado `pendiente`, un solo uso. El admin recibe el enlace **una vez** y lo envía por canal privado. El admin **nunca** ve ni fija la contraseña.
2. **Enlace HTTPS** `https://<host>/alta#<token>`: el token va en el **fragmento** (no viaja al servidor, ni a logs, ni en `Referer`); el JS lo lee y lo envía en el cuerpo de un POST. Página con `Referrer-Policy: no-referrer`, sin analítica. El enlace de instalación de la app es **otro enlace, sin token ni credenciales**.
3. **Canje** (POST público, limitado): valida token (comparación en tiempo constante, caducidad, no usado). Respuesta uniforme ante cualquier fallo (sin enumerar usuarios). El token pasa a `en_curso` con una sesión de alta efímera (15 min), ligada a ese token.
4. **Contraseña personal:** la teclea el titular en su navegador; el servidor aplica la política existente (≥ 12, 4 clases, sin el usuario, sin reutilización) y guarda **solo scrypt + sal** (como hoy). Ni el administrador ni el servidor pueden recuperarla.
5. **TOTP:** el servidor genera la semilla (160 bit) y la muestra **una sola vez** como QR local (SVG generado en el servidor; sin servicios externos) + clave manual. La semilla se guarda **cifrada** (AES-256-GCM, nonce único, `usuario` como dato asociado) en la BD.
6. **Confirmación del factor:** el titular introduce el primer código; solo entonces el usuario pasa a `activo`, la invitación a `consumida` y se invalidan todos sus datos de alta. Sin confirmación no hay acceso.
7. **Revocar:** el admin revoca invitaciones pendientes y sesiones de cualquier usuario; baja = desactivar + borrar factor.
8. **Cambio de contraseña (sesión + contraseña actual + TOTP):** revoca las demás sesiones; respeta antigüedad mínima y no reutilización.
9. **Recuperación:** el admin emite una **nueva invitación de recuperación** (invalida contraseña, factor y sesiones del usuario *en el momento de canjearla*, no antes, para evitar bloqueos por error ajenos); el titular repite pasos 3-6. Identidad verificada fuera de banda por el admin (voz/en persona).
10. **Permisos:** los fija el admin en la invitación (perfil cerrado: `viewer`, `analyst`, `approver`; **nunca admin por invitación**) y quedan auditados; el titular no puede cambiarlos. Un admin no puede invitarse ni elevarse a sí mismo sin segundo administrador.
11. **Auditoría sin secretos:** `invite.create/redeem/fail/revoke`, `user.activate`, `password.change`, `factor.enroll`, `recovery.start/finish`; solo usuario, actor, perfil, hora y resultado; nunca token, contraseña, semilla ni código.
12. **App instalable:** el alta es una página del mismo origen bajo la misma CSP; ningún service worker ni caché; el flujo funciona igual instalada o en el navegador.

**Protección de semillas TOTP.** La verificación TOTP necesita la semilla en claro en memoria (es simétrica): el cifrado protege **BD, copias y respaldos**, no a quien controle el servicio en ejecución. Clave maestra (32 B) en un secreto del proveedor (`AMAZON_PRO_SEED_KEY`), **fuera de la BD y de los respaldos**, con versión de clave para rotarla; `cryptography` ya está en la imagen (`requirements-ops.txt`). **Límite honesto:** quien administre el panel del proveedor podría leer la clave y descifrar. Reducirlo exige KMS/HSM de terceros (coste; fuera de alcance sin autorización) o doble custodia (clave partida entre José y un segundo custodio).

**Riesgos nuevos y mitigaciones.** Superficie pública nueva (2 endpoints): token de 256 bits + hash en BD + un solo uso + caducidad + limitador por proceso e IP + respuesta uniforme + sin reflejar entradas; CSRF del canje vinculado a la sesión de alta; contraseña/semilla nunca en logs; página con CSP actual (sin `unsafe-inline` en script). Riesgo de enlace interceptado: caducidad corta, un solo uso y avisar al admin si se canjea antes de lo previsto (el admin ve el estado `consumida` y la hora; si no fue el titular, revoca).

## B. Impacto sobre la seguridad SP-API
- **Ningún cambio** en conectores, credenciales SP-API, `catalog_item` ni en la lista cerrada de ASIN; el alta no puede activar conectores.
- **Mejora** frente a los requisitos del plan SP-API ya aprobado (credenciales individuales, MFA, mínimo privilegio, revocación y registro): desaparece el conocimiento de contraseñas ajenas por el admin y mejora la trazabilidad individual.
- **Riesgos a vigilar:** nuevos endpoints públicos dentro del perímetro (se añaden a `perimetro_cloud_test`); aprobador SP-API (si es el titular) nunca se crea por invitación sin segundo admin; sin acceso a datos de Amazon para `viewer`. La solicitud SP-API sigue **no presentada** (NO-GO).

## C. Compatibilidad con la arquitectura
- **Reutiliza:** `Store.create_user`, scrypt, `password_history`, política `auth_policy`, `LoginLimit`, auditoría encadenada, `sessions`, `revoke_sessions`, bloqueo central del viewer, CSP, perímetro HTTPS/Host/Origin.
- **Cambios necesarios:** (a) tablas `invitations` y `factor_store` (cifrado); (b) `_check_factor` y `session()` consultan primero la BD cifrada y luego `AMAZON_PRO_MFA_CONFIG` (compatibilidad total con el mecanismo actual y con `protect_restored_factors`); (c) rutas públicas `/alta` (estática) y `/api/alta/*`, rutas admin `/api/admin/invitaciones*`, ruta `/api/me/password`; (d) `arranque.py` exige `AMAZON_PRO_SEED_KEY` válida si hay factores en BD; (e) respaldo/restauración: los factores cifrados viajan con la BD, la clave **no** (procedimiento de custodia en el plan de migración); (f) generador de QR en servidor (sin dependencia externa: codificador QR propio mínimo en stdlib o librería pura-Python con hash fijado; decisión a aprobar).
- **Staging:** hoy `STAGING` impide toda escritura salvo login/logout. El alta es escritura: requiere una **excepción explícita y estrecha** (`/api/alta/*` y `/api/admin/invitaciones*` y `/api/me/password`), con pruebas de que nada más se abre. Decisión a aprobar.
- **Frankfurt congelado:** todo va en ramas nuevas; se despliega solo con autorización y SHA aprobado (`comprobar_despliegue`).

## Viewer en producción: por qué no lee
`server._sess` deniega toda lectura del viewer cuando `CLOUD` y no `STAGING` (fail-closed deliberado de fases anteriores): el viewer lee **como administrador** (rol efectivo admin) y eso en producción abriría todo el árbol de lectura con datos reales. **Propuesta:** perfil `ejecutivo` (o viewer v2) con **lista blanca explícita de GET** (panel, productos, economía, benchmark, lanzamientos, ventas por cuenta autorizada), ligado a cuentas concretas, **sin** rol efectivo admin, con pruebas negativas por ruta. **No se habilita** acceso a datos reales: queda detrás de la decisión de producción (NO-GO) y de la migración.

## D. Plan de implementación y pruebas (fases, cada una en PR de borrador sobre ramas nuevas)
1. **F0 — Decisiones** (José/ChatGPT): excepción de staging, custodia de la clave maestra, QR sin dependencia, política de recuperación, un segundo admin.
2. **F1 — Núcleo:** invitaciones, hash de token, canje, contraseña personal, cifrado de semilla, confirmación TOTP, auditoría. *Pruebas:* token inválido/caducado/reutilizado/enumeración, fuerza bruta (429), contraseña débil, semilla cifrada en BD y ausente en logs/auditoría/respaldos, QR válido (decodificable), TOTP errónea no activa, admin sin acceso a contraseña (no existe ruta ni dato), compatibilidad con `MFA_CONFIG`.
3. **F2 — Sesiones y mantenimiento:** revocación de invitaciones/sesiones, cambio de contraseña, recuperación. *Pruebas:* revocación aislada, recuperación solo tras canje, historial y antigüedad mínima.
4. **F3 — Perímetro y SP-API:** rutas nuevas en `perimetro_cloud_test`, RBAC/MFA matriz ampliada, regresión SP-API (`spapi_controls`, `spapi_mfa`), verificación de que `viewer`/`analyst` no crean ni invitan.
5. **F4 — Viewer/ejecutivo v2** (si se aprueba): lista blanca, pruebas negativas por ruta con datos sintéticos.
6. **F5 — Staging:** despliegue autorizado, pruebas en dispositivos reales (Windows, Android, iPhone) y auditoría de ChatGPT. CI Linux + Windows en cada fase.
Estimación orientativa: F1 y F2 son las piezas críticas; todo con datos sintéticos.

## E. Procedimiento provisional seguro para Carlos (hasta que exista F1-F2)
Limitaciones: con el código actual no se puede cumplir «sin entregar secretos al administrador». Opciones, de mejor a peor:
- **P1 (recomendada para la demostración, staging con datos sintéticos):** credenciales **temporales** de staging generadas por el administrador con el generador existente, entregadas en persona; se documenta que el administrador las conoce, no se reutilizan en ningún otro servicio, y **se descartan** al implantar F1 (el titular crea las suyas por invitación). Riesgo bajo: solo datos sintéticos y solo lectura.
- **P2:** el titular genera sus propias credenciales (Python, `tools/generar_credenciales_titular.py`) y las entrega en privado (no cumple «sin Python»).
- **No usar** para datos reales ni producción ninguna de las dos.

## F. Staging para probar #11 y #12 conjuntamente
Rama `staging/aht-demo-icono-alta` (sobre `ccc47a9`, une los PR #11 y #12; cambios de servidor limitados a icono/manifest/CSP `manifest-src`). Requisitos para desplegarla: autorización expresa, apuntar el servicio de staging a esa rama (o a su SHA), `comprobar_despliegue antes/después` y reinicio; no toca producción ni la rama congelada. El **SHA a aprobar** se publica en el PR #10.
