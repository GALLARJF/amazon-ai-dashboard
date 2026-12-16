# AHT-PRO-ONBOARDING-011 · Botón de administrador, panel de usuarios y E2E en navegador real

Candidato para auditoría. No fusionado, no desplegado, Render y producción sin tocar, sin invitaciones reales, sin secretos. `ccc47a9` intacta. Incluye las correcciones previas de ONBOARDING-010 (rama apilada sobre `candidate/acceso-010`).

## 1. Investigación (reproducida en Chrome real)
La prueba del operador (`GET /api/admin/usuarios` = 200) demuestra que el backend funciona. El fallo estaba en la interfaz, con **dos causas independientes**:
1. **«admin · admin» no era un botón**: `renderSession()` lo pintaba como `<span class="sessu">` sin manejador. En el dashboard *Executive Neon* (`body.shell7`, `styles7.css`) la barra de navegación `#nav6`/`#subnav6` está oculta (`display:none!important`), así que la entrada «Administración → Usuarios» (que sí existe en `nav.js` y se alimenta con `usuarios.js`) **no tenía ningún acceso visible**: el wiring existente quedó huérfano al ocultar la navegación clásica.
2. **El guardián de solo lectura (`ro.js`) desactivaba los controles del propio panel** en staging: «Crear invitación», «Reautenticar»/«Confirmar» y los campos de texto quedaban `disabled`, aunque el servidor sí permite las rutas de identidad en STAGING.
Ambas se reprodujeron con clics reales antes de corregir (control negativo: con los 3 ficheros antiguos el E2E falla en el botón y en el clic).

## 2. Corrección (mínima)
- `js/v03.js`: para el rol `admin`, el distintivo pasa a ser `<button id="sessAdmin">` con `aria-label` «Administración de usuarios e invitaciones»; su clic abre Administración → Usuarios (`NAV6.go('adm',1)`). Otros perfiles siguen viendo una etiqueta (sin acción).
- `js/usuarios.js` + `js/ro.js`: los controles de `#usuariosRoot` quedan exentos del bloqueo de solo lectura (son rutas de identidad; el servidor sigue exigiendo rol admin, CSRF y reautenticación reciente para invitar).
- `styles.css`: estilo/foco del botón. Sin cambios en endpoints, MFA, CSRF, ACL ni cifrado.

## 3. Prueba E2E con clics reales (`tests/admin_e2e_011_test.py`, 54/54)
Chrome real + Playwright; servidor real (STAGING+ONBOARDING, BD temporal) tras un proxy local que solo añade `X-Forwarded-Proto`/Host/Origin como haría Render. Cubre: bloqueo **prelogin** (sin nav, sin gráficos, `/js/data.js` y API → 401); login erróneo; botón admin visible, accesible y operativo; panel con perfiles viewer/analyst/approver; **invitar sin reautenticación → bloqueado**, con reautenticación → enlace de un solo uso mostrado una vez y ocultable, no persistido en el navegador; **alta de viewer y approver sintéticos** en contexto aislado (QR SVG local, contraseña débil rechazada, clave manual, botón otpauth, enlaces oficiales de apps, TOTP erróneo no activa, TOTP correcto activa, enlace reutilizado no repite el alta); entrada con MFA obligatorio; el invitado no ve el botón admin ni el panel, y `/api/admin/usuarios` → 403; Salir/Atrás/Adelante no muestran la app; el log del servidor no contiene contraseñas, claves ni enlaces. El E2E descubrió además que `wait_for_function` choca con la CSP (sin `unsafe-eval`): la CSP no se ha relajado, el test usa esperas por selector.
Los enlaces de invitación existen solo en memoria durante la prueba, con usuarios sintéticos `visor_demo` y `aprobador_demo`.

## 4. CI
Nuevo job `e2e-navegador` en `security-ci` (Chrome del runner, Playwright fijado, sin red durante la prueba). Resto de las 28 suites + `acceso_010`: pasan en local.

## 5. Límites / pendiente
- Verificado en Chrome (Chromium) de escritorio sobre servidor local con proxy; **NO PROBADO en PWA Windows instalada, Android, iPhone ni en el Render real**; requiere prueba del operador tras aprobación.
- En el Render real el comportamiento puede diferir si sirve una versión anterior de los ficheros estáticos o caché de navegador: tras un hipotético despliegue, comprobar la versión servida.
- Sin despliegue, sin invitaciones reales; custodia suplente, autorización de gasto y auditoría independiente siguen pendientes. NO-GO Render.
