# Procedimiento operativo: respaldo cifrado del staging Frankfurt existente, transferencia y verificación LOCAL (PREPARADO · NO EJECUTADO)

Solo lectura sobre el servidor (`GET /api/v07/respaldo`); **no modifica Render ni la BD**, no despliega, sin gasto. **Nada de claves, contraseñas, códigos TOTP, URLs privadas ni datos en GitHub**: en el PR solo se registran SHA-256 y resultados PASS/FAIL. Herramientas reutilizadas (ya en el candidato): `tools/respaldo_remoto.py`, `tools/copia_externa.py`, `tools/verificar_migracion.py`, `tools/comprobar_despliegue.py`. Requisitos del equipo del titular: Windows 10/11 (o Linux/macOS), Python ≥3.11, `pip install cryptography`, `openssl` (Git para Windows lo aporta), el repo en el SHA aprobado, y que **la carpeta de destino NO esté sincronizada** (OneDrive/Dropbox/red).

Leyenda: 👤 = lo hace **José/titular** (credenciales, MFA, clave privada, custodia); 🤖 = lo puede preparar/verificar Claude/ChatGPT sin secretos.

## A. Una sola vez: par de claves RSA de custodia (👤)
1. En el equipo del custodiante (fuera del repo y de carpetas sincronizadas):
   `openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -aes-256-cbc -out custodia_privada.pem` (pide una **frase**; guardarla en el gestor de contraseñas).
   `openssl pkey -in custodia_privada.pem -pubout -out custodia_publica.pem`
2. La **privada y la frase NUNCA salen** del custodiante ni se suben a ningún sitio. La pública puede copiarse al equipo que descarga. Si ya existe una custodia vigente (006 §2.2), **reutilizarla** y saltar este bloque.

## B. Descarga depurada (👤 — credenciales y MFA)
`python tools/respaldo_remoto.py descargar https://<URL-del-staging-Frankfurt> --usuario admin --carpeta <CARPETA_PRIVADA>`
- Pide contraseña y TOTP por consola (no por argumento ni variable guardada). Descarga por TLS, comprueba el hash del servidor, **elimina las sesiones EN MEMORIA** y solo entonces escribe `respaldo_<UTC>_<id>.db` + `.sha256` con ACL privada.
- Resultado esperado: JSON con `sha256`, `sha256_servidor` y `sesiones_purgadas: true`. Anotar la hora UTC. **No** pegar la URL ni el JSON completo en GitHub (solo «OK» y el SHA-256).
- Si pide `--ca` (certificado propio) o rechaza (403/401): PARAR e informar.

## C. Cifrado (👤 o 🤖 con la pública)
`python tools/copia_externa.py create --db <CARPETA_PRIVADA>/respaldo_….db --archive <DESTINO>/staging_YYYYMMDD.aht --key custodia_publica.pem`
- Cifra con AES-GCM + RSA-OAEP (≥3072), depura sesiones otra vez, verifica integridad y devuelve `{sha256, bytes}`. **Ese SHA-256 del `.aht` es el que se registra** (en GitHub y aparte, anotado por el titular).
- Borrar de forma segura el `.db` en claro de la carpeta intermedia cuando esté verificado el `.aht` (§E).

## D. Transferencia segura (👤)
- Copiar **solo el `.aht`** (ya cifrado) al medio de custodia acordado (USB cifrado / disco de la custodia existente). No por correo ni chat; no a GitHub. El SHA-256 se comunica por canal distinto al del fichero.

## E. Verificación LOCAL de restauración (👤 en el equipo del custodiante; nunca en Frankfurt)
1. `python tools/copia_externa.py restore --archive <ruta>.aht --db <NUEVA_RUTA>/restaurada.db --key custodia_privada.pem --sha256 <SHA256_anotado>` → pide la frase; debe devolver `{'integridad': True, 'filas_auditoria': N}`.
2. `restore` ya ejecuta la verificación de integridad (`respaldo100.verificar`). Comprobación adicional: `python -c "import sqlite3;c=sqlite3.connect('<NUEVA_RUTA>/restaurada.db');print(c.execute('pragma integrity_check').fetchone(), c.execute('select count(*) from sessions').fetchone())"` ⇒ `('ok',) (0,)`. (`verificar_migracion.py` es para la migración con manifiesto y clave maestra: no se usa aquí.)
3. Registrar solo: SHA-256, bytes, `integridad: True`, nº de filas de auditoría, fecha/hora y SO. Borrar la BD restaurada si no se necesita.
4. Prueba negativa recomendada (sintética): SHA-256 alterado ⇒ rechazo «el SHA-256 del archivo no coincide».

## F. Qué requiere al titular y qué no
| Paso | Quién |
|---|---|
| Credenciales de admin + TOTP del staging (B) | 👤 solo José |
| Clave privada y frase de custodia (A, E) | 👤 solo el custodiante |
| Elegir carpeta privada no sincronizada y medio de custodia (B, D) | 👤 |
| Revisar SHA-256 y PASS/FAIL anotados, actualizar el checklist | 🤖 |
| Modo efectivo (variables y **grupos heredados**) en el panel de Render, solo lectura | 👤 (o permiso de lectura al asistente); sigue PENDIENTE |
| Confirmar que el panel permite *Deploy a specific commit* con el SHA exacto | 👤 solo lectura del panel; PENDIENTE |

## G. Criterios de parada
Cualquier error de hash/ACL/integridad, `sesiones_purgadas` distinto de true, restauración que falle, o sospecha de que algo con datos o secretos haya llegado a GitHub ⇒ PARAR, no desplegar, informar. **Sigue el NO-GO** hasta cumplir: copia cifrada actual + SHA-256 + restauración local verificada, modo efectivo real, disponibilidad real de despliegue al commit exacto y autorización expresa de José. Estado actual de todo lo anterior: **NO EJECUTADO / NO PROBADO**.
