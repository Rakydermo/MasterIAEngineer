# Spec Delta

## ADDED Requirements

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
