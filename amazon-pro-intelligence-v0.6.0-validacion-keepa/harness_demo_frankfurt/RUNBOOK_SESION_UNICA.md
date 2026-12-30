# Runbook — aceptación DEMO en el staging Frankfurt EXISTENTE (una sola sesión de José, sin Carlos/Sergio)

**Harness EXTERNO al candidato: el SHA `364aaabf66fb105f893a922699d95952c513fa8f` permanece CONGELADO** (no hay cambios de código ni de plantilla en `candidate/pro-020`; no hace falta nueva CI). Nada de esto se ha ejecutado. Producción (Oregón), Amazon real, SP-API/Ads/Keepa/CRM/IA: bloqueados y sin credenciales.

## 0. Corrección del plan anterior (honestidad)
`tools/comprobar_despliegue.py` valida la plantilla de **producción** (`amazon-pro-intelligence-fra`, LIVE) y `render.staging.yaml` describe otro staging (rama `aht-finalizacion-fase4`). **P3 FAIL del validador de producción no se arregla tocando Render**: queda sustituido por `preflight_staging_demo.py`, que valida el servicio EXISTENTE. `comprobar_despliegue.py despues` solo sirve para comparar dos SHA (no usa plantilla) y se mantiene. `verificar_separacion_demo.py` sigue siendo válido para BD/copias, pero rechaza `SEED_VIEWERS`/`PASSWORD_*` heredados y exige factores nuevos: el preflight recoge esas mismas reglas.

## 1. Configuración DEMO objetivo (nombres y valores NO secretos)
`AMAZON_PRO_STAGING=1` · `AMAZON_PRO_BIND=0.0.0.0` · `AMAZON_PRO_PUBLIC_HOST=<host del servicio>` · `AMAZON_PRO_DB=/data/demo/amazon_pro_demo.db` · `AMAZON_PRO_BACKUP_DIR=/data/demo/backups` · `AMAZON_PRO_AI_ENABLE=0` · `AMAZON_PRO_KEEPA_ENABLE=0` · `AMAZON_PRO_NO_WORKER=1` · `AMAZON_PRO_ONBOARDING=1` · `AMAZON_PRO_INVENTARIO_PERSISTENTE=1` · `AMAZON_PRO_INVENTARIO_DB=/data/demo/inventario020.db`.
**Secretas NUEVAS** (las escribe José en el panel, nunca en chat/GitHub): `ADMIN_PASSWORD`, `MFA_CONFIG`, `SEED_KEY` (generadas con `tools/generar_clave_maestra.py` / `generar_credenciales_titular.py` en su estación).
**Eliminar/no definir:** `SEED_VIEWERS`, `SEED_USERS`, `PASSWORD_*`, `ROTATE`, `RECOVER_USERS`, `CONNECTORS`, `LIVE_*`, cualquier clave de SP-API/Ads/Keepa/IA/CRM. El viewer DEMO se crea nuevo por invitación (solo lectura); el viewer antiguo no se reutiliza.
Servicio y disco no cambian (sin coste); solo cambian rama y variables. **Hecho a confirmar por José en el panel:** que Render permite desplegar un commit concreto de la rama configurada; si no, hay que apuntar la rama a `candidate/pro-020` (cabeza = SHA aprobado).

## 2. Sesión única (≈90 min, estación de José)
**A. Metadatos sanitizados (sin secretos)**
1. Panel → Environment → copiar el contenido actual a un `.env` LOCAL **fuera de GitHub y de Drive** (es también la copia de rollback de configuración; guardarlo cifrado y offline).
2. `python harness_demo_frankfurt/preflight_staging_demo.py metadatos --env anterior.env --salida anterior.json` (secretas → `SET`/`UNSET`; sin valores ni hashes).
3. Preparar `demo.json` igual a partir del `.env` objetivo (§1) y `servicio.json` anotado desde el panel (nombre, región, autoDeploy, rootDir, rama, SHA actual, disco, workers, cron).
4. `python -c "import subprocess;print(subprocess.check_output(['git','ls-remote','https://github.com/GALLARJF/amazon-ai-dashboard.git','refs/heads/candidate/pro-020'],text=True))"` y anotar hora UTC.
5. Factores nuevos: `python harness_demo_frankfurt/preflight_staging_demo.py comparar-factor --nombre AMAZON_PRO_ADMIN_PASSWORD` (y `MFA_CONFIG`, `SEED_KEY`): debe decir DISTINTO. No se guarda ni se publica ningún hash.
6. `python harness_demo_frankfurt/preflight_staging_demo.py verificar --servicio servicio.json --anterior anterior.json --demo demo.json --sha 364aaabf66fb105f893a922699d95952c513fa8f --cabeza-rama <SHA ls-remote> --leido-en <UTC>` → todo PASS (P2 CI = EXTERNO, ya PASS en el run 52629766983). Publicar en GitHub solo la salida JSON.

