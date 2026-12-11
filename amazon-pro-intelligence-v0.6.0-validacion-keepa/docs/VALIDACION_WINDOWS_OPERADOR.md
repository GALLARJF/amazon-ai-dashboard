# Validación en Windows por el operador (José Gallardo)

**Estado:** preparada y ejecutada en Windows de GitHub Actions (no equivale a tu ordenador). **No se declara hecha en tu equipo hasta recibir tu informe.**

## Qué hace (y qué no)
- Descarga el commit exacto por su SHA (si el SHA no existe, falla), crea un **entorno virtual propio** en `%TEMP%` con Python 3.12 + cryptography 51.0.1 (instalado con comprobación de hashes) y ejecuta la batería con **datos sintéticos**.
- **No** toca tu instalación de Python, tus carpetas, la aplicación en uso, secretos, Amazon, SMTP ni Render. Al terminar borra todo menos el informe.
- Requisitos: Python 3.12 instalado (`py -3.12`) y Git para Windows (aporta `openssl`). Si falta algo, lo dice y no modifica nada.

- **Entorno saneado ANTES de Python/venv/pip:** lista blanca de variables del sistema; todo lo demás (credenciales, `PYTHON*`, `PIP_*`, …) se retira del proceso y el informe lista solo sus **nombres**. Python y el venv se invocan en modo aislado (`-I`) y pip con `--isolated` (ignora `pip.ini` y `PIP_*`) y con hashes. Los proxies se conservan solo para la instalación.
- **Sin PASS incondicional:** si el borrado del entorno temporal falla, el resultado es `FAIL` con el aviso del residuo (puede contener bases sintéticas), no `PASS`.
- **Siempre informe y limpieza:** si falla antes de empezar (falta Python, SHA inexistente, sin Internet) se escribe igualmente un informe `FAIL` con el motivo y se borra el entorno temporal; si el borrado fallara, el informe lo dice.
- Probado en el Windows de CI: ejecución completa con variables centinela hostiles (no llegan al informe) y fallo temprano con SHA inexistente.
- **Aún no se te pide ejecutarlo** hasta que el cierre de auditoría (READY_FOR_AUDIT) lo confirme.

## Qué hacer
1. Abre **PowerShell** (no hace falta ser administrador).
2. Pega el bloque de abajo **sustituyendo el SHA** por el commit que figura en el comentario final del PR #10 (40 caracteres).
3. Al terminar verás `RESULTADO: PASS` o `FAIL` y la ruta de un informe `.txt` en `%TEMP%`. Envíame el **contenido** de ese informe (no lleva contraseñas ni datos reales; tu nombre de usuario y carpeta personal van sustituidos).

```powershell
$Commit = "PEGA_AQUI_EL_SHA_DE_40_CARACTERES"
$s = Join-Path $env:TEMP "AHT_validar_$Commit.ps1"
Invoke-WebRequest -UseBasicParsing -OutFile $s -Uri "https://raw.githubusercontent.com/GALLARJF/amazon-ai-dashboard/$Commit/amazon-pro-intelligence-v0.6.0-validacion-keepa/tools/validar_windows_operador.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Commit $Commit
Remove-Item $s -ErrorAction SilentlyContinue
```

## Errores habituales
| Mensaje | Qué significa | Qué hacer |
|---|---|---|
| `FALTA Python 3.12` | No existe `py -3.12` | Instalar Python 3.12 desde python.org (convive con tu versión actual) |
| `FALTA openssl` | No hay openssl | Instalar Git para Windows |
| `No se pudo instalar cryptography 51.0.1…` | Sin Internet/proxy o hash distinto | Reintentar con Internet; si persiste, enviar el informe |
| `La descarga no corresponde al commit pedido` | SHA incorrecto | Copiar de nuevo el SHA del PR |
| `FAIL …` dentro del informe | Fallo real de la batería (p. ej. permisos) | Enviar el informe completo; no se edita nada a mano |
