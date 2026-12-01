# estimations Specification

## Purpose
Expone una API HTTP que recibe la transcripción de una reunión y devuelve una estimación de software generada por un LLM, sin persistir datos ni recuperar contexto externo (arquitectura CAG).

## Requirements

### Requirement: Health check

El servicio DEBE (MUST) exponer `GET /health` y responder 200 con el estado, la versión y el entorno de la aplicación.

#### Scenario: Servicio operativo

- **WHEN** se solicita `GET /health`
- **THEN** responde 200 con `status: "healthy"`, `version` y `environment`

### Requirement: Estimación desde transcripción

El servicio DEBE (MUST) aceptar `POST /api/v1/estimate` con un cuerpo JSON `{"transcription": "..."}`, donde la transcripción tenga entre 50 y 50.000 caracteres y contenga al menos un carácter no blanco, y DEBE devolver la estimación en markdown junto con el modelo, el proveedor, el uso de tokens, el coste estimado en USD y si la respuesta se sirvió desde el cache.

#### Scenario: Transcripción válida

- **WHEN** se envía una transcripción de entre 50 y 50.000 caracteres con contenido real
- **THEN** responde 200 con `estimation`, `model`, `provider`, `cache_hit` y `usage` (tokens de entrada, salida, total y `cost_usd`)

#### Scenario: Coste no disponible

- **WHEN** el modelo que responde no está en la tabla de precios de LiteLLM
- **THEN** responde 200 igualmente y `usage.cost_usd` vale `null`, sin hacer fallar la petición

#### Scenario: Respuesta servida desde el cache

- **WHEN** la petición coincide con una estimación cacheada vigente
- **THEN** responde 200 con la misma `estimation`, `cache_hit` vale `true` y `usage` informa de cero tokens y `cost_usd` igual a `0.0`

#### Scenario: Transcripción inválida

- **WHEN** falta la transcripción, tiene menos de 50 caracteres o está formada solo por espacios en blanco
- **THEN** responde 422 y no se llama al proveedor LLM

#### Scenario: Transcripción demasiado larga

- **WHEN** la transcripción supera los 50.000 caracteres
- **THEN** responde 422 indicando el límite y no se llama al proveedor LLM

### Requirement: Error controlado del LLM

Si la llamada al proveedor LLM falla, el servicio DEBE (MUST) responder con un código que distinga la causa, con un mensaje estable que no exponga el mensaje original del proveedor, secretos ni detalles de la petición, y DEBE registrar el fallo completo con proveedor y modelo. El proveedor y modelo registrados DEBEN (MUST) ser los del despliegue que realmente falló, incluso cuando se agotó el principal y el error provino del de respaldo. La respuesta DEBE (MUST) incluir el identificador de petición para poder cruzar el error con el log.

#### Scenario: Tiempo de espera agotado

- **WHEN** el proveedor no responde dentro del presupuesto de tiempo configurado
- **THEN** responde 504 con un mensaje genérico y registra el timeout con proveedor y modelo

#### Scenario: Proveedor saturado

- **WHEN** el proveedor responde 429 tras agotar los intentos permitidos
- **THEN** responde 503 con la cabecera `Retry-After` y registra la saturación

#### Scenario: Fallo del proveedor

- **WHEN** el proveedor responde 5xx o falla la conexión tras agotar los intentos permitidos
- **THEN** responde 502 con un mensaje genérico y registra el error con el proveedor y modelo que fallaron

#### Scenario: Error de configuración o credenciales

- **WHEN** el proveedor rechaza las credenciales o la configuración es inválida
- **THEN** responde 500 con un mensaje genérico y registra el error completo sin exponer la clave

#### Scenario: Sin filtración del mensaje del proveedor

- **WHEN** se produce cualquier fallo del proveedor
- **THEN** el campo `detail` de la respuesta no contiene el texto original del proveedor, identificadores de organización ni fragmentos de la petición

#### Scenario: Fallo del despliegue de respaldo

- **WHEN** el despliegue principal se agota y el error final proviene del despliegue de respaldo
- **THEN** la respuesta mantiene la taxonomía de error correspondiente y el log identifica al proveedor y modelo del respaldo como origen del fallo

### Requirement: Sin persistencia ni retrieval (CAG)

El servicio DEBE (MUST) no guardar transcripciones ni historial de peticiones, y no DEBE consultar fuentes externas para construir el contexto. El contexto DEBE limitarse a los ejemplos estáticos incluidos en el prompt. El servicio PUEDE (MAY) cachear estimaciones ya generadas y servirlas ante una petición idéntica; esa cache no es una fuente de contexto y no modifica los ejemplos que alimentan el prompt.

