# Tasks

## 1. Dependencias y configuración

- [x] 1.1 Añadir el cliente `redis` con `uv add redis` desde `estimador-cag/` y verificar que `uv run python -c "import redis"` termina sin error y que `pyproject.toml` y `uv.lock` quedan actualizados
- [x] 1.2 Añadir `CACHE_ENABLED` (bool, `false`), `REDIS_URL` (str, `redis://localhost:6379/0`), `CACHE_TTL_S` (int, `gt=0`, `86400`) y `CACHE_TIMEOUT_MS` (int, `gt=0`, `100`) a `Settings` y verificar en `tests/test_config.py` que los valores por defecto cargan y que TTL o timeout no positivos hacen fallar la construcción
- [x] 1.3 Documentar las cuatro variables en `.env.example` y verificar que `uv run uvicorn app.main:app` arranca con los valores por defecto sin Redis levantado

## 2. Núcleo del cache

- [x] 2.1 Implementar `normalize_transcription()` en `app/services/cache.py` y verificar con tests que recorta extremos, colapsa espacios internos, no altera mayúsculas ni puntuación y es idempotente
- [x] 2.2 Definir la interfaz `Cache` (`get`/`set`) y `InMemoryCache` con TTL, y verificar con tests de hit, miss y expiración
- [x] 2.3 Implementar `RedisCache` con cliente singleton (`decode_responses=True`, `socket_connect_timeout` y `socket_timeout` desde `CACHE_TIMEOUT_MS`), lectura con `is not None`, escritura con `setex` y payload versionado `{"v": 1, ...}`; verificar con un doble del cliente Redis, sin red
- [x] 2.4 Añadir `_get_cache()` y `reset_cache_state()` con el mismo patrón que `_get_router()` y verificar con un test que dos llamadas devuelven la misma instancia y que el reset la descarta

## 3. Composición de la clave

- [x] 3.1 Implementar `build_cache_key(messages, max_tokens, temperature, deployments)` con JSON canónico (`sort_keys=True`) y SHA-256, y verificar con tests que es determinista y que cambia al cambiar cada uno de los cuatro argumentos
- [x] 3.2 Verificar con tests que dos transcripciones que solo difieren en espacios producen la misma clave y que dos transcripciones con contenido distinto producen claves distintas

## 4. Integración en el servicio

- [x] 4.1 Añadir `temperature=0` a la llamada de `_call_router()` y verificar con el `FakeRouter` existente que recibe `temperature=0` además de `max_tokens`
- [x] 4.2 Consultar el cache antes de adquirir el semáforo y guardar solo tras un éxito; verificar con un test que, con `LLM_MAX_CONCURRENCY=1` y el hueco ocupado, una petición que puede resolverse desde el cache responde sin 503 y sin llamar al proveedor
- [x] 4.3 Añadir `cache_hit: bool` a `EstimationResponse` y devolver `usage` a ceros y `cost_usd=0.0` en un hit; verificar con tests de esquema y del endpoint que el hit conserva `estimation`, `model` y `provider` almacenados
- [x] 4.4 Envolver lookup y guardado para que cualquier excepción del cache se registre como `cache_unavailable` y la petición continúe como miss; verificar con un cache que lanza al leer y al escribir que el endpoint responde 200 y llama al proveedor

## 5. Observabilidad

- [x] 5.1 Añadir `cache_hit`, hash corto de la clave y `cost_avoided_usd` al evento `estimation_completed`, y verificar con un test que el log del hit incluye las tres claves y el del miss incluye `cache_hit=false`

## 6. Integración y operación

- [x] 6.1 Añadir el servicio `redis` a `docker-compose.yml` con `maxmemory-policy allkeys-lru` y las variables `CACHE_*` al servicio `app`, y verificar con `docker compose config` que el fichero es válido
- [x] 6.2 Verificar con un test de extremo a extremo que dos `POST /api/v1/estimate` idénticos con el cache en memoria producen `cache_hit=false` y `cache_hit=true`, y que el proveedor recibe una sola llamada
- [x] 6.3 Documentar el cache en `README.md` (variables, activación, degradación sin Redis) y verificar que las cuatro variables aparecen
- [x] 6.4 Ejecutar `uv run pytest` y `openspec validate cache-exacto-redis --strict` y verificar que ambos terminan sin errores
