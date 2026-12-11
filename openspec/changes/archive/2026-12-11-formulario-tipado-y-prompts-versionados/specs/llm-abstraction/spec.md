# Spec Delta

## MODIFIED Requirements

### Requirement: Respuesta normalizada del proveedor

Toda respuesta exitosa DEBE (MUST) exponer internamente la estimación generada, el modelo físico que respondió, el proveedor que respondió y el consumo de tokens de entrada, salida y total, junto con el coste estimado en USD, con independencia del proveedor utilizado. Si el coste no se puede calcular, DEBE (MUST) exponerlo como nulo sin hacer fallar la petición. Estos datos se conservan para logs y cache; la proyección HTTP se rige por la spec `estimations` y solo expone `text` y `prompt_version`.

#### Scenario: Respuesta del despliegue primario

- **WHEN** responde el despliegue primario
- **THEN** el resultado interno identifica el modelo, el proveedor y el coste del primario

#### Scenario: Respuesta del despliegue secundario

- **WHEN** responde el despliegue secundario tras un fallo del primario
- **THEN** el resultado interno identifica el modelo, el proveedor y el coste del secundario, no los del primario

#### Scenario: Coste desconocido

- **WHEN** el modelo no figura en la tabla de precios
- **THEN** el resultado interno incluye `cost_usd: null` y la petición termina con éxito

### Requirement: Cache exacto de estimaciones

El servicio DEBE (MUST) reutilizar la estimación almacenada cuando reciba una petición cuyos parámetros efectivos de generación coincidan exactamente con los de una entrada previa. La clave DEBE (MUST) derivarse de todo lo que puede cambiar la respuesta: el contenido completo de los mensajes renderizados, los parámetros de generación, la lista ordenada de despliegues configurados, la versión de la plantilla de prompt y la versión del formato almacenado. Dos peticiones que solo difieran en espacios en blanco al inicio, al final o entre palabras de `description` DEBEN (MUST) considerarse la misma entrada.

#### Scenario: Hit exacto

- **WHEN** llega una petición cuyos mensajes renderizados y parámetros coinciden con una entrada vigente del cache
- **THEN** el servicio devuelve la estimación almacenada sin invocar al proveedor

#### Scenario: Miss y almacenamiento

- **WHEN** no existe una entrada para la petición
- **THEN** el servicio invoca al proveedor una sola vez, almacena el resultado normalizado y lo devuelve

#### Scenario: Diferencias de espacios

- **WHEN** la segunda petición repite `description` con espacios adicionales al inicio, al final o entre palabras
- **THEN** se resuelve como un hit y no se invoca al proveedor

#### Scenario: Transcripciones distintas

- **WHEN** dos peticiones difieren en `description` o en los parámetros tipados, no solo en espacios
- **THEN** producen claves distintas y la segunda no recibe la estimación de la primera

#### Scenario: Cambio del contexto CAG

- **WHEN** cambia el contenido de las plantillas, los ejemplos de referencia o la lista de despliegues configurados
- **THEN** las peticiones posteriores generan claves nuevas y no reutilizan entradas anteriores

#### Scenario: Cambio de versión del prompt

- **WHEN** dos peticiones son idénticas salvo por la versión de la plantilla solicitada
- **THEN** producen claves distintas aunque el texto renderizado fuera el mismo

#### Scenario: Entrada caducada

- **WHEN** una entrada supera el tiempo de vida configurado
- **THEN** deja de servirse y la siguiente petición se comporta como un miss

### Requirement: Registro de parámetros y huella del prompt

Toda invocación al proveedor DEBE (MUST) registrarse con los parámetros efectivos de generación -- alias de modelo, `max_tokens`, `temperature` y lista ordenada de despliegues -- y con una huella del prompt formada por los roles, la longitud de cada mensaje, un `sha256` del contenido normalizado y la versión de la plantilla de prompt utilizada. El evento de cierre `estimation_completed` DEBE (MUST) incluir esa versión tanto en generación nueva como en acierto de cache, en JSON y en streaming. El log NO DEBE (MUST NOT) contener la `description` literal ni la estimación generada literal.

#### Scenario: Llamada con parámetros efectivos

- **WHEN** se invoca al proveedor con una petición tipada válida
- **THEN** el log incluye el alias de modelo, `max_tokens`, `temperature`, la lista ordenada de despliegues y la huella del prompt con roles, longitudes, `sha256` y versión de la plantilla

#### Scenario: Sin contenido sensible en el log

- **WHEN** se registran todos los eventos de una petición
- **THEN** ningún evento contiene la `description` recibida ni el texto literal de la estimación devuelta

#### Scenario: Huella estable ante variaciones de espacios

- **WHEN** dos peticiones difieran únicamente en espacios en blanco al inicio, al final o entre palabras de `description`
- **THEN** ambas producen la misma huella del prompt

#### Scenario: Cambio del contexto CAG

- **WHEN** cambia el contenido de la plantilla, los ejemplos de referencia o la versión declarada del prompt
- **THEN** la huella registrada cambia con respecto a la petición anterior

#### Scenario: Versión en el cierre de la estimación

- **WHEN** una estimación termina con éxito o se sirve desde el cache, en JSON o en streaming
- **THEN** el evento `estimation_completed` incluye `prompt_version` con la versión de la plantilla usada
