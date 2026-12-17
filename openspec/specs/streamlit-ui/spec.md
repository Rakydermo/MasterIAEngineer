# streamlit-ui Specification

## Purpose

Interfaz web que permite enviar una petición tipada de estimación mediante un formulario y muestra el texto devuelto junto con la versión del prompt, sin acumular historial ni metadatos que el servicio no informa.

## Requirements

### Requirement: Formulario de parámetros de estimación

La interfaz DEBE (MUST) sustituir la entrada de chat por un formulario con un campo de descripción y selectores para `project_type`, `detail_level` y `output_format`. El envío DEBE (MUST) producir una única petición al endpoint JSON con esos cuatro campos y NO DEBE (MUST NOT) enviar historial, prompt escrito por el usuario ni parámetros distintos de los cuatro declarados.

#### Scenario: Envío del formulario

- **WHEN** el usuario completa los cuatro campos y envía el formulario
- **THEN** se realiza una única petición `POST /api/v1/estimate` cuyo cuerpo contiene exactamente `description`, `project_type`, `detail_level` y `output_format`

#### Scenario: Descripción inválida

- **WHEN** la descripción tiene menos de 20 caracteres, supera los 2000 o está vacía
- **THEN** la interfaz impide el envío o muestra el rechazo del servicio sin presentar una estimación

#### Scenario: Sin reenvío por rerender

- **WHEN** la interfaz se vuelve a dibujar por cambiar un selector o por cualquier interacción que no sea el envío
- **THEN** no se realiza ninguna petición adicional

### Requirement: Resultado con versión del prompt

La interfaz DEBE (MUST) mostrar el resultado estructurado devuelto por el servicio y la versión del prompt informada en la respuesta, sin reconstruir ni inventar datos o metadatos que el servicio no envía. Cuando el formulario pidió `phases_table`, DEBE (MUST) presentar las fases como una tabla con el nombre de la fase, su duración en semanas, su coste y su confianza. En los demás formatos DEBE (MUST) mostrar el resumen devuelto. La interfaz NO DEBE (MUST NOT) extraer números del texto, calcular totales propios ni mostrar un resultado como válido cuando el servicio informó un error.

#### Scenario: Respuesta correcta

- **WHEN** el usuario eligió «Tabla de fases» y el servicio responde 200 con un resultado que incluye fases
- **THEN** la interfaz muestra una tabla con una fila por fase y las columnas fase, semanas, coste y confianza, junto con la versión del prompt

#### Scenario: Respuesta correcta con narrativa

- **WHEN** el usuario eligió «Partidas» o «Narrativa» y el servicio responde 200 con un resultado estructurado
- **THEN** la interfaz muestra el resumen devuelto sin convertirlo en tabla ni añadir cifras calculadas por la interfaz

#### Scenario: Respuesta sin fases

- **WHEN** el servicio responde 200 con un resultado válido pero sin fases
- **THEN** la interfaz muestra el resumen e indica que no hay fases que tabular, sin mostrar una tabla vacía como estimación completa

#### Scenario: Respuesta sin versión

- **WHEN** una respuesta conforme al contrato anterior no incluye `prompt_version`
- **THEN** la interfaz indica que la versión no está disponible sin interrumpir la visualización del resultado

#### Scenario: Resultado ausente

- **WHEN** el servicio responde 200 sin el objeto de resultado
- **THEN** la interfaz avisa de que la respuesta no contiene una estimación y no presenta la respuesta como válida

### Requirement: Errores visibles

La interfaz DEBE (MUST) mostrar el mensaje de error devuelto por el servicio y el identificador de petición cuando esté disponible, y NO DEBE (MUST NOT) presentar una respuesta fallida como una estimación válida.

#### Scenario: Validación rechazada

- **WHEN** el servicio responde 422 por un campo del formulario inválido
- **THEN** la interfaz muestra el motivo sin mostrar una estimación

#### Scenario: Fallo del proveedor

- **WHEN** el servicio responde con un error controlado del proveedor
- **THEN** la interfaz muestra el detalle genérico y el identificador de petición, y no muestra texto de estimación

#### Scenario: Fallo durante el streaming

