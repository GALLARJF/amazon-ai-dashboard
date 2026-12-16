# AHT-PRO-013 · Paquete integrado (M1–M6)

Candidato para auditoría. **No fusionado, no desplegado, Render y producción sin tocar, SP-API sin activar, sin gasto, sin datos reales, sin invitaciones reales.** `ccc47a9` intacta. Rama `candidate/pro-013` sobre `candidate/admin-ui-012` (`b630053`). SHA exacto y CI: ver el comentario EJECUTADO en el PR.

## 1. Hitos
| Hito | Contenido | Código principal | Pruebas |
|---|---|---|---|
| M1 | Filtros División→Producto × Región→País→Periodo (rango y granularidad) aplicados a KPIs, gráficos, alertas, benchmarking (ámbito) y contexto del Director IA; cabecera sin selector técnico | `js/dash7calc.js`, `js/dash7.js`, `js/v03.js`, `js/usuarios.js`, `server.py` (`/api/v13/catalogo`, `validate_dash_context`) | `catalogo_013` 40, `dash_e2e_013` 44 (Chrome real, 1280 y 390 px) |
| M2 | Alta interrumpida: reanudación con el mismo enlace (rota sesión de alta), reemisión por admin, estados | `backend/identidad.py` (`redeem2`, `reissue`, `_expire`), `js/alta.js`, `js/usuarios.js` | `onboarding_013` 21 + 004/005/acceso_010 adaptadas |
| M3 | AMAZON PRO SIMULATION LAB (ver `docs/SIMULATION_LAB_013.md`) | `backend/simlab/` | `simlab_013` 100 |
| M4 | Evaluación de agentes, trazabilidad y métricas | `backend/simlab/agents.py`, `harness.py`, `report.py` | `simlab_013` |
| M5 | Seguridad y regresión: bloqueo visual local, guardas, ACL | `js/v03.js`, `server.py` | `dash_e2e_013`, 29 suites CI, `admin_e2e_011` 68 |
| M6 | Este paquete | `docs/` | — |

## 2. Arquitectura
- **Filtros**: `dash7calc.js` (módulo puro, sin DOM) calcula todo a partir de (línea, producto, región, país, periodo|rango, granularidad). Un único contexto alimenta KPIs, gráficos, alertas y Director IA; `ctx()` lo envía al servidor, que lo **valida con lista blanca** (`validate_dash_context`). Incompatibles ⇒ estado vacío explícito y «Restablecer». Catálogo por cuenta/rol: id estable, sin SKU en el código.
- **Cabecera**: el selector técnico `#acSel` sale del dashboard; admin lo tiene en Administración («Contexto de cuenta»); no admin con >1 cuentas ve un selector **etiquetado y acotado** a sus cuentas; con 1 cuenta, chip de solo lectura. Inicio / Admin / Benchmarking / Director IA / Salir intactos.
- **Alta**: pendiente → en curso («canjeada») → activada; expirada / revocada / bloqueada. Un alta abandonada vuelve a **pendiente** si la invitación sigue vigente (contadores de intentos conservados); el token consumido **nunca** se reutiliza; reemitir cierra la anterior y crea otra. Ventana de alta 30 min.
- **Laboratorio**: ver `docs/SIMULATION_LAB_013.md`.

## 3. Matriz de cobertura (requisito → prueba)
| Req. | Cubierto por |
|---|---|
| 1 Filtros: totales ponderados, moneda, IVA, periodos, incompatibles, móvil, roles | `dash7calc` vía `dash_e2e_013` (admin/viewer/approver, 1280 y 390 px), `catalogo_013` |
| 2 Cabecera | `dash_e2e_013` (chip, selector etiquetado, sin `#sessAdmin` para no admin), `admin_e2e_011` |
| 3 Alta: abandono, recarga, dos dispositivos, expiración, revocación concurrente | `onboarding_013`, `onboarding_004` (C6, C21), `onboarding_005`, `acceso_010` |
| 4 Laboratorio, fallos, idempotencia, conciliación, modo fail-closed | `simlab_013` (guardas, adaptadores, 429/5xx/timeout/paginación/duplicados) |
| 5 Evaluación de agentes (≥10 escenarios, métricas, baseline) | `simlab_013` |
| 6 Seguridad: datos no verificados ≠ hechos, libro aislado, roles, auditoría sin secretos, bloqueo local, regresión 012 | `simlab_013`, `dash_e2e_013`, `admin_e2e_011`, suites CI |

