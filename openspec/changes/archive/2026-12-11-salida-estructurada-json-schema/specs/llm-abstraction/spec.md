# Spec Delta

## ADDED Requirements

### Requirement: Salida estructurada por nombre lógico

La capa de abstracción DEBE (MUST) solicitar al proveedor un resultado conforme a un esquema declarado, usando el nombre lógico configurado sin que el código de negocio construya clientes ni elija mecanismos por proveedor. El esquema DEBE (MUST) viajar como parte de la petición al proveedor, DEBE (MUST) ser el mismo para todos los despliegues configurados y DEBE (MUST) validarse al volver con el mismo modelo que lo generó. Los límites numéricos y las reglas de coherencia NO DEBEN (MUST NOT) enviarse como restricciones del esquema al proveedor, sino comprobarse en la validación local. La capa DEBE (MUST) fallar en el arranque si algún despliegue configurado no puede recibir el esquema, en lugar de degradarse a texto sin aviso. NO DEBE (MUST NOT) crear un cliente directo de proveedor ni añadir una biblioteca intermedia de estructuración que rodee al cliente compartido.

#### Scenario: Mismo esquema con dos proveedores

- **WHEN** el despliegue principal y el de respaldo pertenecen a proveedores distintos
- **THEN** la petición a ambos lleva el mismo esquema declarado y el resultado se valida con el mismo modelo, sin cambiar el código que consume la capa

#### Scenario: Esquema no soportado

- **WHEN** un despliegue configurado no admite el envío del esquema
- **THEN** el arranque falla con un error explícito que identifica el despliegue, sin esperar a la primera petición

#### Scenario: Resultado conforme al esquema

- **WHEN** el proveedor devuelve un objeto con los campos y tipos declarados
- **THEN** la capa devuelve una instancia validada del modelo y conserva proveedor, modelo, uso y coste de esa llamada

#### Scenario: Resultado no conforme

- **WHEN** el proveedor devuelve un objeto que no respeta campos, tipos o reglas locales de coherencia
- **THEN** la capa no lo entrega como válido, agota solo el número acotado de intentos configurados y clasifica el fallo

#### Scenario: Reintentos acotados sin retroalimentación

- **WHEN** un intento falla por validación y quedan intentos disponibles
- **THEN** el siguiente intento repite los mismos mensajes y el mismo esquema, sin añadir mensajes de corrección que alteren la huella del prompt

### Requirement: Clasificación de salida inválida

La taxonomía normalizada DEBE (MUST) incluir una categoría específica para un resultado que, siendo recibido del proveedor, no supera la validación estructurada o las reglas de coherencia. El código DEBE (MUST) ser estable y distinto de los de tiempo agotado, saturación, fallo del proveedor, configuración y capacidad. El mensaje expuesto al cliente DEBE (MUST) ser genérico y NO DEBE (MUST NOT) incluir el contenido rechazado ni el mensaje original del proveedor. El registro interno DEBE (MUST) conservar el motivo de validación y el proveedor y modelo reales.

#### Scenario: Validación agotada

- **WHEN** se agotan los intentos acotados sin obtener un resultado válido
- **THEN** el fallo se clasifica con el código de salida inválida y se mantiene la distinción frente a un fallo de conexión

#### Scenario: Sin filtración del resultado rechazado

- **WHEN** se informa del fallo de validación al cliente
- **THEN** ni la respuesta HTTP ni el evento del stream contienen el objeto rechazado, fragmentos de `description` ni secretos

## MODIFIED Requirements

### Requirement: Respuesta normalizada del proveedor

Toda respuesta exitosa DEBE (MUST) exponer internamente el resultado estructurado validado, el modelo físico que respondió, el proveedor que respondió y el consumo de tokens de entrada, salida y total, junto con el coste estimado en USD, con independencia del proveedor utilizado. Si el coste no se puede calcular, DEBE (MUST) exponerlo como nulo sin hacer fallar la petición. Estos datos se conservan para logs y cache; la proyección HTTP se rige por la spec `estimations` y solo expone `result` y `prompt_version`.

#### Scenario: Respuesta del despliegue primario