- **WHEN** una integración que consume el stream recibe un evento `error` tras varios fragmentos
- **THEN** la interfaz no presenta el texto parcial como estimación completada ni lo añade como respuesta válida

### Requirement: Sesión sin contexto compartido con el modelo

La interfaz DEBE (MUST) tratar cada envío del formulario como una petición independiente que contiene solo los cuatro parámetros del envío. La interfaz NO DEBE (MUST NOT) acumular en la sesión un historial de estimaciones para enviarlo como contexto adicional, y DEBE (MUST) indicar que cada envío es una petición nueva.

#### Scenario: Envíos sucesivos

- **WHEN** el usuario envía dos combinaciones distintas de parámetros
- **THEN** la segunda petición contiene solo los parámetros de ese envío

#### Scenario: Aviso de independencia

- **WHEN** se muestra el formulario
- **THEN** la interfaz indica que cada envío es una petición nueva y que no se envía historial al modelo

### Requirement: Punto de entrada en la raíz del proyecto

La interfaz DEBE (MUST) estar disponible mediante un fichero `streamlit_app.py` en la raíz del proyecto, de modo que `streamlit run streamlit_app.py` abra la interfaz de chat sin necesidad de curl, Postman ni Swagger. El punto de entrada DEBE delegar en la misma implementación de la interfaz que el entry point alternativo `frontend/app.py`, sin duplicar la lógica de envío, renderizado ni metadatos.

#### Scenario: Arranque con el comando del enunciado

- **WHEN** se ejecuta `streamlit run streamlit_app.py` desde la raíz del proyecto con el servicio disponible
- **THEN** se abre una interfaz de chat con el título del estimador y el campo de entrada de transcripción

#### Scenario: Un único renderizado

- **WHEN** se usa cualquiera de los dos puntos de entrada
- **THEN** ambos ejecutan la misma función de renderizado y muestran el mismo historial, modos y metadatos

### Requirement: Presentación de resultado fuera de alcance

Cuando el servicio devuelve un resultado marcado como fuera de alcance, la interfaz DEBE (MUST) mostrar el resumen devuelto e indicar que no hay fases que tabular, sin presentar una tabla vacía como estimación completa, sin calcular totales propios y sin tratar la confianza cero como un error del servicio.

#### Scenario: Fuera de alcance con tabla de fases

- **WHEN** el usuario eligió «Tabla de fases» y el servicio devuelve un resultado fuera de alcance sin fases
- **THEN** la interfaz muestra el resumen e indica que no hay fases, sin mostrar una tabla vacía como estimación completa

#### Scenario: Fuera de alcance en otros formatos

- **WHEN** el usuario eligió «Partidas» o «Narrativa» y el resultado está marcado como fuera de alcance
- **THEN** la interfaz muestra el resumen devuelto sin añadir cifras calculadas por la interfaz

#### Scenario: Confianza cero no es error

- **WHEN** el resultado llega con confianza cero y el resumen prefijado
- **THEN** la interfaz lo presenta como una respuesta clara del servicio y no como un fallo ni como una estimación válida con datos

### Requirement: Rechazo de entrada visible

Cuando el servicio responde 400 con `input_rejected`, la interfaz DEBE (MUST) mostrar el `detail` devuelto —texto genérico con las categorías `category=<categoría>` que bloquearon— y el `request_id` disponible, NO DEBE (MUST NOT) presentar una estimación ni reenviar automáticamente la petición, y NO DEBE (MUST NOT) mostrar el valor detectado, el patrón, los scores ni fragmentos de la descripción.

#### Scenario: Rechazo mostrado

- **WHEN** el servicio responde 400 con `input_rejected`
- **THEN** la interfaz muestra el detalle con las categorías devueltas y el identificador de petición, y no muestra ninguna estimación

#### Scenario: Sin reenvío automático

- **WHEN** la interfaz recibe un rechazo de entrada
- **THEN** no vuelve a enviar la misma petición sin una nueva acción del usuario

#### Scenario: Sin filtración en pantalla

- **WHEN** el rechazo se origina en un patrón de inyección o en datos personales detectados
- **THEN** la interfaz no muestra el valor detectado, el patrón, los scores ni fragmentos de la descripción rechazada
