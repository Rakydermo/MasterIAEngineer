# streamlit-ui Specification

## Purpose

Interfaz web que permite enviar transcripciones al servicio de estimaciones, seguir la respuesta mientras se genera y hacer visible el origen en caché y los metadatos de cada petición sin consultar logs.

## Requirements

### Requirement: Modos de estimación

La interfaz DEBE (MUST) ofrecer dos modos seleccionables por el usuario: uno que consume el endpoint de streaming y otro que consume el endpoint JSON. El modo de streaming DEBE ser el seleccionado por defecto. Ambos modos DEBEN enviar el mismo cuerpo con la transcripción introducida y DEBEN mostrar la estimación resultante con el mismo conjunto de metadatos.

#### Scenario: Selección por defecto

- **WHEN** se abre la interfaz por primera vez
- **THEN** el modo de streaming está activo y el modo JSON disponible para seleccionar

#### Scenario: Misma transcripción en ambos modos

- **WHEN** el usuario envía una transcripción válida en modo streaming y después la misma en modo JSON
- **THEN** ambas peticiones usan el mismo cuerpo y ambas muestran estimación, modelo, proveedor, uso y estado de caché

### Requirement: Renderizado progresivo

En modo streaming, la interfaz DEBE (MUST) mostrar el texto de la estimación a medida que llegan los fragmentos, antes de que la respuesta termine. DEBE respetar el orden de los eventos: primero el evento inicial de metadatos, después los fragmentos de texto y finalmente el evento de cierre. Cuando la respuesta provenga de la caché, DEBE mostrar la estimación completa en un único fragmento, sin simular una escritura progresiva que no ocurrió.

#### Scenario: Respuesta generada por el proveedor

- **WHEN** el servicio emite varios fragmentos de texto antes del evento de cierre
- **THEN** la interfaz incorpora cada fragmento al texto visible antes de recibir el evento de cierre

#### Scenario: Respuesta servida desde la caché

- **WHEN** el servicio emite un único fragmento con la estimación completa y marca la respuesta como procedente de la caché
- **THEN** la interfaz muestra el texto íntegro de una vez y no presenta indicadores de generación token a token

### Requirement: Indicador de caché y metadatos

La interfaz DEBE (MUST) mostrar para cada estimación si la respuesta se sirvió desde la caché, con los valores `HIT` y `MISS` derivados del campo `cache_hit` del evento inicial o de la respuesta JSON. También DEBE mostrar el modelo, el proveedor, los tokens de entrada y salida, el coste estimado en USD y el identificador de petición devuelto por el servicio. En un acierto de caché DEBE mostrar el uso a cero. La interfaz NO DEBE mostrar ni reconstruir la clave interna de la caché.

#### Scenario: Acierto de caché

- **WHEN** la respuesta indica `cache_hit=true`
- **THEN** la interfaz muestra `HIT`, tokens a cero, `cost_usd` a cero y el identificador de petición, sin mostrar la clave de caché

#### Scenario: Fallo de caché

- **WHEN** la respuesta indica `cache_hit=false`
- **THEN** la interfaz muestra `MISS` junto al consumo real de tokens y al coste estimado

#### Scenario: Coste no disponible

- **WHEN** el coste estimado es nulo
- **THEN** la interfaz lo indica como no disponible sin interrumpir la presentación de la estimación

### Requirement: Errores visibles

Si el servicio rechaza la petición antes de iniciar el stream, la interfaz DEBE (MUST) mostrar el mensaje de error devuelto y el identificador de petición cuando esté disponible. Si el fallo ocurre después de iniciado el stream, DEBE conservar el texto parcial, marcarlo como incompleto y mostrar el código y el detalle genéricos del evento de error. La interfaz NO DEBE presentar una estimación incompleta como si estuviera terminada ni DEBE añadirla al historial como respuesta válida.

#### Scenario: Validación rechazada

- **WHEN** el servicio responde 422 por una transcripción demasiado corta
- **THEN** la interfaz muestra el motivo sin mostrar una estimación y sin añadir una respuesta al historial

#### Scenario: Fallo durante el streaming

- **WHEN** el servicio emite fragmentos y después un evento de error
- **THEN** la interfaz muestra el texto recibido marcado como incompleto junto con el código y el detalle del error

### Requirement: Sesión sin contexto compartido con el modelo

La interfaz DEBE (MUST) conservar en la sesión del usuario el historial de estimaciones y las métricas acumuladas de peticiones, aciertos de caché, tokens y coste. Cada envío DEBE ser una petición independiente: el historial visible NO DEBE enviarse al servicio como contexto adicional. La interfaz DEBE indicar explícitamente que el historial no se envía al modelo.

