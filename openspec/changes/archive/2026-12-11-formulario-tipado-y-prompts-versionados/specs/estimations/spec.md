# Spec Delta

## REMOVED Requirements

### Requirement: Estimación desde transcripción

**Reason**: La transcripción libre delega el prompting en el usuario y no permite un contrato tipado ni un prompt versionado.

**Migration**: Enviar `description`, `project_type`, `detail_level` y `output_format` según el nuevo requisito «Estimación desde petición tipada».

### Requirement: Contexto CAG consultable

**Reason**: El system prompt deja de ser un texto estático único: depende de los parámetros y de la versión de la plantilla, por lo que el endpoint no puede representar «el prompt activo» sin una petición concreta.

**Migration**: Los ejemplos viven en la plantilla incluida y la versión efectiva se informa en cada respuesta de estimación.

### Requirement: Duración de la estimación

**Reason**: `duration_ms` sale del contrato HTTP junto al resto de metadatos de la fase anterior.

**Migration**: La duración total sigue disponible en el log estructurado de la petición; el cliente no la recibe en la respuesta.

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Sin persistencia ni retrieval (CAG)

El servicio DEBE (MUST) no guardar `description` ni historial de peticiones, y no DEBE (MUST NOT) consultar fuentes externas para construir el contexto. El contexto DEBE (MUST) limitarse a los ejemplos estáticos incluidos en la plantilla versionada. El servicio PUEDE (MAY) cachear estimaciones ya generadas y servirlas ante una petición idéntica; esa cache no es una fuente de contexto y no modifica los ejemplos que alimentan el prompt.

#### Scenario: Peticiones independientes

- **WHEN** se envían dos estimaciones con descripciones o parámetros distintos
- **THEN** la segunda se genera con el mismo contexto estático y la misma versión de plantilla que la primera, sin depender de ella, y `description` no se persiste

#### Scenario: El cache no es retrieval

- **WHEN** una petición se resuelve desde el cache
- **THEN** la respuesta no incorpora contexto adicional: es la estimación previamente generada con la misma plantilla versionada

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
