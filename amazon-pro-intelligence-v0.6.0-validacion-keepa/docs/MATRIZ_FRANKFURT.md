# Matriz técnica de despliegue en Frankfurt (UE) · Amazon Pro Intelligence

Estado: **borrador técnico para revisión**; no es un dictamen jurídico ni una decisión de contratación. No se ha cambiado `render.yaml`, `render.staging.yaml` ni ningún servicio. Lo que figura como «verificar» no está probado en este repositorio.

## 0. Hechos del repositorio (a3f00d6+)

- **Evidencia real de Render (aportada por AHT tras la auditoría independiente; no verificable desde este repositorio):**

| | Producción | Staging |
|---|---|---|
| Servicio | `amazon-pro-intelligence` (`srv-dbublhec6qcc73d8nu3g`) | `amazon-pro-intelligence-staging-7cna` (`srv-dc0fun4s728c73a5677g`) |
| **Región** | **Oregón (oregon), Estados Unidos** | **Oregón (oregon), Estados Unidos** |
| Plan / disco | Starter · 1 GB | Starter · 1 GB |
| Rama | `aht-v100-desarrollo` | `aht-integracion-amazon-pro-global` |

  **Ambos servicios están hoy en Estados Unidos. Frankfurt es la ubicación OBJETIVO, no la actual.** Por tanto los datos de §1 salvo expedientes residen actualmente en EE. UU. Render no permite cambiar la región de un servicio existente: requiere servicio nuevo (ver `docs/PLAN_MIGRACION_FRANKFURT.md`, no ejecutado). `render.yaml` y `render.staging.yaml` siguen sin declarar `region`.
- SP-API: único host `sellingpartnerapi-eu.amazon.com`, operación `getCatalogItem`, marketplace Amazon España, `includedData=summaries`, solo ASIN propios. Sin pedidos, finanzas, inventario ni datos de compradores en el alcance.
- IA (`AMAZON_PRO_AI_ENABLE=0`) y Keepa (`AMAZON_PRO_KEEPA_ENABLE=0` en staging) desactivados por defecto; hosts de pago solo con doble activación.
- La base SQLite vive en el disco persistente del servicio (`/data`); las copias en `/data/backups`.

## 1. Datos

| Categoría | Contenido | Dónde reside | ¿Dato personal? | Ubicación objetivo |
|---|---|---|---|---|
| Cuentas y credenciales de usuario | usuario, hash scrypt, huella MFA, sesiones (hash de token) | SQLite en disco del servicio | Sí (identificadores de usuarios de AHT) | Frankfurt |
| Semillas TOTP, secretos SP-API | solo variables de entorno / almacén de secretos; nunca en SQLite | Panel del proveedor | No personal; **secreto crítico** | Frankfurt (almacén del servicio) |
| Datos de negocio | catálogo propio (ASIN, título, marca), análisis, dossiers | SQLite | No (sin datos de compradores) | Frankfurt |
| Auditoría | cadena de hashes de eventos de autenticación y operaciones sensibles | SQLite | Sí (usuario, hora) | Frankfurt |
| Alertas | destinatarios, cola, fallos de entrega (sin texto del servidor) | SQLite | Sí (direcciones de correo) | Frankfurt |
| Expedientes de incidentes | cronología, evidencias, hashes, comunicaciones | **Fuera del servicio** | Posible | **España** (custodia nominal; ver §5) |

## 2. Registros

| Registro | Contenido | Retención | Estado |
|---|---|---|---|
| Log HTTP de la aplicación | solo método y estado (sin URL, cabeceras ni cuerpos) | la fija el proveedor | probado (`spapi_controls_test`); retención **verificar** |
| Eventos `security.*` | alertas, entrega, salud del canal | log del proveedor + SQLite | retención y acceso **verificar** |
| Log del proxy/edge del proveedor | IP, ruta, estado (fuera del control de la app) | según proveedor | **verificar** y documentar |
| Log de CI (GitHub Actions) | resultado de tests sintéticos | GitHub | sin secretos ni datos reales por diseño |

## 3. Copias

