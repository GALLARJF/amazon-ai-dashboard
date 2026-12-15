# ONBOARDING-009 · ¿Reutilizar el staging existente para la demo, sin servicio nuevo ni gasto?

**Estado: EVALUACIÓN. NO-GO activación.** Nada de esto se ejecuta sin orden expresa. No se toca Render, ramas congeladas, producción, SP-API.

## 1. Veredicto
**ACEPTABLE CON CONDICIONES para una demo con datos exclusivamente sintéticos; NO es aislamiento de infraestructura** (mismo servicio, mismo disco, mismo contenedor, mismo UID 10001, misma URL). Se pasa a **BLOQUEADO** (y se usa la alternativa de §8) si falla cualquiera de: (a) no hay respaldo verificado de la BD anterior; (b) los secretos originales del servicio no están guardados fuera de Render; (c) el servicio anterior no puede quedar parado durante la demo; (d) la BD anterior contiene datos cuya exposición ante una vulnerabilidad del proceso (acceso de lectura del mismo usuario del sistema al disco) no se acepta; (e) `tools/verificar_separacion_demo.py` da algún bloqueo; (f) no se puede aplicar la secuencia con «Save only».
**Consecuencia ineludible:** al ser un único servicio, **mientras dure la demo el servicio anterior no sirve a sus usuarios** (mismo proceso, misma URL).

## 2. Hallazgos verificados (código + `tests/demo_dos_bd_test.py`, servidor real en subproceso, 21 comprobaciones)
1. **La BD de demo debe vivir en su PROPIO directorio.** La restauración pendiente (`<dir de la BD>/restore/pendiente.db`) y las copias por defecto (`<dir>/backups`) cuelgan del directorio de la BD. Prueba negativa B: con la BD de demo junto a la anterior se **aplicó la restauración pendiente de la anterior sobre la demo (datos anteriores expuestos)** y la rotación de copias (conserva 7) **borró copias anteriores**.
2. **`AMAZON_PRO_BACKUP_DIR` distinto es obligatorio**: si apuntara al directorio anterior, la rotación de la demo borraría las copias anteriores más antiguas.
3. Con `AMAZON_PRO_DB=/data/demo/amazon_pro.db` y `AMAZON_PRO_BACKUP_DIR=/data/demo/backups` (A): la BD anterior, sus 8 copias y su restauración pendiente quedan **idénticas (sha256 y mtime)**, sin ficheros nuevos (ni `-wal/-shm/previo/aplicado`) junto a ellas; el log no contiene datos anteriores.
4. **Ninguna ruta HTTP expone datos anteriores**: `/api/status`, `/api/accounts`, administración, `/api/v07/respaldo` (la descarga es la BD **activa**, solo admin: contiene únicamente la demo), `/alta`, y 8 intentos de salida de directorio (`/../data/...`, `%2e%2e`, `/backups/`, `/restore/pendiente.db`…) → 404 sin datos. Los ficheros estáticos solo se sirven desde el directorio de la aplicación.
5. **Parche mínimo necesario (incluido en esta rama):** el servidor no creaba el directorio de la BD (arranque falla con «unable to open database file» si `/data/demo` no existe). `make_server` crea ahora el directorio de la BD con modo 0700 (`exist_ok`); sin efecto si ya existe. Evita depender de un shell en Render.
6. **BD nueva = inicialización sintética por código**: usuarios: solo `admin` (más los de `SEED_USERS`/`SEED_VIEWERS`, que **deben estar vacíos**: heredarían las contraseñas `AMAZON_PRO_PASSWORD_*` del entorno anterior); cuentas: `activcore-eu`, `catalogo-aht` (3 productos y 2 datasets del catálogo AHT definidos en el código público), `sintetico-primera-llamada`, `phivital-pendiente` (sin datos operativos). **Invitar al visor solo con la cuenta `sintetico-primera-llamada`** si no se quiere mostrar el catálogo.
7. **Correo**: con `STAGING=1` el canal de alertas es simulado (no usa SMTP aunque queden credenciales). **Credenciales de entorno**: `STAGING=1` hace que el servidor **no arranque** si existe cualquiera de `KEEPA/OPENAI/ANTHROPIC/AI_API_KEY`, `SPAPI_*`, `ADS_*`, `LIVE_*`, `H10_API_KEY`, y fuerza IA/Keepa/worker apagados. Aun así hay que **retirar** del entorno todo lo heredado (`SEED_*`, `PASSWORD_*`, `ROTATE`, `RECOVER_USERS`, SMTP, etc.).
8. **Docker/UID/montaje** (CI, `tools/ci_smoke_imagen.sh`): contenedor como uid 10001; con un volumen que contiene una BD anterior sintética, la demo crea `/data/demo` (uid 10001, modo 700), arranca, responde `/healthz`, y la BD anterior queda con el mismo sha256 y sin ficheros extra. **No probado:** propiedad real del disco persistente de Render (el servicio ya escribe `/data` como `app`, lo que indica que es escribible).
9. **Factores**: `AMAZON_PRO_MFA_CONFIG`, `AMAZON_PRO_ADMIN_PASSWORD` y `AMAZON_PRO_SEED_KEY` **nuevos y distintos** de los anteriores; `verificar_separacion_demo.py` acepta huellas (8 hex de sha256 calculadas por el operador) para detectar secretos compartidos sin revelarlos.

