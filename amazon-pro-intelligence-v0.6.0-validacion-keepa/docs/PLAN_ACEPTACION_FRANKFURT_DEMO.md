# Plan ejecutable — aceptación del SHA congelado en Frankfurt (DEMO, aislado)

**Estado: PLAN. No se ejecuta nada hasta autorización expresa de José y aprobación del SHA exacto por ChatGPT.** Candidato congelado: PR #30, `candidate/pro-020` @ `364aaabf66fb105f893a922699d95952c513fa8f` (CI 4/4). Sin merge, sin despliegue ni cambios de permisos/credenciales por parte de Claude. Envío a Amazon y GO operativo siguen **bloqueados**. No se repiten las baterías sintéticas ya cerradas.

## 0. Condiciones fijas (no negociables)
DEMO/aislado · SP-API, Ads, Keepa, CRM e IA **OFF y sin credenciales** · sin datos reales de clientes · sin costes nuevos · producción (Oregón) intacta · autodeploy desactivado · POST denegado en staging (ingesta solo offline).

## 1. Dónde (sin coste)
Opción recomendada: **reutilizar el staging Frankfurt ya existente** (`…-staging-fra`, disco 1 GB, autodeploy off, E08) cambiando manualmente rama/SHA desde el panel. Un servicio nuevo implicaría coste, así que queda descartado. Antes: `tools/verificar_separacion_demo.py anterior.json demo.json` (metadatos sanitizados) debe dar 0 BLOQUEOS, y revisar que `AMAZON_PRO_SPAPI_*`, `ADS_*`, `KEEPA_API_KEY`, `OPENAI_API_KEY` estén sin definir.

## 2. Preflight (Claude, solo lectura, hoy posible)
| # | Verificación | Herramienta | Estado |
|---|---|---|---|
| P1 | SHA aprobado = cabeza remota de la rama | `git ls-remote` + `tools/comprobar_despliegue.py antes --plantilla render.staging.yaml --sha 364aaabf… --rama candidate/pro-020 --cabeza-rama <ls-remote> --leido-en <UTC>` | PENDIENTE (se ejecuta justo antes) |
| P2 | CI 4/4 en el SHA exacto | check-runs | **PASS** (run 52629766983) |
| P3 | Plantilla staging válida, flags OFF | `comprobar_despliegue.py` | PENDIENTE |
| P4 | Separación DEMO ↔ configuración anterior | `verificar_separacion_demo.py` | PENDIENTE (requiere metadatos de José) |

## 3. Copia vigente y rollback verificado (ANTES de tocar nada)
1. Copia cifrada de la BD de staging actual (`tools/copia_externa.py create`, clave pública) → SHA-256 → cotejo.
2. Rollback = volver el servicio a `b63005372c1add9c7dcb128d2bc2218c03305695` (SHA actual, E08) con la BD restaurada de la copia del paso 1. **Restauración de prueba previa** en estación aislada con `integridad=True` antes de cualquier cambio.
3. Anotar el SHA y la hora del despliegue anterior como punto de retorno.

## 4. Migración reversible
`tools/ingesta_mock020.py migrar --db <ruta>`: migraciones aditivas v1/v2, huella de tablas previas idéntica (la ingesta mock está desactivada por defecto). Reversión: restaurar la copia del §3. Nada destructivo.

## 5. Checklist smoke (solo lo no cubierto por la batería cerrada)
S1 `/healthz` = `{"ok":true}` · S2 el SHA mostrado por el proveedor = SHA aprobado (`comprobar_despliegue.py despues`) · S3 región Frankfurt · S4 login con MFA estricto y viewer solo lectura · S5 dashboard carga en escritorio y móvil, 1440×900 sin desbordes · S6 «Unidades en inventario» única y datos DEMO · S7 CRM/SP-API/Ads/Keepa «no conectada» · S8 POST denegado y `/api/v20/*` solo GET · S9 reinicio del proceso sin pérdida · S10 restauración desde copia reproduce el estado. Resultado PASS/FAIL/PENDIENTE/NO PROBADO por línea, solo hashes y estados.

## 6. Intervención de José: UNA sola sesión (~60–90 min)
| Orden | Acción de José | Claude |
|---|---|---|
| 1 | Exportar metadatos sanitizados de entorno (anterior y DEMO) | Corre `verificar_separacion_demo.py` |
| 2 | Copia cifrada de la BD de staging + SHA-256 + restauración de prueba | Verifica evidencia |
| 3 | Panel Render: apuntar el servicio al SHA aprobado y desplegar **manualmente** (solo con autorización expresa) | `ls-remote` + `comprobar_despliegue.py antes` justo antes |
| 4 | Migración (`migrar`) en el servicio | Verifica huella |
| 5 | Pasar S1–S10 (capturas sin datos privados) | `comprobar_despliegue.py despues` + informe |
| 6 | Si algo falla: rollback al SHA anterior + restaurar copia | Registro |
La sesión de E11 (offline, estación aislada) puede hacerse el mismo día.

## 7. Qué sigue bloqueado
E11 (custodia/suplente), E07 (restauración real con RPO/RTO), E17 (MFA/rotación), E19, E20 (IVA en Seller Central), autorización de Amazon, doble revisión, GO expreso de José y de ambos revisores. La aceptación DEMO **no** equivale a GO operativo, ni habilita SP-API real, ni producción.
