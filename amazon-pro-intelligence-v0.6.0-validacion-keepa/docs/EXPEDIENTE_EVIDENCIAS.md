# Expediente de evidencias · Amazon Pro Intelligence (PR #10)

Alcance: controles de seguridad SP-API cloud. Estados: **Verificado** (prueba automática ejecutada y en verde), **Parcial**, **Pendiente**, **Sin evidencia**. «Implantación» describe el estado real, no el diseño. **No se atribuyen aprobaciones que no consten**: la única aprobación registrada es la aprobación escrita de José Gallardo del 10/12/2026 sobre el Plan de Incidentes V1.0, sin firma y con implantación incompleta. Ninguna prueba usa datos, credenciales ni servicios reales. Commit de esta fase: `232a538`. CI: ver enlaces del PR.

## A. Controles de código

| Control | Evidencia | Commit | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|---|
| SP-API cloud limitado a `getCatalogItem`, ASIN propios, Amazon España, `summaries` | `server.py amazon_leer`, `CLOUD_SPAPI_READS` | a3f00d6 | `tests/spapi_controls_test.py`, `tests/perimetro_cloud_test.py` | Verificado | Código en rama del PR, sin fusionar ni desplegar | José Gallardo | Fusión y despliegue no autorizados |
| Lista de ASIN vacía rechaza todo | `amazon_leer` | a3f00d6 | `perimetro_cloud_test` | Verificado | Igual | José Gallardo | Poblar la lista con ASIN propios verificados (futuro) |
| Defensa en profundidad en el transporte (Ads y rutas SP-API no catálogo bloqueadas en cloud) | `_cloud_denied` | 232a538 | `tests/rbac_mfa_matriz_test.py` | Verificado | Solo en la rama | José Gallardo | — |
| Amazon Ads cerrado en cloud (habilitación, lectura, prueba, catálogo de ops, transporte) | `CLOUD_CLOSED_CONNECTORS` | 232a538 | `rbac_mfa_matriz_test` (sección D) | Verificado; sin llamadas reales | Solo en la rama | José Gallardo | Ads no autorizado para este despliegue |
| `/api/status` exige sesión (admin fuera de staging) | `server.py do_GET` | 0ac4f4b | `perimetro_cloud_test`, matriz RBAC | Verificado | Solo en la rama | José Gallardo | — |
| RBAC por perfil, sesión expirada/revocada, CSRF | matriz de 67 comprobaciones | 232a538 | `tests/rbac_mfa_matriz_test.py` | Verificado | Solo en la rama | José Gallardo | Revisión de permisos por ruta y cuenta antes de datos reales (`SP_API_SECURITY.md`) |
| MFA ausente/vacío/inválido/correcto en cloud | `load_factors`, `Store(require_mfa)` | 232a538 | `rbac_mfa_matriz_test` (sección A) | Verificado: ausente o vacío = nadie entra; inválido = el arranque falla | Solo en la rama | José Gallardo | `AMAZON_PRO_MFA_CONFIG` por crear en el panel de producción |
| Respaldo remoto sin sesiones, en memoria, ACL/permisos | `tools/respaldo_remoto.py` | e60e71c, 6c6262c, e105a47 | cierre (38), h1 (38), diagnóstico (8) | Verificado en Linux y en **Windows de GitHub Actions** (run 48677818145: cierre 40, h1 30, diagnóstico 8/8, ACL real con icacls); **ordenador real del operador pendiente** | Solo en la rama | José Gallardo | Ejecutar la batería en el ordenador del operador |
| Copia externa cifrada y restauración | `tools/copia_externa.py` | anterior a a3f00d6 | `tools.ensayo_seguridad` | Verificado con datos sintéticos | Sin uso real | José Gallardo | Cuenta/carpeta de Drive y clave privada sin designar |
| Alertas y canal | `backend/security_monitor.py` | 0624285 | `alert_access`, `alert_channel` | Verificado solo con SMTP simulado | **Sin entrega real verificada** | José Gallardo | SMTP real y destinatarios |
| Ensayo de incidente (revocación simulada, recuperación) | `tools/ensayo_incidente_spapi.py` | f2d1652 | ensayo | Verificado (sintético) | — | José Gallardo | — |

## B. Controles de CI

