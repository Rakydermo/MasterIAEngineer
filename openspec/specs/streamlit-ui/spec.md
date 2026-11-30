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
