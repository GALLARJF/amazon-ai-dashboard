# Rotación SOLO de la Seed Key DEMO (antes del despliegue) — secuencia breve y reversible

**Estado: PROCEDIMIENTO PROPUESTO; nada ejecutado.** Lo ejecuta el titular en su estación; Claude no ve ni pide valores y no toca Render. Mantiene `ADMIN_PASSWORD` y el TOTP (`MFA_CONFIG`) ya verificados. No publica ni imprime secretos.

## 0. Por qué es segura ahora
`AMAZON_PRO_SEED_KEY` (formato `v<N>:<base64 de 32 bytes>[,v<M>:…]`) es la clave maestra que cifra la custodia de los factores TOTP de los usuarios **dados de alta por invitación en la BD**. Como `/data/demo-pro020/` **aún no existe** (no hay despliegue), la BD nueva no contiene ningún factor cifrado con la clave antigua: se puede sustituir sin migrar datos. **Tras el primer arranque esto deja de ser cierto**: una rotación posterior exigiría `v2:<nueva>,v1:<antigua>` (la primera cifra, las demás solo descifran) — no sustituir.

## 1. Secuencia (cada paso tiene su comprobación y su vuelta atrás)
| # | Acción (titular, local) | Comprobación (sin mostrar valores) | Vuelta atrás |
|---|---|---|---|
| 1 | Generar `v1:<base64 de 32 bytes aleatorios>` (p. ej. con `python -c "import os,base64;print('v1:'+base64.b64encode(os.urandom(32)).decode())"` **con la salida directa a una variable protegida**, nunca a chat/GitHub/fichero en claro) | Formato validado por el verificador (`nuevo.seed_formato`) | Descartar; nada aplicado |
| 2 | **Conservar** el contenedor actual como `PRO020-Credenciales-seed-anterior.dpapi` (copia, mismo directorio `%LOCALAPPDATA%\AHT-Seguridad\Configuracion-Local`). Escribir un `PRO020-Credenciales.dpapi` nuevo (JSON `{password, mfa, seed}`, guardado con `ConvertTo-SecureString`/`ConvertFrom-SecureString`/`Set-Content`) donde **solo cambia `seed`**; `password` y `mfa` (ya verificados) se copian sin regenerar | El verificador con `--seed-anterior` exige: `rotacion.seed_distinta_de_la_expuesta`, `rotacion.password_sin_cambios`, `rotacion.mfa_sin_cambios` | Restaurar la copia `-seed-anterior` como `PRO020-Credenciales.dpapi` |
| 3 | Custodia: Bitwarden: actualizar la nota de la Seed Key DEMO y **verificar por comparación exacta en memoria** nota ↔ DPAPI (`preflight_staging_demo.py comparar-factor`; solo IGUAL/DISTINTO; portapapeles sobrescrito con marcador entre intentos) | Captura «SEED KEY VERIFICADO» sin valores | Restaurar la versión anterior de la nota (Bitwarden guarda historial) |
| 4 | Dashboard de Render → Environment → cambiar SOLO `AMAZON_PRO_SEED_KEY` → **Save only** (sin deploy) | — | Volver a poner la anterior y Save only |
| 5 | Copiar la configuración guardada al portapapeles y ejecutar `python harness_demo_frankfurt/verificar_config_guardada_windows.py --original <RUTA EXACTA Frankfurt-….dpapi validada> --nuevo <…\PRO020-Credenciales.dpapi> --seed-anterior <…\PRO020-Credenciales-seed-anterior.dpapi> --host <HOST_PUBLICO_AUTORIZADO> [--original-sha256 <SHA-256 del .dpapi original>]` (la ruta original es explícita: sin comodines ni carpeta; el verificador no elige copias) | 17/17 nombres (CONNECTORS presente y vacío), PUBLIC_HOST = host autorizado, BACKUP_HOURS/SPAPI_OWN_ASINS/BIND iguales al original, `secretos.*_igual_a_nuevo` PASS (MFA semántico), rotación solo de seed, `portapapeles.limpiado` PASS | Si FAIL: corregir el campo señalado (el informe da el nombre, nunca el valor) |
| 6 | Revalidar el pin de SHA: `git ls-remote … refs/heads/candidate/pro-020` (≤5 min) = `364aaabf66fb105f893a922699d95952c513fa8f`; `preflight_staging_demo.py verificar …` PASS | P1–P4 PASS | No desplegar |
| 7 | **Despliegue manual** (solo con GO explícito de José en ese momento; Claude no despliega) | `comprobar_despliegue.py despues --sha 364aaabf… --sha-desplegado <SHA Render>` | Rollback §3 |
| 8 | Shell: `AMAZON_PRO_INGESTA_MOCK=1 python tools/ingesta_mock020.py migrar\|escenario --autorizado-por jose\|estado --db /data/demo-pro020/inventario020.db` | cadena íntegra, 20 eventos, v1/v2 aplicadas | Rollback §3 (la BD anterior no se toca) |
| 9 | Smoke S1–S10 (ver `PLAN_ACEPTACION_FRANKFURT_DEMO.md` §5) | PASS/FAIL por línea | Rollback §3 |

## 1 bis. Formatos y límites del verificador (corrección tras la revisión del 02/01)
- Los `.dpapi` son texto de `ConvertFrom-SecureString` (DPAPI del usuario actual), **no** blobs crudos. El original es un `.env` de 14 variables; el nuevo es JSON `{password, mfa, seed}` (`mfa` = Base32 de `admin` o JSON `{admin: Base32}`; se mapea a `MFA_CONFIG` compacto y se compara semánticamente).
- `PUBLIC_HOST` se añade a las 14 originales: se coteja con `--host` (obligatorio). `CONNECTORS` debe existir y estar vacío (matriz de 17).
- Limpieza: `Set-Clipboard -Value ''` falló en la estación del titular; se sobrescribe con el marcador no secreto «Portapapeles limpiado» y se **comprueba** la lectura posterior (también ante error de lectura). Eso no borra el historial de Windows (Win+V): desactivarlo o limpiarlo manualmente.
- Las salidas contienen solo nombres de la lista cerrada de 17 y códigos PASS/FAIL; nombres ajenos o malformados se cuentan, no se muestran.
- **NO PROBADO en Windows real**: solo mocks y fixtures ficticios en Linux; en Windows existe un test opcional (`TWindows`) con datos ficticios que crea y lee un `.dpapi` real.

## 2. Qué NO es
- El tiempo de restauración local (16,94 s con entrada de frase) **no es RTO**: no incluye redespliegue, DNS/servicio ni validación. La restauración real de servicio sigue NO PROBADA.
- La verificación por Bitwarden es de contenido de notas frente a DPAPI, **no** cierra E11 (recuperación independiente ante indisponibilidad del titular).

## 3. Rollback previo intacto
Rama `candidate/admin-ui-012` y SHA `b63005372c1add9c7dcb128d2bc2218c03305695`; variables originales (14) del `.env` DPAPI (`DB=/data/demo/amazon_pro.db`, `BACKUP_DIR=/data/demo/backups`, sin `INVENTARIO_*`); `/data/demo/` no se modifica en ningún paso; copia cifrada vigente del 01/01/2027 (SHA-256 `f2cb63851ab1101bce1bd24a7b0ddadbc3775bfcd077b8520a67a5f71fe3fddb`, verificada en Drive). Tras el rollback: `/healthz`, SHA y región.
