# Spec Delta

## REMOVED Requirements

### Requirement: Registro de consumo y coste
**Reason**: El requisito prohibía explícitamente reutilizar respuestas (`dos peticiones idénticas DEBEN invocar al proveedor dos veces`). El cache exacto sustituye esa garantía por un contrato de hit y miss.
**Migration**: El registro de consumo pasa al requisito `Registro de consumo y coste con cache exacto`, que conserva el log de proveedor, modelo, tokens y coste y añade el estado del hit y el coste evitado.

## ADDED Requirements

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
