# Alta individual de un titular VIEWER (AHT-FRA-ALTA-001) — procedimiento soportado por `ccc47a9`

Genérico: sin nombres, identificadores, URL operativa, contraseñas ni semillas. Los datos concretos viajan por canal privado.

## Qué soporta realmente el candidato
- **Alta:** solo por variables de entorno del servicio, leídas al arrancar (`server.seed_viewers`): `AMAZON_PRO_SEED_VIEWERS` (lista), `AMAZON_PRO_PASSWORD_<USUARIO>` (≥ 12 car., mayúscula, minúscula, cifra y símbolo, sin contener el usuario) y el factor TOTP del usuario dentro de `AMAZON_PRO_MFA_CONFIG` (JSON usuario → Base32 de 32 car.; semillas repetidas entre usuarios se rechazan; sin factor no hay acceso).
- **No existe** autoservicio de contraseña ni de TOTP, ni endpoint de alta o cambio de contraseña. «Contraseña establecida por el titular» significa: la **genera el titular** en su dispositivo (`tools/generar_credenciales_titular.py`) y se la entrega en privado al operador, que la escribe en el panel del proveedor. **Límite:** contraseña y semilla TOTP residen en las variables del servicio y las conoce quien las gestiona. Autoservicio real = desarrollo nuevo, requiere autorización.
- **Usuario:** `str.isidentifier()` (letras, cifras y `_`, sin empezar por cifra; sin correos ni puntos).
- **Idempotente:** nunca sobrescribe ni degrada un usuario existente; en STAGING un usuario de la lista se fuerza a `viewer`.

## Cambios exactos (los ejecuta el operador; NO se ejecutan sin autorización específica)
1. Titular: ejecutar `python tools/generar_credenciales_titular.py <usuario>` en su dispositivo y entregar contraseña y clave TOTP al operador por canal privado. Titular: añadir la clave en su app TOTP (clave de configuración manual).
2. Panel del servicio (staging Frankfurt): añadir `<usuario>` a `AMAZON_PRO_SEED_VIEWERS`; crear el secreto `AMAZON_PRO_PASSWORD_<USUARIO>`; añadir `"<usuario>":"<BASE32>"` a `AMAZON_PRO_MFA_CONFIG` conservando el resto.
3. Guardar → el proveedor reinicia el servicio. **Impacto:** unos segundos de indisponibilidad y **revocación de todas las sesiones** (verificado en prueba); usuarios y datos persisten si hay disco. Sin redeploy de código ni cambio del SHA.
4. Borrar la copia privada de los valores. Revocar sesiones o semillas compartidas de pruebas anteriores: sustituir su entrada en `AMAZON_PRO_MFA_CONFIG` y rotar su contraseña (`AMAZON_PRO_ROTATE=<usuario>` + `AMAZON_PRO_RECOVER_USERS=<usuario>` si han pasado menos de 24 h desde la última), luego quitar `ROTATE`.
- **Recuperación / cambio de contraseña:** `AMAZON_PRO_ROTATE` (cierra las sesiones del usuario). **Pérdida del móvil:** nueva clave en `MFA_CONFIG` y reinicio. **Baja:** quitar su factor (acceso denegado al instante tras reinicio).

## Qué puede y qué no puede hacer el viewer (verificado)
- **Lee** (como administrador, sin secretos): `/api/accounts`, `/status`, `/eu/overview`, `/eu/benchmark`, `/eu/economics`, `/eu/k3`, `/catalog`, `/discovery/last`, `/ai/status`, `/amazon/ops`, `/me`, novedades de una cuenta.
- **Denegado (403):** toda escritura (POST/PUT/DELETE/PATCH, rutas existentes e inventadas), auditoría, uso y llamadas de IA, respaldos, Keepa, alertas de seguridad, conectores, administración. Intentos auditados.
- **Límite 1:** el viewer solo funciona en **STAGING** (datos sintéticos). Con `AMAZON_PRO_STAGING` ausente (producción) inicia sesión pero **toda lectura da 403**. Para ver datos reales hace falta un cambio de código aprobado y la migración de producción (NO-GO vigente).
- **Límite 2:** ventas reales (`records` por cuenta) no son accesibles con datos sintéticos; no se amplían permisos sin justificación y aprobación.

## Pruebas (`tests/alta_individual_test.py`, 35, datos y TOTP sintéticos)
01 creación · 02 HTTPS · 03/05 login · 04 contraseña errónea · 06 MFA erróneo/reutilizado/ajeno/ausente y limitador 429 · 07 lectura · 08 admin/conectores 403 · 09 escritura 403 sin cambios en BD · 10 logout y CSRF · 11 revocación por usuario, rotación, reinicio · alta sucesiva · baja por factor · límite de producción · generador. Estas son pruebas **locales sintéticas**: el alta **real** en Frankfurt, el acceso desde ordenador y móvil y la instalación siguen **PENDIENTES / NO PROBADOS**.
