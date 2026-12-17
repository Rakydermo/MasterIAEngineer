# Spec Delta

## MODIFIED Requirements

### Requirement: Sin persistencia ni retrieval (CAG)

El servicio DEBE (MUST) no guardar historial de peticiones ni usar la descripción de una petición anterior como contexto para construir el prompt. El contexto DEBE (MUST) limitarse a los ejemplos estáticos incluidos en la plantilla versionada. El servicio PUEDE (MAY) conservar la descripción como prompt del índice de cache semántico con un tiempo de vida configurado, únicamente para localizar respuestas derivadas; ese índice NO DEBE (MUST NOT) considerarse una fuente de contexto ni modificar los ejemplos que alimentan el prompt. Toda respuesta servida desde el índice DEBE (MUST) corresponder a la versión de plantilla de la entrada y derivar de una estimación validada previamente.

#### Scenario: Peticiones independientes

- **WHEN** se envían dos estimaciones con descripciones o parámetros distintos
- **THEN** la segunda se genera con el mismo contexto estático y la misma versión de plantilla que la primera, sin usar la descripción de la primera como contexto

#### Scenario: El cache no es retrieval

- **WHEN** una petición se resuelve desde el cache semántico
- **THEN** la respuesta no incorpora contexto adicional: es la estimación previamente generada con la misma plantilla versionada

#### Scenario: Descripción con tiempo de vida acotado

- **WHEN** una entrada del índice supera el tiempo de vida configurado
- **THEN** deja de servirse y la descripción almacenada como prompt del índice deja de conservarse

## ADDED Requirements

### Requirement: Respuesta cacheada por similitud semántica

El servicio DEBE (MUST) servir una estimación cacheada cuando la petición pertenezca al mismo bucket determinista que una entrada vigente y la similitud con su descripción supere el umbral configurado, tanto en `POST /api/v1/estimate` como en `POST /api/v1/estimate/stream`. La respuesta DEBE (MUST) informar `prompt_version` de la entrada cacheada. La respuesta JSON NO DEBE (MUST NOT) incluir un campo de estado de cache. En streaming, el evento `meta` DEBE (MUST) informar `cache_hit=true` y el evento `done` DEBE (MUST) contener el resultado y la versión de la entrada, sin invocar al proveedor.

#### Scenario: Hit en el endpoint JSON

- **WHEN** una petición válida supera el umbral de similitud dentro de un bucket vigente
- **THEN** responde 200 con el resultado y la `prompt_version` de la entrada, sin campo `cached` y sin invocar al proveedor

#### Scenario: Hit en el endpoint de streaming

- **WHEN** una petición válida al endpoint de streaming supera el umbral de similitud dentro de un bucket vigente
- **THEN** emite `meta` con `cache_hit=true` y `done` con el resultado y la `prompt_version` de la entrada, sin invocar al proveedor ni emitir `delta`

#### Scenario: Miss y almacenamiento

- **WHEN** no existe una entrada suficientemente similar dentro del bucket
- **THEN** el servicio invoca al proveedor, valida el resultado y almacena la pareja descripción-respuesta para peticiones equivalentes posteriores

#### Scenario: Versión de la entrada cacheada

- **WHEN** una estimación se sirve desde el cache semántico
- **THEN** `prompt_version` es la de la entrada cacheada y no una versión distinta calculada en el momento de la petición