## 3. Verificación previa de la configuración (offline)
Metadatos sanitizados (`"SET"`/`"UNSET"`, rutas y flags no secretos; opcional `_huella`) de la configuración anterior y de la propuesta → `python tools/verificar_separacion_demo.py anterior.json demo.json` (rc≠0 si hay bloqueos: mismo directorio, copias compartidas, SEED/PASSWORD heredados, credenciales prohibidas, conectores, VIEWER_PRODUCCION, STAGING ausente, factores compartidos). Rechaza valores reales de variables secretas.

## 4. Secuencia exacta de cambios en Render (cuando haya orden; **todo con «Save only»**)
Hechos verificados en la documentación de Render: al guardar variables de entorno Render lanza un despliegue **salvo que se elija «Save only»**; Auto-Deploy (Off) solo gobierna los *pushes* a la rama, **no** los cambios de variables. **No verificado:** si cambiar la rama en Settings dispara un despliegue (con Auto-Deploy Off se espera que no; comprobarlo en la pantalla antes de guardar) y si un reinicio de instancia ajeno recoge variables guardadas sin desplegar.
0. **Instantánea previa** (rama, SHA desplegado, Root Directory, Dockerfile, disco y mount, plan, Auto-Deploy, lista de variables con valores no secretos y `SET` para secretos) en un `anterior.json` guardado en el gestor externo. Confirmar que Auto-Deploy está Off.
1. **Respaldo previo verificado** de la BD anterior: `tools/respaldo_remoto.py descargar` + `copia_externa create` en la estación del custodiante + prueba de restauración local (ya probada por el operador el 15/12).
2. **Guardar fuera de Render los valores originales** de los secretos que se van a sobrescribir (admin, MFA, etc.) en el gestor con MFA. Sin esto no hay rollback completo → BLOQUEO.
3. Generar los secretos nuevos (admin, TOTP admin, clave maestra) en la estación del propietario; huellas opcionales.
4. Preparar `demo.json` y ejecutar el verificador (§3): debe dar 0 bloqueos.
5. **Opcional recomendado:** suspender el servicio antes de editar (evita que un reinicio recoja una configuración a medias). Reanudar suspende/lanza despliegue: confirmar el comportamiento en pantalla.
6. Environment → editar **en una sola operación** (bulk) con **«Save only»**: `AMAZON_PRO_DB=/data/demo/amazon_pro.db`, `AMAZON_PRO_BACKUP_DIR=/data/demo/backups`, `AMAZON_PRO_STAGING=1`, `AMAZON_PRO_ONBOARDING=1`, `AMAZON_PRO_CONNECTORS=` (vacío), `AMAZON_PRO_AI_ENABLE=0`, `AMAZON_PRO_KEEPA_ENABLE=0`, `AMAZON_PRO_NO_WORKER=1`, secretos nuevos; **eliminar** `SEED_USERS`, `SEED_VIEWERS`, `PASSWORD_*`, `ROTATE`, `RECOVER_USERS`, credenciales SMTP y cualquier clave de integración. No definir `VIEWER_PRODUCCION`.
7. Settings → Branch = `candidate/onboarding-demo-008` (o la candidata final) → guardar.
8. **Manual Deploy → «Deploy a specific commit»** con el SHA exacto aprobado.
9. Comprobaciones (§6) y respaldo de la BD demo vacía.

## 5. Reversión completa (a rama, configuración y BD anteriores, sin modificar datos)
1. Environment → restaurar **todas** las variables a la instantánea (incluidos los secretos originales desde el gestor) con **«Save only»**; en particular `AMAZON_PRO_DB` y `AMAZON_PRO_BACKUP_DIR` a sus valores anteriores y quitar `STAGING/ONBOARDING` si no estaban.
2. Branch = la anterior; Manual Deploy del **SHA anterior** exacto (no usar el «Rollback» de Render para la configuración: Render no revierte todo).
3. Verificar con el verificador/metadatos que la configuración coincide con `anterior.json`; comprobar acceso con MFA original y que la BD anterior responde con sus datos (sha256 del fichero sin cambios respecto al respaldo previo mientras no hubo escritura).
4. `/data/demo` se conserva o se borra (datos sintéticos). La BD anterior no se abre ni se escribe durante la demo (probado en A).

## 6. Pruebas posteriores al despliegue de la demo
`/healthz` 200; admin con contraseña+TOTP **nuevos** (los anteriores deben fallar); `/api/status` sin conectores; `GET /api/v07/respaldo` descarga una BD con solo `admin`; invitar un visor sintético y comprobar negativas (sin 2.º factor no entra; 403 en respaldo/administración/Keepa; POST 403); `ls /data` (si hay shell) muestra la BD anterior sin cambios de tamaño/fecha.

## 7. Cuenta comercial existente vs cuenta de demo
El servicio de Render pertenece a la cuenta/workspace comercial existente; **reutilizarlo no crea una cuenta de demo separada** (facturación, usuarios del panel y permisos son los mismos). Conservación: instantánea + respaldo + secretos originales (§4.0–4.2) y la BD anterior sin tocar. **Renovación individual posterior:** si la demo debe persistir o repetirse, la opción es un servicio propio (plantilla 008) con su suscripción, decidida y autorizada aparte; reutilizar es solo transitorio.

## 8. Alternativas si no puede verificarse algún punto
(1) Servicio nuevo con `render.demo-aislada.yaml` (~7,25 USD/mes, requiere autorización). (2) Ejecución local de la demo en la estación del operador (BD sintética, sin exposición pública, sin coste). (3) Posponer.

## 9. Pendiente / no probado
Despliegue real en Render; propiedad del disco persistente; comportamiento de «cambiar rama»/reinicios con «Save only»; custodia suplente y auditoría final; autenticador real del visor.
