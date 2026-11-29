# Procedimiento de backup real, despliegue y rollback de STAGING (no toca producción)

Servicio: `amazon-pro-intelligence-staging-7cna` (Render, existente; **no crear servidores**). Rama actual del servicio: `aht-finalizacion-fase4`. Candidato: `aht-integracion-amazon-pro-global` (regresión 91/91, `docs/rediseno/evidencias/`). `autoDeploy: false` → nada se despliega solo.

## A. Antes (backup real) — cada paso deja evidencia
1. Anotar el SHA servido hoy: Render › Events › último deploy (commit). Guardarlo como **SHA de rollback**.
2. Backup de datos: Render › Disks › **Snapshot** de `datos-staging` (`/data`), o, con sesión admin, descargar el respaldo coherente de la app (`respaldo100.exportar_bytes`, con SHA-256) y comprobarlo con `python3 -c "from backend import respaldo100 as R; print(R.verificar('ruta.db'))"` → `ok: true`.
3. Prueba de restauración en local (sin tocar STAGING): `RB.restaurar(respaldo, '/tmp/prueba.db')` → íntegro, y `tests/rollback_compat_test.py` 6/6 con `ROLLBACK_OLD_ROOT` = árbol de `aht-finalizacion-fase4`.
4. Confirmar variables de STAGING (sin tocarlas): `AMAZON_PRO_STAGING=1`, `KEEPA_ENABLE=0`, `AI_ENABLE=0`, `CONNECTORS=""`, sin claves de Amazon/Keepa/IA.

## B. Despliegue
1. Settings › Branch → `aht-integracion-amazon-pro-global` (misma rootDir).
2. Manual Deploy › Deploy latest commit. Esperar `Live`.
## C. Verificación (publicar URL, SHA, capturas/logs)
`/healthz` → `{"ok": true}`; el SHA desplegado = el del PR; login `auditor` → rol viewer; banner «STAGING · DATOS SINTÉTICOS»; 4 filtros, 6 KPI, Benchmarking a pantalla completa; POST/PUT/DELETE → 403; persistencia tras redeploy; 0 llamadas externas; producción intacta.
## D. Rollback (si falla cualquier punto de C)
Render › Events › deploy anterior (SHA de rollback) › **Rollback**; si hubiera daño de datos, restaurar el snapshot del paso A.2. Compatibilidad verificada: el esquema SQLite no cambia (solo un `kind` nuevo `bench7_run`), y el código anterior lee la BD del candidato (test rollback 6/6).
## Quién puede ejecutarlo
Hace falta una sesión con acceso al panel de Render (Chrome conectado de José, o ChatGPT con su conector Render una vez confirmado el workspace). Claude no dispone hoy de ese acceso.
