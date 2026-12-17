# Spec Delta

## MODIFIED Requirements

### Requirement: Rechazo de entrada por guardrail

El servicio DEBE (MUST) responder 400 con el código estable `input_rejected` cuando un guardrail semántico de entrada dispare en modo `enforce`, tanto en `POST /api/v1/estimate` como antes de abrir `POST /api/v1/estimate/stream`. El campo `detail` DEBE (MUST) ser genérico, e incluir las categorías estables que causaron el bloqueo en forma `category=<categoría>`, pero NO DEBE (MUST NOT) contener la descripción recibida, el valor detectado, el patrón detectado, los scores ni el resultado. El mismo `detail` DEBE (MUST) emplearse en la respuesta HTTP y en el evento `error` del streaming. La respuesta DEBE (MUST) incluir `X-Request-ID`, NO DEBE (MUST NOT) invocar al proveedor y NO DEBE (MUST NOT) escribir cache. En modo `log_only` NO DEBE (MUST NOT) rechazar la petición.

#### Scenario: Rechazo en el endpoint JSON

- **WHEN** un guardrail de entrada dispara en modo `enforce` durante una petición a `POST /api/v1/estimate`
- **THEN** responde 400 con `input_rejected`, `X-Request-ID`, un detalle genérico con las categorías que bloquearon, sin llamada al proveedor ni entrada de cache

#### Scenario: Rechazo antes del stream

- **WHEN** un guardrail de entrada dispara en modo `enforce` durante la validación previa de `POST /api/v1/estimate/stream`
- **THEN** responde 400 antes de emitir el primer evento, sin abrir el stream ni invocar al proveedor

#### Scenario: Sin filtración en el rechazo

- **WHEN** se construye la respuesta de rechazo
- **THEN** `detail` no contiene fragmentos de `description`, valores detectados, patrones detectados ni scores del guardrail

#### Scenario: Detalle idéntico en HTTP y SSE

- **WHEN** un rechazo de entrada se produce después de que el stream haya emitido su primer evento
- **THEN** el evento `error` contiene el mismo `detail` que habría devuelto la respuesta HTTP para esa misma causa

#### Scenario: Modo solo registro

- **WHEN** un guardrail de entrada dispara estando el servicio en modo `log_only`
- **THEN** la petición sigue su curso normal y solo se emite la métrica de disparo