## 4. Comandos reproducibles
```
python -m venv /tmp/v312 && /tmp/v312/bin/pip install -r amazon-pro-intelligence-v0.6.0-validacion-keepa/requirements.txt playwright
cd amazon-pro-intelligence-v0.6.0-validacion-keepa
for t in tests/onboarding_013_test.py tests/catalogo_013_test.py tests/simlab_013_test.py; do PYTHONPATH=tests/_sin_red python $t; done
PYTHONPATH=tests/_sin_red python tests/dash_e2e_013_test.py        # Chrome real
PYTHONPATH=tests/_sin_red python tests/admin_e2e_011_test.py
AMAZON_PRO_SIMULATION=1 python -m backend.simlab --seed 7 --out /tmp/simlab
```
CI (`security-ci`): seguridad-linux, seguridad-windows (incluye FASE 3c con onboarding_013 y simlab_013), imagen-docker, e2e-navegador.

## 5. Resultados locales
onboarding_004 106/106 · onboarding_005 72/72 · onboarding_013 21/21 · acceso_010 75/75 · catalogo_013 40/40 · simlab_013 100/100 · dash_e2e_013 44/44 · admin_e2e_011 68/68 · resto de las 29 suites CI en verde (rc=0). Laboratorio, semilla 7: agentes P=100 %, R=100 %, 0 falsas alarmas, latencia media ≈3,1 días; baseline P=25 %, R≈55 %, 42 falsas alarmas. Otras semillas (1, 2, 3, 11, 23): recall 100 %, precisión 85–96 %. IA externa DESACTIVADA, 0 llamadas.
**PENDIENTE / NO PROBADO**: dispositivos reales (móvil/PC del operador) y Frankfurt; no se declara PASS.

## 6. Decisiones por defecto (reversibles)
1. Catálogo global de AHT (ACL `catalogo-aht`), sin mapeo producto↔cuenta.
2. Ventana de alta de 30 min (antes 15).
3. El mismo enlace reanuda un alta en curso (rota la sesión de alta; el token consumido no se reutiliza).
4. Contrafactual de bucle abierto; baseline y agentes comparten supuestos de modelo.
5. Benchmarking es investigación de mercado: muestra el ámbito activo pero no se filtra por dimensiones de venta.
6. Los datos de producto del dashboard siguen siendo **demo** (15 ids `demo-*`).

## 7. Limitaciones
- Pruebas UI antiguas (`dash7_test`, `ui_*`, `dash7_auth_test`) referencian `.sessu`/`#acSel` y requieren navegadores Playwright empaquetados: **no están en CI y no se han adaptado**.
- Bloqueo local por pérdida persistente de validación (3 fallos de `/api/me`): es visual; no afirma cierre de sesión remoto.
- Simulación ≠ Amazon real (ver `SIMULATION_LAB_013.md` §2 y §7).

## 8. Validación en Frankfurt (solo demo; «no autoriza datos reales ni gastos»)
1. Desplegar la rama solo tras auditoría de ChatGPT (no hecho aquí).
2. Admin: crear invitación sintética, canjear en móvil, cerrar la pestaña, reabrir el mismo enlace → debe mostrar «alta retomada»; reemitir desde el panel.
3. Dashboard en móvil y PC: filtros División/Producto/Región/País/Periodo, «Restablecer», estado vacío, sin desbordamiento horizontal.
4. Viewer/approver: sin botón de administración; selector etiquetado solo con sus cuentas; `/api/admin/usuarios` → 403.
5. Cortar la red del navegador: tras 3 fallos aparece el bloqueo local; «Reintentar» lo retira al volver.
