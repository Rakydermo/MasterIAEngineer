# llm-abstraction Specification

## Purpose
Permite que el servicio invoque a cualquier proveedor de LLM bajo un nombre lógico de modelo, con failover ordenado, tiempo acotado, concurrencia limitada y errores normalizados, sin que el código de negocio sepa qué proveedor responde.

## Requirements

### Requirement: Invocación por nombre lógico de modelo

El servicio DEBE (MUST) invocar al proveedor LLM usando un nombre lógico de modelo definido en configuración. El código de negocio DEBE (MUST NOT) seleccionar el proveedor ni construir clientes por petición, y el cambio de proveedor DEBE (MUST) resolverse únicamente por configuración.

#### Scenario: Resolución del nombre lógico

- **WHEN** el servicio necesita una completación y la configuración define el nombre lógico con un despliegue concreto
- **THEN** la llamada se resuelve contra ese despliegue sin que el código de negocio mencione proveedor ni modelo físico

#### Scenario: Cambio de proveedor por configuración

- **WHEN** se cambia el despliegue asociado al nombre lógico en la configuración y se reinicia el servicio
- **THEN** la siguiente petición se atiende con el nuevo despliegue sin modificar código

#### Scenario: Reutilización de la conexión

- **WHEN** llegan varias peticiones consecutivas
- **THEN** el servicio reutiliza la misma instancia de cliente en lugar de crear una por petición

### Requirement: Failover ordenado entre despliegues

El servicio DEBE (MUST) intentar los despliegues configurados en orden de prioridad y DEBE (MUST) pasar al siguiente cuando el anterior falle. Si todos los despliegues fallan, DEBE (MUST) devolver el error normalizado del último intento. Un error de configuración o de credenciales DEBE (MUST NOT) considerarse recuperable por un despliegue posterior con la misma credencial inválida.

#### Scenario: Despliegue primario no disponible

- **WHEN** el despliegue primario falla y hay un despliegue secundario configurado y sano
- **THEN** la petición responde con éxito usando el secundario y la respuesta identifica al proveedor que respondió

#### Scenario: Todos los despliegues fallan

- **WHEN** el primario y el secundario fallan
- **THEN** la petición responde con el error normalizado del último intento, sin reintentos ilimitados

#### Scenario: Sin despliegue secundario

- **WHEN** no hay despliegue secundario configurado y el primario falla
- **THEN** la petición responde con el error normalizado del primario

### Requirement: Presupuesto de tiempo acotado

El servicio DEBE (MUST) aplicar un tiempo máximo configurable a cada intento de llamada al proveedor. El tiempo total de una petición DEBE (MUST) estar acotado por el número de intentos configurados multiplicado por ese tiempo máximo, más el backoff aplicado.

#### Scenario: Proveedor lento

- **WHEN** el proveedor no responde dentro del tiempo máximo por intento
- **THEN** el intento se aborta y la petición termina en un tiempo acotado, sin esperas indefinidas

#### Scenario: Tiempo total acotado

- **WHEN** se agotan todos los despliegues por tiempo de espera
- **THEN** el tiempo total de la petición no supera el presupuesto declarado por la configuración

### Requirement: Clasificación normalizada de fallos

El servicio DEBE (MUST) clasificar cualquier fallo del proveedor en una de estas categorías: tiempo agotado, saturación, fallo del proveedor, configuración o credenciales, y capacidad local agotada. La clasificación DEBE (MUST) ser independiente del proveedor que haya fallado.

#### Scenario: Tiempo agotado

- **WHEN** el proveedor no responde dentro del tiempo máximo
- **THEN** el fallo se clasifica como tiempo agotado

#### Scenario: Saturación del proveedor

- **WHEN** el proveedor responde con un límite de tasa
- **THEN** el fallo se clasifica como saturación

#### Scenario: Fallo del proveedor

- **WHEN** el proveedor responde con un error de servidor o falla la conexión
- **THEN** el fallo se clasifica como fallo del proveedor

#### Scenario: Credenciales o configuración inválidas

- **WHEN** el proveedor rechaza las credenciales o la petición construida es inválida
- **THEN** el fallo se clasifica como configuración o credenciales

#### Scenario: Fallo no reconocido

- **WHEN** el proveedor devuelve un error que no encaja en ninguna categoría conocida
- **THEN** el fallo se clasifica como fallo del proveedor y se registra el error original en el log

### Requirement: Concurrencia acotada con rechazo inmediato

El servicio DEBE (MUST) limitar el número de llamadas simultáneas al proveedor. Al alcanzar el límite, DEBE (MUST) rechazar la petición de inmediato, sin invocar al proveedor y sin mantenerla en espera, y DEBE (MUST) liberar el hueco al terminar la llamada, haya éxito o fallo.