#### Scenario: Peticiones independientes

- **WHEN** se envían dos estimaciones con transcripciones distintas
- **THEN** la segunda se genera con el mismo contexto estático que la primera, sin depender de ella, y la transcripción no se persiste

#### Scenario: El cache no es retrieval

- **WHEN** una petición se resuelve desde el cache
- **THEN** la respuesta no incorpora contexto adicional: es la estimación previamente generada con el mismo prompt estático

### Requirement: Identificador de petición

Toda respuesta HTTP del servicio DEBE (MUST) incluir la cabecera `X-Request-ID` con un identificador generado por el servicio, y el mismo valor DEBE (MUST) aparecer en todas las líneas de log de esa petición. El servicio DEBE (MUST NOT) reutilizar un identificador enviado por el cliente.

#### Scenario: Petición sin identificador

- **WHEN** se envía una petición sin la cabecera `X-Request-ID`
- **THEN** la respuesta incluye un `X-Request-ID` no vacío y los logs de la petición usan ese mismo valor

#### Scenario: Identificador enviado por el cliente

- **WHEN** el cliente envía un `X-Request-ID`
- **THEN** el servicio genera uno nuevo y no reutiliza el valor recibido

#### Scenario: Respuesta de error controlado

- **WHEN** la petición termina con un error controlado del LLM
- **THEN** la respuesta incluye `X-Request-ID` y el log del error usa el mismo valor

### Requirement: Registro de request HTTP completada

El servicio DEBE (MUST) emitir un evento de log estructurado por cada respuesta HTTP, incluidas las respuestas de validación fallida, las rutas no encontradas y las respuestas streaming, con `request_id`, `method`, `path`, `status_code` y `duration_ms`. El `request_id` registrado DEBE (MUST) coincidir con la cabecera `X-Request-ID` devuelta en esa respuesta.

#### Scenario: Estimación completada

- **WHEN** una petición a `POST /api/v1/estimate` termina con éxito
- **THEN** se emite un evento con `status_code=200`, `method`, `path`, `duration_ms` y el mismo `request_id` de la cabecera de la respuesta

#### Scenario: Validación fallida

- **WHEN** una petición termina con un error de validación 422
- **THEN** se emite el evento de request completada con `status_code=422` y el `request_id` de la respuesta

#### Scenario: Ruta no encontrada

- **WHEN** se solicita una ruta inexistente
- **THEN** se emite el evento de request completada con `status_code=404`, aunque la petición no haya llegado a ningún endpoint de estimación

#### Scenario: Respuesta streaming

- **WHEN** una petición a `POST /api/v1/estimate/stream` cierra su respuesta
- **THEN** se emite el evento de request completada con `status_code=200` y una duración que cubre toda la emisión del stream

### Requirement: Estimación en streaming por SSE

El servicio DEBE (MUST) aceptar `POST /api/v1/estimate/stream` con el mismo cuerpo JSON y las mismas reglas de validación que `POST /api/v1/estimate`, y DEBE responder `Content-Type: text/event-stream` cuando la petición sea válida. La respuesta DEBE emitir, en orden, un evento `meta`, uno o más eventos `delta` con fragmentos de la estimación en markdown como dato crudo —sin comillas JSON añadidas ni escape— y un evento `done` final con `model`, `provider`, `usage` (tokens de entrada, salida, total y `cost_usd`) y `cache_hit`. Los eventos NO DEBEN (MUST NOT) incluir los campos SSE `id` ni `retry`. Toda respuesta DEBE (MUST) incluir la cabecera `X-Request-ID` generada por el servicio.

#### Scenario: Flujo completo de streaming

- **WHEN** se envía una transcripción válida al endpoint de streaming
- **THEN** responde 200 con `Content-Type: text/event-stream`, emite `meta` antes que cualquier `delta`, emite fragmentos de texto progresivamente y cierra con un evento `done` que contiene `model`, `provider`, `usage` y `cache_hit=false`

#### Scenario: Transcripción inválida

- **WHEN** falta la transcripción, tiene menos de 50 caracteres, supera los 50.000 o está formada solo por espacios en blanco
- **THEN** responde 422 antes de iniciar el stream, incluye `X-Request-ID` y no llama al proveedor LLM

#### Scenario: Estimación servida desde el cache

- **WHEN** la petición coincide con una estimación cacheada vigente
- **THEN** emite `meta` con `cache_hit=true`, un único evento `delta` con la estimación completa y `done` con cero tokens y `cost_usd` igual a `0.0`, sin invocar al proveedor

#### Scenario: Coste no disponible en streaming

