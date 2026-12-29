# AHT-PRO-020 — Checklist de aceptación en STAGING (sintético)
Marcar PASS/FAIL/PENDIENTE/NO PROBADO con evidencia (solo SHA-256 y resultado; sin secretos ni datos).
1. [ ] Rama/SHA exacto = el aprobado por ChatGPT; PR #28 y #29 intactos (SHA congelados).
2. [ ] Copia verificada de la BD ANTES de migrar (`respaldar` + sha256).
3. [ ] `tools/ingesta_mock020.py migrar --db <ruta>`: migraciones 1 y 2 aplicadas; huella de tablas previas idéntica.
4. [ ] Sin `AMAZON_PRO_INGESTA_MOCK=1` la herramienta responde DENEGADO.
5. [ ] `escenario --autorizado-por <responsable>`: 3 fuentes mock autorizadas; cadena de eventos íntegra (`estado`).
6. [ ] Con `AMAZON_PRO_INVENTARIO_PERSISTENTE=1`, tarjeta única «Unidades en inventario» = 278 físicas (escenario base tras ingesta +10) y desglose sin duplicar stock entre canales.
7. [ ] Línea de frescura y estado de fuente visibles; CRM real y SP-API inventario FBA = «no conectada».
8. [ ] Reingestión duplicada y reinicio del proceso: sin duplicados ni pérdidas.
9. [ ] Alerta de materia prima con plazo de 30 días visible en Director IA.
10. [ ] POST denegado en STAGING; rutas `/api/v20/*` solo GET; 403 con flag apagado.
11. [ ] Restauración desde copia (y copia cifrada con claves de ensayo) devuelve el mismo saldo a la fecha de corte.
12. [ ] CI 4/4 (Linux, Windows, E2E, Docker) en el SHA exacto.
13. [ ] Escritorio y móvil sin desbordes (incluido 1440×900).
14. [ ] Custodia de la copia externa cifrada (José) — PENDIENTE; aceptación Frankfurt — PENDIENTE; autorización expresa de José para cualquier despliegue — PENDIENTE.
NO-GO operativo se mantiene hasta auditoría independiente, custodia externa y autorización expresa.
