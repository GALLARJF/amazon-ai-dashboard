# ONBOARDING-007 · Visor de demostración con MFA obligatorio — evaluación y configuración PROPUESTA (nada se activa)

Situación sanitizada confirmada por el operador: `AI_ENABLE`, `KEEPA_ENABLE`, `LIVE_ADS`, `LIVE_SPAPI` = 0; `CONNECTORS` y `SPAPI_OWN_ASINS` vacíos; BD y respaldos en disco persistente; `STAGING` y `PUBLIC_HOST` **ausentes** de las variables configuradas (el modo cloud lo da el host del proveedor). Hoy: MFA activo, escrituras del administrador permitidas, visor invitado sin lecturas (403).

## Comparación (verificada con `tests/onboarding_006_modo_test.py`, tres modos, 21–22 comprobaciones cada uno)
| | A) Sin cambios | B) `AMAZON_PRO_STAGING=1` | C) `AMAZON_PRO_VIEWER_PRODUCCION=1` |
|---|---|---|---|
| Visor lee (lista cerrada de GET) | **no (403)** | sí | sí |
| MFA para el visor | obligatorio | obligatorio | obligatorio |
| Escrituras comerciales del admin | sí | **no** (POST bloqueado salvo login/logout/identidad) | sí |
| Restauración por API (POST) | sí | **no** | sí |
| Alta/invitaciones (identidad) | sí | sí | sí |
| Visor escribe / administra / respaldo / Keepa / llamadas IA | no | no | no |
| Cambia otras cosas | – | cabecera `X-Env`, bloquea POST de todo el producto, otras reglas de staging | solo abre la lectura del visor |
| Rollback | – | quitar la variable y reiniciar | quitar la variable y reiniciar |

## Recomendación (a decidir por José/ChatGPT; **no activada, no autorizada**)
- Para un visor de demostración **con el menor cambio de superficie**: **C** (`AMAZON_PRO_VIEWER_PRODUCCION=1`): no altera las escrituras del admin ni el resto de reglas; el visor queda en lectura sobre lista cerrada, sin respaldo/Keepa/IA/administración.
- Para una demostración **estrictamente de solo lectura incluso para el administrador**: **B**; coste: se pierde la restauración por API y las escrituras comerciales mientras dure, y los cambios de modo sí afectan a más comportamientos.
- Con datos reales presentes en la BD, el visor vería lo que la lista cerrada expone (catálogo, cuentas, estado, paneles v06–v08/k4/bench7/eu). **Si no se quieren mostrar datos reales, usar una BD de demostración separada, no estas variables.**
- Los conectores siguen bloqueados en ambos casos por `CONNECTORS` vacío y los interruptores `LIVE_*`=0 (pruebas: ninguno CONECTADO/HABILITADO).

## Activación manual posterior (cuando haya orden expresa)
1. Respaldo verificado (ver `DESPLIEGUE_STAGING_ONBOARDING_006.md` §2) y SHA a desplegar anotado; Auto-Deploy OFF.
2. En el panel del proveedor: añadir **solo** la variable elegida (C: `AMAZON_PRO_VIEWER_PRODUCCION=1`) y, para el alta por invitación, `AMAZON_PRO_ONBOARDING=1` + `AMAZON_PRO_SEED_KEY` (clave ya generada y custodiada fuera; recuperación independiente y suplencia **PENDIENTES de confirmación**).
3. Reiniciar; comprobar `/healthz`, inicio de sesión del admin con MFA, `/api/status` (conectores sin CONECTADO), invitar un visor sintético y comprobar las negativas: sin segundo factor no entra; 403 en respaldo/Keepa/IA/administración; POST 403.
4. Rollback: retirar la variable y reiniciar (compatible: la identidad creada queda inerte sin `ONBOARDING`, los usuarios existentes siguen).

## NO PROBADO
Autenticador en dispositivo real, sesión real del visor en Frankfurt, comportamiento con datos reales.