- **WHEN** el modelo que responde no figura en la tabla de precios
- **THEN** el evento `done` incluye `cost_usd: null` y el stream termina con éxito

### Requirement: Errores controlados durante el streaming

Antes de enviar el primer evento, el servicio DEBE (MUST) responder con la taxonomía HTTP del endpoint JSON: 422 por validación, 503 con `Retry-After` por capacidad agotada y 504, 502 o 500 según la clasificación del fallo del proveedor. Una vez enviado el primer evento, el servicio DEBE (MUST) notificar cualquier fallo mediante un evento `error` con un `code` estable entre `timeout`, `rate_limit`, `upstream`, `capacity` y `config`, un campo `detail` genérico y el `request_id` de la petición, y DEBE (MUST) cerrar el stream. El evento `error` NO DEBE (MUST NOT) contener el mensaje original del proveedor, secretos ni fragmentos de la transcripción. La estimación parcial NO DEBE (MUST NOT) presentarse como completa ni almacenarse en el cache.

#### Scenario: Fallo antes del primer evento

- **WHEN** el proveedor falla antes de que se envíe el primer evento
- **THEN** la respuesta usa el código HTTP estable correspondiente (504 por tiempo agotado, 502 por fallo del proveedor, 500 por configuración), incluye `X-Request-ID` y registra el detalle completo en el log

#### Scenario: Capacidad agotada antes del primer evento

- **WHEN** el límite de concurrencia está agotado al iniciar una petición de streaming
- **THEN** responde 503 con `Retry-After` y `X-Request-ID`, sin abrir el stream ni invocar al proveedor

#### Scenario: Fallo después del primer evento

- **WHEN** el proveedor falla después de haberse entregado al menos un evento `delta`
- **THEN** el servicio emite un evento `error` con `code`, `detail` genérico y `request_id`, cierra el stream y no envía evento `done`

#### Scenario: Sin filtración en el evento de error

- **WHEN** se produce un fallo del proveedor durante el streaming
- **THEN** el campo `detail` del evento `error` no contiene el mensaje original del proveedor, identificadores de organización, secretos ni fragmentos de la petición

#### Scenario: Texto parcial no se cachea

- **WHEN** un stream termina con evento `error` después de varios eventos `delta`
- **THEN** el texto parcial no se almacena y una petición idéntica posterior no se sirve desde el cache

### Requirement: Contexto CAG consultable

El servicio DEBE (MUST) exponer `GET /api/v1/context` sin cuerpo de petición y devolver el system prompt activo y la lista de ejemplos estáticos que alimentan el CAG. La respuesta DEBE incluir la cabecera `X-Request-ID` generada por el servicio. Este endpoint NO DEBE (MUST NOT) invocar al proveedor LLM, consumir el límite de concurrencia, consultar la caché ni incluir claves, transcripciones ni estimaciones de usuarios. El contenido es el mismo que usa el endpoint de estimación, de modo que el system prompt y los ejemplos tienen una única fuente de verdad.

#### Scenario: Consulta del contexto

- **WHEN** se solicita `GET /api/v1/context`
- **THEN** responde 200 con `system_prompt` y `examples`, cada ejemplo con `meeting_summary` y `estimation`, y con `X-Request-ID`

#### Scenario: Sin efectos sobre el servicio

- **WHEN** se consulta el contexto varias veces
- **THEN** no se llama al proveedor, no se consume concurrencia, no se consulta la caché y no aparecen secretos en la respuesta

### Requirement: Duración de la estimación

El servicio DEBE (MUST) informar del tiempo total de cada estimación en el campo opcional `duration_ms`, expresado en milisegundos, tanto en la respuesta JSON de `POST /api/v1/estimate` como en el evento `done` de `POST /api/v1/estimate/stream`. El valor DEBE medirse desde el inicio de la petición e incluir la espera de concurrencia y la consulta de caché cuando ocurran. Si no se puede medir, el campo DEBE ser `null` o estar ausente, sin hacer fallar la petición. La adición del campo NO DEBE (MUST NOT) cambiar el contrato de los campos existentes.

#### Scenario: Duración en la respuesta JSON

- **WHEN** una petición válida termina con una estimación, generada o servida desde la caché
- **THEN** la respuesta incluye `duration_ms` con un valor numérico mayor o igual que cero

#### Scenario: Duración en el streaming

- **WHEN** un stream termina con un evento `done`, tanto en un miss como en un hit de caché
- **THEN** el evento `done` incluye `duration_ms` con el tiempo medido por el servicio

#### Scenario: Duración no disponible

- **WHEN** el servicio no puede medir la duración
- **THEN** `duration_ms` es `null` o no aparece, y la estimación se devuelve igualmente con éxito