#### Scenario: Capacidad disponible

- **WHEN** el número de llamadas en curso está por debajo del límite configurado
- **THEN** la petición se atiende con normalidad

#### Scenario: Capacidad agotada

- **WHEN** el número de llamadas en curso alcanza el límite configurado
- **THEN** la petición se rechaza de inmediato y el proveedor no recibe la llamada

#### Scenario: Liberación tras fallo

- **WHEN** una llamada que ocupaba un hueco termina con error
- **THEN** el hueco queda disponible para la siguiente petición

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

### Requirement: Registro de consumo y coste con cache exacto

El servicio DEBE (MUST) registrar en el log, por cada petición, el proveedor, el modelo, los tokens de entrada y salida, el coste estimado y si la respuesta se sirvió desde el cache, junto con el bucket y la similitud del vecino cuando el origen sea el cache. En una llamada al proveedor, los tokens y el coste son los de esa llamada; en un hit no hay llamada y el registro DEBE (MUST) indicar el coste evitado.

#### Scenario: Registro de una llamada al proveedor

- **WHEN** una llamada al proveedor termina con éxito
- **THEN** el log incluye proveedor, modelo, tokens de entrada, tokens de salida, coste estimado y `cache_hit=false`

#### Scenario: Registro de un hit

- **WHEN** la respuesta se sirve desde el cache
- **THEN** el log incluye `cache_hit=true`, el proveedor y modelo que generaron la entrada y el coste que se ha evitado, sin tokens de esta petición

#### Scenario: Registro de un hit semántico

- **WHEN** la respuesta se sirve por similitud semántica
- **THEN** el log incluye el bucket, la similitud observada y un identificador opaco del vecino, sin incluir la descripción literal ni el resultado

### Requirement: Cache semántico de estimaciones

El servicio DEBE (MUST) reutilizar la estimación almacenada cuando la similitud entre la descripción recibida y la de una entrada vigente supere un umbral configurable y ambas pertenezcan al mismo bucket determinista. El bucket DEBE (MUST) derivarse de todo lo que puede cambiar la respuesta salvo la descripción libre: parámetros de generación, lista ordenada de despliegues, versión de la plantilla, versión del esquema de salida, formato de respuesta declarado, versión de la política de guardrails y los valores tipados de `project_type`, `detail_level` y `output_format`. La similitud DEBE (MUST) medirse con vectores generados por el mismo modelo y dimensión tanto al indexar como al consultar. Solo resultados validados, que hayan superado todas las capas de guardrails activas y cuyo motivo de finalización no indique truncamiento, DEBEN (MUST) almacenarse. El contenido almacenado DEBE (MUST) corresponder al contrato vigente y las entradas de un contrato anterior NO DEBEN (MUST NOT) servirse como respuestas del nuevo contrato.

#### Scenario: Hit por reformulación

- **WHEN** llega una descripción con palabras distintas pero de la misma intención que una entrada vigente del mismo bucket, con similitud sobre el umbral
- **THEN** el servicio devuelve la estimación almacenada sin invocar al proveedor

#### Scenario: Hit entre idiomas

- **WHEN** una descripción en otro idioma expresa la misma intención que una entrada vigente del mismo bucket y supera el umbral
- **THEN** el servicio devuelve la estimación almacenada sin invocar al proveedor

#### Scenario: Miss por similitud insuficiente

- **WHEN** la mejor coincidencia dentro del bucket queda por debajo del umbral configurado
- **THEN** el servicio invoca al proveedor una sola vez, valida y almacena el resultado

#### Scenario: Miss por bucket distinto

- **WHEN** dos peticiones difieren en `output_format`, en la versión de la plantilla, en la versión del esquema, en la política de guardrails o en la lista ordenada de despliegues
- **THEN** no comparten entrada y la segunda invoca al proveedor aunque las descripciones sean idénticas

#### Scenario: Diferencias de espacios

- **WHEN** la segunda petición repite `description` con espacios adicionales al inicio, al final o entre palabras
- **THEN** se resuelve como un hit dentro del mismo bucket y no se invoca al proveedor

#### Scenario: Cambio del modelo de embeddings

- **WHEN** cambia el modelo o la dimensión de los vectores entre despliegues
- **THEN** las entradas indexadas con el modelo anterior dejan de ser alcanzables y la siguiente petición invoca al proveedor

#### Scenario: Entrada caducada

- **WHEN** una entrada supera el tiempo de vida configurado
- **THEN** deja de servirse y la siguiente petición se comporta como un miss

