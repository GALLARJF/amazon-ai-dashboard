# Controles de seguridad de Amazon Pro Intelligence

## Alcance de la rama

Cambios para revisión y validación en staging. El entorno de ensayo debe usar su propio almacenamiento, usuarios de prueba y datos sintéticos. Los conectores de Amazon, servicios de pago y procesos automáticos deben permanecer desactivados durante el ensayo.

| Control | Evidencia y alcance |
|---|---|
| Identidad y sesiones | Usuarios SQLite con scrypt y sal. Hash del token de sesión, CSRF, caducidad de ocho horas y cookies Secure, HttpOnly y SameSite=Strict en cloud. El login limita tamaño, intentos por cuenta y por proceso, y verificaciones simultáneas. El contador se reinicia con el proceso. |
| Privilegios | Las consultas externas de Amazon requieren administrador en cloud y se deniegan en staging. El visor cloud fuera de staging queda limitado a identificación y cierre de sesión hasta disponer de una política de lectura por cuenta. En staging conserva los flujos de demostración y pierde acceso a auditoría, métricas privadas de IA, Keepa y copias. Completar inventario de permisos por ruta y cuenta antes de manejar datos reales. |
| Secretos | La nube toma la configuración del entorno y omite archivos de secretos locales. El arranque del staging nominal requiere modo staging y rechaza las credenciales de conectores identificadas. Documentar custodia, rotación y revocación por entorno. |
| HTTPS y red | El servicio cloud comprueba el host y la indicación HTTPS del proxy en las rutas de aplicación. HSTS, CSP y rechazo de orígenes ajenos. El endpoint de salud queda disponible para el proveedor y devuelve únicamente estado. La protección perimetral y la política de salida requieren evidencia del entorno. |
| Registro | Los registros HTTP de la aplicación omiten URL, consultas, cabeceras y cuerpos. SQLite registra autenticación y operaciones sensibles mediante una cadena de hashes. Verificar por separado los registros del proxy, el control de acceso, la retención, las alertas y la exportación a un destino protegido. |
| Copias | Copia consistente de SQLite, comprobación de la base copiada y de la cadena de auditoría antes de publicar, SHA-256 y nombres únicos. El proceso utiliza permisos restrictivos para archivos nuevos. La restauración se prueba en datos desechables. Pendientes las pruebas de copia externa cifrada, restauración operativa y objetivos RPO/RTO. |
| Contraseñas y MFA | El arranque cloud exige un secreto de administrador de al menos 12 caracteres. La rotación existente revoca las sesiones de la cuenta. Pendientes una política aprobada de altas y bajas, MFA obligatorio y evidencia de recuperación. |
| Cifrado en reposo | SQLite y sus copias no implementan cifrado propio. Verificar por separado el cifrado del volumen, snapshots, copias externas y gestión de llaves. |

## Verificación

Desde el directorio de la aplicación ejecutar `python tests/spapi_controls_test.py` en un entorno sin credenciales de integraciones. Complementar con `viewer_test.py`, `api_test.py`, `v070_security_test.py` y `v100_persistencia_test.py`. En el servicio de prueba confirmar el SHA en el historial, revisar `/healthz`, redirección HTTP, HSTS, ausencia de sesión por defecto y denegación de escritura. Para validar el flujo autenticado usar una cuenta de prueba de staging con custodia aprobada.

## Respuesta a incidentes propuesta

1. Abrir un incidente, anotar hora UTC, responsable, entorno y alcance inicial. Preservar registros y referencias de despliegue bajo acceso restringido.
2. Contener el incidente según el alcance. Revocar sesiones afectadas y rotar las credenciales comprometidas mediante el custodio autorizado. Coordinar las decisiones de producción con su propietario.
3. Identificar qué datos y terceros pudieron verse afectados. Seguridad y el responsable de privacidad determinan la obligación y el plazo aplicables y documentan las notificaciones.
4. Recuperar primero en un entorno aislado desde una copia verificada. Comprobar integridad, acceso, alertas y pruebas funcionales. Registrar la recuperación y realizar una revisión posterior.

Asignar responsables y suplentes y registrar un simulacro antes de describir este procedimiento como operativo.
