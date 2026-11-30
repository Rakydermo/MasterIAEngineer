# Proposal

## Why

Hoy dos peticiones con la misma transcripción producen dos llamadas al proveedor: se paga dos veces y se esperan dos veces los segundos de generación. La transcripción es inmutable y el contexto CAG es estático, así que la segunda respuesta no aporta nada nuevo. Un cache exacto elimina ese coste y esa latencia sin cambiar el contenido que recibe el usuario.

## What Changes

- Cache exacto de estimaciones en Redis, con clave derivada de la llamada completa: `messages` (system prompt + transcripción normalizada), `max_tokens`, `temperature` y la lista ordenada de despliegues configurados.
- Normalización de la transcripción (`strip` + colapsar espacios) antes de hashear y antes de enviarla al proveedor, para que la clave y la llamada usen el mismo texto.
- `temperature=0` explícita en la llamada, de forma que un hit y un miss devuelvan el mismo contenido y el cache sea una optimización invisible.
- La respuesta gana `cache_hit: bool`. En un hit, `usage` se devuelve a ceros (`input_tokens`, `output_tokens`, `total_tokens`, `cost_usd: 0.0`) porque esa petición no consumió tokens; `model` y `provider` son los que generaron la entrada cacheada.
- El hit se resuelve antes del semáforo: no consume capacidad del proveedor y no puede recibir un 503 con el proveedor sano.
- El cache es fail-open: si Redis falla o tarda más de lo permitido, se registra un warning y la petición sigue al proveedor.
- Configuración nueva: `CACHE_ENABLED` (por defecto `false`), `REDIS_URL`, `CACHE_TTL_S`.
- **BREAKING** en el contrato de respuesta: aparece `cache_hit` y `usage` puede venir a ceros. Se retira la garantía de que dos peticiones idénticas invocan siempre al proveedor.

## Capabilities

### New Capabilities

Ninguna. El cache es parte de la capa de abstracción LLM existente, no una capacidad nueva.

### Modified Capabilities

- `llm-abstraction`: el requirement *Registro de consumo y coste* deja de prohibir la reutilización de respuestas; se sustituye por el comportamiento del cache exacto (hit, miss, invalidación por cambio de prompt o de despliegues, fail-open, hit sin consumo de concurrencia).
- `estimations`: el requirement *Sin persistencia ni retrieval (CAG)* se precisa para distinguir "no se persisten transcripciones" de "se cachean respuestas derivadas"; el contrato de respuesta incorpora `cache_hit` y la semántica de `usage` en un hit.

## Impact

- Código: `app/services/llm_service.py` (clave, lookup, almacenamiento, `temperature`), `app/config.py` (`CACHE_ENABLED`, `REDIS_URL`, `CACHE_TTL_S`), `app/schemas/estimation.py` (`cache_hit`), nuevo `app/services/cache.py`.
- Dependencias: `redis` (cliente Python) y un servidor Redis accesible en `REDIS_URL`.
- API: `POST /api/v1/estimate` añade `cache_hit` a la respuesta. Sin cambios en la petición.
- Operación: Redis pasa a ser una dependencia opcional del servicio; su caída degrada el rendimiento, no la disponibilidad.
- Tests: hit sin llamada al proveedor, miss con una sola llamada, fail-open, composición de clave y no consumo de semáforo en hit.