#### Scenario: Resultado rechazado o truncado

- **WHEN** un resultado es rechazado por un guardrail de salida o su motivo de finalización indica truncamiento
- **THEN** no se almacena ninguna entrada y una petición equivalente posterior vuelve a invocar al proveedor

#### Scenario: Contrato anterior aislado

- **WHEN** el índice contiene una entrada escrita con un contrato de resultado anterior
- **THEN** la petición actual la trata como miss y nunca la devuelve como resultado del contrato vigente

### Requirement: Hit sin coste ni capacidad

Una respuesta servida desde el cache DEBE (MUST) identificarse como tal mediante `cache_hit=true`, DEBE (MUST) informar de consumo de tokens a cero y coste cero, y DEBE (MUST) indicar el modelo y el proveedor que generaron la entrada. Un hit DEBE (MUST NOT) consumir una plaza del límite de concurrencia ni poder ser rechazado por capacidad local.

#### Scenario: Contrato de un hit

- **WHEN** la respuesta se sirve desde el cache
- **THEN** `cache_hit` es `true`, `usage` informa de cero tokens y `cost_usd` vale `0.0`, y `model` y `provider` son los que generaron la entrada

#### Scenario: Capacidad saturada con hit

- **WHEN** el límite de llamadas simultáneas al proveedor está agotado y la petición puede resolverse desde el cache
- **THEN** la petición responde con la entrada almacenada y no se rechaza por capacidad

### Requirement: Degradación ante fallo del cache

El cache DEBE (MUST) ser opcional en el camino de la petición: si el almacén o el proveedor de embeddings no responde, responde con error o supera el tiempo máximo de acceso, el servicio DEBE (MUST) registrar un aviso y continuar como un miss, sin hacer fallar la petición.

#### Scenario: Almacén no disponible

- **WHEN** el almacén de cache no responde al consultar o al guardar
- **THEN** la petición se atiende llamando al proveedor y termina con éxito

#### Scenario: Almacén lento

- **WHEN** el almacén de cache supera el tiempo máximo de acceso configurado
- **THEN** la petición deja de esperar, se comporta como un miss y no supera el presupuesto de tiempo por la espera del cache

#### Scenario: Proveedor de embeddings no disponible

- **WHEN** el proveedor de embeddings falla al consultar o al guardar
- **THEN** la petición se atiende llamando al proveedor de LLM, se registra el aviso y termina con éxito

#### Scenario: Proveedor de embeddings lento

- **WHEN** el proveedor de embeddings supera su tiempo máximo configurado
- **THEN** la petición deja de esperar, se comporta como un miss y no supera el presupuesto de tiempo por esa espera

### Requirement: Validación de configuración al arranque

El servicio DEBE (MUST) impedir el arranque si el modelo configurado no incluye el proveedor, si falta la clave del proveedor de algún despliegue configurado, si algún tiempo máximo, número de reintentos o límite de concurrencia no es válido, si algún despliegue no puede recibir el esquema de salida estructurado, o si el modelo de embeddings no incluye un proveedor soportado, falta su clave, el umbral de distancia no es válido o el tiempo máximo de embedding no es positivo.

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

- **WHEN** un despliegue configurado no admite el envío del esquema
- **THEN** el arranque falla con un error explícito que identifica el despliegue, sin esperar a la primera petición

#### Scenario: Modelo de embeddings sin proveedor

- **WHEN** el modelo de embeddings no incluye el prefijo de un proveedor soportado
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Falta la clave del proveedor de embeddings

- **WHEN** el cache está habilitado y falta la clave del proveedor de embeddings configurado
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Umbral o tiempo de embedding inválido

- **WHEN** el umbral de distancia del cache o el tiempo máximo de embedding tiene un valor no válido
- **THEN** el arranque falla con un error de configuración explícito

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

### Requirement: Presupuesto wall-clock del streaming

La duración total de una petición en streaming DEBE (MUST) estar acotada por un presupuesto configurable, con independencia de que el proveedor siga enviando fragmentos. Si se agota el presupuesto, la invocación DEBE (MUST) abortarse, clasificarse como tiempo agotado y liberar la plaza de concurrencia.

#### Scenario: Proveedor que gotea fragmentos

- **WHEN** el proveedor emite fragmentos de forma continua sin superar el tiempo máximo entre fragmentos, pero la petición supera el presupuesto total configurado
- **THEN** la petición se aborta al alcanzar el presupuesto y el fallo se clasifica como tiempo agotado

#### Scenario: Presupuesto agotado antes del primer fragmento

