# AHT-PRO-015 · Auditoría de regresiones y matriz de cobertura (012 → 013 → 014)

Base: `candidate/pro-014` = `2eacb66`. Candidata: `candidate/pro-015`. Sin merge, sin despliegue, sin datos reales, sin credenciales reales. Todo sintético.
Leyenda: **PASS** verificado aquí · **PASS-CI** verificado solo por la CI de la base (no reproducido localmente) · **NO PROBADO** · **PENDIENTE** (depende de un tercero).

## 1. Inventario de cambios
| Tramo | Commits | Alcance |
|---|---|---|
| 012 | b630053 | Interfaz de administración, alta de usuarios |
| 013 | 2bff955, e576777 (M1–M6) | Catálogo, filtros División→Producto→Región→País→Periodo, simulador de laboratorio, alta interrumpida/reanudación/reemisión |
| 014 | 527c00e, 746d773, 2eacb66 (A1/A2) | Cliente/UI |
| 015 | (este PR) | Barrido de rutas deny-by-default + corrección PRO-015-F1 |

## 2. Hallazgos
| ID | Gravedad | Estado | Descripción |
|---|---|---|---|
| PRO-015-F1 | Baja | **Corregido** (reproducido ANTES de corregir) | `GET /api/catalog` y `/api/catalog/product` devolvían a un `approver` (solo `catalogo-aht`) el campo `dossiers` con ids/etiquetas de cuentas ajenas (`activcore-eu`, `phivital-pendiente`). Sin datos de negocio, solo metadatos. Fix mínimo: `_scope_dossiers` filtra por las cuentas del usuario (misma regla que `accounts_for`); el admin sigue viendo todo. |
| PRO-015-O1 | Informativa | Sin clasificar como defecto | Un `POST /api/login` hostil con cookie de sesión vigente invalida esa sesión. Afecta solo a la sesión del propio llamante. |
| PRO-015-E1 | Entorno de pruebas | Abierto (no producto) | `dash_e2e_013_test.py` falla en este entorno (Playwright 1.63; la CI fija 1.66): la cookie `Secure` no se reenvía por `ctx.request` sobre `http://127.0.0.1`, y `/api/admin/invitar` responde 401. **Se reproduce igual sobre la base sin mis cambios.** La CI de la base (`2eacb66`) está en verde. Con 1.66 local tampoco corrió (fallo de navegación del harness). Se deja a la CI del PR. |

## 3. Matriz de cobertura
| Área | Evidencia | Estado |
|---|---|---|
| RBAC/MFA | `rbac_mfa_matriz_test` 67/67; `spapi_mfa_test`; `v070_security_test` 23/23; `viewer_test` 32/32 | PASS |
| Deny-by-default en las 86 rutas `/api/*` (sin sesión, viewer, approver) | `pro015_barrido_rutas_test` 9/9 (nuevo) | PASS |
| Alta / reanudación / reemisión | `onboarding_004/005/006/013`, `alta_individual_test` | PASS |
| Aislamiento cuenta/dispositivo | `acl_estricta_test` 9/9; barrido de aislamiento (F1) | PASS (tras F1) |
| Filtros | `catalogo_013_test` 57/57; E2E navegador de filtros | PASS (API) · PASS-CI (navegador) |
| Expiración/revocación | `acceso_010_test` 77/77; `onboarding_013_test` 28/28 | PASS |
| Protección de datos / no-fuga | barrido: ninguna respuesta contiene `pw_hash`, `seed_ct`, `token_hash`, claves privadas ni `AMAZON_PRO_*` | PASS |
| Cifrado/respaldo/migración | `v100_*`, `respaldo_remoto_*`, `migracion_segura_test` 76/76, `ensayo_seguridad` (RPO 0,17 s, RTO 0,004 s) | PASS |
| Arranque/cierre fail-closed | `arranque_failclosed_test` 37/37, `envfile_test` 21/21, `plantilla_frankfurt_test` 48/48 | PASS |
| SP-API controles / incidente | `spapi_controls_test`, `ensayo_incidente_spapi` | PASS (fictício) |
| Simulador/UI heredada | `simlab_013_test` 100/100 | PASS |
| Navegador: administración (Chrome real) | `admin_e2e_011_test` 68/68 | PASS |
| Navegador: filtros/alta interrumpida | `dash_e2e_013_test` | PASS-CI · NO reproducido localmente (E1) |
| Linux CI | `security-ci` seguridad-linux | PASS-CI base; se re-ejecuta en este PR |
| Docker | `tools/ci_smoke_imagen.sh` | PASS-CI base; no ejecutado localmente |
| Windows | batería PowerShell | PASS-CI base. **PC real del operador: NO PROBADO** |
| Dispositivo real / TLS Frankfurt | — | NO PROBADO (PRO-016) |

## 4. Límites
No se declara PASS de nada no ejecutado. Producción y Frankfurt no se han tocado. NO-GO operativo se mantiene; esto no autoriza merge, despliegue, datos ni gasto.
