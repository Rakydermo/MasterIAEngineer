# Design

## Context

El servicio ya tiene un pipeline estable: input guardrails, prompt Jinja2 versionado, Router de LiteLLM con failover ordenado, validación Pydantic, output guardrails y una escritura de cache condicionada a `finish_reason` no truncado. Tanto `/estimate` como `/estimate/stream` comparten esa secuencia; el preflight del stream adquiere la plaza de concurrencia después de consultar el cache. La spec `estimations` prohíbe hoy persistir `description`; este change la modifica para permitirla únicamente como prompt del índice con TTL. Ver `proposal.md` para la motivación y los deltas de spec para el contrato.

## Goals / Non-Goals

**Goals:**

- Sustituir la igualdad literal por similitud semántica dentro de un bucket determinista, sin cambiar el contrato HTTP ni el orden de guardrails.
- Mantener `litellm` como única capa de transporte hacia proveedores, incluido el embedding.
- Conservar el fail-open: caída o lentitud de Redis o del embedding degrada a miss, nunca a error de petición.
- Hacer calibrable el umbral antes de servir hits, con trazabilidad sin contenido sensible.

**Non-Goals:**

- Añadir `cached` al JSON, cambiar esquemas de salida o la taxonomía de errores.
- Introducir un modelo de corrección con feedback en los reintentos.
- Modificar los changes activos sobre coherencia de totales ni su working tree.
- Migrar a búsqueda híbrida, rerankers o un segundo proveedor de embeddings.

## Decisions

### 1. Una sola capa semántica, sin cache exacto previo

Se descarta mantener el cache exacto como primer filtro. Con una sola capa hay una única superficie de fallo, una única escritura y un único conjunto de reglas de aislamiento. El coste del embedding se paga en toda petición con cache activo, pero sustituye una llamada al LLM de varios segundos; el hit exacto queda cubierto como caso límite de similitud máxima.

Alternativas consideradas: dos capas (exacto -> semántico), rechazada por duplicar escrituras y spec; sustitución con índice propio sin RedisVL, rechazada por boilerplate innecesario.

### 2. Embeddings por LiteLLM con Voyage

`EMBEDDING_MODEL=voyage/voyage-4-lite` (1024 dimensiones) se invoca con `litellm.embedding`. La clave `VOYAGE_API_KEY` vive en `estimador-cag/.env`; `Settings` la valida solo cuando el cache está activo, con un mapping separado del de `LLM_MODEL`, porque Voyage no es un proveedor de LLM configurado para el Router.

Alternativas: OpenAI (coste y clave ya presentes, pero sin volumen gratuito preferido), Gemini (3072 dimensiones por defecto y parámetro de reducción adicional), vectorizer nativo de Voyage en RedisVL (más simple, pero acopla el store al proveedor y rompe la regla de no construir clientes directos).

### 3. RedisVL `SemanticCache` con `CustomVectorizer`

El store es `SemanticCache` con `distance_threshold` en distancia coseno de Redis [0, 2]; `0.08` equivale a similitud 0.92. El bucket se declara como `filterable_fields` de tipo `tag` y se filtra en `check` con `Tag("bucket") == bucket`. `ttl` usa `refresh_ttl_on_hit=False` para igualar el `setex` actual: el vencimiento se fija al escribir y un hit no lo extiende.

`CustomVectorizer(embed=fn)` envuelve la llamada a LiteLLM, de modo que el store no conoce al proveedor de embeddings y los tests pueden sustituir `fn` por un vectorizador determinista.

### 4. Bucket determinista

El bucket reutiliza `canonical_request` sin los mensajes renderizados y añade los tres enums tipados: `project_type`, `detail_level`, `output_format`. Incluye además parámetros de generación, deployments ordenados, versión del prompt, versión del esquema, formato de respuesta, versión de política de guardrails y el identificador del modelo de embeddings con su dimensión.

Incluir el modelo de embeddings es necesario porque un cambio de modelo o de dimensión invalida el espacio vectorial; el nuevo bucket deja las entradas antiguas inalcanzables sin borrado manual. La descripción no entra en el bucket: es precisamente la parte vectorial.

### 5. Flujo y puntos de escritura