- **WHEN** se agota el presupuesto total antes de entregar el primer fragmento
- **THEN** la petición termina con el error HTTP correspondiente a tiempo agotado y no supera el presupuesto total declarado

### Requirement: Concurrencia durante el streaming

Una petición en streaming DEBE (MUST) ocupar una plaza del límite de concurrencia desde antes de la llamada al proveedor hasta el cierre del stream, y DEBE (MUST) liberarla cuando el stream termine con éxito, con error o cuando el cliente se desconecte. Una respuesta servida desde el cache NO DEBE (MUST NOT) ocupar plaza ni ser rechazada por falta de capacidad.

#### Scenario: Plaza ocupada durante la generación

- **WHEN** hay un stream en curso y llega una petición que requiere proveedor cuando el límite de concurrencia está agotado
- **THEN** la nueva petición se rechaza de inmediato con el error de capacidad normalizado

#### Scenario: Liberación al cerrar el stream

- **WHEN** un stream termina con éxito, con error o se cancela por desconexión del cliente
- **THEN** la plaza queda disponible para la siguiente petición

#### Scenario: Hit de cache sin plaza

- **WHEN** el límite de concurrencia está agotado y la petición de streaming puede resolverse desde el cache
- **THEN** la petición se atiende desde el cache sin ser rechazada y sin consumir plaza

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

### Requirement: Registro de finish_reason y truncamiento

Toda respuesta del proveedor DEBE (MUST) registrarse con su `finish_reason`, tanto en la invocación normal como en la de streaming. Cuando el motivo de finalización indique truncamiento por límite de tokens, la respuesta NO DEBE (MUST NOT) considerarse completa para fines de cache y el registro DEBE (MUST) marcarla como incompleta.

#### Scenario: Respuesta completa

- **WHEN** el proveedor termina con un motivo de finalización normal
- **THEN** el log registra ese `finish_reason` y la respuesta se almacena en cache cuando la cache está habilitada

#### Scenario: Respuesta truncada

- **WHEN** el proveedor termina por haber alcanzado el límite de tokens
- **THEN** el log registra el truncamiento, la respuesta no se almacena en cache y una petición idéntica posterior vuelve a invocar al proveedor

#### Scenario: Finish reason en streaming

- **WHEN** termina una invocación en streaming
- **THEN** el evento de cierre registra el `finish_reason` observado y, si indica truncamiento, el texto parcial no se almacena en cache

### Requirement: Trazabilidad de la ruta de la llamada

El log DEBE (MUST) permitir reconstruir la ruta de cada invocación: despliegue intentado, proveedor real de cada intento, número de reintentos realizados, si hubo fallback, latencia de cada fase -- consulta de cache, generación del vector, llamada al proveedor y duración total -- y, en un hit, la similitud y el bucket del vecino. En un hit de cache NO DEBE (MUST NOT) registrarse una fase de proveedor.

#### Scenario: Éxito sin fallback

- **WHEN** responde el despliegue principal sin reintentos
- **THEN** el log identifica el despliegue intentado, indica `fallback=false` y `retries=0`, e incluye latencia de cache, de proveedor y total

#### Scenario: Fallback entre despliegues

- **WHEN** el despliegue principal falla y responde el de respaldo
- **THEN** el log registra el intento fallido y el intento que respondió con el proveedor real de cada uno, e indica `fallback=true`

#### Scenario: Reintentos agotados

- **WHEN** se configuran reintentos y se agotan antes de responder
- **THEN** el log registra el número de reintentos efectivamente realizados junto al resultado final

#### Scenario: Respuesta servida desde cache

- **WHEN** la petición se resuelve desde el cache
- **THEN** el log incluye latencia de cache y de embedding, similitud, bucket y duración total, y no incluye fase de llamada al proveedor

### Requirement: Exactitud del proveedor en el registro de fallos

El registro de un fallo DEBE (MUST) identificar el proveedor, modelo y despliegue que realmente produjeron el error, incluido un despliegue de respaldo, en lugar de atribuirlo por defecto al modelo principal configurado. Si no puede determinarse, el registro DEBE (MUST) indicar explícitamente que el proveedor es desconocido.

#### Scenario: Fallo del despliegue de respaldo

- **WHEN** se agota el despliegue principal y el error final proviene del despliegue de respaldo
- **THEN** el log de error identifica al proveedor y modelo del despliegue de respaldo como origen del fallo

#### Scenario: Proveedor no determinable

- **WHEN** el error no permita resolver qué despliegue lo produjo
- **THEN** el log indica el proveedor como desconocido en lugar de imputarlo al principal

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

### Requirement: Aislamiento de cache por política de guardrails

