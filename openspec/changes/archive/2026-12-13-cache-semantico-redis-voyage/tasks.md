# Tasks

## 1. Dependencias, configuración y despliegue

- [x] 1.1 Añadir `redisvl` a `pyproject.toml` y sincronizar el lock; verificar que `uv run python -c "import redisvl"` termina sin error desde `estimador-cag/`.
- [x] 1.2 Añadir a `Settings` los campos `VOYAGE_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_TIMEOUT_S`, `SEMANTIC_CACHE_MODE`, `SEMANTIC_CACHE_DISTANCE_THRESHOLD` y `SEMANTIC_CACHE_TOP_K`, con validación de arranque separada de `LLM_MODEL`; verificar que `uv run pytest tests/test_config.py` pasa, incluidos los casos de prefijo ausente, clave faltante, umbral inválido y timeout no positivo.
- [x] 1.3 Documentar las variables nuevas en `.env.example` y `README.md`; verificar que la tabla de configuración del README incluye modelo, clave, modo, umbral y timeout de embeddings, sin claves reales.
- [x] 1.4 Cambiar `docker-compose.yml` a una imagen de Redis 8+ y reenviar `VOYAGE_API_KEY` y `EMBEDDING_MODEL`; verificar que el archivo declara Redis 8+, que el servicio `app` recibe ambas variables y que `LLM_PROVIDER` sigue sin consumirse.

## 2. Capa de embeddings

- [x] 2.1 Crear `app/services/embeddings.py` con una función que llame a `litellm.embedding(model=EMBEDDING_MODEL, input=[description])`, aplique `EMBEDDING_TIMEOUT_S` y devuelva `list[float]` de longitud 1024; verificar con un test que simula `litellm.embedding` que el vector se devuelve y que una longitud distinta se rechaza con error explícito.
- [x] 2.2 Verificar el comportamiento de `input_type` de Voyage con un test que inspecciona los kwargs enviados a `litellm.embedding`; verificar que el test documenta si se reenvía `document`/`query` o si se usa el valor por defecto del modelo.
- [x] 2.3 Crear un `CustomVectorizer` de RedisVL que envuelva la función anterior y un vectorizador falso determinista para tests; verificar que ambos producen vectores de la misma dimensión y que el falso no hace red.

## 3. Store semántico

- [x] 3.1 Definir en `app/services/cache.py` un puerto con `lookup(description, bucket)` y `store(description, bucket, payload)`, devolviendo similitud e identificador opaco del vecino; verificar con tests de tipo que la interfaz expone esos métodos y que el payload no incluye la descripción literal.
- [x] 3.2 Construir el bucket a partir de `canonical_request` sin `messages`, más los tres enums tipados y el identificador del modelo de embeddings con su dimensión; verificar con tests que cambios de prompt, esquema, política de guardrails, despliegues, enums o modelo de embeddings producen buckets distintos, mientras que diferencias de espacios en `description` no alteran el bucket.
- [x] 3.3 Implementar el backend Redis con `SemanticCache`, `filterable_fields` de tipo `tag`, `distance_threshold`, `ttl` desde `CACHE_TTL_S` y `refresh_ttl_on_hit=False`; verificar con un doble de prueba que `check` usa el filtro del bucket, que `store` recibe la descripción como prompt y que el TTL no se refresca en un hit.
- [x] 3.4 Implementar el backend `memory` con coseno en proceso para tests; verificar que hit, miss y caducidad funcionan sin Redis ni red.
- [x] 3.5 Envolver embedding y store con fail-open que registra avisos y devuelve miss; verificar con tests que una excepción y un timeout de cualquiera de los dos no hacen fallar la petición y emiten `cache_unavailable` o el evento equivalente.

## 4. Integración en el pipeline

- [x] 4.1 Sustituir en `generate_estimation` la consulta de clave exacta por bucket + embedding + `lookup`, conservando input guardrails antes del lookup y el semáforo solo en miss; verificar con tests que un hit no invoca al proveedor, no consume plaza y devuelve `usage` a cero con `cache_hit=true`.
- [x] 4.2 Mover la escritura al punto posterior a la validación estructurada, los guardrails de salida y la comprobación de `finish_reason`; verificar con tests que un resultado rechazado, truncado o con error de stream no se almacena.
- [x] 4.3 Aplicar la misma sustitución en `stream_preflight` y `open_estimation_stream`; verificar con tests que un hit emite `meta` con `cache_hit=true` y `done` con la versión de la entrada, sin abrir proveedor ni consumir semáforo, y que un miss mantiene el orden actual de eventos.
- [x] 4.4 Implementar los modos `log_only` y `enforce`; verificar con tests que en `log_only` se computa y registra el score pero siempre se llama al proveedor, y que en `enforce` un hit sobre el umbral bypassa la llamada.
- [x] 4.5 Añadir a los logs de hit y de cierre el bucket, la similitud y un identificador opaco del vecino, sin descripción ni resultado literales; verificar con `capture_logs` que esos campos aparecen y que la descripción y el resumen no aparecen en ningún evento.
- [x] 4.6 Conservar `prompt_version` y `result_schema_version` de la entrada cacheada tanto en JSON como en SSE; verificar con tests que un hit informa la versión almacenada y no una versión calculada en la petición actual.

## 5. Tests y calidad

- [x] 5.1 Reescribir `tests/test_cache.py` para los comportamientos semánticos: hit por reformulación, hit entre idiomas, miss por umbral, miss por bucket, caducidad, cambio de modelo de embeddings y aislamiento por contrato; verificar que `uv run pytest tests/test_cache.py` pasa sin red.
- [x] 5.2 Actualizar `tests/conftest.py`, `test_llm_service.py`, `test_streaming.py` y `test_estimate.py` para inyectar el embedding y el store falsos; verificar que la suite completa pasa con `CACHE_ENABLED=false` por defecto.
- [x] 5.3 Añadir tests de configuración y degradación para clave de Voyage ausente, embedding lento, embedding caído y Redis caído; verificar que cada caso termina en miss con aviso y sin error HTTP.
- [x] 5.4 Ejecutar `uv run ruff check .` desde `estimador-cag/`; verificar que no hay errores de lint en los módulos nuevos y modificados.

## 6. Verificación final

- [x] 6.1 Ejecutar `uv run pytest` y `uv run ruff check .` desde `estimador-cag/`; verificar que ambos comandos terminan con éxito y que ningún test requiere Redis, Voyage ni red.
- [x] 6.2 Ejecutar `openspec validate --all` desde la raíz; verificar que el change y las specs canónicas validan sin errores.
- [x] 6.3 Revisar que el contrato HTTP no ganó campos nuevos y que `meta.cache_hit` sigue presente en SSE; verificar con los tests de contrato existentes y con la spec `estimations`.
