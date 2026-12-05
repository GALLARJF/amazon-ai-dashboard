# Controles de seguridad de Amazon Pro Intelligence

## Alcance de la rama

Cambios para revisión y validación en staging. El entorno de ensayo debe usar su propio almacenamiento, usuarios de prueba y datos sintéticos. Los conectores de Amazon, servicios de pago y procesos automáticos deben permanecer desactivados durante el ensayo.

| Control | Evidencia y alcance |
|---|---|
| Identidad y sesiones | Usuarios SQLite con scrypt y sal. Hash del token de sesión, CSRF, caducidad de ocho horas y cookies Secure, HttpOnly y SameSite=Strict en cloud. Diez fallos consecutivos bloquean la cuenta 30 minutos. El contador y la caducidad del bloqueo se conservan en SQLite; se mantiene además el límite en memoria por proceso. Los reinicios cloud y la restauración gestionada revocan las sesiones anteriores. |
| Privilegios | Las consultas externas de Amazon requieren administrador en cloud y se deniegan en staging. El visor cloud fuera de staging queda limitado a identificación y cierre de sesión hasta disponer de una política de lectura por cuenta. En staging conserva los flujos de demostración y pierde acceso a auditoría, métricas privadas de IA, Keepa y copias. Completar inventario de permisos por ruta y cuenta antes de manejar datos reales. |
| Secretos | La nube toma la configuración del entorno y omite archivos de secretos locales. El arranque del staging nominal requiere modo staging y rechaza las credenciales de conectores identificadas. Documentar custodia, rotación y revocación por entorno. |
| HTTPS y red | El servicio cloud comprueba el host y la indicación HTTPS del proxy en las rutas de aplicación. HSTS, CSP y rechazo de orígenes ajenos. El endpoint de salud queda disponible para el proveedor y devuelve únicamente estado. La protección perimetral y la política de salida requieren evidencia del entorno. |
| Registro | Los registros HTTP de la aplicación omiten URL, consultas, cabeceras y cuerpos. SQLite registra autenticación y operaciones sensibles mediante una cadena de hashes. Verificar por separado los registros del proxy, el control de acceso, la retención, las alertas y la exportación a un destino protegido. |
| Copias | Copia consistente de SQLite, comprobación de la base copiada y de la cadena de auditoría antes de publicar, SHA-256 y nombres únicos. El proceso utiliza permisos restrictivos para archivos nuevos. La restauración se prueba en datos desechables. Pendientes las pruebas de copia externa cifrada, restauración operativa y objetivos RPO/RTO. |
| Contraseñas y MFA | En cloud fuera de staging se exige TOTP individual y contraseña vigente. La ruta de diagnóstico de conectores exige sesión de administrador y CSRF en cloud. Se verifica la longitud (12 o más), composición, exclusión del nombre completo de cuenta, antigüedad y las diez contraseñas anteriores para las altas y rotaciones en modo estricto. La vigencia máxima es de 365 días. Las cuentas antiguas sin fecha de cambio deben rotar antes de acceder. El TOTP usado no se acepta de nuevo aun al reiniciar. |
| Cifrado en reposo | SQLite y sus copias no implementan cifrado propio. Verificar por separado el cifrado del volumen, snapshots, copias externas y gestión de llaves. |

## Verificación

Desde el directorio de la aplicación ejecutar `python tests/spapi_controls_test.py` en un entorno sin credenciales de integraciones. Complementar con `viewer_test.py`, `api_test.py`, `v070_security_test.py` y `v100_persistencia_test.py`. En el servicio de prueba confirmar el SHA en el historial, revisar `/healthz`, redirección HTTP, HSTS, ausencia de sesión por defecto y denegación de escritura. Para validar el flujo autenticado usar una cuenta de prueba de staging con custodia aprobada.

Ejecutar `python tests/spapi_mfa_test.py` con cuentas y base desechables. Staging sin configuración MFA conserva el visor de demostración con datos sintéticos. Con factores configurados entra en modo estricto para todas las cuentas. En cloud fuera de staging, la ausencia de factor impide acceder aunque la contraseña sea correcta.

## Alta y recuperación de MFA

1. AHT designa a un custodio y un aprobador. El custodio verifica la identidad y el permiso vigente del titular y registra la autorización sin almacenar secretos en el ticket.
2. Generar para cada titular 20 bytes aleatorios, codificados en 32 caracteres Base32, usando un generador de confianza. Entregar el factor por un canal de secretos aprobado. La configuración de despliegue `AMAZON_PRO_MFA_CONFIG` contiene un mapa JSON de identificadores de cuenta a factores. Guardarlo solo en el almacén de secretos del entorno. El enrolamiento usa TOTP de seis dígitos, 30 segundos y HMAC-SHA-1 según RFC 6238.
3. En pérdida del factor, confirmar identidad de nuevo por un canal independiente y retirar el factor anterior. Configurar un factor nuevo y una contraseña nueva. El operador incluye la cuenta en `AMAZON_PRO_ROTATE` y, si el incidente requiere omitir la antigüedad mínima, en `AMAZON_PRO_RECOVER_USERS`. La recuperación conserva una cuenta desactivada como tal, invalida sesiones y respeta el historial de contraseñas. No se emiten códigos de recuperación que eludan el segundo factor.
4. En el entorno autorizado, comprobar que el reinicio revocó la sesión anterior, que factor y contraseña antiguos fallan y que los nuevos funcionan. Registrar el resultado de la rotación y retirar los indicadores temporales de recuperación. El acceso a los secretos y los cambios de configuración requieren permisos del custodio. La aprobación de producción es independiente.

Las semillas TOTP permanecen fuera de SQLite. La base guarda la huella del factor y el último intervalo usado. La restauración gestionada revoca las sesiones y bloquea los códigos TOTP de la ventana actual y la siguiente. Si la copia o el entorno se consideran comprometidos, sustituir los factores afectados. El restablecimiento local heredado rechaza bases gestionadas con MFA.

## Respuesta a incidentes propuesta

1. Abrir un incidente, anotar hora UTC, responsable, entorno y alcance inicial. Preservar registros y referencias de despliegue bajo acceso restringido.
2. Contener el incidente según el alcance. Revocar sesiones afectadas y rotar las credenciales comprometidas mediante el custodio autorizado. Coordinar las decisiones de producción con su propietario.
3. El responsable designado de incidentes identifica los datos y terceros afectados con Privacidad. Si el incidente entra en el ámbito de la DPP, notifica a Amazon en `security@amazon.com` dentro de las 24 horas desde su detección. Documentar hora, alcance, contención, canal y cadena de custodia. Privacidad evalúa las comunicaciones adicionales.
4. Recuperar primero en un entorno aislado desde una copia verificada. Comprobar integridad, acceso, alertas y pruebas funcionales. Registrar la recuperación y realizar una revisión posterior.

Asignar un responsable de incidentes y suplente, un custodio de accesos y un responsable de privacidad. Ensayar el procedimiento, revisarlo cada seis meses y tras cambios relevantes antes de describirlo como operativo. [DPP España](https://sellercentral.amazon.com/solution-provider/policy?policyType=DPP&locale=es_ES)
