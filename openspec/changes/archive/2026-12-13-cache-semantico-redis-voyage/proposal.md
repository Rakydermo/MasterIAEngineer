# Proposal

## Why

El cache exacto solo devuelve una estimación cuando el texto y los parámetros son literalmente idénticos. En la práctica, el equipo de ventas reformula la misma intención quince veces —en inglés, en español, con sinónimos— y cada reformulación paga una llamada al LLM de 3 a 5 segundos. Sustituimos esa capa por un cache semántico sobre Redis con vectores, que reconoce intenciones equivalentes y sirve la respuesta derivada sin invocar al proveedor.

La decisión es adaptar el patrón al servicio existente, no reproducir el código del bloque: se mantiene la abstracción de `litellm`, el orden de guardrails, la prohibición de exponer contenido en logs y el contrato HTTP actual.

## What Changes

- **BREAKING**: el cache exacto se sustituye por un cache semántico. Un hit se decide por similitud de embeddings dentro de un bucket de parámetros, no por igualdad de texto. Las entradas escritas con la clave exacta anterior quedan inalcanzables.
- **BREAKING**: con `CACHE_ENABLED=true` el arranque exige `VOYAGE_API_KEY` y un Redis con búsqueda vectorial (Redis 8+ o Redis Cloud). `docker-compose.yml` deja de usar `redis:7-alpine`.
- Añadir `EMBEDDING_MODEL` con prefijo de proveedor obligatorio (`voyage/voyage-4-lite`, 1024 dimensiones) y validación de clave separada de la de `LLM_MODEL`.
- Integrar `redisvl.extensions.cache.llm.SemanticCache` con un `CustomVectorizer` que delega en `litellm.embedding`, de modo que el servicio no construya un cliente directo de Voyage.
- Componer la entrada: bucket determinista con la versión del prompt, del esquema de resultado, de la política de guardrails, de los despliegues y de los parámetros tipados; vector de `description`. Un cambio de cualquiera de esas versiones deja las entradas anteriores inalcanzables.
- Exponer el umbral como configuración (`distance_threshold` de Redis en distancia coseno; 0.08 equivale a similitud 0.92) y el TTL con `refresh_ttl_on_hit=False` para conservar el vencimiento fijo actual.
- Mantener el orden del pipeline: input guardrails antes del lookup; escritura solo después de la validación estructurada, de los guardrails de salida y de un `finish_reason` no truncado. Un fallo del embedding o de Redis degrada a miss con aviso, sin fallar la petición.
- Arrancar en modo `log_only`: calcular embedding y lookup, registrar score y vecino, pero servir siempre desde el proveedor hasta calibrar el umbral. El modo `enforce` se activa por configuración.
- Registrar en el log el score, el bucket, el hash de la descripción y un identificador opaco del vecino. No registrar la descripción literal ni el resultado. No añadir `cached` a la respuesta HTTP; el streaming conserva `meta.cache_hit`.
- Reescribir los tests del cache con un vectorizer falso y un backend sin red; ajustar los mocks de JSON y streaming.

No se incluye: campo `cached` en el endpoint JSON, reintentos con mensajes de corrección, cambios en el esquema de salida ni en la taxonomía de errores, y ninguna edición de los dos changes activos sobre coherencia de totales.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `llm-abstraction`: sustituir el requisito «Cache exacto de estimaciones» por un requisito de cache semántico con bucket determinista, umbral y TTL; ajustar los requisitos de hit sin coste, degradación ante fallo, aislamiento por política de guardrails, trazabilidad y validación de configuración para incluir el proveedor de embeddings.
- `estimations`: modificar «Sin persistencia ni retrieval (CAG)» para permitir que la descripción se persista como prompt del índice vectorial con TTL, sin convertirse en contexto del prompt; ajustar los escenarios de respuesta cacheada y de versión del prompt observable. El contrato HTTP no gana campos nuevos.

## Impact

- Código: `estimador-cag/app/config.py`, nuevo módulo de embeddings, `app/services/cache.py`, `app/services/llm_service.py` y `app/routers/estimations.py` (el preflight del stream también consulta el cache).
- Dependencias y despliegue: `pyproject.toml` añade `redisvl`; `.env.example` documenta `EMBEDDING_MODEL`, `VOYAGE_API_KEY`, umbral, modo y timeout; `docker-compose.yml` cambia la imagen de Redis y reenvía la clave de Voyage; `README.md` actualiza la tabla de configuración.
- API: sin cambios en el cuerpo de `/estimate`, `/estimate/stream` ni en `X-Request-ID`. Cambia el comportamiento observable: dos descripciones distintas pueden compartir respuesta si superan el umbral dentro del mismo bucket.
- Infra: Redis 8+ con búsqueda vectorial integrada; Redis 7 sin módulo RediSearch no es suficiente.
- Logs: nuevos campos de similitud y bucket; el resto de la taxonomía y de la huella del prompt se conserva.
- Tests: reescritura de `tests/test_cache.py`, nuevos tests de embedding y umbral, y actualización de `tests/conftest.py`, `test_llm_service.py`, `test_streaming.py` y `test_estimate.py`.
- Solapamiento: existen dos changes activos sobre coherencia de totales que también tocan `llm_service.py`. Antes de archivar cualquiera hay que decidir cuál se sincroniza a las specs canónicas.
