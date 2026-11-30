# Spec Delta

## ADDED Requirements

### Requirement: Registro de parámetros y huella del prompt

Toda invocación al proveedor DEBE (MUST) registrarse con los parámetros efectivos de generación -- alias de modelo, `max_tokens`, `temperature` y lista ordenada de despliegues -- y con una huella del prompt formada por los roles, la longitud de cada mensaje, un `sha256` del contenido normalizado y la versión del system prompt. El log NO DEBE (MUST NOT) contener la transcripción literal ni la estimación generada literal.

#### Scenario: Llamada con parámetros efectivos

- **WHEN** se invoca al proveedor con una transcripción válida
- **THEN** el log incluye el alias de modelo, `max_tokens`, `temperature`, la lista ordenada de despliegues y la huella del prompt con roles, longitudes, `sha256` y versión del system prompt

#### Scenario: Sin contenido sensible en el log

- **WHEN** se registran todos los eventos de una petición
- **THEN** ningún evento contiene la transcripción recibida ni el texto literal de la estimación devuelta

#### Scenario: Huella estable ante variaciones de espacios

- **WHEN** dos peticiones difieran únicamente en espacios en blanco al inicio, al final o entre palabras
- **THEN** ambas producen la misma huella del prompt

#### Scenario: Cambio del contexto CAG

- **WHEN** cambia el system prompt, los ejemplos de referencia o la versión declarada del prompt
- **THEN** la huella registrada cambia con respecto a la petición anterior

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

El log DEBE (MUST) permitir reconstruir la ruta de cada invocación: despliegue intentado, proveedor real de cada intento, número de reintentos realizados, si hubo fallback, y latencia de cada fase -- consulta de cache, llamada al proveedor y duración total. En un hit de cache NO DEBE (MUST NOT) registrarse una fase de proveedor.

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

- **WHEN** la petición se resuelve desde la cache
- **THEN** el log incluye latencia de cache y duración total, y no incluye fase de llamada al proveedor

### Requirement: Exactitud del proveedor en el registro de fallos

El registro de un fallo DEBE (MUST) identificar el proveedor, modelo y despliegue que realmente produjeron el error, incluido un despliegue de respaldo, en lugar de atribuirlo por defecto al modelo principal configurado. Si no puede determinarse, el registro DEBE (MUST) indicar explícitamente que el proveedor es desconocido.

#### Scenario: Fallo del despliegue de respaldo

- **WHEN** se agota el despliegue principal y el error final proviene del despliegue de respaldo
- **THEN** el log de error identifica al proveedor y modelo del despliegue de respaldo como origen del fallo

#### Scenario: Proveedor no determinable

- **WHEN** el error no permita resolver qué despliegue lo produjo
- **THEN** el log indica el proveedor como desconocido en lugar de imputarlo al principal
