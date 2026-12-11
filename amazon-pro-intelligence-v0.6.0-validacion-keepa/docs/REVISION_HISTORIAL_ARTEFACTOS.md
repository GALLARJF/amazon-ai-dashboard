# Revisión de artefactos accidentales en el historial (commit 0ac4f4b)

El commit `0ac4f4b` incorporó por error artefactos regenerados por la batería de pruebas; `4a79fc1` y `820a735` los retiraron del árbol actual. Retirar del árbol no elimina el historial: los ficheros siguen en `0ac4f4b`. **No se reescribió el historial, no hubo force push y no se eliminó ninguna rama.**

## Método (sin reproducir valores)
- Lista de ficheros añadidos/modificados respecto a `a3f00d6`: 30 capturas PNG de `CAPTURAS_UI` (cloud y viewer) y `tests/security_results.json`.
- `security_results.json`: 53 booleanos de resultados de pruebas (cambio `false`→`true` en 4 posiciones respecto al padre). Sin cadenas de texto. Patrones buscados: correo, `sk-`/`AKIA`/`eyJ`, Base32 de 32 caracteres, hexadecimal ≥40: **0 coincidencias**.
- PNG: cadenas de texto embebidas (`strings`) y OCR (tesseract, es+en) de las 30 imágenes; patrones: correo, `sk-…`, `AKIA…`, JWT, Base32 de 32 caracteres, `Atzr|…`, hexadecimal largo, bloques de metadatos tEXt/iTXt: **0 coincidencias en las 30**.
- Autoría de los commits: `Claude <noreply@anthropic.com>`; sin correos personales.
- Las capturas proceden de la interfaz con datos sintéticos de staging/cloud de prueba.

## Resultado
**No se detectó exposición de tokens, credenciales, correos, datos privados ni identificadores sensibles.** Limitación: el OCR no garantiza detectar texto de muy baja resolución; las capturas se generan con datos sintéticos, por lo que el riesgo residual es bajo. Si en el futuro se detectara un valor real, procedería detener el uso, rotar la credencial afectada y valorar con José Gallardo si la limpieza del historial es necesaria (decisión explícita, no automática).

## Prevención
Paso final del CI (`git status --porcelain` debe quedar vacío tras las pruebas): falla si una prueba modifica o añade ficheros al árbol. Recomendación local: confirmar solo con `git add <ficheros propios>` y revisar `git status` antes de cada commit; no ejecutar suites de capturas (`ui_*`) sobre el árbol de trabajo sin descartar después `CAPTURAS_UI/` y `tests/security_results.json`.
