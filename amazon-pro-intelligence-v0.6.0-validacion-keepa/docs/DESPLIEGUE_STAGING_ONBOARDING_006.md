# ONBOARDING-006 · Procedimiento de despliegue en Frankfurt (sustituye al de ONBOARDING-005 en lo que contradiga)

Estado: **GO preparación · NO-GO activación**. Nada de esto se ejecuta sin orden expresa. No se modifica Render, no se fusiona, no se activa SP-API, sin gasto.

## 0. Principio: no suponer el modo de Frankfurt
Históricamente el servicio de Frankfurt tuvo **MFA activo sin `AMAZON_PRO_STAGING=1`**. Este procedimiento **no introduce `STAGING=1`, `PUBLIC_HOST` ni ninguna otra variable por suposición**. Primero se contrasta con metadatos sanitizados y el modo efectivo decide los pasos.

### 0.1 Contraste (offline, sin tocar el servicio)
1. Quien tenga acceso al panel anota **solo nombres de variables y, para las no secretas, su valor**; para secretos escribe `"SET"` o `"UNSET"` (nunca el valor). Ejemplo de `metadatos.json`:
   `{"AMAZON_PRO_PUBLIC_HOST":"<host público>","AMAZON_PRO_MFA_CONFIG":"SET","AMAZON_PRO_STAGING":"UNSET","AMAZON_PRO_CONNECTORS":"UNSET","AMAZON_PRO_ONBOARDING":"UNSET","AMAZON_PRO_SEED_KEY":"UNSET"}`
2. `python tools/contrastar_entorno.py metadatos.json` → informa modo efectivo, MFA obligatorio (ahora y con ONBOARDING), conectores bloqueados, y si respaldo/restauración por API son viables. La herramienta **rechaza** cualquier valor real de variable secreta.
3. Matriz verificada por `tests/onboarding_006_modo_test.py` (ambos modos ejecutados con datos sintéticos):

| | Sin `STAGING=1` (MFA activo) | Con `STAGING=1` |
|---|---|---|
| Alta por invitación + TOTP | funciona | funciona |
| Administrador escribe | sí | no (POST bloqueado salvo login/logout/identidad) |
| Visor/ejecutivo invitado | **403 en todas las lecturas** salvo `AMAZON_PRO_VIEWER_PRODUCCION=1` (no se activa) | lee solo la lista cerrada |
| Descarga de respaldo por API (GET, admin) | viable | viable |
| Restauración por API (POST) | viable (se aplica al reiniciar) | **no viable** (403) |
| Conectores | solo con `AMAZON_PRO_CONNECTORS` explícito; vacío ⇒ ninguno CONECTADO | ídem |

**Consecuencia a decidir por José (no asumida):** si Frankfurt real no tiene STAGING=1, los usuarios invitados con rol visor no verían datos; el onboarding serviría para altas y MFA, no para consulta ejecutiva, hasta decidir (a) activar `AMAZON_PRO_VIEWER_PRODUCCION=1` o (b) mantener el servicio como está. No se cambia nada sin instrucción.

### 0.2 Verificación del modo efectivo en el servicio real (solo lectura)
Con la sesión de administrador (MFA): `GET /healthz` (cabecera `X-Env: staging` solo si STAGING=1), `GET /api/status` (conectores: ninguno `CONECTADO`/`HABILITADO`; MFA exigido). Registrar PASS/FAIL; no cambiar nada.

## 1. Variables nuevas (solo estas, sin valores en el repositorio)
`AMAZON_PRO_ONBOARDING=1` y `AMAZON_PRO_SEED_KEY` (clave maestra generada con `tools/generar_clave_maestra.py`, **custodia separada de BD y respaldos**, pendiente de designar; no se genera ni se publica aquí). Requiere además `AMAZON_PRO_MFA_CONFIG` con el factor del administrador (ya existe). Sin clave maestra el servidor **no arranca** (`SEED_KEY_AUSENTE`, probado en la imagen real por CI).

## 2. Respaldo previo (obligatorio, verificable)
1. **Descargar**: `python tools/respaldo_remoto.py descargar` (TLS, admin+MFA; `GET /api/v07/respaldo`). Funciona en ambos modos. No requiere shell en Render.
2. En la **estación del custodiante**: `python tools/copia_externa.py create …` con clave pública RSA ≥3072 (cifra AES-GCM+RSA-OAEP, `.aht`) y anotar el SHA-256.
3. **Prueba de restauración en local** (BD de prueba, nunca en Frankfurt): `copia_externa restore` con SHA-256 y frase; `tools/verificar_migracion.py` y `tools/comprobar_despliegue.py antes` OK.
4. Sin respaldo verificado ⇒ **no se despliega**.

## 3. Restauración/rollback viable según modo
- Sin STAGING=1: `python tools/respaldo_remoto.py subir …` (POST admin) y reinicio.
- Con STAGING=1: el POST de restauración está bloqueado; rollback = redeploy del SHA anterior + restaurar el volumen/disco del proveedor (o retirar temporalmente STAGING bajo orden expresa). Decidir el mecanismo antes de activar.
- Rollback de código en cualquier modo: volver a desplegar el SHA anterior; con `ONBOARDING` ausente el módulo no se carga y las rutas desaparecen; las tablas de identidad quedan inertes.

## 4. Despliegue (cuando haya orden)
Rama exacta: `deploy/staging-fra-onboarding` apuntando al SHA que figure en el comentario de cierre de PR #10. **Auto-Deploy OFF**; despliegue manual de ese SHA. Antes: `tools/comprobar_despliegue.py antes`; después: `despues` + pruebas posteriores (alta sintética de un usuario de prueba, revocación, comprobar que no hay valores secretos en logs).

### Protección de la rama (pendiente de José; no se ha cambiado)
Estado actual verificado: `protected:false`. Para protegerla (requiere permisos de administrador del repositorio):
`gh api -X PUT repos/GALLARJF/amazon-ai-dashboard/branches/deploy/staging-fra-onboarding/protection --input protec.json` con `protec.json`: `{"required_status_checks":{"strict":true,"contexts":[]},"enforce_admins":true,"required_pull_request_reviews":null,"restrictions":null,"allow_force_pushes":false,"allow_deletions":false}` (o desde Settings → Branches). Sin protección, quien tenga escritura podría mover la rama que Render observa.

## 5. Limitaciones (NO PROBADO)
- Dispositivos reales (autenticador en móvil), custodia separada, alta real en Frankfurt, restauración real: **NO PROBADO / PENDIENTE**.
- El build Docker local no existe (sin daemon); se valida en CI Linux (trabajo `imagen-docker`).
