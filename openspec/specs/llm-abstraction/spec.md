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

Toda respuesta exitosa DEBE (MUST) exponer la estimación generada, el modelo físico que respondió, el proveedor que respondió y el consumo de tokens de entrada, salida y total, junto con el coste estimado en USD, con independencia del proveedor utilizado. Si el coste no se puede calcular, DEBE (MUST) exponerlo como nulo sin hacer fallar la petición.

#### Scenario: Respuesta del despliegue primario

- **WHEN** responde el despliegue primario
- **THEN** la respuesta identifica el modelo, el proveedor y el coste del primario

#### Scenario: Respuesta del despliegue secundario

- **WHEN** responde el despliegue secundario tras un fallo del primario
- **THEN** la respuesta identifica el modelo, el proveedor y el coste del secundario, no los del primario

#### Scenario: Coste desconocido

- **WHEN** el modelo no figura en la tabla de precios
- **THEN** la respuesta incluye `cost_usd: null` y la petición termina con éxito

### Requirement: Registro de consumo y coste con cache exacto

El servicio DEBE (MUST) registrar en el log, por cada petición, el proveedor, el modelo, los tokens de entrada y salida, el coste estimado y si la respuesta se sirvió desde el cache. En una llamada al proveedor, los tokens y el coste son los de esa llamada; en un hit no hay llamada y el registro DEBE (MUST) indicar el coste evitado.

#### Scenario: Registro de una llamada al proveedor

- **WHEN** una llamada al proveedor termina con éxito
- **THEN** el log incluye proveedor, modelo, tokens de entrada, tokens de salida, coste estimado y `cache_hit=false`

#### Scenario: Registro de un hit

- **WHEN** la respuesta se sirve desde el cache
- **THEN** el log incluye `cache_hit=true`, el proveedor y modelo que generaron la entrada y el coste que se ha evitado, sin tokens de esta petición

### Requirement: Cache exacto de estimaciones

El servicio DEBE (MUST) reutilizar la estimación almacenada cuando reciba una petición cuyos parámetros efectivos de generación coincidan exactamente con los de una entrada previa. La clave DEBE (MUST) derivarse de todo lo que puede cambiar la respuesta: el contenido completo de los mensajes enviados, los parámetros de generación, la lista ordenada de despliegues configurados y la versión del formato almacenado. Dos peticiones que solo difieran en espacios en blanco al inicio, al final o entre palabras DEBEN (MUST) considerarse la misma entrada.

#### Scenario: Hit exacto

- **WHEN** llega una petición cuyas entradas y parámetros coinciden con una entrada vigente del cache
- **THEN** el servicio devuelve la estimación almacenada sin invocar al proveedor

#### Scenario: Miss y almacenamiento

- **WHEN** no existe una entrada para la petición
- **THEN** el servicio invoca al proveedor una sola vez, almacena la respuesta normalizada y la devuelve

#### Scenario: Diferencias de espacios

- **WHEN** la segunda petición repite la transcripción con espacios adicionales al inicio, al final o entre palabras
- **THEN** se resuelve como un hit y no se invoca al proveedor

#### Scenario: Transcripciones distintas

- **WHEN** dos transcripciones difieren en contenido, no solo en espacios
- **THEN** producen claves distintas y la segunda no recibe la estimación de la primera

#### Scenario: Cambio del contexto CAG

- **WHEN** cambia el system prompt, los ejemplos de referencia o la lista de despliegues configurados
- **THEN** las peticiones posteriores generan claves nuevas y no reutilizan entradas anteriores

#### Scenario: Entrada caducada

- **WHEN** una entrada supera el tiempo de vida configurado
- **THEN** deja de servirse y la siguiente petición se comporta como un miss

### Requirement: Hit sin coste ni capacidad

Una respuesta servida desde el cache DEBE (MUST) identificarse como tal mediante `cache_hit=true`, DEBE (MUST) informar de consumo de tokens a cero y coste cero, y DEBE (MUST) indicar el modelo y el proveedor que generaron la entrada. Un hit DEBE (MUST NOT) consumir una plaza del límite de concurrencia ni poder ser rechazado por capacidad local.

#### Scenario: Contrato de un hit

- **WHEN** la respuesta se sirve desde el cache
- **THEN** `cache_hit` es `true`, `usage` informa de cero tokens y `cost_usd` vale `0.0`, y `model` y `provider` son los que generaron la entrada

#### Scenario: Capacidad saturada con hit

- **WHEN** el límite de llamadas simultáneas al proveedor está agotado y la petición puede resolverse desde el cache
- **THEN** la petición responde con la entrada almacenada y no se rechaza por capacidad

### Requirement: Degradación ante fallo del cache

El cache DEBE (MUST) ser opcional en el camino de la petición: si el almacén no responde, responde con error o supera el tiempo máximo de acceso, el servicio DEBE (MUST) registrar un aviso y continuar como un miss, sin hacer fallar la petición.

#### Scenario: Almacén no disponible

- **WHEN** el almacén de cache no responde al consultar o al guardar
- **THEN** la petición se atiende llamando al proveedor y termina con éxito

#### Scenario: Almacén lento

- **WHEN** el almacén de cache supera el tiempo máximo de acceso configurado
- **THEN** la petición deja de esperar, se comporta como un miss y no supera el presupuesto de tiempo por la espera del cache

### Requirement: Validación de configuración al arranque

El servicio DEBE (MUST) impedir el arranque si el modelo configurado no incluye el proveedor, si falta la clave del proveedor de algún despliegue configurado o si algún tiempo máximo, número de reintentos o límite de concurrencia no es válido.

#### Scenario: Modelo sin proveedor

- **WHEN** el modelo configurado no incluye el prefijo de proveedor
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Falta la clave del despliegue secundario

- **WHEN** hay un despliegue secundario configurado y falta su clave de API
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Valor de configuración inválido

- **WHEN** un tiempo máximo, el número de reintentos o el límite de concurrencia tiene un valor negativo o cero donde no corresponde
- **THEN** el arranque falla con un error de configuración explícito
