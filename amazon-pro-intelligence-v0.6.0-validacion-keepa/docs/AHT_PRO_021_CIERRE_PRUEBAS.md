# AHT-PRO-021 — Cierre de pruebas: discrepancias de `dash7_test`, `dash_e2e_013` y evidencia Playwright reproducible

**Estado:** sin funcionalidades nuevas. Sintético, sin red. NO-GO operativo se mantiene.

## 1. Causas y correcciones (ninguna aserción rebajada)
| Prueba | Fallo | Causa | Corrección |
|---|---|---|---|
| `dash7_test` «filtros: línea, región, país y periodo» ×3 | La etiqueta del selector debía empezar por `AHT` | Desde el catálogo dinámico (PRO-013) la etiqueta vigente es **«División»**; la expectativa estaba obsoleta (ya fallaba en #28) | Se exige el texto exacto vigente `División`; listas de opciones, región y periodo siguen exigidas literalmente |
| `dash7_test` «el filtro cambia las cifras» ×3 | `"Sin datos"` no debía aparecer en TODO `#dash7` | La tarjeta de inventario (PRO-019) muestra «Sin datos» de forma legítima en DEMO sin cuenta | La prohibición de «Sin datos» se mantiene para **todo el panel salvo** `#inv7`, y se añade que `#inv7` exista una sola vez; `41.239,67` sigue sin poder aparecer |
| `dash7_test` «16:9 sin desplazamiento» 1440×900 | scrollHeight 979 > 900 | Regresión REAL de PRO-019 | Corregida con CSS acotado en PRO-020 (sin tocar la prueba) |
| `dash_e2e_013_test` (local) | `KeyError: 'enlace'` (401 en `ctx.request`) | Playwright **1.63.0** local frente a **1.66.0** fijado en `requirements-e2e-hashes.txt` | Sin cambio de código: en el entorno fijado pasa; se ejecuta la matriz completa con 1.66.0 |
| `dash7_test` / `dash7_auth_test` | No estaban en la CI y usaban el Chromium por defecto | Por eso el desvío pasó inadvertido | Ahora usan `CHROME_BIN` (Chrome del runner), **no reescriben capturas con `CI=1`** y están en el job E2E |

## 2. Entorno fijado y reproducción
Python 3.13 · **Playwright 1.66.0** · cryptography 51.0.1 · **Google Chrome for Testing 158.0.8127.107** · Linux (microVM). CI: Python 3.12, cierre transitivo con hashes (`requirements-ci-hashes.txt`, `requirements-e2e-hashes.txt`), Chrome del runner, red denegada (`tools/ci_sin_red.sh`).
```
python -m venv v && v/bin/pip install --require-hashes --only-binary=:all: -r requirements-ci-hashes.txt -r requirements-e2e-hashes.txt
CHROME_BIN=$(command -v google-chrome) v/bin/python tools/matriz_e2e021.py --salida salida --paralelo 4
```
Salida versionada: `docs/evidencias/AHT_PRO_021_matriz_suites.md` (tabla por suite) y `AHT_PRO_021_comprobaciones.txt` (PASS/FAIL por comprobación, 1.808 OK / 0 FAIL en la ejecución completa).
**Resultado:** 45 suites; 44 PASS y 1 FAIL en la primera pasada (`dash7_auth_test`, el Chromium por defecto no existía en el venv 1.66); corregida con `CHROME_BIN` y reejecutada: 13/13 PASS. `dash7_test` 98/98 (incluye 1440×900), `dash_e2e_013_test` 46/46 con 1.66.0.
No probado: Windows con navegador real (equipo de José), otros navegadores/versiones.

## 3. Cobertura pedida
| Requisito | Dónde se prueba |
|---|---|
| Filtros cruzados canal/producto/ubicación/periodo | `canal_e2e_018`, `inventario_e2e_019`/`020` (ubicación + periodo + cliente/comercial; stock compartido sin cambios), `pro018`, `pro019` F13c |
| Inventario consolidado sin duplicados | `pro019` (identidad físico = disponible+reservado+no disponible+tránsito), `pro020` (reingesta/doble entrega), `pro021` I3/I5 |
| Alertas por lead time | `pro019`, `pro020` (insumo 30 d), `pro021` I2 |
| Trazabilidad de coworkers | `pro021` D4–D6 (tareas, aprobación, auditoría `ops.*`), `pro017` |
| Separación simulado / real | Todo `simulacion=True`; **pendientes y NO simulados**: CRM de Sergio, catálogo real, operación continua 24/7, SP-API (`getCatalogItem` no ejecutado) |

## 4. GO / NO-GO
GO solo de la batería sintética. **NO-GO** general: sin merge, despliegue ni conexión real hasta la revisión final y la doble aprobación.