- **WHEN** responde el despliegue primario
- **THEN** el resultado interno identifica el modelo, el proveedor y el coste del primario, junto con el resultado estructurado validado

#### Scenario: Respuesta del despliegue secundario

- **WHEN** responde el despliegue secundario tras un fallo del primario
- **THEN** el resultado interno identifica el modelo, el proveedor y el coste del secundario, no los del primario, y el resultado estructurado es el del secundario

#### Scenario: Coste desconocido

- **WHEN** el modelo no figura en la tabla de precios
- **THEN** el resultado interno incluye `cost_usd: null` y la petición termina con éxito

### Requirement: Cache exacto de estimaciones

El servicio DEBE (MUST) reutilizar la estimación almacenada cuando reciba una petición cuyos parámetros efectivos de generación coincidan exactamente con los de una entrada previa. La clave DEBE (MUST) derivarse de todo lo que puede cambiar la respuesta: el contenido completo de los mensajes renderizados, los parámetros de generación, la lista ordenada de despliegues configurados, la versión de la plantilla de prompt, la versión del esquema de salida y el formato de respuesta declarado. Dos peticiones que solo difieran en espacios en blanco al inicio, al final o entre palabras de `description` DEBEN (MUST) considerarse la misma entrada. El contenido almacenado DEBE (MUST) corresponder al contrato de respuesta vigente y las entradas de un contrato anterior NO DEBEN (MUST NOT) servirse como respuestas del nuevo contrato.

#### Scenario: Hit exacto

- **WHEN** llega una petición cuyos mensajes renderizados y parámetros coinciden con una entrada vigente del cache
- **THEN** el servicio devuelve el resultado estructurado almacenado sin invocar al proveedor

#### Scenario: Miss y almacenamiento

- **WHEN** no existe una entrada para la petición
- **THEN** el servicio invoca al proveedor una sola vez, valida y almacena el resultado normalizado y lo devuelve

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

#### Scenario: Cambio del esquema de salida

- **WHEN** cambia la versión del esquema de salida o el formato de respuesta declarado
- **THEN** las peticiones posteriores producen claves nuevas y no reutilizan entradas generadas con otro esquema

#### Scenario: Entrada caducada

- **WHEN** una entrada supera el tiempo de vida configurado
- **THEN** deja de servirse y la siguiente petición se comporta como un miss

#### Scenario: Contrato anterior aislado

- **WHEN** el cache contiene una entrada escrita con el contrato de texto anterior
- **THEN** la petición actual la trata como miss y nunca la devuelve como resultado estructurado

### Requirement: Validación de configuración al arranque

El servicio DEBE (MUST) impedir el arranque si el modelo configurado no incluye el proveedor, si falta la clave del proveedor de algún despliegue configurado, si algún tiempo máximo, número de reintentos o límite de concurrencia no es válido, o si algún despliegue no puede recibir el esquema de salida estructurado.

#### Scenario: Modelo sin proveedor

- **WHEN** el modelo configurado no incluye el prefijo de proveedor
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Falta la clave del despliegue secundario

- **WHEN** hay un despliegue secundario configurado y falta su clave de API
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Valor de configuración inválido

- **WHEN** un tiempo máximo, el número de reintentos o el límite de concurrencia tiene un valor negativo o cero donde no corresponde
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Despliegue sin soporte de esquema

- **WHEN** un despliegue configurado no admite el parámetro que transporta el esquema
- **THEN** el arranque falla con un error explícito que nombra el despliegue, sin degradar la salida a texto

### Requirement: Invocación en streaming por nombre lógico

La capa de abstracción DEBE (MUST) ofrecer una modalidad de invocación que solicite un resultado estructurado al proveedor y lo entregue como un objeto validado al cierre, resolviendo el proveedor únicamente a partir del nombre lógico configurado. NO DEBE (MUST NOT) entregar fragmentos de texto como resultado parcial, porque un objeto no se puede deserializar hasta recibirlo completo. Al cerrar, DEBE (MUST) exponer el modelo físico que respondió, el proveedor, los tokens de entrada, salida y total, y el coste estimado en USD, o `null` cuando no pueda calcularse.

