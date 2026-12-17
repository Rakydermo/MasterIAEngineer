# Spec Delta

## ADDED Requirements

### Requirement: Plantilla v3 de contención semántica

El servicio DEBE (MUST) disponer de una versión `v3` que instruya al modelo para limitarse a la `description`, los ejemplos de referencia y las tarifas declaradas, para declarar explícitamente fuera de alcance cuando la información sea insuficiente o el proyecto no sea de desarrollo de software, y para no inventar detalles con conocimiento general para completar el esquema. La sección DEBE (MUST) incluir un ejemplo de la forma segura con resumen prefijado, confianza cero, fases vacías y totales a cero. Las versiones anteriores, incluida `v2` y sus pruebas golden, DEBEN (MUST) permanecer intactas. El texto renderizado NO DEBE (MUST NOT) presentarse como prueba de que el modelo obedece la instrucción ni de que la estimación es correcta.

#### Scenario: Restricción de conocimiento

- **WHEN** se renderiza la versión `v3`
- **THEN** el mensaje de sistema indica que solo se usen la descripción, los ejemplos y las tarifas, y que no se inventen detalles

#### Scenario: Ejemplo de forma segura

- **WHEN** se renderiza la versión `v3`
- **THEN** los ejemplos incluyen una respuesta fuera de alcance con resumen prefijado, confianza cero, fases vacías y totales a cero

#### Scenario: Versiones anteriores intactas

- **WHEN** se selecciona `v2` o `v1` después de introducir `v3`
- **THEN** su texto renderizado y sus golden siguen siendo los que tenían antes del cambio

#### Scenario: Alcance de la prueba

- **WHEN** pasan los tests golden de `v3`
- **THEN** ello acredita solo la corrección del renderizado, no la obediencia del modelo ni la precisión de la estimación

## MODIFIED Requirements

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
