# AHT-PRO-ONBOARDING-005 · Procedimiento de despliegue en el staging de Frankfurt EXISTENTE (preparado; NO ejecutado)

**No se ha desplegado nada, no se ha tocado Render, producción ni SP-API.** Este procedimiento solo se ejecuta tras un **GO** expreso de la dirección. El SHA definitivo es el que figure en el comentario de cierre del PR #10 y coincida con la cabeza de `feature/onboarding-004`.
Auto-Deploy permanece **OFF** (`autoDeploy: false`) antes, durante y después. Un despliegue manual toma la cabeza de la rama en ese instante, no un SHA: por eso se usa una rama de despliegue independiente y se verifica antes y después.

## 0. Precondiciones
- CI Linux y Windows en verde para el SHA definitivo (run indicado en PR #10).
- Staging de Frankfurt existente, ya desplegado con `ccc47a9`, con disco `/data`, MFA del administrador operativo y AUTO-DEPLOY OFF.
- Datos **sintéticos** únicamente; sin conectores, sin SP-API, sin gasto adicional (mismo plan Starter ya autorizado; no se crea servicio nuevo).

## 1. Rama de despliegue independiente
Rama `deploy/staging-fra-onboarding` apuntando EXACTAMENTE al SHA definitivo (fast-forward desde `feature/onboarding-004`), sin commits adicionales. Proteger la rama (sin force-push). Cualquier cambio posterior exige nuevo SHA, nueva auditoría y nuevo GO.

## 2. Respaldo previo verificable (ANTES de tocar nada)
1. En la estación del custodio: par RSA ≥3072 bits; la clave privada (con frase) queda fuera del servidor y de Drive.
2. En el servicio actual (shell): `python -m tools.copia_externa create --db /data/amazon_pro.db --archive COPIA.aht --key PUBLICA.pem`.
3. SHA-256 de `COPIA.aht` comunicado por **canal distinto** al del archivo.
4. **Restauración de ensayo en la estación:** `python -m tools.copia_externa restore --db ENSAYO.db --archive COPIA.aht --key PRIVADA.pem --sha256 HASH` → debe indicar integridad OK. Si falla, **STOP**: no se despliega.
5. (Opcional, recomendado) `python tools/verificar_migracion.py manifiesto --db ... --salida MANIFIESTO.json` para tener huellas por tabla.
Ensayo equivalente sintético automatizado: `tests/onboarding_005_test.py` (8.1–8.5).

## 3. Clave maestra: custodia independiente
1. El **operador** genera la clave en su terminal: `python tools/generar_clave_maestra.py v1` (no se escribe en ficheros ni se pega en chats/GitHub).
2. Se guarda en (a) el secreto del proveedor `AMAZON_PRO_SEED_KEY` y (b) una copia offline **separada** de la base de datos y de sus respaldos (p. ej. gestor de contraseñas personal del operador). **Nunca** en el mismo medio que `COPIA.aht` ni en Drive/GitHub.
3. Custodio principal: operador de AHT. **Custodio alterno: pendiente de aceptación** (no se atribuye a nadie hasta que acepte expresamente).
4. Límite documentado: quien tenga acceso privilegiado al panel/servidor del proveedor puede técnicamente leer la clave; no es aislamiento absoluto.
5. Sin la clave, los factores TOTP cifrados no se pueden usar; el administrador de entorno sigue pudiendo entrar y reinvitar.

## 4. Variables de entorno (nombres; sin valores secretos)
Se mantienen todas las del staging actual (`AMAZON_PRO_STAGING=1`, `AMAZON_PRO_DB`, `AMAZON_PRO_BACKUP_DIR`, `AMAZON_PRO_CONNECTORS=""`, `AMAZON_PRO_AI_ENABLE=0`, `AMAZON_PRO_KEEPA_ENABLE=0`, `AMAZON_PRO_NO_WORKER=1`, `AMAZON_PRO_PUBLIC_HOST`, `AMAZON_PRO_ADMIN_PASSWORD`, `AMAZON_PRO_MFA_CONFIG` con el factor del administrador).
**Nuevas:** `AMAZON_PRO_ONBOARDING=1` · `AMAZON_PRO_SEED_KEY` (secreto, `sync: false`). **No definir:** `AMAZON_PRO_VIEWER_PRODUCCION`, ninguna credencial de Amazon/Keepa/IA.
El servidor **no abre el puerto** si falta o es inválida la clave maestra, si faltan `segno`/`cryptography`, o si falta el factor del administrador (códigos `SEED_KEY_*`, `QR_NO_DISPONIBLE`, `MFA_*`).

## 5. Despliegue manual (solo tras GO)
1. `git ls-remote origin refs/heads/deploy/staging-fra-onboarding`; anotar hora UTC.
2. `python tools/comprobar_despliegue.py antes --plantilla <PLANTILLA_RELLENADA.yaml> --sha <SHA_DEFINITIVO> --rama deploy/staging-fra-onboarding --cabeza-rama <ls-remote> --leido-en <ISO-8601 UTC>` → debe pasar.
3. En el panel del servicio existente: añadir las dos variables nuevas y cambiar la rama a `deploy/staging-fra-onboarding`; mantener Auto-Deploy OFF; **Manual Deploy** de esa rama.
4. `python tools/comprobar_despliegue.py despues --sha <SHA_DEFINITIVO> --sha-desplegado <SHA declarado por el proveedor>`; si difiere → incidente: no abrir, aplicar rollback (§7).

## 6. Pruebas posteriores al despliegue (reales, con datos sintéticos)
1. `GET /healthz` 200; cabeceras (HSTS, CSP, no-store, nosniff) y banner de STAGING.
2. **Acceso del administrador:** entrar con contraseña + TOTP; si falla, rollback inmediato.
3. Administración › Usuarios: reautenticar, crear una invitación de prueba (usuario `prueba_*`, perfil viewer, caducidad corta); abrir el enlace en un dispositivo real, fijar contraseña, escanear el QR con una app de autenticación real, confirmar; entrar; comprobar lectura ejecutiva y que `/api/admin/*` da 403.
4. Reutilizar el enlace → rechazado; revocar otra invitación → rechazada; suspender/reactivar al usuario de prueba; cerrar sesiones; cambiar contraseña (cierra sesiones).
5. Verificar que ninguna operación comercial/escritura funciona en staging (403) y que no hay salida a Amazon/Keepa/IA.
6. Reiniciar el servicio: el usuario de prueba sigue entrando (factor descifrado con la clave) y el admin también.
7. Instalación como app y comprobación del icono en un móvil real.
8. Registrar resultados como PASS/FAIL/PENDIENTE/NO PROBADO en PR #10, sin datos personales ni secretos. Eliminar los usuarios de prueba (suspender; la BD de staging es sintética).

## 7. Rollback
1. Panel: volver a la rama/commit anterior (`ccc47a9` o la de la plantilla actual) y **Manual Deploy**; Auto-Deploy sigue OFF.
2. Quitar `AMAZON_PRO_ONBOARDING` y `AMAZON_PRO_SEED_KEY` (opcional; sin ellas las rutas nuevas no existen).
3. Las tablas `invitations`/`factor_store` quedan inertes; los usuarios creados por invitación no podrán entrar con el código anterior (comportamiento seguro). Si hiciera falta volver al estado previo exacto: restaurar `COPIA.aht` (§2) con el flujo cifrado.
4. Comprobar de nuevo el acceso del administrador y `/healthz`.

## 8. Rotación y mantenimiento de la clave
`AMAZON_PRO_SEED_KEY="v2:...,v1:..."` → reiniciar → `Identity.rotate_key()` (re-cifra factores activos **y** semillas de incorporaciones pendientes) → retirar `v1` tras comprobar. Probado en `tests/onboarding_004_test.py` H5–H7 y `onboarding_005_test.py` 4.1–4.2.
