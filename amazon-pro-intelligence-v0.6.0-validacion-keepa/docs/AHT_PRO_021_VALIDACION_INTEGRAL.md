# AHT-PRO-021 — Validación integral: 7 coworkers + Director IA (sintética) y preparación del conector

**Estado:** simulación SINTÉTICA sobre el inventario persistente de PRO-020. Sin red, sin IA, sin credenciales, sin escritura externa. **NO-GO operativo.** Candidato en `candidate/pro-020` (PR #30, borrador). No se conecta Amazon real, no se despliega, no se mergea.

## 1. Reproducción
```
cd amazon-pro-intelligence-v0.6.0-validacion-keepa
export PYTHONUTF8=1 PYTHONPATH=$PWD/tests/_sin_red
python tests/pro021_integral_test.py        # 34 comprobaciones (matriz de abajo)
python tools/informe_integral021.py         # informe legible: coworkers, alertas, arbitraje, pedido sugerido
```
Flujo visible para José (sin conectar nada): `informe_integral021.py` en consola y, en el dashboard STAGING con persistencia (`AMAZON_PRO_INVENTARIO_PERSISTENTE=1`), la tarjeta única «Unidades en inventario», la frescura de fuentes y la alerta del Director IA (PRO-020, E2E `inventario_e2e_020_test`).

## 2. Cambios de esta fase (mínimos, sin duplicar PRO-020)
- `backend/integral021.py` (nuevo): deriva el expediente ACTIVCORE del ledger persistido (stock disponible, previsión, plazo total; ausente ≠ 0), ejecuta los 7 coworkers, el arbitraje del Director y el pedido sugerido; registra cada coworker como tarea N1 y el pedido sugerido como tarea N3 en la cola de operaciones.
- `backend/coworkers.py`: **TACoS** en PPC (gasto/ventas totales, solo con dato aportado) y **hueco explícito en Precios** cuando un coste carece de evidencia documental (antes se daba por válido en silencio).
- `tests/pro021_integral_test.py`, `tools/informe_integral021.py`, CI Linux/Windows.

## 3. Matriz individual (PASS/FAIL) — `pro021_integral_test.py`, 34/34
| Coworker / área | Prueba | Resultado |
|---|---|---|
| Mercado | Sin competidores ⇒ `datos_insuficientes`, declara qué falta, sin cifras inventadas (M1); con datos ⇒ ok y verificación cruzada (M2) | PASS |
| Precios | Margen/contribución y ACoS de equilibrio con verificación cruzada (P1); coste sin evidencia ⇒ hueco declarado (P2) | PASS |
| SEO | Keywords con fuente/fecha; no estima volúmenes (S1) | PASS |
| Creatividad / claims | Claim sin evidencia ⇒ riesgo y expediente «no listo» (S2); el Director bloquea publicación hasta revisión humana (S3) | PASS |
| PPC | ACoS objetivo vs equilibrio, CPC máximo y TACoS = 300/1500 = 20 % (C1); sin ventas totales no inventa TACoS (C2); solo propone, presupuesto intacto (C3) | PASS |
| Reputación y cumplimiento | Sin valoración propia ⇒ la pide; no fabrica reseñas (R1); registro sanitizado sin PII/secretos (R2) | PASS |
| Inventario | Ledger persistido: 68 disponibles, plazo 48 d, hueco de stock (I1); alerta de materia prima con **plazo de compra 30 d** (I2); reingesta duplicada sin eventos nuevos (I3); conciliación multicanal con devolución parcial (I4); identidad físico = disponible+reservado+no disponible+tránsito (I5); pedido sugerido explicable, con aprobación humana y sin acción automática (I6) | PASS |
| Director IA | Resuelve contradicciones (R2 inventario > PPC; R3 cumplimiento > creatividad/PPC) (D1); prioridades respetadas (D2); determinista y sin IA (D3); 7 coworkers como tareas N1 completadas (D4); pedido N3 en `ESPERA_APROBACION` (D5); con aprobación nominal queda registrado con `pedido_real=False` y auditado (D6) | PASS |
| Transversales | Aislamiento tenant y fuente (X1, X2); entradas incompletas (X3); error interno aislado (X4); reintentos con backoff (X5); persistencia tras reinicio (X6); recuperación de cola tras reinicio (X7); rollback de transacción (X8) y por restauración de copia (X9); salidas marcadas como simulación (X10) | PASS |

Escenario: 550 uds iniciales (OF-001), salidas multicanal Amazon/farmacias/web/B2B, devolución parcial, reservas, entradas, traspaso a FBA y luteolina con compra a 30 d (variante «insumo»).

## 4. Trabajos programados: qué está demostrado y qué no
- **Demostrado (sintético):** cola de operaciones con ejecución priorizada, reintentos con backoff, recuperación tras reinicio, aprobación humana para N3 (D4–D6, X5, X7).
- **Existe en el servidor** un trabajador de fondo (solo tareas N1/N2) y un bucle de respaldo/monitor en cloud; **no hay evidencia de ejecución continua 24/7 en un entorno real**. Ninguna ejecución programada remota se ha lanzado: **24/7 = NO PROBADO**, no se promete.
- Los coworkers no se ejecutan solos contra Amazon: solo calculan sobre el expediente aportado.

## 5. Simulación, catálogo real inicial y APIs futuras (separación)
| Capa | Estado |
|---|---|
| Simulación integral | Esta fase: datos sintéticos, `simulacion=True`, `externo=False` |
| Catálogo real inicial | No cargado. Primera prueba prevista: `getCatalogItem` (`summaries`) de ASIN propios, Amazon ES, lectura; **no ejecutada** |
| APIs futuras (pedidos, inventario/FBA, finanzas, Ads, escritura) | Fuera de alcance; cada una exige nueva autorización, evaluación y DPP |
| CRM de Sergio | NO conectado; contrato provisional `crm_v1` (mock desactivado por defecto) |

## 6. Conector bajo feature flag OFF
Estado heredado de PR #10 y verificado en este árbol: sin `AMAZON_PRO_CONNECTORS` no hay llamadas de red; el modo real exige credenciales completas **y** `AMAZON_PRO_LIVE_<SERVICIO>=1`; en cloud solo `catalog_item` (Amazon ES, `summaries`, ASIN propios). Comprobado por `spapi_controls_test` (PASS), `perimetro_cloud_test` (22/22) y `spapi_mfa_test` (OK). **No existen credenciales ni app client**; no se ha hecho ninguna llamada real.

## 7. Limitaciones
- Previsión de demanda = ventas del escenario sintético; sin datos reales no hay previsión (no se fabrica).
- La valoración propia/reseñas no existen: Reputación solo señala el hueco.
- El Director aplica reglas deterministas; no hay IA en esta validación.
- Validación en dispositivos reales de José (Windows) y 24/7 en entorno real: NO PROBADO.
- Fallos de arnés heredados de PRO-020 (dash7_test, dash_e2e_013 local) siguen documentados en `AHT_PRO_020_PERSISTENCIA.md` §8.

## 8. Aceptación (NO-GO vigente)
Requiere: CI Linux/Windows/E2E/Docker en el SHA congelado; cierre de PR #31 (seguridad); autorización de Amazon al registro; **GO explícito de Claude y de ChatGPT** y autorización expresa de José. Hasta entonces: sin credenciales, sin llamadas reales, sin despliegue, sin merge, sin gasto.