El bucket determinista del cache semántico definido en «Cache semántico de estimaciones» DEBE (MUST) incluir una versión de política de guardrails formada por el modo, los umbrales, la versión de la plantilla y la versión del modelo de moderación. Un cambio en cualquiera de esos valores DEBE (MUST) producir un bucket nuevo y dejar inalcanzables las respuestas derivadas con decisiones anteriores. Solo resultados que hayan superado todas las capas activas y no estén truncados DEBEN (MUST) almacenarse; un resultado rechazado por un guardrail NO DEBE (MUST NOT) almacenarse.

#### Scenario: Cambio de modo o umbrales

- **WHEN** cambia el modo de los guardrails o cualquiera de sus umbrales
- **THEN** las peticiones posteriores producen buckets nuevos y no reciben respuestas generadas con la política anterior

#### Scenario: Recalibración del modelo de moderación

- **WHEN** cambia la versión del modelo de moderación externa
- **THEN** la versión de política y el bucket cambian aunque el resto de parámetros sean idénticos

#### Scenario: Resultado rechazado no cacheado

- **WHEN** un guardrail de salida rechaza un resultado
- **THEN** no se escribe ninguna entrada de cache y una petición equivalente posterior vuelve a invocar al proveedor

#### Scenario: Resultado seguro cacheado

- **WHEN** un resultado marcado como fuera de alcance supera todas las capas activas y no está truncado
- **THEN** puede almacenarse y servirse como respuesta derivada con su versión de política

### Requirement: Validación semántica dentro del presupuesto de reintentos

Los validadores semánticos de salida DEBEN (MUST) ejecutarse dentro del mismo bucle acotado de reintentos que la validación estructurada, repitiendo los mismos mensajes sin añadir el error al prompt, de modo que la huella del prompt y la clave de cache permanezcan estables para la misma petición y versión. Agotados los intentos, el fallo DEBE (MUST) clasificarse como salida inválida con detalle genérico, y los registros NO DEBEN (MUST NOT) incluir el contenido rechazado ni los datos detectados.

#### Scenario: Reintento sin feedback

- **WHEN** un validador semántico falla y quedan intentos acotados
- **THEN** se repite la llamada con mensajes idénticos y la huella registrada no cambia

#### Scenario: Intentos agotados

- **WHEN** el fallo semántico persiste tras los intentos acotados
- **THEN** la petición termina con salida inválida y el mensaje expuesto es genérico

#### Scenario: Datos personales en la salida

- **WHEN** el contenido validado contiene datos personales detectados por las reglas locales
- **THEN** el fallo se clasifica como salida inválida, no se cachea y el registro no incluye los datos detectados

#### Scenario: Registro sin contenido rechazado

- **WHEN** se registran los reintentos semánticos
- **THEN** el log incluye categoría y número de intento, sin resumen, supuestos, nombres de fase ni fragmentos de `description`

### Requirement: Registro discriminado de reintentos por validación

Cuando un intento falla por validación estructurada y quedan intentos disponibles, el evento de registro DEBE (MUST) identificar la causa concreta —desajuste de semanas, desajuste de costes, forma de fuera de alcance incompleta u otra causa de esquema— mediante valores numéricos y booleanos que no revelen el contenido. El evento DEBE (MUST) usar mensajes distintos para cada causa declarada, de modo que el registro permita diagnosticar el fallo sin leer la estimación rechazada. El registro NO DEBE (MUST NOT) incluir la `description` recibida, el resumen, los supuestos ni los nombres de fase. La huella del prompt y la clave de cache NO DEBEN (MUST NOT) cambiar como consecuencia de este registro.

#### Scenario: Desajuste de semanas

- **WHEN** la suma de semanas de las fases difiere de `total_duration_weeks` en más de una semana
- **THEN** el evento de reintento incluye la suma observada y el total declarado, con un mensaje propio de causa de semanas, distinto del de forma de fuera de alcance

#### Scenario: Forma de fuera de alcance incompleta

- **WHEN** el resultado declara totales a cero, fases vacías o confianza cero sin cumplir íntegramente el marcador de fuera de alcance
- **THEN** el evento de reintento incluye el número de fases, la confianza y si el resumen estaba marcado, con un mensaje propio de forma incompleta

#### Scenario: Registro sin contenido

- **WHEN** se registran reintentos por validación, en JSON y en streaming
- **THEN** el evento no contiene la descripción recibida, el resumen, los supuestos ni los nombres de fase del resultado rechazado

#### Scenario: Huella estable

- **WHEN** un reintento por validación añade campos numéricos al registro
- **THEN** la huella del prompt y la clave de cache permanecen idénticas a las de la petición original
