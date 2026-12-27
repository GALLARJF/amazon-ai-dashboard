# Checklist de validación AUTENTICADA del candidato integrado en el staging de Frankfurt EXISTENTE (PREPARADO · NO EJECUTADO)

**No se despliega nada sin autorización EXPRESA de José.** Sin modificar Render desde la sesión de Claude; todo paso en el panel lo hace José/el titular. Datos sintéticos; sin SP-API/Ads/Keepa reales; sin CRM; v18 APAGADO. NO-GO de producción vigente.

## 0. Datos de partida (a confirmar por el titular; NO verificados desde aquí)
- Servicio: staging de Frankfurt existente (docs 005/006/ALTA); SHA documentado `ccc47a9`; Auto-Deploy OFF; disco `/data`.
- Candidato: PR #28, rama `candidate/integrado-015-018`; SHA exacto = el que figure en el comentario de cierre (el último de la rama tras CI 4/4).
- Región real y servicios existentes: ver `AHT_PRO_016_VALIDACION_FRANKFURT.md` §3-bis.

## 1. Antes (solo lectura)
1. Anotar hora UTC y `git ls-remote origin refs/heads/<rama>`; el SHA debe coincidir con el aprobado y con CI 4/4 verde.
2. Rama de despliegue protegida, sin force-push; el SHA exacto, sin commits adicionales (procedimiento 006 §1).
3. `python tools/comprobar_despliegue.py antes --plantilla <PLANTILLA> --sha <SHA> --rama <RAMA> --cabeza-rama <ls-remote> --leido-en <ISO UTC>` → debe pasar.
4. **Verificar el modo efectivo** (006 §0.2, solo lectura): STAGING sí/no, MFA, `AMAZON_PRO_CANALES_MOCK` AUSENTE (v18 apagado), `AMAZON_PRO_LIVE_SPAPI` AUSENTE. No introducir variables por suposición.
5. Rollback preparado: SHA anterior (`ccc47a9`) anotado; **copia cifrada** (`tools/copia_externa.py create …`, SHA-256 anotado) y prueba de restauración en LOCAL (nunca en Frankfurt).

## 2. Despliegue (SOLO con autorización expresa de José)
Panel del servicio existente: cambiar a la rama/SHA aprobado, Auto-Deploy OFF, Manual Deploy. Sin variables nuevas.

## 3. Después
1. `comprobar_despliegue.py despues` (SHA desplegado = aprobado) y `tools/validacion_frankfurt_016.py` (solo lectura) contra la URL del staging.
2. Pruebas autenticadas con dispositivo real: login admin/approver/viewer con MFA (matriz 12 de PRO-016), 401/403 sin sesión, CSRF, escritura 403 para viewer.
3. **No regresión**: dashboard Amazon (filtros, KPI, export), `/api/v18/*` ⇒ 403 (apagado), selector de canal solo Amazon.
4. Registrar PASS/FAIL/NO PROBADO por paso, sin secretos ni capturas con datos reales.

## 4. Rollback
Panel: volver a `ccc47a9` (o el SHA anotado) + Manual Deploy; si hubo daño de datos, restaurar la copia cifrada según 006 §3. Auto-Deploy sigue OFF. Tras el rollback repetir 3.1–3.3.

## 5. Criterios de parada
Cualquier discrepancia de SHA, modo efectivo inesperado (p. ej. MFA sin STAGING, ver 006), v18 accesible, o secreto en logs ⇒ PARAR, no continuar, informar. Dispositivos reales y Windows del operador: NO PROBADO hasta ejecutarse.