#### Scenario: Resolución del nombre lógico en streaming

- **WHEN** el servicio solicita una estimación estructurada con el nombre lógico configurado
- **THEN** la llamada se resuelve contra el despliegue configurado sin que el código de negocio mencione proveedor ni modelo físico

#### Scenario: Fragmentos uniformes entre proveedores

- **WHEN** se invoca en streaming primero con un despliegue de un proveedor y después con el de otro
- **THEN** el código que consume la capa recibe el mismo tipo validado y el cierre expone el modelo, el proveedor y el consumo del despliegue que respondió

#### Scenario: Coste desconocido en streaming

- **WHEN** el modelo que responde en streaming no figura en la tabla de precios
- **THEN** el cierre expone `cost_usd: null` sin hacer fallar la petición

### Requirement: Frontera de failover en streaming

En una invocación en streaming, el failover ordenado entre despliegues DEBE (MUST) aplicarse únicamente mientras no se haya entregado el resultado validado. Una vez entregado, un fallo DEBE (MUST) clasificarse y notificarse sin intentar otro despliegue. Como no se entregan fragmentos de texto, un fallo de validación del resultado DEBE (MUST) agotar primero los intentos acotados configurados antes de considerarse definitivo.

#### Scenario: Fallo del primario antes del primer fragmento

- **WHEN** el despliegue primario falla antes de entregar el resultado validado y hay un secundario sano
- **THEN** se intenta el secundario y el cierre identifica al proveedor que respondió

#### Scenario: Fallo del primario después del primer fragmento

- **WHEN** el despliegue primario falla después de haberse entregado el resultado validado
- **THEN** no se intenta el secundario, el fallo se clasifica con la taxonomía normalizada y la petición termina con error

#### Scenario: Validación agotada antes de entregar el resultado

- **WHEN** los intentos acotados de validación se agotan antes de entregar el resultado
- **THEN** el fallo se clasifica como salida inválida y no se entrega ningún resultado parcial

### Requirement: Registro de parámetros y huella del prompt

Toda invocación al proveedor DEBE (MUST) registrarse con los parámetros efectivos de generación -- alias de modelo, `max_tokens`, `temperature` y lista ordenada de despliegues -- y con una huella del prompt formada por los roles, la longitud de cada mensaje, un `sha256` del contenido normalizado, la versión de la plantilla de prompt utilizada y la versión del esquema de salida. El evento de cierre `estimation_completed` DEBE (MUST) incluir la versión de la plantilla y la del esquema tanto en generación nueva como en acierto de cache, en JSON y en streaming. El log NO DEBE (MUST NOT) contener la `description` literal ni el resultado estructurado literal, incluidos resumen, supuestos y nombres de fase.

#### Scenario: Llamada con parámetros efectivos

- **WHEN** se invoca al proveedor con una petición tipada válida
- **THEN** el log incluye el alias de modelo, `max_tokens`, `temperature`, la lista ordenada de despliegues, la versión del esquema y la huella del prompt con roles, longitudes, `sha256` y versión de la plantilla

#### Scenario: Sin contenido sensible en el log

- **WHEN** se registran todos los eventos de una petición
- **THEN** ningún evento contiene la `description` recibida, el resumen, los supuestos ni los nombres de fase del resultado devuelto

#### Scenario: Huella estable ante variaciones de espacios

- **WHEN** dos peticiones difieran únicamente en espacios en blanco al inicio, al final o entre palabras de `description`
- **THEN** ambas producen la misma huella del prompt

#### Scenario: Cambio del contexto CAG

- **WHEN** cambia el contenido de la plantilla, los ejemplos de referencia o la versión declarada del prompt
- **THEN** la huella registrada cambia con respecto a la petición anterior

#### Scenario: Cambio del esquema de salida

- **WHEN** cambia la versión del esquema de salida
- **THEN** la huella y el evento de cierre informan la versión nueva

#### Scenario: Versión en el cierre de la estimación

- **WHEN** una estimación termina con éxito o se sirve desde el cache, en JSON o en streaming
- **THEN** el evento `estimation_completed` incluye `prompt_version` con la versión de la plantilla usada y la versión del esquema de salida