**B. Copia vigente cifrada + rollback verificado (ANTES de cambiar nada)**
7. `python tools/respaldo_remoto.py descargar https://<servicio-actual> --usuario admin --carpeta respaldos` (pide contraseña y TOTP; descarga autenticada GET, verifica `X-Backup-SHA256`, purga sesiones en memoria) → anota `sha256` e `integridad`.
8. `python -m tools.copia_externa create --db respaldos/respaldo_….db --archive Frankfurt-STAGING-ACTUAL.aht --key PUBLICA.pem` → SHA-256 del `.aht`.
9. Restauración local de prueba: `Measure-Command { python -m tools.copia_externa restore --db PRUEBA.db --archive Frankfurt-STAGING-ACTUAL.aht --key PRIVADA.pem --sha256 <HASH> }` (clave y frase solo en su estación) → `integridad=True`, filas de auditoría, RTO. Borrar `PRUEBA.db`. **E10 histórico (copia del 27/12) no sustituye esta copia actual.**

**C. Cambio y despliegue (SOLO con autorización expresa de José en ese momento)**
10. Repetir `ls-remote` (≤5 min) y `comprobar_despliegue.py despues` no aplica aún. Panel: rama → `candidate/pro-020` (autoDeploy sigue OFF), aplicar variables §1, **desplegar manualmente**. Claude no despliega.
11. `comprobar_despliegue.py despues --sha 364aaabf… --sha-desplegado <SHA que muestra Render>` → debe coincidir.

**D. Migración de la BD DEMO (nueva, aislada; la BD anterior no se toca)**
12. En el Shell de Render del servicio (si el plan no lo ofrece: NO PROBADO, ver §4): `AMAZON_PRO_INGESTA_MOCK=1 python tools/ingesta_mock020.py migrar --db /data/demo/inventario020.db` y `… escenario --db /data/demo/inventario020.db --autorizado-por jose` (la variable solo vive en ese comando; el servidor HTTP no escribe).

**E. Smoke (solo lo no cubierto por la batería cerrada)**
13. S1 `/healthz` · S2 SHA · S3 región · S4 login con MFA y viewer nuevo solo lectura · S5 1440×900 y móvil · S6 tarjeta única de inventario · S7 CRM/SP-API/Ads/Keepa «no conectada» · S8 POST denegado, `/api/v20/*` solo GET · S9 reinicio sin pérdida · S10 restauración desde copia (paso 9). Capturas sin datos privados.

## 3. Rollback (si cualquier paso falla o a petición de José)
- **Código:** rama → `candidate/admin-ui-012`, desplegar `b63005372c1add9c7dcb128d2bc2218c03305695` (SHA anterior, E08).
- **Configuración:** restaurar en el panel el `.env` guardado en el paso 1 (solo José lo ve).
- **BD:** la BD anterior (`/data/amazon_pro_staging.db`) no se ha modificado porque DEMO vive en `/data/demo/`; si hiciera falta, restaurar desde la copia del paso 8 en estación aislada. Retirar `/data/demo/` solo con orden expresa.
- Verificar `/healthz`, SHA y región tras el rollback.

## 4. Límites y puntos que Claude no puede asegurar
- **Conservar la configuración anterior sin exponerla** no lo hace ninguna herramienta del repo: solo el `.env` local cifrado del paso 1 (Render no versiona variables). Es responsabilidad de José; si no se guarda, el rollback de configuración queda NO PROBADO.
- Que el plan de Render ofrezca Shell y despliegue de commit concreto: **por confirmar en el panel**; sin Shell, la migración D queda NO PROBADA y habría que decidirlo aparte (sin subir bases por HTTP: POST denegado).
- Staging con Frankfurt ≠ producción; aceptación DEMO ≠ GO operativo.
- Sin hashes de factores de baja entropía en GitHub; solo PASS/FAIL.
