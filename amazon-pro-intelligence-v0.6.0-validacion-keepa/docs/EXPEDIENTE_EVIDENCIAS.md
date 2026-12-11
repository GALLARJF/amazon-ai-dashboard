# Expediente de evidencias · Amazon Pro Intelligence (PR #10)

Alcance: controles de seguridad SP-API cloud. Estados: **Verificado** (prueba automática ejecutada y en verde), **Parcial**, **Pendiente**, **Sin evidencia**. «Implantación real» describe lo que está desplegado, no el diseño. **No se atribuyen aprobaciones que no consten**: la única aprobación registrada es la aprobación escrita de José Gallardo del 10/12/2026 sobre el Plan de Incidentes V1.0, sin firma y con implantación incompleta. Ninguna prueba usa datos, credenciales ni servicios reales.

## Aviso de alcance: qué NO está protegido todavía

Todos los controles de las secciones A y B existen **solo en la rama `security/sp-api-controls` (PR #10, sin fusionar)**. Las ramas que ejecutan hoy los servicios son otras: producción `amazon-pro-intelligence` usa `aht-v100-desarrollo` y staging `amazon-pro-intelligence-staging-7cna` usa `aht-integracion-amazon-pro-global` (datos aportados por AHT desde Render; no verificables desde el repositorio). **Riesgo registrado:** fusionar o desplegar solo PR #10 no protege nada hasta que su contenido llegue a la rama de cada servicio, y viceversa, un despliegue de esas ramas puede traer código sin estos controles. Ni producción ni staging deben presentarse como protegidos por este PR. Ambos servicios están en **Oregón (EE. UU.)**; Frankfurt es un objetivo, no el estado actual.

## A. Controles técnicos verificados (en la rama del PR)

| Control | Evidencia | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|
| SP-API cloud limitado a `getCatalogItem`, ASIN propios, Amazon España, `summaries` | `server.py amazon_leer`, `CLOUD_SPAPI_READS` | `tests/spapi_controls_test.py`, `tests/perimetro_cloud_test.py` | Verificado | Código en rama del PR, sin fusionar ni desplegar | José Gallardo | Fusión y despliegue no autorizados |
| Lista de ASIN vacía rechaza todo | `amazon_leer` | `perimetro_cloud_test` | Verificado | Igual | José Gallardo | Poblar la lista con ASIN propios verificados (futuro) |
| Defensa en profundidad en el transporte (Ads y rutas SP-API no catálogo bloqueadas en cloud) | `_cloud_denied` | `tests/rbac_mfa_matriz_test.py` | Verificado | Solo en la rama | José Gallardo | — |
| Amazon Ads cerrado en cloud (habilitación, lectura, prueba, catálogo de ops, transporte) | `CLOUD_CLOSED_CONNECTORS` | `rbac_mfa_matriz_test` (sección D) | Verificado; sin llamadas reales | Solo en la rama | José Gallardo | Ads no autorizado para este despliegue |
| `/api/status` exige sesión (admin fuera de staging) | `server.py do_GET` | `perimetro_cloud_test`, matriz RBAC | Verificado | Solo en la rama | José Gallardo | — |
| RBAC por perfil, sesión expirada/revocada, CSRF | matriz de 67 comprobaciones | `tests/rbac_mfa_matriz_test.py` | Verificado | Solo en la rama | José Gallardo | Revisión de permisos por ruta y cuenta antes de datos reales (`SP_API_SECURITY.md`) |
| MFA ausente/vacío/inválido/correcto en cloud | `load_factors`, `Store(require_mfa)` | `rbac_mfa_matriz_test` (sección A) | Verificado: ausente o vacío = nadie entra; inválido = el arranque falla | Solo en la rama | José Gallardo | `AMAZON_PRO_MFA_CONFIG` por crear en el panel de producción |
| Copia externa cifrada y restauración | `tools/copia_externa.py` | `tools.ensayo_seguridad` | Verificado con datos sintéticos | Sin uso real | José Gallardo | Cuenta/carpeta de Drive y clave privada sin designar |
| Arranque cloud fail-closed: host público sin nombre válido, Render sin hostname, staging sin cloud, MFA ausente/vacío/inválido/sin admin, contraseña admin ausente → se rechaza ANTES de abrir el puerto; local y cloud legítimos arrancan | `backend/arranque.py`, `server.py __main__` | `tests/arranque_failclosed_test.py` (37; incluye arranques reales de proceso: puerto nunca abierto, sin valores en el mensaje) | Verificado | **Solo en la rama del PR; producción y staging NO ejecutan este código** | José Gallardo | Efecto al desplegar: producción en Render se negará a arrancar sin `AMAZON_PRO_MFA_CONFIG` válido con factor `admin` en el panel |
| Migración con clave RSA fuera del servicio: restauración en estación de confianza, subida por TLS+MFA, sin clave/frase en el servicio, sin sesiones heredadas, rotación de credenciales/TOTP, base corrupta rechazada, rollback sin tocar el origen, pérdida silenciosa detectada | `tools/copia_externa.py` (0600), `tools/verificar_migracion.py`, `docs/PLAN_MIGRACION_FRANKFURT.md` §4-5 | `tests/migracion_segura_test.py` (59, datos sintéticos; incluye contenido por tabla con valores tipados (TEXT≠BLOB≠INT≠REAL≠NULL), corte en una transacción y rechazo si cambia durante el corte, manifiesto autenticado HMAC con clave y manifiesto privados, UPDATE de igual cardinalidad detectado, permisos 0700/0600 desde la creación con umask 000, ACL de Windows simulada y real, limpieza ante fallo y aviso de residuos) + `respaldo_remoto_h1_test` (TLS/MFA e2e) | Verificado (sintético) | Ninguna migración real realizada | José Gallardo | Cifrado de disco de la estación/volumen, tiempos RTO reales: sin evidencia |
| Plantilla Frankfurt: región, cloud y MFA obligatorios, Ads/IA/Keepa/SP-API cerrados, ASIN vacío, secretos sin valor, despliegue manual sobre commit aprobado; servicios vigentes sin tocar | `deploy/frankfurt/render.frankfurt.template.yaml` | `tests/plantilla_frankfurt_test.py` (48; `tools/comprobar_despliegue.py` con analizador YAML estricto: claves duplicadas, servicios/variables no autorizados, valores efectivos, comandos alternativos, conectores, región; cabeza de rama ≠ SHA aprobado o lectura antigua se rechazan y se contrasta el SHA desplegado; entrypoint real `python server.py`) | Verificado como plantilla | No desplegada ni contratada | José Gallardo | GO/decisiones de la sección E |
| Respaldo remoto sin sesiones, en memoria, ACL/permisos; alertas; ensayos de incidente | `tools/respaldo_remoto.py`, `backend/security_monitor.py`, `tools/ensayo_*` | cierre, h1, alertas, ensayos | Verificado en Linux y en **Windows de GitHub Actions**; alertas solo con SMTP simulado | Sin entrega real de alertas verificada | José Gallardo | SMTP real y destinatarios (sección B) |

Windows en CI (job `seguridad-windows`, Python 3.12, cryptography 51.0.1): TODO PASS en los runs 48678797170 y 48678805881 sobre fc2adbe; defecto hallado y corregido (alias SDDL «LA»). **No equivale al ordenador del operador** (sección B).

## B. Controles operativos pendientes

| Control | Evidencia | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|
| Custodio y aprobador de secretos | Sin designar | — | — | No implantado | José Gallardo | Designación |
| Suplente de incidentes | Sin designar | — | — | No implantado | José Gallardo | Designación |
| Ubicación en España de expedientes de incidentes | Sin definir | — | — | No implantado | José Gallardo | Definir con acceso nominal |
| Verificación de Windows real (ACL, restauración) | Batería `tools/validacion_windows_respaldo.ps1` | Pendiente en el equipo del operador | Pendiente | No ejecutado | José Gallardo | Ejecución |
| Recepción real de alertas y dirección crítica | Sin evidencia | — | Sin evidencia | No verificado | José Gallardo | Prueba controlada con confirmación |
| Validación en el ordenador real de José (procedimiento de un solo bloque, entorno temporal, commit identificado por SHA, solo datos sintéticos) | `tools/validar_windows_operador.ps1`, `docs/VALIDACION_WINDOWS_OPERADOR.md`; en CI se ejecuta contra el propio commit | Preparado y probado en Windows de CI (entorno heredado hostil saneado, fallo temprano con informe y limpieza); **sin evidencia del equipo real; aún no se pide ejecutarlo** | Pendiente | No ejecutado por José | José Gallardo | Enviar el informe PASS/FAIL |
| `AMAZON_PRO_MFA_CONFIG`, `AMAZON_PRO_PUBLIC_HOST` y contraseñas definidos en el panel de producción y staging | Panel del proveedor (no accesible desde el repositorio) | Sin evidencia | Sin evidencia | Desconocida | José Gallardo | Verificar antes de desplegar código con arranque fail-closed |
| Mismo contenido de PR #10 en las ramas de producción/staging | Diferencia de ramas registrada arriba | Ninguna automática | Pendiente | No integrado | José Gallardo | Decisión de integración (sección E) |

## C. Evidencia de infraestructura

| Control | Evidencia | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|
| Región de producción y staging | Evidencia de Render aportada por AHT: **Oregón (EE. UU.)** ambos | Ninguna automática | Hecho constatado, no verificable desde el repositorio | **Fuera de Frankfurt** | José Gallardo | Decisión sobre migración (`PLAN_MIGRACION_FRANKFURT.md`) |
| Cifrado de volumen y snapshots | Sin evidencia | — | Sin evidencia | Desconocida | José Gallardo | Verificar con el proveedor |
| MFA de la cuenta del proveedor y lista de miembros | Sin evidencia | — | Sin evidencia | Desconocida | José Gallardo | Verificar |
| Cadena de suministro del CI: acciones fijadas por SHA en versiones Node 24 (checkout v6.0.3, setup-python v6.3.0; se retira el aviso de Node 20) y dependencias con hashes (`requirements-ci-hashes.txt`, `pip --require-hashes --only-binary=:all:`, comprobado para Linux y win_amd64) | `.github/workflows/security-ci.yml` | Run de Actions de este commit | Verificado (ver PR) | Solo CI | José Gallardo | Docker de producción (`requirements-ops.txt`) sigue sin hashes: decisión de aplicar al desplegar |
| Visibilidad del repositorio **público** y documentos expuestos | `git ls-files`: CSV de economía/ranking de ActivCore, `docs/comercial/**`, informes internos y manuales | Revisión de nombres de fichero (no de todo el contenido) | **Riesgo abierto**: documentación comercial y operativa de AHT es legible por cualquiera | Repositorio público | José Gallardo | Decidir si pasa a privado o si se retiran esos documentos; **no se ha cambiado la visibilidad ni reescrito historial** |

## D. Evidencia documental y legal

| Control | Evidencia | Prueba | Resultado | Implantación real | Responsable | Bloqueo |
|---|---|---|---|---|---|---|
| Plan de Incidentes V1.0: aprobación escrita registrada, sin firma | `docs/RESPUESTA_INCIDENTES_SP_API.md` | Revisión documental | Verificado el texto | **Implantación incompleta** | José Gallardo | Archivar el original de la aprobación |
| DPA y subencargados (Render, Google, SMTP) | Sin evidencia | — | Sin evidencia | No obtenidos | Privacidad / José Gallardo | Obtener y archivar |
| Evaluación de transferencias internacionales | Sin evidencia | — | Sin evidencia | No realizada | Privacidad / asesoría legal | Dictamen |
| Revisión del historial Git (0ac4f4b) | `docs/REVISION_HISTORIAL_ARTEFACTOS.md` | Escaneo de patrones y OCR | Sin exposición detectada | Historial intacto (sin reescritura) | José Gallardo | — |
| Solicitud SP-API / formulario Amazon | No presentada; sin cambios | — | — | No realizada | José Gallardo | Bloqueos de este expediente |
| Matriz y plan de migración Frankfurt (contradicción de custodia RSA resuelta; procedimiento probado en sintético) | `docs/MATRIZ_FRANKFURT.md`, `docs/PLAN_MIGRACION_FRANKFURT.md` | Revisión + `migracion_segura_test` | Borrador técnico completo | No ejecutado | José Gallardo | Decisión, costes, DPA |

## E. Decisiones reservadas a José Gallardo

| # | Decisión | Estado | Qué desbloquea |
|---|---|---|---|
| 1 | Migrar o no a Frankfurt (coste Starter+disco ≈ 7,25 USD/mes por servicio nuevo; DPA y transferencias pendientes) | Sin decidir | Crear el servicio nuevo desde la plantilla |
| 2 | Custodio y suplente de la clave RSA y ubicación en España del expediente de incidentes | Sin designar | Generar el par de claves y ejecutar el ensayo real |
| 3 | Rama y commit aprobados para producción/staging (integrar PR #10) y fecha de despliegue, sabiendo que producción dejará de arrancar sin MFA válido | Sin decidir | Que los controles lleguen a producción |
| 4 | Escribir `AMAZON_PRO_MFA_CONFIG` y `AMAZON_PRO_PUBLIC_HOST` en el panel | Pendiente | Arranque del código nuevo |
| 5 | Visibilidad del repositorio y retirada de documentos comerciales | Sin decidir | Reducir la exposición |
| 6 | Presentar o no la solicitud SP-API / poblar ASIN propios | No presentada | Cualquier uso real de SP-API |
| 7 | SMTP real y dirección crítica de escalado | Sin verificar | Alertas reales |
| 8 | Ejecutar el procedimiento de Windows y enviar el informe | Pendiente | Cerrar la verificación del operador |

## F. Checklist operativo pendiente (por prioridad)

| # | Acción | Responsable | Depende de |
|---|---|---|---|
| 1 | Auditoría de cierre del PR #10 (ChatGPT) y, si procede, decisión de José sobre integración | José / ChatGPT | CI verde del commit final |
| 2 | Ejecutar el procedimiento PowerShell en el equipo real y enviar el informe PASS/FAIL (no hacerlo antes de la auditoría de cierre) | José | 1 |
| 3 | Elegir rama/commit aprobados y confirmar `AMAZON_PRO_MFA_CONFIG` y `AMAZON_PRO_PUBLIC_HOST` en el panel antes de desplegar el código con arranque fail-closed | José | 1 |
| 4 | Decidir visibilidad del repositorio público y retirada de documentación comercial/operativa | José | — |
| 5 | Designar custodio y suplente de la clave RSA y ubicación en España del expediente de incidentes | José | — |
| 6 | Decidir migración a Frankfurt (coste, DPA, transferencias) y evidenciar cifrado de disco | José | 5 |
| 7 | SMTP real y dirección crítica verificados con entrega real | José | — |
| 8 | Presentar o no la solicitud SP-API / poblar ASIN propios | José | 3 |
