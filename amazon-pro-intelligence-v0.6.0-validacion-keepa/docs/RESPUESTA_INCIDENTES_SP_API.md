# Plan de respuesta a incidentes SP-API de AHT · V1.0

**Estado:** V1.0 con aprobación escrita de José Gallardo (10/12/2026). **Implantación: NO completa** (ver «Registro de aprobación e implantación»). **Responsable operativo único:** José Gallardo.
Revisar cada seis meses y tras incidentes, simulacros o cambios de infraestructura.

1. **Detectar y registrar.** Abrir un expediente ante indicios de exposición de secretos, accesos anómalos, alertas, fuga o pérdida de datos. Registrar detección y fuente en UTC, entorno, activos, sospecha, responsable y próxima acción. José revisa las alertas del sistema y del proveedor.
2. **Clasificar y escalar.** Crítico si hay credenciales activas posiblemente expuestas, acceso no autorizado o impacto confirmado sobre información de Amazon. Alto si hay un indicio sin confirmar o pérdida de un control crítico. Menor para eventos controlados sin exposición. Escalar de inmediato a José los dos primeros niveles y registrar hora, decisión y canales. José solicita apoyo legal o técnico cuando corresponda.
3. **Contener.** Aislar el proceso, deshabilitar el conector y detener accesos salientes afectados. Revocar sesiones afectadas. Para credenciales reales, José inicia la revocación en el sistema emisor conforme a permisos vigentes y rota el secreto en el almacén designado. Verificar que la credencial antigua falla. Registrar qué se revocó mediante identificadores sin valor secreto.
4. **Preservar.** Exportar registros minimizados, intervalo temporal, referencias a commits, evidencias del proveedor y cambios de acceso. Conservar originales protegidos, calcular SHA-256 cuando aplique, anotar origen, custodio, hora y transferencias. Guardar expedientes bajo acceso nominal en una ubicación aprobada en España. Evitar contraseñas, tokens, semillas y datos de compradores en registros y comunicaciones.
5. **Evaluar comunicaciones.** José evalúa con apoyo legal si el incidente afecta a información de Amazon conforme a la DPP aplicable. Cuando corresponda, avisar a security@amazon.com dentro de las 24 horas desde detección y completar con actualizaciones. Registrar la decisión, el plazo y la evidencia de envío. Evaluar por separado las obligaciones legales y contractuales aplicables. No esperar al cierre de la investigación cuando corresponda comunicar.
6. **Recuperar.** Restaurar en aislamiento desde una copia verificada y probar integridad, acceso y disponibilidad. Validar rechazo de secretos y sesiones anteriores, acceso nominal y privilegios mínimos, auditoría y alertas. Reabrir solo con decisión registrada de José.
7. **Cerrar.** Registrar impacto, causa, cronología, RPO/RTO observados, comunicaciones, acciones correctivas, responsables y plazos. Revisar cada acción hasta cierre.

**Registro del incidente:** ID | detección UTC | fuente | entorno | activos | gravedad | impacto | acciones y hora | custodia y SHA-256 | decisión y plazo de notificación | recuperación | cierre.

**Comunicación a Amazon:** asunto «Incidente de seguridad SP-API de AHT [ID]». Incluir contacto operativo, hora UTC de detección, estado, información y alcance conocidos, medidas de contención y hora de próxima actualización. Mantener el borrador en el expediente y guardar la constancia de envío únicamente si corresponde.

**Simulacro:** usar un entorno desechable y credenciales ficticias; sustituir los transportes por dobles de prueba. Inyectar un aviso ficticio, cronometrar la clasificación y decidir sobre comunicación sin enviarla. Comprobar cierre del conector, revocación simulada, recuperación con un secreto ficticio nuevo, integridad de la restauración y ausencia de sesiones antiguas. Registrar resultados y fallos y asignar correcciones. No habilitar servicios externos.

## Registro de aprobación e implantación

| Campo | Valor |
|---|---|
| Documento y versión | Plan de respuesta a incidentes SP-API de AHT · V1.0 |
| Aprobación | Aprobación **escrita** comunicada por José Gallardo el **10/12/2026** |
| Firma | **No consta firma** (manuscrita ni electrónica cualificada) en este expediente; la aprobación escrita no se presenta como firma |
| Evidencia de la aprobación | Pendiente de archivar en el expediente (mensaje o documento original, con fecha) por el responsable; este repositorio no la contiene |
| Implantación | **No completa.** Pendiente: suplente del responsable de incidentes; confirmación real de recepción de alertas (SMTP real no verificado) y de la dirección de escalado crítico; ensayo con el equipo; verificación de la ubicación de custodia de expedientes en España y de su control de acceso nominal; DPP/canal `security@amazon.com` confirmado por Privacidad; retención de registros |
| Próxima revisión | Seis meses desde la aprobación o tras el primer simulacro o incidente |

[Política de protección de datos de Amazon](https://sellercentral.amazon.com/solution-provider/policy?policyType=DPP&locale=es_ES)
