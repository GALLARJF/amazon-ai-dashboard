# Matriz PASS/FAIL por suite (AHT-PRO-021)

Entorno: python=3.13.18, so=Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39, playwright=1.66.0, cryptography=51.0.1, chrome=Google Chrome for Testing 158.0.8127.107

| Suite | Estado | Comprobaciones OK/FAIL | Resumen | s |
|---|---|---|---|---|
| acceso_010 | **PASS** | 77 / 0 | 77/77 comprobaciones OK | 34.2 |
| acl_estricta | **PASS** | 9 / 0 | 9/9 comprobaciones OK | 0.3 |
| admin_e2e_011 | **PASS** | 68 / 0 | 68/68 comprobaciones OK | 156.1 |
| alert_access | **PASS** | 0 / 0 | OK | 1.1 |
| alert_channel | **PASS** | 0 / 0 | OK | 0.2 |
| alta_individual | **PASS** | 35 / 0 | 35/35 OK | 3.9 |
| arranque_failclosed | **PASS** | 37 / 0 | 37/37 OK | 2.4 |
| canal_e2e_018 | **PASS** | 22 / 0 | 22/22 comprobaciones OK | 6.8 |
| catalogo_013 | **PASS** | 57 / 0 | 57/57 comprobaciones OK | 1.1 |
| ci_entorno | **PASS** | 6 / 0 | 6/6 OK | 0.6 |
| dash7 | **PASS** | 98 / 0 | 98/98 OK | 23.0 |
| dash_e2e_013 | **PASS** | 46 / 0 | 46/46 comprobaciones OK | 34.9 |
| demo_dos_bd | **PASS** | 21 / 0 | 21/21 comprobaciones OK | 1.2 |
| demo_rollback | **PASS** | 43 / 0 | 15/15 OK (fase 4) | 3.5 |
| envfile | **PASS** | 21 / 0 | 21/21 OK | 0.8 |
| icono_aht_pro | **PASS** | 29 / 0 | 29/29 OK | 0.9 |
| inventario_e2e_019 | **PASS** | 46 / 0 | 46/46 comprobaciones OK | 10.8 |
| inventario_e2e_020 | **PASS** | 15 / 0 | 15/15 comprobaciones OK | 8.1 |
| migracion_segura | **PASS** | 76 / 0 | 76/76 OK | 80.4 |
| onboarding_004 | **PASS** | 109 / 0 | 109/109 comprobaciones OK | 4.6 |
| onboarding_005 | **PASS** | 72 / 0 | 72/72 comprobaciones OK | 4.4 |
| onboarding_006_modo | **PASS** | 69 / 0 | 5/5 comprobaciones de contraste OK | 2.8 |
| onboarding_013 | **PASS** | 28 / 0 | 28/28 comprobaciones OK | 0.7 |
| perimetro_cloud | **PASS** | 22 / 0 | 22/22 OK | 1.0 |
| plantilla_frankfurt | **PASS** | 48 / 0 | 48/48 OK | 0.0 |
| pro015_barrido_rutas | **PASS** | 9 / 0 | 9/9 OK | 1.6 |
| pro016_spapi_lectura | **PASS** | 35 / 0 | 35/35 OK | 0.1 |
| pro016_validacion_remota | **PASS** | 9 / 0 | 9/9 OK | 0.8 |
| pro017_coworkers | **PASS** | 69 / 0 | 69/69 OK | 0.1 |
| pro018_canales | **PASS** | 97 / 0 | 97/97 OK | 0.9 |
| pro019_inventario | **PASS** | 84 / 0 | 84/84 OK | 0.9 |
| pro020_persistencia | **PASS** | 74 / 0 | 74/74 OK | 1.8 |
| pro021_integral | **PASS** | 34 / 0 | 34/34 comprobaciones OK | 0.3 |
| rbac_mfa_matriz | **PASS** | 67 / 0 | 67/67 OK | 69.5 |
| respaldo_remoto_cierre | **PASS** | 40 / 0 | 40/40 OK | 11.9 |
| respaldo_remoto_h1 | **PASS** | 38 / 0 | 38/38 OK | 86.0 |
| simlab_013 | **PASS** | 100 / 0 | 100/100 comprobaciones OK | 39.0 |
| sin_red_guard | **PASS** | 5 / 0 | 5/5 OK | 0.8 |
| spapi_controls | **PASS** | 1 / 0 |  | 1.0 |
| spapi_mfa | **PASS** | 0 / 0 | OK | 2.1 |
| v070_security | **PASS** | 23 / 0 | 23/23 OK | 0.4 |
| v100_persistencia | **PASS** | 16 / 0 | 16/16 OK | 0.2 |
| v100_respaldo_cloud | **PASS** | 20 / 0 | 20/20 OK | 145.7 |
| viewer | **PASS** | 32 / 0 | 32/32 OK | 1.8 |
| dash7_auth | **FAIL en esta ejecución (Chrome por defecto de Playwright no instalado en el venv 1.66); corregido después: 13/13 PASS con CHROME_BIN** | 2 / 0 |  | 0.7 |

Total: 45 suites, 44 PASS, 1 FAIL (dash7_auth, corregido y reejecutado: 13/13 PASS).
