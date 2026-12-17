# AHT-PRO-014 · Corrección del cliente tras la auditoría preliminar de AHT-PRO-013

Candidato para auditoría. Rama `candidate/pro-014` sobre `candidate/pro-013` (`e576777`). **No fusionado, no desplegado, Render/producción sin tocar, sin gasto, sin datos reales.** Este PR contiene SOLO el cliente; el Laboratorio independiente (AHT-SIM-001) va en un repositorio aparte.

## 1. Alta (punto 3 de la auditoría)
| Hallazgo | Corrección |
|---|---|
| `redeem2` permitía a cualquier poseedor del enlace rotar la sesión en curso y borrar contraseña/semilla | El primer canje emite una **credencial privada de reanudación** (aleatoria, 256 bits) que se guarda en el navegador de ESE dispositivo (`localStorage`, clave `aht_alta_res`) y de la que el servidor solo guarda el **hash** (`resume_hash`). Un alta `en_curso` solo se reanuda con enlace **+** credencial (comparación en tiempo constante). Enlace solo ⇒ 400 «ya se canjeó en otro dispositivo… pide al administrador que la reemita». Se borra al activarse. |
| Un alta abandonada volvía a «pendiente» (reactivaba un token ya canjeado) | Ya **no** vuelve a pendiente: sigue «canjeada · alta interrumpida»; la sesión de alta caducada pierde contraseña/semilla; solo el mismo dispositivo la retoma o el admin **reemite** (pérdida/cambio de dispositivo). |
| TTL absoluto: `_enrolling` no miraba `expires_at` y `set_password` extendía | `_enrolling` exige `expires_at > ahora`; `set_password` y el canje limitan `enroll_expires ≤ expires_at`; `enroll_ttl` devuelto = mínimo con lo que queda de invitación; a `expires_at` pasa a «expirada» y se purgan secretos y `resume_hash`. |
| Concurrencia reissue/revoke/confirm | `reissue` es una sección crítica (revocar+crear bajo el mismo lock reentrante); una sola invitación abierta por usuario (índice lógico de `invite`). Pruebas con 4 hilos de reemisión y confirm‖reissue‖revoke. |
| Migración 012 | La columna `resume_hash` se añade con `ALTER` si falta; una invitación 012 «expirada» no se resucita (prueba 7b.5). |
Pruebas: `onboarding_013` 28, `onboarding_004` 109, `onboarding_005` 72, `acceso_010` 77.

## 2. Filtros y contexto (punto 4)
- `validate_dash_context`: todo valor debe ser texto (JSON hostil —lista, objeto, número, null— ⇒ 400, nunca 500); fechas de **calendario** reales (`date.fromisoformat`), 2000–2100, rango ≤ 400 días, `custom` exige desde/hasta; producto no demo **debe pertenecer al catálogo autorizado de la sesión** (admin o ACL `catalogo-aht`); `demo-*` solo en modo demo; **`scope` y `mode` los deriva el servidor** (`cuenta <id> · <rol>`; `demo` en STAGING) y lo que envíe el cliente se descarta.
- El dashboard declara en pantalla que el catálogo demo son 15 genéricos con reparto fijo, IVA 21 % en todos los países, series de forma fija y rango prorrateado: **no son ventas observadas**.
- Benchmarking muestra «Ámbito activo» y declara que **no se filtra** por dimensiones de venta.
- Cambio rápido de cuenta A→B→A: las respuestas tardías de catálogo, expedientes y coworkers de una cuenta abandonada se descartan (prueba F014 con retraso inyectado). Logout/offline: pruebas G de 013.
- Pruebas: `catalogo_013` 57 (incluye 15 casos hostiles).

## 3. Pruebas UI antiguas
`tests/ui_legacy_runner.py` ejecuta las pruebas UI antiguas con el Chrome del sistema (sin tocarlas). Comparación **contra la base 012 (`b630053`)**:
| Prueba | 012 | 014 |
|---|---|---|
| `dash7_test`, `dash7_auth_test` | OK | fallaban por cambios legítimos de 013 (opción «Rango de fechas», contexto con producto/rango); **adaptadas** → OK |
| `ui_fase4`, `ui_nav_modo`, `ui_staging_final`, `ui_v100_cloud`, `ui_viewer_ro_total`, `ui_viewer` | FALLAN igual | FALLAN igual (preexistentes, no causados por 013/014) |
| `ui_lanz_aislamiento` | 8 fallos | 1 fallo (inestable) |
| resto (≈15 ficheros) | OK | OK |
Los fallos preexistentes NO se han corregido (fuera de alcance); se listan para el auditor. Estas pruebas **no están en CI**.

## 4. Lo que NO se ha hecho / limitaciones
- El Laboratorio independiente: ver su README (repositorio privado aún por crear; esta sesión no puede crear repositorios). Se entrega empaquetado.
- Windows: las suites nuevas corren en la CI de Windows existente; los comandos Windows del Lab no se han ejecutado.
- Frankfurt y dispositivos reales: PENDIENTE.
- `simlab` de 013 queda como prototipo de pruebas (no entrega del Lab). Sus métricas P/R de semilla 7 son prueba sintética de reglas nuevas, no de agentes existentes ni IA real.
