# AHT-PRO-017 · Inventario funcional de coworkers / Director IA / orquestador, interfaz de fuentes y ruta sombra

Alcance: **código del repositorio público del dashboard**. No se incorpora ni se cita código/datos privados del Lab. No se afirma aprendizaje autónomo ni entrenamiento de IA: los 7 coworkers son **deterministas**; la IA (opcional) solo redacta la síntesis desde hechos numerados con comprobación de anclaje.
Pruebas: `tests/pro017_coworkers_test.py` (62). Código nuevo: `backend/fuentes017.py` (**no enganchado** a `server.py` ni al Director nativo; se prueba que no lo está).

## 1. Inventario funcional
| Componente | Fichero | Entrada | Salida | Dependencias |
|---|---|---|---|---|
| 7 coworkers: mercado, seo, inventario, precios, creatividad, ppc, cumplimiento | `backend/coworkers.py` | expediente (dict: product, econ, competitors, keywords, claims, regulatory, content, logistics, costDocs, pvpScenarios, listing, adBudgetMonth, cvrPct…) + fecha + pizarra | `{coworker,status,findings[calc|data|gap|risk],metrics,data_used,needs,checks,checks_ok,ai_used=false,external_data=false}` | `DEPS`: precios→mercado; creatividad→seo; ppc→precios,seo; cumplimiento→creatividad,mercado |
| Director | `backend/director.py` | pregunta + (opcional) lista de coworkers | plan en orden topológico, tareas, decisión (`pilot.assess`), respuesta (determinista `SIN_IA` o IA anclada), consulta persistida | coworkers, `engine`, `pilot`, `ai` |
| Estado de coworkers | `Director.coworker_status` | tareas persistidas | etiqueta honesta: SIN EJECUCIÓN / DATOS INSUFICIENTES / EJECUTADO SOBRE DATOS PRUEBA (no operativo) / VERIFICACIÓN FALLIDA / OPERATIVO (solo datos del USUARIO con checks ok) | Store |
| Otros directores (ACTIVCORE `eu_director.py`, K4 `k4_director.py`, `director7.py`) | — | — | — | **inventariados, no modificados** |

**Reglas de decisión:** enrutado por palabras clave → coworkers; cierre de dependencias; ejecución en `ORDER` (topológico, acíclico); decisión GO/NO-GO/… por `pilot.assess`. **Intervención humana:** confirmación explícita antes de la primera llamada facturable de IA. **Persistencia:** tareas (`inputs_hash`, origen, duración), consulta (plan, decisión, respuesta) y `ai_run`; todo con auditoría. **Evaluación:** `checks` (recálculo independiente) → `checks_ok`.

## 2. Dónde el flujo nativo difiere de una prueba aislada (demostrado por pruebas)
1. **Pizarra/dependencias:** ejecutado «solo» (sin pizarra) `precios`, `creatividad` y `ppc` dan resultados distintos; `ppc` pasa a `datos_insuficientes`. El flujo nativo resuelve la dependencia (B1–B2, D3). Los coworkers sin dependencias son idénticos (B3). **Consecuencia:** una prueba unitaria aislada de esos tres NO valida el comportamiento real.
2. **«Vista previa» (`dry_run`) no es de solo lectura (PRO-017-O1, informativa):** no crea consulta ni llamada de IA, pero **sí persiste las tareas** de los coworkers (D7). No se ha modificado; se deja documentado. Si se quiere una vista previa pura, usar la ruta sombra (sin escritura).
3. **Operatividad:** ningún coworker puede aparecer «operativo» sobre datos de PRUEBA; solo con origen USUARIO y verificación (D6).

## 3. Interfaz de fuentes intercambiable (mock) y pruebas de contrato
`FuenteDatos.leer({"expediente": id}) → {"datos","origen","modo"}`. Contrato reutilizable (`contrato_fuente` en el test): solo lectura (sin `escribir/put/guardar`), modo ∈ {mock, shadow} (**`live` no existe**), consultas hostiles rechazadas, copias (no se muta el origen), **fail-closed** (fuente no registrada = `NoDisponible`; mock desactivada por defecto), sin PII ni secciones ajenas, tamaño acotado. Aislamiento total de modos: el registro rechaza `live`, escritura o no-fuentes.

## 4. Ruta sombra / solo lectura (NO activada)
`ejecutar_sombra`: lee del origen, valida, ejecuta los coworkers **en memoria** con la misma coordinación (plan + pizarra); **no escribe en el Store, no llama a IA, no toca rutas LIVE**; permisos verificados (solo `leer`); huella reproducible; abstenciones declaradas. `go_no_go`: **NO-GO siempre sin aprobación independiente**; con ella, solo si no hay abstenciones ni divergencias con el flujo nativo → «GO-CONDICIONADO» (sigue sin activarse). Sin ampliar privilegios ni modificar rutas LIVE.

## 5. Trabajo combinado (cubierto) y pendiente
Cubierto: conflictos/prioridades por dependencias (C1–C4), abstención con datos insuficientes (D8), revisión humana (confirmación IA; sombra con `revision_humana`), trazabilidad (`inputs_hash`, huella), recuperación idempotente (D2), rollback (la sombra no deja nada que revertir; F2).
**Pendiente / no existe / requiere servicios reales:** resolución de **conflictos entre coworkers con recomendaciones contrapuestas** (el Director no arbitra por prioridad explícita: solo orden de dependencias); **rollback de tareas ya persistidas** por el flujo nativo; fuentes reales (Amazon/CRM) = NO-GO; shadow contra datos reales = pendiente de aprobación independiente.

## Árbitro de conflictos y vista previa sin persistencia (revisión 27/12)
- **Prioridad explícita** (`fuentes017.PRIORIDAD`): cumplimiento 100 > inventario 90 > precios 80 > mercado 70 > seo 60 > creatividad 50 > ppc 40. El árbitro es determinista, sin IA, y NO modifica resultados: emite decisiones con razón.
- Reglas: **R1** ACOS objetivo de ppc > ACOS de equilibrio de precios ⇒ tope = equilibrio; **R2** hueco de stock ⇒ ppc no escala; **R3** cumplimiento no listo ⇒ creatividad/ppc no publicables; **R4** dependencia sin datos ⇒ abstención (no se arbitra con datos ausentes).
- **Vista previa** (`vista_previa`): ejecuta en memoria y no recibe ningún Store (a diferencia del `dry_run` nativo, que persiste tareas: hallazgo PRO-017-O1). **Reversión identificada**: no hay nada que revertir (sin escritura en Store/archivos/red); la `huella` reproducible permite comprobar que nada cambió.
- Ruta sombra y vista previa siguen **desconectadas** de `server.py` y del Director (prueba G1) y se contrastan con el flujo nativo (F3, H6). Pruebas: `pro017_coworkers_test` 69/69.
- Límite: el árbitro cubre 4 reglas; no hay arbitraje de conflictos entre `seo` y `creatividad` (dependencia lineal) ni ponderación económica. NO se activa en producción.
