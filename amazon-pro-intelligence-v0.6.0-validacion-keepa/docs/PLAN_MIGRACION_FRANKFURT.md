# Plan de migración a Frankfurt (sin ejecutar)

Estado: **propuesta técnica. No se ha creado ningún servicio, no se ha tocado producción ni staging, y no hay costes contratados.** Cada paso con coste o efecto en producción requiere autorización escrita de José Gallardo. Situación de partida: producción y staging en **Oregón (EE. UU.)**, plan Starter, disco 1 GB (evidencia de Render aportada por AHT).

## 1. Alternativas técnicas

| Opción | Descripción | Ventajas | Inconvenientes |
|---|---|---|---|
| A. Servicio nuevo en `frankfurt` en Render (recomendada para valorar) | Blueprint nuevo con `region: frankfurt`, disco propio, mismo código | Cambio mínimo; mismo proveedor y DPA; rollback sencillo (el servicio antiguo sigue vivo) | Coste duplicado durante la transición (**por confirmar en el panel**); el proveedor sigue siendo estadounidense |
| B. Otro proveedor con región UE y sede UE | Mismo contenedor Docker | Puede reducir exposición a acceso desde EE. UU. | Nueva contratación, nuevo DPA y subencargados, más trabajo; **no se evalúa aquí ningún proveedor concreto** |
| C. Mantener en Oregón | Sin migración | Sin coste ni riesgo de migración | Datos fuera del EEE; requiere base jurídica de transferencia validada por Privacidad |

La opción A no se presenta como solución jurídica completa: el encargado sigue siendo una entidad con matriz en EE. UU. y **Frankfurt no elimina por sí solo todas las posibles transferencias internacionales** (acceso de soporte remoto, subencargados, telemetría, copias de seguridad del proveedor).

## 2. Dependencias

Región nueva (`region: frankfurt`) y disco nuevo; secretos recreados en el panel (`AMAZON_PRO_MFA_CONFIG`, contraseñas, `AMAZON_PRO_PUBLIC_HOST`, `AMAZON_PRO_SPAPI_OWN_ASINS` vacía); dominio y TLS; cuentas de alertas (SMTP sin verificar); clave pública RSA para la copia cifrada; decisión sobre `AMAZON_PRO_CONNECTORS` (Ads permanece cerrado en cloud por código); DPA y subencargados revisados; ventana acordada con los usuarios. La rama de despliegue debe fijarse a una confirmada (hoy producción sigue `aht-v100-desarrollo`).

## 3. Costes (pendientes de confirmar; nada contratado)

Servicio Starter y disco adicionales durante la transición, tráfico saliente y posible dominio. **No se estiman cifras**: confirmarlas en el panel de Render antes de aprobar. Coste de oportunidad: horas de operación y ensayo.

## 4. Migración cifrada de SQLite (clave privada NUNCA en el servicio)

**Contradicción resuelta:** la versión anterior de este plan restauraba en el servicio nuevo con `PRIVADA.pem`, lo que obligaba a poner la clave privada en Render. Queda **prohibido**. La descifra una **estación de confianza en España** (equipo del custodio, disco cifrado); al servicio nuevo solo llega la base ya verificada, por TLS y con sesión admin + MFA, mediante el mecanismo de restauración pendiente que ya existe.

Pasos (cada uno, salvo el 0, probado con datos sintéticos en `tests/migracion_segura_test.py`; el flujo TLS+MFA de subida en `tests/respaldo_remoto_h1_test.py`):

