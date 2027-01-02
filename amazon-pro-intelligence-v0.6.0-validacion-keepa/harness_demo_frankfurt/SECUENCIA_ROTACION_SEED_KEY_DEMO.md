# Rotación SOLO de la Seed Key DEMO (antes del despliegue) — secuencia breve y reversible

**Estado: PROCEDIMIENTO PROPUESTO; nada ejecutado.** Lo ejecuta el titular en su estación; Claude no ve ni pide valores y no toca Render. Mantiene `ADMIN_PASSWORD` y el TOTP (`MFA_CONFIG`) ya verificados. No publica ni imprime secretos.

## 0. Por qué es segura ahora
`AMAZON_PRO_SEED_KEY` (formato `v<N>:<base64 de 32 bytes>[,v<M>:…]`) es la clave maestra que cifra la custodia de los factores TOTP de los usuarios **dados de alta por invitación en la BD**. Como `/data/demo-pro020/` **aún no existe** (no hay despliegue), la BD nueva no contiene ningún factor cifrado con la clave antigua: se puede sustituir sin migrar datos. **Tras el primer arranque esto deja de ser cierto**: una rotación posterior exigiría `v2:<nueva>,v1:<antigua>` (la primera cifra, las demás solo descifran) — no sustituir.

## 1. Secuencia (cada paso tiene su comprobación y su vuelta atrás)
| # | Acción (titular, local) | Comprobación (sin mostrar valores) | Vuelta atrás |
|---|---|---|---|
| 1 | Generar `v1:<base64 de 32 bytes aleatorios>` (p. ej. `python -c "import os,base64;print('v1:'+base64.b64encode(os.urandom(32)).decode())"` **con la salida redirigida directamente al portapapeles** o a una variable cifrada con DPAPI; no pegar en chat/GitHub) | Formato validado por `verificar_config_guardada_windows.py` (`secretos.SEED_KEY_formato`) | Descartar; nada aplicado |
| 2 | Guardar la nueva en DPAPI (`NUEVO.dpapi`), **conservando la anterior** en su contenedor actual hasta el cierre | El verificador lee ambos y exige DISTINTO | Borrar `NUEVO.dpapi` nuevo; el anterior sigue intacto |
| 3 | Bitwarden: actualizar la nota de la Seed Key DEMO y **verificar por comparación exacta en memoria** nota ↔ DPAPI (misma técnica que el 01/01 23:30: portapapeles limpiado entre intentos) | Captura «SEED KEY VERIFICADO» sin valores | Restaurar la versión anterior de la nota (Bitwarden guarda historial) |
| 4 | Dashboard de Render → Environment → cambiar SOLO `AMAZON_PRO_SEED_KEY` → **Save only** (sin deploy) | — | Volver a poner la anterior y Save only |
| 5 | Copiar la configuración guardada al portapapeles y ejecutar `python harness_demo_frankfurt/verificar_config_guardada_windows.py --original ORIGINAL.dpapi --nuevo NUEVO.dpapi --host <host>` | 17/17 nombres, `secretos.*_igual_a_nuevo` PASS, `portapapeles.limpiado` PASS | Si FAIL: corregir el campo señalado (el informe da el nombre, nunca el valor) |
| 6 | Revalidar el pin de SHA: `git ls-remote … refs/heads/candidate/pro-020` (≤5 min) = `364aaabf66fb105f893a922699d95952c513fa8f`; `preflight_staging_demo.py verificar …` PASS | P1–P4 PASS | No desplegar |
| 7 | **Despliegue manual** (solo con GO explícito de José en ese momento; Claude no despliega) | `comprobar_despliegue.py despues --sha 364aaabf… --sha-desplegado <SHA Render>` | Rollback §3 |
| 8 | Shell: `AMAZON_PRO_INGESTA_MOCK=1 python tools/ingesta_mock020.py migrar\|escenario --autorizado-por jose\|estado --db /data/demo-pro020/inventario020.db` | cadena íntegra, 20 eventos, v1/v2 aplicadas | Rollback §3 (la BD anterior no se toca) |
| 9 | Smoke S1–S10 (ver `PLAN_ACEPTACION_FRANKFURT_DEMO.md` §5) | PASS/FAIL por línea | Rollback §3 |

## 2. Qué NO es
- El tiempo de restauración local (16,94 s con entrada de frase) **no es RTO**: no incluye redespliegue, DNS/servicio ni validación. La restauración real de servicio sigue NO PROBADA.
- La verificación por Bitwarden es de contenido de notas frente a DPAPI, **no** cierra E11 (recuperación independiente ante indisponibilidad del titular).

## 3. Rollback previo intacto
Rama `candidate/admin-ui-012` y SHA `b63005372c1add9c7dcb128d2bc2218c03305695`; variables originales (14) del `.env` DPAPI (`DB=/data/demo/amazon_pro.db`, `BACKUP_DIR=/data/demo/backups`, sin `INVENTARIO_*`); `/data/demo/` no se modifica en ningún paso; copia cifrada vigente del 01/01/2027 (SHA-256 `f2cb63851ab1101bce1bd24a7b0ddadbc3775bfcd077b8520a67a5f71fe3fddb`, verificada en Drive). Tras el rollback: `/healthz`, SHA y región.