```
 request -> input guardrails -> bucket + embed(description) -> lookup
        |                                                      |
        |                                      hit (enforce) ---+--> sirve entrada
        |                                                      |
        +--> semaphore -> Router -> validate -> output guardrails
                                      |
                                      +--> store si completo y aceptado
```

En modo `log_only` el lookup se ejecuta y se registra, pero la respuesta siempre viene del proveedor; la escritura sigue ocurriendo para acumular muestras. En `enforce`, un hit bypassa el semáforo y no registra fase de proveedor. La escritura ocurre en el mismo punto que hoy, después de los guardrails de salida y solo si el `finish_reason` no indica truncamiento.

### 6. Backend de tests

`CACHE_BACKEND=memory` sigue disponible para pruebas herméticas: implementa el mismo puerto semántico con coseno en proceso y vectores falsos. Producción usa RedisVL. `conftest.py` continúa desactivando el cache por defecto; los tests nuevos activan el modo memoria explícitamente. Ningún test requiere Redis, Voyage ni red.

### 7. Campos de configuración añadidos

`EMBEDDING_MODEL`, `EMBEDDING_TIMEOUT_S`, `SEMANTIC_CACHE_MODE` (`log_only`/`enforce`), `SEMANTIC_CACHE_DISTANCE_THRESHOLD`, `SEMANTIC_CACHE_TOP_K` y `CACHE_ENABLED` como interruptor maestro. `CACHE_TTL_S` y `CACHE_TIMEOUT_MS` se reutilizan. `docker-compose.yml` cambia a Redis 8+ y reenvía `VOYAGE_API_KEY`.

## Risks / Trade-offs

- **Falsos positivos**: descripciones que difieren en una funcionalidad material pueden superar el umbral -> arranque en `log_only`, bucket con parámetros tipados y umbral 0.08 calibrado con muestras; no se añade lógica de margen entre vecinos en esta entrega.
- **Coste fijo de embedding**: toda petición paga el embedding aunque sea miss -> timeout acotado, fail-open y cache activo solo si `CACHE_ENABLED=true`.
- **Descripción persistida**: el texto vive en Redis durante el TTL -> spec modificada explícitamente, TTL configurado y acceso al índice restringido a Redis; nunca se escribe en logs.
- **Dimensión del índice**: un vector de distinta longitud rompe el índice -> validar longitud 1024 antes de `store`/`check` y endurecer el bucket con el modelo de embeddings.
- **Redis 7 sin búsqueda vectorial**: el índice no se crea -> imagen Redis 8+ en compose y validación temprana de conexión.
- **Solapamiento con changes activos**: dos changes tocan `llm_service.py` -> este change no los edita; antes de `archive` hay que decidir cuál se sincroniza a las specs canónicas.
- **Latencia en streaming**: el embedding entra en el preflight, antes de commitear headers -> timeout propio y degradación a miss; la plaza de concurrencia no se adquiere hasta después del lookup.

## Migration Plan

1. Añadir `redisvl`, configuración y validadores; el arranque con `CACHE_ENABLED=false` queda intacto.
2. Sustituir la imagen de Redis por Redis 8+ y reenviar la clave de Voyage.
3. Desplegar con `SEMANTIC_CACHE_MODE=log_only`: se crea el índice, se calculan scores y se escriben entradas, pero no se sirven hits.
4. Revisar muestras durante uno o dos días y fijar `SEMANTIC_CACHE_DISTANCE_THRESHOLD`.
5. Cambiar a `enforce`. Rollback: volver a `log_only` o `CACHE_ENABLED=false`. Las entradas de la clave exacta anterior quedan huérfanas y desaparecen por TTL; no hace falta borrarlas.

## Open Questions

- Confirmar si `CustomVectorizer` infiere la dimensión 1024 del primer vector o requiere declararla explícitamente al crear el índice. No cambia la spec ni el enfoque; se resuelve al construir el store.
- Confirmar si `litellm.embedding` reenvía el parámetro `input_type` de Voyage (`document` al guardar, `query` al consultar). Si no se reenvía, se usa el comportamiento por defecto del modelo y se calibra el umbral con datos reales; no cambia el contrato.