0. Antes: el custodio genera en la estación el par RSA ≥3072 con frase (`PRIVADA.pem` cifrada); solo `PUBLICA.pem` sale de la estación. Congelar escritura en Oregón (RPO=0 respecto al corte).
1. En el servicio actual (shell/estación con acceso): `python -m tools.copia_externa create --db BASE --archive COPIA.aht --key PUBLICA.pem` (AES-256-GCM + RSA-OAEP-SHA256, sesiones eliminadas, límite 64 MiB, permisos 0600). Nunca la descarga en claro.
2. Calcular el SHA-256 de `COPIA.aht` y comunicarlo por **canal distinto** al del archivo. Transferir solo el archivo cifrado a la estación.
3. En la estación: `python -m tools.copia_externa restore --db NUEVA.db --archive COPIA.aht --key PRIVADA.pem --sha256 HASH` (pide la frase). Rechaza SHA incorrecto, archivo alterado, clave equivocada o destino existente, sin dejar base parcial. Usar un directorio de trabajo local del custodio, no sincronizado con Drive/nube.
4. **Evidencia del origen sin transferir `BASE_ORIGEN.db` en claro:** con la escritura congelada, en el ORIGEN: `python tools/verificar_migracion.py manifiesto --db BASE --clave CLAVE.hex --salida MANIFIESTO.json`. El manifiesto (recuentos, huella SHA-256 del contenido de cada tabla, huella de la cadena de auditoría) **no contiene datos** y va autenticado con HMAC-SHA256; `CLAVE.hex` (32 bytes aleatorios, distinta de la RSA) la entrega el custodio por un canal distinto al del archivo. En la estación, antes de subir: `python tools/verificar_migracion.py verificar --manifiesto MANIFIESTO.json --clave CLAVE.hex --db NUEVA.db` debe dar OK (integridad SQLite, cadena de auditoría, 0 sesiones, **mismo contenido por tabla**, no solo recuentos: un UPDATE de igual cardinalidad se detecta). Exclusiones explícitas y esperadas por restauración/rotación: `sessions`, `auth_attempts`, `auth_factors`, `password_history`, sal/hash de contraseñas de `users` y filas de `audit` posteriores al corte (el prefijo del historial debe coincidir). Si hay diferencias: NO continuar; repetir con escritura congelada.
5. Arrancar el servicio nuevo (Frankfurt, MFA obligatorio) con **secretos y factores TOTP nuevos** (no copiados del antiguo). Subir `NUEVA.db` con `python tools/respaldo_remoto.py subir https://SERVICIO_NUEVO --usuario admin --archivo NUEVA.db --ca ...` (solo https). El servicio valida hash, integridad y auditoría y deja la restauración pendiente; al reiniciar se aplica, se revocan las sesiones y se bloquea la ventana TOTP en curso.
6. Rotar de inmediato contraseñas (`AMAZON_PRO_ROTATE` con secreto nuevo en el panel) y confirmar que el TOTP antiguo y las contraseñas del origen ya no entran. Ejecutar `verificar --post-apertura` contra una copia de la base del servicio nuevo (descargada por el flujo cifrado): además admite las sesiones y la telemetría propias del entorno nuevo (`auth_settings`, `security_alerts`, `security_delivery`) y las filas de auditoría posteriores; todo lo demás debe coincidir con el manifiesto.
7. Borrado seguro de intermedios en la estación (`NUEVA.db`, copias) tras la aceptación; **conservar la clave privada y el archivo cifrado** el periodo de rollback.

Controles probados: la clave privada y la frase no existen en el entorno ni en ningún fichero del servicio nuevo; el archivo cifrado no contiene datos en claro, cabecera SQLite ni tokens de sesión; sin residuos en el directorio temporal; una base corrupta se rechaza antes de quedar pendiente y deja el destino intacto; el origen no se modifica en ningún paso; una escritura posterior a la copia es detectada (no hay pérdida silenciosa). **No probado (requiere entorno real):** cifrado de disco de la estación y del volumen de Render, tiempos reales (RTO), conducta de Render con volúmenes.

### 4 bis. Despliegue manual sin fijar commit en la plantilla (procedimiento; no ejecutado)

