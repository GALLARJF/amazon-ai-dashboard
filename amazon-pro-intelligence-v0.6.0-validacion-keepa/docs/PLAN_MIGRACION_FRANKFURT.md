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

## 4. Migración cifrada de SQLite

1. En el servicio actual, generar copia con el mecanismo existente: `python -m tools.copia_externa create --db BASE --archive COPIA.aht --key PUBLICA.pem` (AES-256-GCM + RSA-OAEP, sesiones eliminadas, límite 64 MiB). No usar la descarga en claro.
2. Calcular y registrar el SHA-256 por separado. Transferir solo el archivo cifrado.
3. En el servicio nuevo (recién creado, sin tráfico): `restore --db NUEVA.db --archive COPIA.aht --key PRIVADA.pem --sha256 HASH`; la herramienta verifica hash, etiqueta, estructura SQLite y cadena de auditoría y exige destino nuevo.
4. Arrancar con MFA y secretos nuevos: la restauración gestionada revoca sesiones y bloquea los TOTP de la ventana actual; confirmar login con contraseña + TOTP.
5. Borrado seguro de las copias intermedias tras validar.

## 5. Custodia de claves

La clave RSA privada permanece cifrada y **fuera del servidor y de Drive**, en custodia nominal en España (custodio y suplente por designar). Los factores TOTP y contraseñas se regeneran para el entorno nuevo; no se copian del antiguo. Rotar las credenciales del entorno de Oregón al cerrarlo.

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
