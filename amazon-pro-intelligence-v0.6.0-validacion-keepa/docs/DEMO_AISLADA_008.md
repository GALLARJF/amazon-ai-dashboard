# ONBOARDING-008 · Demo aislada (STAGING=1 + MFA + ONBOARDING) — propuesta exacta y rollback probado

**Estado: PROPUESTA. NO-GO activación.** Nada de esto se ejecuta sin orden expresa y autorización de gasto. No se toca Frankfurt, producción, Render existente, ramas congeladas, SP-API.

## 1. Candidato independiente
Rama `candidate/onboarding-demo-008` = `fbe494a` (candidata de onboarding `a0880037` + parche de ACL 007, validado por el operador en cuenta real no RID 500: 15/15) + este documento, la plantilla y `tests/demo_rollback_test.py`. Sin cambios de código de producto. Auto-Deploy OFF. Protección de rama pendiente (ver DESPLIEGUE_STAGING_ONBOARDING_006 §4).

## 2. Aislamiento
Servicio **nuevo** `amazon-pro-intelligence-demo` (plantilla `render.demo-aislada.yaml`), disco **nuevo** `datos-demo`, BD **sintética** (sin datos reales), `STAGING=1` (ningún POST salvo login/logout/identidad), `ONBOARDING=1`, conectores vacíos, IA/Keepa/worker apagados, sin SP-API/Ads/LIVE, `VIEWER_PRODUCCION` no definida. Secretos (`ADMIN_PASSWORD`, `MFA_CONFIG`, `SEED_KEY`) solo en el panel (`sync:false`), generados por el propietario; la clave maestra con **custodia separada** (suplente: aprobado por dirección, aceptación y entrega pendientes; sin recuperación por suplente probada).

## 3. Pasos exactos (cuando haya orden)
1. Autorizar gasto (~7,25 USD/mes) o decidir reutilizar un servicio de pruebas existente.
2. Generar en la estación del propietario: contraseña de admin, factor TOTP del admin y clave maestra (`tools/generar_clave_maestra.py`); guardarlos en el gestor externo con MFA; **no** en chat ni repositorio.
3. Aplicar la plantilla desde el panel (Blueprint manual) apuntando a la rama candidata; cargar los tres secretos; despliegue manual del SHA exacto.
4. Verificar: `/healthz` 200; admin entra con contraseña+TOTP; `/api/status` sin conectores CONECTADO; `/alta` sirve; sin sesión `/api/admin/usuarios` ≠ 200.
5. **Respaldo previo** (antes de invitar a nadie): `tools/respaldo_remoto.py descargar` → `copia_externa create` en la estación del custodiante → anotar SHA-256.
6. Invitar al visor de demostración (rol viewer, TOTP propio); comprobar negativas: sin segundo factor no entra; lee la lista cerrada; 403 en respaldo/administración/Keepa; POST 403.

## 4. Rollback (probado de forma sintética en `tests/demo_rollback_test.py`, 5 fases)
- **A. Retirar `AMAZON_PRO_ONBOARDING`** (misma BD): desaparecen `/alta` y las rutas de administración de identidad; el admin sigue entrando; los visores creados con onboarding **no pueden entrar** (fail-closed: su factor está cifrado en BD y sin el módulo no se lee).
- **B. Restaurar el respaldo previo**: con el servicio parado se sustituye la BD (en STAGING el POST de restauración por API está bloqueado, por eso es por disco/redeploy); el visor desaparece, la cadena de auditoría verifica, el admin entra.
- **C. Repetible**: tras B se puede volver a activar y repetir el alta (fase 4).
- Rollback extremo: suspender el servicio demo y borrar disco (datos sintéticos, sin valor).

## 5. Evidencias y límites
PASS sintético: demo_rollback (3+14+3+3+15 comprobaciones + 5 de plantilla), ACL real del operador (007), recuperación operativa de la copia desde gestor externo con MFA (evidencia del operador, no publicada). **PENDIENTE:** aceptación/entrega al suplente, recuperación por suplente, factores nuevos en un servicio real, auditoría independiente, autorización de gasto. **NO PROBADO:** autenticador real del visor, servicio demo en Render, restauración real en Render.
