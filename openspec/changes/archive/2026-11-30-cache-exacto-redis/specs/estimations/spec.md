# Spec Delta

## MODIFIED Requirements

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

### Requirement: Sin persistencia ni retrieval (CAG)

El servicio DEBE (MUST) no guardar transcripciones ni historial de peticiones, y no DEBE consultar fuentes externas para construir el contexto. El contexto DEBE limitarse a los ejemplos estáticos incluidos en el prompt. El servicio PUEDE (MAY) cachear estimaciones ya generadas y servirlas ante una petición idéntica; esa cache no es una fuente de contexto y no modifica los ejemplos que alimentan el prompt.

#### Scenario: Peticiones independientes

- **WHEN** se envían dos estimaciones con transcripciones distintas
- **THEN** la segunda se genera con el mismo contexto estático que la primera, sin depender de ella, y la transcripción no se persiste

#### Scenario: El cache no es retrieval

- **WHEN** una petición se resuelve desde el cache
- **THEN** la respuesta no incorpora contexto adicional: es la estimación previamente generada con el mismo prompt estático
