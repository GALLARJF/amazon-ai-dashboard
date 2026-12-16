# AHT-PRO-ONBOARDING-010 · Pantalla de acceso exclusiva y auditoría del alta individual

Estado: **candidato para auditoría** (PR borrador). No fusionado, no desplegado, sin Render, sin invitaciones reales, sin gastos. `ccc47a9` intacta.

## 1. Hallazgo y reproducción
Antes de iniciar sesión, `GET /` servía `index.html` completo y `GET /js/*.js` servía los scripts (incluido `data.js`, con las cifras de demostración): cualquiera podía ver los gráficos sintéticos y navegar por las pestañas. **Reproducible y de alcance real en el servidor, no solo en la interfaz.** Los datos de la API ya exigían sesión (401); lo expuesto eran la aplicación y los datos de demostración embebidos en los scripts.
Prueba de reproducción: `tests/acceso_010_test.py` contra el `server.py` anterior → **13 FAIL**; con el parche → **75/75 OK**.

## 2. Parche mínimo (servidor + 3 ficheros de interfaz)
- `server.py` (modo CLOUD, es decir con `AMAZON_PRO_PUBLIC_HOST`/Render): `GET /` y `/index.html` sin sesión válida devuelven **solo `acceso.html`**; los scripts de la aplicación devuelven **401** sin sesión. Lista cerrada de scripts públicos: `js/acceso.js`, `js/alta.js` (formularios, sin datos).
- `acceso.html` + `js/acceso.js`: pantalla corporativa (icono AHT PRO, usuario/contraseña/código de 6 cifras, etiqueta STAGING sintético). Sin dashboard, sin navegación, sin almacenamiento del navegador.
- `js/v03.js`: un 401 con sesión previa o el cierre de sesión llevan a `/` (pantalla de acceso); `pageshow` con `persisted` recarga (botón atrás tras logout).
- Modo local sin `PUBLIC_HOST` (desarrollo en el propio equipo): comportamiento anterior sin cambios (intencionado; no es una exposición pública).

## 3. Cobertura (no se confía solo en la UI)
Sin cookie, cookie inválida y cookie basura: `/` e `/index.html` → solo acceso (`Cache-Control: no-store`); HEAD no filtra; los 40 scripts de la aplicación → 401; 20 rutas API GET y 8 POST → 401/403/404 sin datos; **tras logout** y con **sesión caducada** (expiración forzada en BD) la cookie antigua → acceso, 401 en scripts y API. Públicos legítimos comprobados (200): estilos, iconos, manifest, `/alta`, `/healthz`, `acceso.js`, `alta.js`. **No hay service worker** (solo `manifest`), y todas las respuestas llevan `no-store`: la PWA instalada no cachea la aplicación ni datos.

## 4. Auditoría del alta individual por invitación (reutiliza ONBOARDING-004/005; cambios mínimos)
Verificado con servidor real, STAGING+ONBOARDING: el administrador crea invitaciones (exige reautenticación contraseña+TOTP reciente; sin ella 403); enlace de un solo uso (segundo canje rechazado), caducidad (invitación caducada rechazada), contraseña elegida por el destinatario (débil rechazada; el administrador no la ve), QR TOTP generado localmente (SVG), código incorrecto no activa, **MFA obligatorio** (sin código o con código erróneo no entra), roles: `viewer` y `approver` entran con contraseña+TOTP; ambos reciben 403/denegado en administración, respaldo y escrituras (STAGING es solo lectura). El enlace no aparece en el listado de invitaciones ni en el log; no se envían secretos ni contraseñas por correo (SMTP simulado: **entrega manual por canal privado**).
Cambios en `/alta`: instrucciones en español en dos pasos, enlaces oficiales a Google Authenticator (Google Play / App Store) y Microsoft Authenticator, QR para otro dispositivo, **botón «Abrir en mi app de autenticación»** (URI `otpauth://` para el mismo móvil) y clave manual. La URI tiene la misma sensibilidad que la clave manual y solo viaja en la respuesta HTTPS de `/api/alta/contrasena`. Los nombres de prueba son sintéticos (`visor_demo`, `aprobador_demo`); no hay nombres reales en el repositorio.

## 5. Demo etiquetada y modo operativo
Sin cambios: la etiqueta STAGING sintético sigue visible (también en la pantalla de acceso) y el modo operativo no se ha tocado. No se han añadido cifras ficticias.

## 6. Límites / pendiente (no declarado PASS)
- **NO PROBADO en dispositivos reales** (Windows instalado, Android, iPhone): el apartado de instrucciones, el botón `otpauth://` en Android/iOS y el atrás/adelante del navegador requieren prueba del operador. PENDIENTE.
- La caducidad de sesión se prueba forzando `expires` en la BD, no esperando las 8 horas.
- Persisten pendientes anteriores: decisión reutilizar/crear servicio, custodia suplente, autorización de gasto, auditoría independiente. NO-GO Render.

## 7. Regresiones ejecutadas (Python 3.12)
`acceso_010` 75/75 · `viewer` 32/32 · `arranque_failclosed` 37/37 · `onboarding_004` 106/106 (C3 ajustada: permite solo enlaces `<a>` a tiendas oficiales, sigue prohibiendo recursos externos) · `onboarding_005` 72/72 · `alta_individual` 35/35 · `onboarding_006_modo` 22+21+5 · `demo_dos_bd` 21/21 · `v100_persistencia` 16/16 · `icono_aht_pro` 29/29 (ajustada: usa sesión para leer index.html e instalar.js) · las 28 suites del workflow pasan en local. CI: ver PR.