La plantilla fija la rama y `autoDeploy: false`, pero **un despliegue manual toma la cabeza de la rama en ese instante**, no un SHA. Procedimiento:
1. Rama protegida de despliegue que solo contiene el commit aprobado.
2. **Inmediatamente antes** de desplegar: `git ls-remote origin refs/heads/<rama>` y anotar la hora UTC de la lectura. Ejecutar `python tools/comprobar_despliegue.py antes --plantilla RENDER_RELLENADA.yaml --sha <aprobado> --rama <rama> --cabeza-rama <ls-remote> --leido-en <ISO-8601 UTC>` (la lectura debe tener ≤300 s). OK solo si la cabeza coincide con el SHA aprobado y la plantilla supera la validación **estructural**: analizador estricto de YAML sin dependencias que rechaza claves duplicadas o contradictorias, servicios o secciones adicionales, variables no autorizadas, secretos con valor, valores efectivos distintos (tipo incluido), comandos de arranque alternativos, conectores habilitados, región distinta de Frankfurt, anclas/alias/etiquetas/fusiones/colecciones en línea y documentos múltiples.
3. Solo entonces crear el servicio y desplegar a mano.
4. **Después**: con el SHA que el proveedor declara desplegado, `python tools/comprobar_despliegue.py despues --sha <aprobado> --sha-desplegado <declarado>`; si difiere se trata como incidente (no abrir al público, revertir).

Probado con casos sintéticos en `tests/plantilla_frankfurt_test.py` (48); no se ha desplegado nada. El fail-closed vive en `server.py __main__`, único entrypoint del contenedor (`CMD ["python","server.py"]`, comprobado por prueba).

## 5. Custodia de claves

`PRIVADA.pem` (cifrada con frase) permanece **fuera del servidor y de Drive**, en la estación del custodio en España (custodio y suplente por designar: decisión de José Gallardo). La frase se guarda por separado de la clave. Los factores TOTP y contraseñas se regeneran para el entorno nuevo; no se copian del antiguo. Rotar las credenciales de Oregón al cerrarlo.

## 6. Validación de integridad

`PRAGMA integrity_check = ok`; cadena de auditoría verificada; recuento de registros por tabla antes/después; SHA-256 del archivo; 0 sesiones heredadas; pruebas `tests/perimetro_cloud_test.py` y `tests/rbac_mfa_matriz_test.py` contra el entorno nuevo con datos sintéticos antes de abrirlo a usuarios.

## 7. RPO y RTO

Objetivos propuestos (a aprobar): **RPO = 0 respecto al corte** (se congela la escritura antes de la copia final) y **RTO ≤ 2 h** de ventana. Los tiempos reales deben medirse en un ensayo en el servicio nuevo; el ensayo local de `tools.ensayo_seguridad` no acredita tiempos de Render.

## 8. Rollback

El servicio de Oregón se mantiene intacto y apagado a escritura hasta la aceptación. Si falla la validación: reabrir el servicio antiguo, restaurar DNS al valor anterior y descartar el nuevo. No se borra nada del entorno antiguo antes de la autorización de cierre.

## 9. DNS y TLS

Reducir el TTL con antelación. El TLS lo termina el proxy del proveedor para el dominio configurado; `AMAZON_PRO_PUBLIC_HOST` debe coincidir con el dominio final o la aplicación rechazará las peticiones (falla cerrado). Comprobar HSTS y redirección HTTP. Si el dominio actual es el de `onrender.com`, el nombre cambiará: avisar a los usuarios.

## 10. Cierre del servicio antiguo

Solo tras: validación completa, periodo de convivencia acordado, copia final cifrada archivada en España, rotación de secretos y **autorización escrita de José Gallardo**. Borrado del disco con constancia.

## 11. DPA, subencargados y transferencias internacionales

Obtener y archivar el DPA de Render, su lista de subencargados y de ubicaciones de soporte; lo mismo para Google (Drive), el proveedor SMTP y cualquier proveedor adicional. Privacidad/asesoría legal determina si hay transferencias internacionales y su base (adecuación, cláusulas tipo, evaluación de impacto). El resultado se registra en `docs/MATRIZ_FRANKFURT.md`. Hasta entonces no se afirma cumplimiento.

## 12. Custodia de incidentes

Los expedientes de incidentes **permanecen en España** (ubicación aprobada con acceso nominal, por definir) y no se almacenan en el servicio, ni en Oregón ni en Frankfurt.
