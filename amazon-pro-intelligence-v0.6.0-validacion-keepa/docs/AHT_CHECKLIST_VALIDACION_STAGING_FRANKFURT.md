# Checklist de validación AUTENTICADA del candidato integrado en el staging de Frankfurt EXISTENTE (PREPARADO · NO EJECUTADO)

**No se despliega nada sin autorización EXPRESA de José.** Sin modificar Render desde la sesión de Claude; todo paso en el panel lo hace José/el titular. Datos sintéticos; sin SP-API/Ads/Keepa reales; sin CRM; v18 APAGADO. NO-GO de producción vigente.

## 0. Datos de partida (a confirmar por el titular; NO verificados desde aquí)
- Servicio: staging de Frankfurt existente; Auto-Deploy OFF; disco persistente `/data`; healthcheck `/healthz` (consulta de SOLO LECTURA al proveedor aportada por ChatGPT el 27/12, comentario 8117678949).
- **SHA realmente LIVE = `b63005372c1add9c7dcb128d2bc2218c03305695` (ONBOARDING-012). NO `ccc47a9`** (dato antiguo de los docs 005/006/ALTA; queda superado). **Ese commit exacto es el RETORNO de rollback.**
- Variables directas del servicio: no incluyen `AMAZON_PRO_LIVE_SPAPI` ni `AMAZON_PRO_CANALES_MOCK`; **valores efectivos y grupos de entorno NO verificados** (puede haber variables heredadas de un grupo).
- Candidato: PR #28, rama `candidate/integrado-015-018`; head de la rama tras CI 4/4; el SHA aprobado lo fija ChatGPT/José en GitHub (el verificado en la revisión de cierre fue `0652ff76`; este commit solo añade documentación, el código no cambia).
- Región real y servicios existentes: ver `AHT_PRO_016_VALIDACION_FRANKFURT.md` §3-bis.

## 1. Antes (solo lectura) — PRERREQUISITOS OBLIGATORIOS (sin ellos: NO-GO)
0. (Procedimiento paso a paso y qué requiere al titular: `docs/AHT_PROCEDIMIENTO_RESPALDO_CIFRADO_STAGING.md`.) **Copia cifrada ACTUAL de la BD de ESTE staging** (`/data`) con `tools/copia_externa.py create …`, SHA-256 anotado, y **restauración verificada en LOCAL** (nunca en Frankfurt). Estado: **PENDIENTE**.
0b. **Modo efectivo** verificado en solo lectura (valores reales, incluidos grupos heredados): `AMAZON_PRO_LIVE_SPAPI` y `AMAZON_PRO_CANALES_MOCK` ausentes/apagados. Estado: **PENDIENTE**.
0c. Confirmar el método de despliegue al SHA exacto (ver §2). Estado: **PENDIENTE**.
1. Anotar hora UTC y `git ls-remote origin refs/heads/<rama>`; el SHA debe coincidir con el aprobado y con CI 4/4 verde.
2. Rama de despliegue protegida, sin force-push; el SHA exacto, sin commits adicionales (procedimiento 006 §1).
3. `python tools/comprobar_despliegue.py antes --plantilla <PLANTILLA> --sha <SHA> --rama <RAMA> --cabeza-rama <ls-remote> --leido-en <ISO UTC>` → debe pasar.
4. **Verificar el modo efectivo** (006 §0.2, solo lectura): STAGING sí/no, MFA, `AMAZON_PRO_CANALES_MOCK` AUSENTE (v18 apagado), `AMAZON_PRO_LIVE_SPAPI` AUSENTE. No introducir variables por suposición.
5. Rollback preparado: retorno = **`b63005372c1add9c7dcb128d2bc2218c03305695`** (SHA realmente live) anotado; **copia cifrada** (`tools/copia_externa.py create …`, SHA-256 anotado) y prueba de restauración en LOCAL (nunca en Frankfurt).

## 2. Despliegue (SOLO con autorización expresa de José)
Servicio EXISTENTE, sin crear ni duplicar. Solo con autorización expresa de José y tras cumplir §1:
1. Método: **Manual Deploy de un commit EXACTO** (panel → *Manual Deploy → Deploy a specific commit* con el SHA aprobado). **NO** usar un trigger genérico «Deploy latest commit» sobre la rama anterior ni cambiar la rama del servicio sin fijar el SHA: el commit desplegado debe coincidir con el aprobado.
2. Auto-Deploy permanece OFF; sin variables nuevas ni cambios de grupos de entorno; sin tocar disco `/data`.
3. Anotar hora UTC, SHA solicitado y SHA que el panel reporta tras el despliegue.

## 3. Después
1. `comprobar_despliegue.py despues` (SHA desplegado = aprobado) y `tools/validacion_frankfurt_016.py` (solo lectura) contra la URL del staging.
2. Pruebas autenticadas con dispositivo real: login admin/approver/viewer con MFA (matriz 12 de PRO-016), 401/403 sin sesión, CSRF, escritura 403 para viewer.
3. **No regresión**: dashboard Amazon (filtros, KPI, export), `/api/v18/*` ⇒ 403 (apagado), selector de canal solo Amazon.
4. Registrar PASS/FAIL/NO PROBADO por paso, sin secretos ni capturas con datos reales.

## 4. Rollback
Panel: *Deploy a specific commit* = **`b63005372c1add9c7dcb128d2bc2218c03305695`**; si hubo daño de datos, restaurar la copia cifrada según 006 §3. Auto-Deploy sigue OFF. Tras el rollback repetir 3.1–3.3.

## 5. Criterios de parada
Cualquier discrepancia de SHA, modo efectivo inesperado (p. ej. MFA sin STAGING, ver 006), v18 accesible, o secreto en logs ⇒ PARAR, no continuar, informar. Dispositivos reales y Windows del operador: NO PROBADO hasta ejecutarse.
