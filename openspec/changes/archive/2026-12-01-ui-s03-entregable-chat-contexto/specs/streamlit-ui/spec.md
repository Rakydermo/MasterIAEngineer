# Spec Delta

## ADDED Requirements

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