#### Scenario: Envíos sucesivos

- **WHEN** el usuario envía dos transcripciones distintas en la misma sesión
- **THEN** la segunda petición contiene solo su propia transcripción y las métricas de la sesión incluyen ambas peticiones

#### Scenario: Aviso de independencia

- **WHEN** se muestra el historial de la sesión
- **THEN** la interfaz indica que cada envío es una petición nueva y que el historial no se envía al modelo

### Requirement: Repetición y exportación

La interfaz DEBE (MUST) ofrecer una acción para repetir idénticamente la última transcripción enviada, de modo que la petición siguiente produzca un acierto de caché cuando la entrada siga vigente. También DEBE permitir copiar al portapapeles y descargar como fichero markdown la estimación mostrada.

#### Scenario: Repetir idéntica

- **WHEN** el usuario pulsa «Repetir idéntica» después de una estimación
- **THEN** se envía la misma transcripción y la respuesta muestra `HIT` si la entrada de caché sigue vigente

#### Scenario: Descarga de la estimación

- **WHEN** el usuario descarga la estimación
- **THEN** obtiene un fichero markdown con el mismo contenido mostrado en pantalla

### Requirement: Punto de entrada en la raíz del proyecto

La interfaz DEBE (MUST) estar disponible mediante un fichero `streamlit_app.py` en la raíz del proyecto, de modo que `streamlit run streamlit_app.py` abra la interfaz de chat sin necesidad de curl, Postman ni Swagger. El punto de entrada DEBE delegar en la misma implementación de la interfaz que el entry point alternativo `frontend/app.py`, sin duplicar la lógica de envío, renderizado ni metadatos.

#### Scenario: Arranque con el comando del enunciado

- **WHEN** se ejecuta `streamlit run streamlit_app.py` desde la raíz del proyecto con el servicio disponible
- **THEN** se abre una interfaz de chat con el título del estimador y el campo de entrada de transcripción

#### Scenario: Un único renderizado

- **WHEN** se usa cualquiera de los dos puntos de entrada
- **THEN** ambos ejecutan la misma función de renderizado y muestran el mismo historial, modos y metadatos

### Requirement: Entrada nativa de chat e historial con roles

La interfaz DEBE (MUST) usar `st.chat_input` para escribir o pegar la transcripción y `st.chat_message` para mostrar los mensajes. El historial de la sesión DEBE conservar tanto los turnos del usuario como las estimaciones del asistente, con su rol correspondiente, de modo que varias preguntas seguidas sigan visibles tras cada rerun. La acción de repetir la última transcripción DEBE seguir disponible sin usar el campo de entrada principal.

#### Scenario: Envío desde el campo de chat

- **WHEN** el usuario introduce una transcripción en `st.chat_input` y la envía
- **THEN** el turno del usuario y la estimación del asistente aparecen en el historial y persisten en el siguiente rerun

#### Scenario: Varios turnos seguidos

- **WHEN** el usuario envía dos transcripciones distintas en la misma sesión
- **THEN** ambas parejas de mensajes usuario/asistente siguen visibles y cada petición contiene solo su propia transcripción

#### Scenario: Sin reenvío por rerun

- **WHEN** un rerun se produce por cambiar el modo, desplegar un expander o descargar la estimación
- **THEN** no se envía ninguna petición adicional al servicio

### Requirement: Visibilidad del contexto CAG y de la última llamada

La interfaz DEBE (MUST) mostrar en un panel lateral, en solo lectura, el system prompt activo y el contexto estático inyectado con las estimaciones de ejemplo. También DEBE mostrar las métricas de la última llamada completada: modelo utilizado, tokens de entrada, tokens de salida y tiempo de respuesta en milisegundos, o una indicación de no disponible cuando el servicio no lo informe. El prompt y los ejemplos DEBEN obtenerse del servicio, sin que la interfaz importe la capa de aplicación ni envíe el historial al modelo.

#### Scenario: Contexto visible

- **WHEN** se abre la interfaz con el servicio disponible
- **THEN** el panel lateral muestra el system prompt del estimador y las estimaciones de ejemplo, sin campos editables

#### Scenario: Métricas de la última llamada

- **WHEN** una petición termina con una estimación completa
- **THEN** el panel lateral muestra el modelo, los tokens de entrada y salida y el tiempo de respuesta de esa llamada

#### Scenario: Servicio sin contexto disponible

- **WHEN** el servicio no devuelve el contexto o devuelve un error
- **THEN** la interfaz indica que el contexto no está disponible sin interrumpir el envío de estimaciones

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
