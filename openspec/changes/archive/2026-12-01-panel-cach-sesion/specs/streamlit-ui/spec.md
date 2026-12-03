# Spec Delta

## ADDED Requirements

### Requirement: Panel lateral de entradas reutilizables

La interfaz DEBE (MUST) ofrecer un panel colapsable a la derecha del área de chat, oculto por defecto, que liste las estimaciones completas generadas en la sesión actual del navegador. Cada entrada DEBE (MUST) mostrar un título derivado del encabezado de nivel dos de la estimación, la fecha local en que se completó, los tokens y el coste originales de su generación y un identificador corto local. Si no hay entradas, DEBE (MUST) indicar que aún no hay estimaciones en la sesión. El panel NO DEBE (MUST NOT) presentarse como un listado de la caché del servidor ni mostrar la clave interna de caché.

#### Scenario: Panel colapsado por defecto

- **WHEN** se abre la interfaz por primera vez
- **THEN** el panel lateral derecho no está visible y el área de chat ocupa el ancho disponible

#### Scenario: Despliegue del panel sin superposición

- **WHEN** el usuario activa el control para mostrar el panel
- **THEN** el panel aparece a la derecha, el área de chat reduce su ancho para dejarle espacio y el control permite volver a ocultarlo

#### Scenario: Listado vacío

- **WHEN** se despliega el panel antes de completar ninguna estimación
- **THEN** muestra el mensaje «Aún no hay estimaciones en caché» o equivalente, sin entradas

#### Scenario: Entradas tras estimaciones completas

- **WHEN** la sesión contiene dos estimaciones completas
- **THEN** el panel muestra dos entradas con título, fecha local, tokens y coste de generación, e identificador corto, y NO muestra la clave interna de caché

#### Scenario: Actualización sin recarga

- **WHEN** se completa una nueva estimación mientras el panel está desplegado
- **THEN** la lista incluye la nueva entrada sin que el usuario recargue la página ni pulse un control de actualización

### Requirement: Regeneración desde el panel

Cada entrada del panel DEBE (MUST) ofrecer una acción que reenvíe su transcripción original al mismo endpoint de estimación que esté usando la interfaz, sin cambiar el modo seleccionado. La respuesta DEBE (MUST) añadirse al chat como un turno nuevo del asistente con el mismo formato de metadatos que cualquier otra estimación. El indicador visual de origen DEBE (MUST) derivarse del estado de caché realmente devuelto por el servicio; si la respuesta no se sirvió desde la caché, la interfaz DEBE (MUST) avisar de que la entrada ya no estaba vigente y se generó de nuevo. La acción NO DEBE (MUST NOT) enviar el historial visible ni reenviar peticiones en reruns sin intervención del usuario.

#### Scenario: Regeneración con acierto de caché

- **WHEN** el usuario pulsa «Regenerar» en una entrada cuya estimación sigue en la caché del servicio
- **THEN** se envía la transcripción original al endpoint correspondiente, aparece un nuevo mensaje del asistente y el mensaje muestra el indicador de respuesta cacheada con uso a cero

#### Scenario: Regeneración sin acierto de caché

- **WHEN** el usuario pulsa «Regenerar» y el servicio responde con estado de caché negativo
- **THEN** la estimación se muestra con el estado real, el indicador no afirma que vino de caché y se avisa de que hubo una generación nueva

#### Scenario: Sin reenvío por rerun

- **WHEN** se despliega el panel, se consulta una entrada o cambia el modo sin pulsar «Regenerar»
- **THEN** no se envía ninguna petición adicional al servicio

### Requirement: Tema oscuro con acento naranja

La interfaz DEBE (MUST) mostrar fondo oscuro, texto claro y acentos en naranja de forma consistente, sin depender de la configuración de tema del navegador.

#### Scenario: Aspecto de la interfaz

- **WHEN** se abre la interfaz en un navegador con cualquier tema configurado
- **THEN** el área de chat y el panel mantienen fondo oscuro, texto claro y acentos naranjas
