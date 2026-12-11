# estimations Specification

## Purpose
Expone una API HTTP que recibe una petición tipada con la descripción de un proyecto y sus parámetros, devuelve el texto de una estimación de software generada por un LLM junto con la versión del prompt, sin persistir datos ni recuperar contexto externo (arquitectura CAG).

## Requirements

### Requirement: Health check

El servicio DEBE (MUST) exponer `GET /health` y responder 200 con el estado, la versión y el entorno de la aplicación.

#### Scenario: Servicio operativo

- **WHEN** se solicita `GET /health`
- **THEN** responde 200 con `status: "healthy"`, `version` y `environment`

### Requirement: Estimación desde petición tipada

El servicio DEBE (MUST) aceptar `POST /api/v1/estimate` con un cuerpo JSON que contenga `description` (entre 20 y 2000 caracteres, con al menos un carácter no blanco), `project_type`, `detail_level` y `output_format`, siendo los tres últimos valores de listas cerradas, y DEBE (MUST) responder 200 con `{"text": "...", "prompt_version": "..."}`. La respuesta NO DEBE (MUST NOT) incluir campos de proveedor, modelo, uso de tokens, coste, estado de cache ni duración.

#### Scenario: Petición tipada válida

- **WHEN** se envían los cuatro campos con valores válidos
- **THEN** responde 200 con `text` y `prompt_version`, y el texto se ha generado con la plantilla de esa versión

#### Scenario: Descripción demasiado corta

- **WHEN** `description` tiene menos de 20 caracteres
- **THEN** responde 422 y no se invoca al proveedor

#### Scenario: Descripción demasiado larga

- **WHEN** `description` supera los 2000 caracteres
- **THEN** responde 422 indicando el límite y no se invoca al proveedor

#### Scenario: Descripción solo en blanco

- **WHEN** `description` contiene únicamente espacios en blanco
- **THEN** responde 422 y no se invoca al proveedor

#### Scenario: Valor de enum desconocido

- **WHEN** cualquiera de `project_type`, `detail_level` u `output_format` no pertenece a su lista cerrada
- **THEN** responde 422 y no se invoca al proveedor

#### Scenario: Campo ausente

- **WHEN** falta alguno de los cuatro campos
- **THEN** responde 422 y no se invoca al proveedor

### Requirement: Versión del prompt observable

Toda respuesta de estimación DEBE (MUST) incluir `prompt_version` con la versión de la plantilla efectivamente usada, tanto en una generación nueva como en una respuesta servida desde el cache, y la huella del prompt registrada en el log DEBE (MUST) identificar esa misma versión.

#### Scenario: Generación nueva

- **WHEN** la estimación se genera llamando al proveedor
- **THEN** `prompt_version` coincide con la versión de la plantilla renderizada y aparece en la huella del log

#### Scenario: Respuesta cacheada

- **WHEN** la estimación se sirve desde el cache
- **THEN** `prompt_version` sigue siendo la de la entrada cacheada y no se informa una versión distinta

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

El servicio DEBE (MUST) no guardar `description` ni historial de peticiones, y no DEBE (MUST NOT) consultar fuentes externas para construir el contexto. El contexto DEBE (MUST) limitarse a los ejemplos estáticos incluidos en la plantilla versionada. El servicio PUEDE (MAY) cachear estimaciones ya generadas y servirlas ante una petición idéntica; esa cache no es una fuente de contexto y no modifica los ejemplos que alimentan el prompt.

#### Scenario: Peticiones independientes

- **WHEN** se envían dos estimaciones con descripciones o parámetros distintos
- **THEN** la segunda se genera con el mismo contexto estático y la misma versión de plantilla que la primera, sin depender de ella, y `description` no se persiste

#### Scenario: El cache no es retrieval

- **WHEN** una petición se resuelve desde el cache
- **THEN** la respuesta no incorpora contexto adicional: es la estimación previamente generada con la misma plantilla versionada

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

El servicio DEBE (MUST) aceptar `POST /api/v1/estimate/stream` con el mismo cuerpo tipado y las mismas reglas de validación que `POST /api/v1/estimate`, y DEBE (MUST) responder `Content-Type: text/event-stream` cuando la petición sea válida. La respuesta DEBE (MUST) emitir, en orden, un evento `meta`, uno o más eventos `delta` con fragmentos de la estimación en markdown como dato crudo —sin comillas JSON añadidas ni escape— y un evento `done` final con `text` y `prompt_version`. Los eventos NO DEBEN (MUST NOT) incluir los campos SSE `id` ni `retry`. Toda respuesta DEBE (MUST) incluir la cabecera `X-Request-ID` generada por el servicio.

#### Scenario: Flujo completo de streaming

- **WHEN** se envía una petición tipada válida al endpoint de streaming
- **THEN** responde 200 con `Content-Type: text/event-stream`, emite `meta` antes que cualquier `delta`, emite fragmentos de texto progresivamente y cierra con un evento `done` que contiene `text` y `prompt_version`

#### Scenario: Transcripción inválida

- **WHEN** falta un campo, `description` está fuera de longitud o un enum no es válido
- **THEN** responde 422 antes de iniciar el stream, incluye `X-Request-ID` y no llama al proveedor LLM

#### Scenario: Coste no disponible en streaming

- **WHEN** el modelo que responde no figura en la tabla de precios
- **THEN** el stream termina con éxito y el evento `done` contiene `text` y `prompt_version`, sin campo de coste

#### Scenario: Estimación servida desde el cache

- **WHEN** la petición tipada coincide con una estimación cacheada vigente
- **THEN** emite `meta` con `cache_hit=true`, un único evento `delta` con la estimación completa y `done` con el mismo `text` y `prompt_version`, sin invocar al proveedor

#### Scenario: Versión en el cierre del stream

- **WHEN** el stream termina con éxito
- **THEN** el evento `done` informa la versión de la plantilla usada, tanto en generación nueva como en acierto de cache

### Requirement: Errores controlados durante el streaming

Antes de enviar el primer evento, el servicio DEBE (MUST) responder con la taxonomía HTTP del endpoint JSON: 422 por validación, 503 con `Retry-After` por capacidad agotada y 504, 502 o 500 según la clasificación del fallo del proveedor. Una vez enviado el primer evento, el servicio DEBE (MUST) notificar cualquier fallo mediante un evento `error` con un `code` estable entre `timeout`, `rate_limit`, `upstream`, `capacity` y `config`, un campo `detail` genérico y el `request_id` de la petición, y DEBE (MUST) cerrar el stream. El evento `error` NO DEBE (MUST NOT) contener el mensaje original del proveedor, secretos ni fragmentos de `description`. La estimación parcial NO DEBE (MUST NOT) presentarse como completa ni almacenarse en el cache.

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
- **THEN** el campo `detail` del evento `error` no contiene el mensaje original del proveedor, identificadores de organización, secretos ni fragmentos de `description`

#### Scenario: Texto parcial no se cachea

- **WHEN** un stream termina con evento `error` después de varios eventos `delta`
- **THEN** el texto parcial no se almacena y una petición idéntica posterior no se sirve desde el cache


