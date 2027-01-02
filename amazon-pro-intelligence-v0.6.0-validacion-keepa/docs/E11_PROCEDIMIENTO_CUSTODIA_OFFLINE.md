# E11 — Procedimiento de custodia offline de la clave RSA v2 (PROPUESTA para revisión formal)

**Estado: PROPUESTO. NO es PASS de E11.** Es un control compensatorio candidato. No se presupone ninguna exigencia de Amazon (el requisito de custodio/suplente nominal consta solo como control interno de AHT; fuente de Amazon: no verificada). Sin claves, frases ni identificadores privados en este documento ni en GitHub (solo SHA-256 y PASS/FAIL).

## 1. Dos riesgos, dos coberturas
| Riesgo | Qué lo cubre | Estado |
|---|---|---|
| **A. Pérdida/fallo del equipo de José** | Segunda copia de `PRIVADA.pem` ya cifrada con frase, en soporte offline o bóveda corporativa independiente del equipo y del `.aht`; frase guardada por separado | Cubrible con los pasos 1–5 |
| **B. Indisponibilidad de José** | Acta de acceso de emergencia (§4) con una persona o mecanismo institucional autorizado y **probado** | **ABIERTO**: sin esa persona/mecanismo no hay cobertura |

## 2. Pasos (los ejecuta José; Claude no ve ni toca claves)
1. **Verificar el original.** En la estación de confianza: `certutil -hashfile PRIVADA.pem SHA256` (PowerShell: `Get-FileHash`). Anotar solo el hash (H1). La clave debe estar cifrada con frase.
2. **Copiar** la clave ya cifrada a un soporte offline (USB cifrado) o bóveda corporativa independiente. **No** en Drive, **no** junto al `.aht`, **no** en Render, GitHub ni correo.
3. **Cotejar huella.** Hash de la copia (H2) = H1.
4. **Frase aparte.** Guardada por separado (sobre cerrado o gestor corporativo), en lugar físico/lógico distinto del soporte. Nunca en chat ni en repo.
5. **Recuperación controlada** en estación aislada, con la copia (no con el original):
   `Measure-Command { python -m tools.copia_externa restore --db RESTAURADA.db --archive Frankfurt-PR28-2026-12-27-RSA-v2.aht --key COPIA_PRIVADA.pem --sha256 ff1227c30b4b1d19b6dea57c3ced64427c95dce6552d8b9159cc2f496968b4e7 }`
   Anotar: duración (RTO), `integridad=True`, 75 filas de auditoría esperadas, hora UTC de creación de la copia (RPO = ahora − creación). Borrar `RESTAURADA.db` después.

## 3. Criterios verificables (marcar PASS/FAIL/PENDIENTE/NO PROBADO)
| # | Criterio | Evidencia a aportar |
|---|---|---|
| C1 | H2 = H1 | Dos hashes (solo hex) |
| C2 | Copia y frase en ubicaciones distintas e independientes de equipo y `.aht` | Declaración de José (sí/no, sin ubicación exacta en GitHub) + fecha |
| C3 | Restauración con la copia: `integridad=True`, 75 filas, RTO medido | Salida sanitizada |
| C4 | Frase y soporte no están en Drive, Render, GitHub ni correo | Declaración de José |
| C5 | Acta de acceso de emergencia firmada (§4) | Fecha y firmante; contenido fuera del repo |
| C6 | **Riesgo B cubierto:** persona/mecanismo autorizado y **probado** (apertura simulada) | Acta de prueba |
**Resultado:** C1–C4 cubren el riesgo A. E11 solo puede ser PASS con C5–C6 y si la fuente exacta del requisito lo admite. Si exige suplente nominal, queda **PARCIAL** con este control compensatorio.

## 4. Acta de acceso de emergencia (plantilla, a firmar fuera del repo)
Contenido mínimo: quién puede iniciar la recuperación y en qué supuestos (fallecimiento, incapacidad, pérdida de acceso >N días); cómo se obtiene el soporte y la frase por separado y por quién (dos personas o persona + asesoría); qué puede hacer y qué no (restaurar la copia, no exponer la clave ni usarla fuera de la estación); registro del uso (fecha, motivo, hash); rotación de la clave y de la frase tras cualquier uso; revisión semestral. Debe nombrar a la persona o mecanismo y no depender de Carlos/Sergio salvo que José decida otra cosa.

## 5. Lo que NO se hace
Enviar claves/frases, instalar servicios, cambiar permisos, desplegar, gastar. Sin cambios en Drive (la copia `.aht` ya verificada en E10 no se toca).