| Control | Evidencia | Commit | Prueba | Resultado | Implantación | Responsable | Bloqueo |
|---|---|---|---|---|---|---|---|
| CI sin secretos reales; comprobación que no imprime valores | `tools/ci_comprobar_entorno.py` | 232a538 | `tests/ci_entorno_test.py` (centinelas) | Verificado | Activo en el PR | José Gallardo | — |
| Pruebas sin salida a Internet (namespace de red + guarda Python) | `tools/ci_sin_red.sh`, `tests/_sin_red` | 232a538 | `tests/sin_red_guard_test.py`, paso FASE 2b | Ver run de Actions | Activo en el PR | José Gallardo | — |
| Acciones fijadas por SHA; dependencias exactas | workflow, `requirements-ci.txt` | 232a538 | revisión | Parcial: sin hashes de paquetes | Activo | José Gallardo | `--require-hashes` pendiente |
| Windows en CI (batería PowerShell, Python 3.12, cryptography 51.0.1) | job `seguridad-windows` | 7b9ff05 | Run 48677818145 | **TODO PASS**; defecto hallado y corregido (alias SDDL «LA»); **no equivale al ordenador del operador** | Activo en el PR | José Gallardo | Verificación real |
| Pruebas no añaden artefactos al repositorio | FASE 4 del workflow | 232a538 | `git status --porcelain` limpio | Ver run | Activo | José Gallardo | — |

## C. Infraestructura

| Control | Evidencia | Commit | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|---|
| Región de producción y staging | Evidencia de Render aportada por AHT: **Oregón (EE. UU.)** ambos | — | Ninguna automática | Hecho constatado, no verificable desde el repositorio | **Fuera de Frankfurt** | José Gallardo | Decisión sobre migración (`PLAN_MIGRACION_FRANKFURT.md`) |
| Cifrado de volumen y snapshots | Sin evidencia | — | — | Sin evidencia | Desconocida | José Gallardo | Verificar con el proveedor |
| `AMAZON_PRO_PUBLIC_HOST` definido en producción | No consta en `render.yaml` | — | — | Sin evidencia | Desconocida (sin ella no hay controles cloud) | José Gallardo | Verificar en el panel |
| MFA de la cuenta del proveedor y lista de miembros | Sin evidencia | — | — | Sin evidencia | Desconocida | José Gallardo | Verificar |

## D. Operaciones

| Control | Evidencia | Commit | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|---|
| Custodio y aprobador de secretos | Sin designar | — | — | — | No implantado | José Gallardo | Designación |
| Suplente de incidentes | Sin designar | — | — | — | No implantado | José Gallardo | Designación |
| Ubicación en España de expedientes de incidentes | Sin definir | — | — | — | No implantado | José Gallardo | Definir con acceso nominal |
| Verificación de Windows real (ACL, restauración) | Batería `tools/validacion_windows_respaldo.ps1` | e105a47 | Pendiente en el equipo del operador | Pendiente | No ejecutado | José Gallardo | Ejecución |
| Recepción real de alertas y dirección crítica | Sin evidencia | — | — | Sin evidencia | No verificado | José Gallardo | Prueba controlada con confirmación |

## E. Cumplimiento documental

| Control | Evidencia | Commit | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|---|
| Plan de Incidentes V1.0: aprobación escrita registrada, sin firma | `docs/RESPUESTA_INCIDENTES_SP_API.md` | 0ac4f4b | Revisión documental | Verificado el texto | **Implantación incompleta** | José Gallardo | Archivar el original de la aprobación |
| Matriz Frankfurt y plan de migración | `docs/MATRIZ_FRANKFURT.md`, `PLAN_MIGRACION_FRANKFURT.md` | 232a538 | Revisión | Borrador | No ejecutado | José Gallardo | Decisión, costes, DPA |
| DPA y subencargados (Render, Google, SMTP) | Sin evidencia | — | — | Sin evidencia | No obtenidos | Privacidad / José Gallardo | Obtener y archivar |
| Evaluación de transferencias internacionales | Sin evidencia | — | — | Sin evidencia | No realizada | Privacidad / asesoría legal | Dictamen |
| Revisión del historial Git (0ac4f4b) | `docs/REVISION_HISTORIAL_ARTEFACTOS.md` | 232a538 | Escaneo de patrones y OCR | Sin exposición detectada | Historial intacto (sin reescritura) | José Gallardo | — |
| Solicitud SP-API / formulario Amazon | No presentada; sin cambios | — | — | — | No realizada | José Gallardo | Bloqueos de este expediente |
