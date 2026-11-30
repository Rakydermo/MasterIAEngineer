# Spec Delta

## ADDED Requirements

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
