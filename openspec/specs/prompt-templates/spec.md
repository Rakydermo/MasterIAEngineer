# prompt-templates Specification

## Purpose

Define el prompt del estimador como un artefacto de software versionado y testeable: plantillas que el servicio renderiza con parámetros tipados antes de invocar al proveedor, con una versión observable en cada respuesta.

## Requirements

### Requirement: Prompt del estimador versionado

El servicio DEBE (MUST) construir los mensajes del estimador a partir de un conjunto de plantillas identificado por una versión explícita, en lugar de componerlos en el código del endpoint. La versión seleccionada DEBE (MUST) determinar íntegramente el texto del system prompt y del mensaje de usuario, y DEBE (MUST) ser informada en la respuesta sin que el llamador tenga que modificar código para cambiar de versión.

#### Scenario: Renderizado de la versión inicial

- **WHEN** se solicita una estimación con la versión inicial de las plantillas
- **THEN** el mensaje de sistema contiene el rol del estimador, las instrucciones correspondientes a `output_format` y `detail_level` y los ejemplos incluidos, y el mensaje de usuario contiene `description` envuelta en un bloque delimitado

#### Scenario: Cambio de versión sin tocar el resto del código

- **WHEN** se solicita una versión disponible distinta de la inicial
- **THEN** se emplean las plantillas de esa versión y la respuesta informa esa versión, sin cambios en el endpoint ni en el cliente

#### Scenario: Una sola fuente de ejemplos

- **WHEN** se renderiza cualquier versión que declare ejemplos de referencia
- **THEN** los ejemplos se incorporan mediante una inclusión de plantilla y no se mantienen duplicados en el código del servicio

### Requirement: Renderizado estricto de las plantillas

El renderizado DEBE (MUST) fallar de forma explícita cuando una variable requerida por la plantilla no esté disponible, NO DEBE (MUST NOT) sustituirla por una cadena vacía ni por el nombre de la variable, y DEBE (MUST) producir el mismo texto para la misma petición y versión, sin espacios en blanco dependientes de la indentación del fichero.

#### Scenario: Variable ausente

- **WHEN** una petición no aporta una variable que la plantilla necesita
- **THEN** el renderizado falla con un error explícito y no se envía ningún mensaje al proveedor

#### Scenario: Salida estable

- **WHEN** se renderiza dos veces la misma petición con la misma versión
- **THEN** ambos mensajes son byte a byte idénticos, sin líneas en blanco añadidas por la indentación de las plantillas

### Requirement: Tests del compilador de plantillas

El proyecto DEBE (MUST) disponer de tests que verifiquen el texto renderizado para combinaciones representativas de parámetros y para cada versión soportada, sin invocar al proveedor. Estos tests DEBEN (MUST) comprobar la rama condicional elegida, la inclusión de ejemplos y el rechazo de variables no definidas, y NO DEBEN (MUST NOT) presentarse como evidencia de que el modelo obedece el formato solicitado ni de la calidad de la estimación.

#### Scenario: Golden por petición y versión

- **WHEN** se ejecutan los tests de plantilla sobre una petición dada y una versión dada
- **THEN** el texto renderizado coincide con el valor golden registrado para esa combinación

#### Scenario: Sin proveedor ni red

- **WHEN** se ejecutan los tests de plantilla
- **THEN** no se realiza ninguna llamada al proveedor ni se requieren credenciales reales

#### Scenario: Alcance del test

- **WHEN** un test de plantilla pasa correctamente
- **THEN** ello acredita únicamente la corrección del renderizado, no la obediencia del modelo ni la precisión de la estimación
