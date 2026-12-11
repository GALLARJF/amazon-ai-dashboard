# Respaldo remoto en Windows — protección por ACL y procedimiento de validación

**Estado: PENDIENTE de validación en un equipo Windows real.** Las pruebas automáticas se ejecutan en Linux y solo *simulan* `whoami` e `icacls`.

## Qué hace el cliente (`tools/respaldo_remoto.py descargar`)
1. Descarga el respaldo por TLS y lo **depura en memoria** (elimina `sessions`); en disco solo se escribe la copia ya depurada.
2. Carpeta de destino:
   - **Nueva:** se crea y se ejecuta `icacls <carpeta> /inheritance:r /grant:r *<SID-usuario>:(OI)(CI)F /grant:r *S-1-5-18:(OI)(CI)F` **antes** de escribir nada, y se verifica leyendo la ACL (`icacls /save`, SDDL independiente del idioma).
   - **Existente:** se exige que su ACL solo permita al usuario actual, SYSTEM y Administradores; si no, **se rechaza y no se guarda nada**.
   - Si `icacls`/`whoami` fallan: **no se guarda nada** (fail-closed).
3. Los ficheros nacen dentro de la carpeta y heredan su ACL privada; se vuelve a verificar la ACL del parcial. Publicación con `os.replace` (reintentos si un antivirus bloquea el fichero un instante).
4. Mínimo privilegio: solo el usuario actual y SYSTEM (necesario para Defender/copias del sistema). Administradores no reciben acceso explícito (pueden tomar posesión: es inherente a Windows). **No se depende de BitLocker**, que sigue recomendándose como defensa adicional del disco.

## Procedimiento de prueba en Windows (sintético; sin datos reales)
Requisitos: Windows 10/11, Python ≥3.11, repositorio en la rama del PR #10. Usar solo el servidor de pruebas sintético (`tests/respaldo_remoto_cierre_test.py` no requiere red) y credenciales sintéticas de `tests/cloud_fixtures.py`.
1. `py -3 tests\respaldo_remoto_cierre_test.py` y `py -3 tests\respaldo_remoto_h1_test.py` (estos dos usan `openssl`/Linux; en Windows ejecutar al menos la parte de depuración: `py -3 -c "import sys; sys.path[:0]=['tools','.']; import respaldo_remoto as R; print(R.sid_actual())"`).
2. ACL de una carpeta nueva: ejecutar el cliente con `--carpeta C:\Users\<usuario>\RespaldosPrueba\nuevo` (contra el servidor sintético) y luego:
   `icacls C:\Users\<usuario>\RespaldosPrueba\nuevo` → debe listar solo el usuario y `NT AUTHORITY\SYSTEM` con `(OI)(CI)(F)`; sin `BUILTIN\Users`, `Everyone` ni `Authenticated Users`.
   `icacls <carpeta>\respaldo_*.db` → mismos principales (heredada).
3. Carpeta compartida/heredada permisiva (p. ej. `C:\Datos`): el cliente debe **rechazar** con «accesible a otros principales» y no crear ficheros.
4. Defender: con la protección en tiempo real activa, descargar 5 veces seguidas; debe completar siempre (reintentos de `os.replace`) y no dejar `.parcial`. Repetir añadiendo la carpeta a una exclusión **solo para medir diferencias** y retirar la exclusión.
5. Interrupciones: Ctrl+C, cierre de la consola y `taskkill /F /PID <pid>` durante la descarga; `dir /a` de la carpeta: no debe haber ficheros con sesiones (si queda un `.parcial`, debe abrirse con `sqlite3` y tener `select count(*) from sessions` = 0).
6. Restauración sintética: subir la copia depurada con `respaldo_remoto.py subir ...` contra el servidor sintético, reiniciar y comprobar el acceso con contraseña + TOTP sintéticos.
7. Carpetas sincronizadas (OneDrive/Dropbox/red): **no usar** como destino sin cifrar el respaldo antes con `tools/copia_externa.py`.

Registrar en el PR: versión de Windows, salida de `icacls` (sin nombres reales si se prefiere anonimizar), versión de Python y resultado de cada paso.


## Batería única de validación (PowerShell)

Desde la raíz de la app: `powershell -ExecutionPolicy Bypass -File tools\validacion_windows_respaldo.ps1`. Usa solo datos sintéticos bajo `%TEMP%`, sin red ni credenciales; ejecuta `tests/diagnostico_respaldo_sqlite.py` (etapas aisladas), las suites `respaldo_remoto_cierre_test.py` y `respaldo_remoto_h1_test.py`, comprueba ACL real con icacls (aceptar carpeta restringida, rechazar carpeta accesible a `Todos`, retirar el permiso temporal) y escribe un informe sin secretos. Requiere `openssl` en PATH para la suite h1. Estado: **pendiente de ejecución real en Windows**.

### Diagnóstico del fallo `database disk image is malformed`
Causa probable (hipótesis; hecho = reproducible en Linux): el control negativo del test escribía la imagen con `os.open` sin `O_BINARY`; el CRT de Windows traduce LF→CRLF y corrompe la base. `tools/respaldo_remoto.py` ya usa `O_BINARY` y rechaza imágenes CRLF.
