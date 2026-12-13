# prompt-templates Specification

## Purpose

Define el prompt del estimador como un artefacto de software versionado y testeable: plantillas que el servicio renderiza con parámetros tipados antes de invocar al proveedor, con una versión observable en cada respuesta.

## Requirements

### Requirement: Prompt del estimador versionado

El servicio DEBE (MUST) construir los mensajes del estimador a partir de un conjunto de plantillas identificado por una versión explícita, en lugar de componerlos en el código del endpoint. La versión seleccionada DEBE (MUST) determinar íntegramente el texto del system prompt y del mensaje de usuario, y DEBE (MUST) ser informada en la respuesta sin que el llamador tenga que modificar código para cambiar de versión. La versión por defecto DEBE (MUST) ser `v3`, la que incluye la sección de contención semántica.

#### Scenario: Renderizado de la versión inicial

- **WHEN** se solicita una estimación con la versión inicial de las plantillas
- **THEN** el mensaje de sistema contiene el rol del estimador, las instrucciones correspondientes a `output_format` y `detail_level` y los ejemplos incluidos, y el mensaje de usuario contiene `description` envuelta en un bloque delimitado

#### Scenario: Cambio de versión sin tocar el resto del código

- **WHEN** se solicita una versión disponible distinta de la inicial
- **THEN** se emplean las plantillas de esa versión y la respuesta informa esa versión, sin cambios en el endpoint ni en el cliente

#### Scenario: Una sola fuente de ejemplos

- **WHEN** se renderiza cualquier versión que declare ejemplos de referencia
- **THEN** los ejemplos se incorporan mediante una inclusión de plantilla y no se mantienen duplicados en el código del servicio

#### Scenario: Versión por defecto estructurada

- **WHEN** se solicita una estimación sin indicar versión explícita
- **THEN** se emplea `v3`, que incluye la sección de contención, y la respuesta informa esa versión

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

### Requirement: Plantilla versionada de salida estructurada

El servicio DEBE (MUST) disponer de una versión de plantillas que instruya al modelo para producir los campos del esquema de salida —resumen, totales, confianza y fases con sus semanas, coste, confianza y supuestos— en lugar de tablas markdown o narrativa libre. Esa versión DEBE (MUST) incluir ejemplos de referencia coherentes con el esquema y DEBE (MUST) pasar a ser la versión por defecto. Las versiones anteriores DEBEN (MUST) permanecer disponibles con su texto y sus pruebas golden intactos, de modo que cambiar por configuración a una versión anterior siga siendo posible. Este requisito acredita únicamente el texto renderizado: NO DEBE (MUST NOT) presentarse como evidencia de que el modelo obedece el esquema.

#### Scenario: Renderizado de la versión estructurada

- **WHEN** se renderiza la petición con la versión de salida estructurada
- **THEN** el mensaje de sistema describe los campos del esquema y el mensaje de usuario contiene la descripción delimitada, sin instrucciones de tablas markdown

#### Scenario: Ejemplos coherentes con el esquema

- **WHEN** se renderiza la versión estructurada
- **THEN** los ejemplos incluidos muestran totales y fases con los mismos nombres de campo que el esquema, y no se mantienen ejemplos en texto libre duplicados en el código

#### Scenario: Versiones anteriores intactas

- **WHEN** se selecciona una versión anterior tras introducir la versión estructurada
- **THEN** el texto renderizado y su golden siguen siendo los que tenía antes del cambio

#### Scenario: Alcance del test de plantilla

- **WHEN** pasan los tests golden de la versión estructurada
- **THEN** ello acredita solo la corrección del renderizado, no la obediencia del modelo ni la precisión de la estimación