| Copia | Cifrado | Ubicación | Estado |
|---|---|---|---|
| Respaldo SQLite en `/data/backups` | no (volumen) | mismo servicio | cifrado de volumen/snapshots **verificar** |
| Descarga remota (`tools/respaldo_remoto.py`) | en claro en el equipo del operador; sin sesiones; ACL/0600 | estación de confianza | probado en Linux; **Windows pendiente** |
| Copia externa (`tools/copia_externa.py`) | AES-256-GCM + RSA-OAEP, sin sesiones | Drive corporativo solo cifrada | probada con ensayo sintético; **ubicación de la cuenta de Drive: verificar** |
| Clave RSA privada | cifrada, fuera del servidor y de Drive | custodia AHT en España | **pendiente de designar** |

## 4. Proveedores y posibles transferencias internacionales

| Proveedor | Función | Datos que recibe | Posible transferencia fuera del EEE | Evidencia pendiente |
|---|---|---|---|---|
| Render | alojamiento, disco, logs | todo lo de §1 salvo expedientes | **Hoy en Oregón (EE. UU.)**: los datos ya están fuera del EEE. Aun en Frankfurt, el proveedor tiene matriz en EE. UU. y su soporte/subencargados podrían acceder: no se presupone que Frankfurt elimine toda transferencia; verificar DPA y cláusulas | región del panel; DPA; subencargados |
| GitHub / Microsoft | código y CI | ningún dato real ni secreto | Código y logs de CI en EE. UU. posible | confirmar que no hay datos en repositorio (revisión de secretos) |
| Google Drive | copia externa cifrada | archivo opaco cifrado | Depende de la región de datos de Workspace | región de la cuenta; DPA |
| Proveedor SMTP (por designar) | alertas por correo | asunto/cuerpo de alertas, direcciones | por determinar | proveedor, región, DPA; SMTP real **no verificado** |
| Amazon SP-API (EU) | catálogo propio | ASIN, marketplace | Amazon es el titular de los datos de catálogo; endpoint UE | DPP, evaluación de Privacidad |
| Keepa | precios públicos por ASIN | ASIN | desactivado en cloud | decisión antes de activar |
| OpenAI / Anthropic (IA) | análisis opcional | lo que se envíe al activar | EE. UU. | desactivado; no activar sin DPA y minimización |

La existencia de transferencia internacional y su base jurídica (decisión de adecuación, cláusulas tipo, etc.) **la determina Privacidad/asesoría legal**; esta matriz solo lista los puntos técnicos.

## 5. Accesos

| Acceso | Quién | Control técnico | Pendiente |
|---|---|---|---|
| Aplicación | usuarios nominales; administrador con TOTP | MFA, RBAC (admin/aprobador/viewer), CSRF, sesión 8 h | alta/baja de usuarios documentada |
| Panel del proveedor (Render) | propietario/custodio | **fuera del código** | MFA de la cuenta del proveedor; lista de miembros |
| Soporte del proveedor | personal del proveedor | contractual | DPA / política de acceso |
| Secretos | custodio designado | almacén de secretos del servicio | custodio y aprobador **sin designar** |
| Expedientes de incidentes | José Gallardo (responsable); suplente **pendiente** | ubicación en España con acceso nominal | ubicación concreta **sin definir**; **no** guardar en el servicio ni en carpetas compartidas abiertas |

## 6. Evidencias pendientes para cerrar Frankfurt

1. ~~Región de cada servicio~~ obtenida: Oregón para producción y staging (evidencia aportada por AHT; archivar captura del panel). Pendiente: decisión de José Gallardo sobre crear servicio nuevo en `frankfurt` (requiere aprobación de costes).
2. DPA y lista de subencargados de Render, Google y del proveedor SMTP.
3. Confirmación de cifrado en reposo de volumen y snapshots.
4. Ubicación en España aprobada para expedientes, con permisos nominales.
5. Retención de logs (app, proxy, CI) y acceso a ellos.
6. Evaluación de transferencias internacionales por Privacidad.
7. Primera restauración real (RPO/RTO medidos) en el entorno elegido.
