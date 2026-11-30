# Design

## Context

Ver `proposal.md` para la motivación y `specs/` para el contrato. El punto de partida real:

- `generate_estimation()` construye `messages`, adquiere el `BoundedSemaphore` con `acquire(blocking=False)` y llama a `_call_router()`, que usa el `Router` con el alias `estimator` y `max_tokens=MAX_TOKENS`.
- El endpoint es `def` y corre en el threadpool de FastAPI, así que el servicio se ejecuta en varios hilos dentro del mismo proceso.
- `build_system_prompt()` es determinista: depende solo de `ESTIMATION_EXAMPLES`, y contiene tanto los ejemplos CAG como las tarifas (62,50 EUR/h y 50 EUR/h).
- La respuesta se normaliza en `_normalize_response()` a `{estimation, model, provider, usage}`.
- `temperature` no se envía hoy: se usa el default del proveedor (1.0).
- No existe cliente de Redis ni dependencia `redis` en `pyproject.toml`.

## Goals / Non-Goals

**Goals:**

- Reutilizar la estimación ante una petición idéntica, sin invocar al proveedor.
- Que un hit sea indistinguible de un miss en contenido: `temperature=0`.
- Que el cache no pueda degradar la disponibilidad ni la latencia del endpoint.
- Que la invalidación sea automática al cambiar el prompt, los ejemplos o los despliegues.

**Non-Goals:**

- Cache semántico, embeddings o búsqueda por similitud.
- Cache de proveedor (prompt caching) y cache de LiteLLM (`cache_responses=True`).
- Persistencia de transcripciones, historial o métricas en un backend nuevo.
- Single-flight o deduplicación de peticiones concurrentes idénticas.

## Decisions

### D1. `temperature=0` explícita

Se añade `temperature=0` a la llamada y a la clave. Alternativa descartada: dejarla en el default y aceptar que un hit devuelva una muestra distinta de la que generaría un miss; eso convierte el cache en un cambio de comportamiento, no en una optimización.

Un efecto secundario buscado: la estimación pasa a ser repetible, que es lo deseable en una tarea determinista.

### D2. La clave se deriva de la llamada, no de campos elegidos a mano

Se hashea un JSON canónico (`sort_keys=True`) con:

```
{
  "v": 1,                       # versión del payload y del esquema almacenado
  "messages": [...],            # system prompt completo + transcripción normalizada
  "max_tokens": 4000,
  "temperature": 0,
  "deployments": [              # lista ordenada, primario + fallback
    "anthropic/claude-haiku-4-5",
    "openai/gpt-4o-mini"
  ]
}
```

Se hashea el payload real que se envía al proveedor, más lo que queda fuera de él y también cambia la respuesta (`deployments`). Así, un parámetro nuevo en `messages` entra en la clave sin tocar el código del cache. El alias `estimator` no vale: el Router puede responder con el primario o el fallback y la entrada debe declarar con qué despliegue se generó.

Alternativa descartada: `hash(prompt + model + system_prompt)`. Omite `max_tokens`, la lista de despliegues y la temperatura, y sirve respuestas generadas por el fallback como si fueran del primario.

### D3. Normalización única

`normalize_transcription()` hace `strip()` y colapsa secuencias de espacios en blanco a un solo espacio. El texto normalizado se usa **a la vez** para la clave y para `messages`. Alternativa descartada: normalizar solo la clave y enviar el texto crudo; dos textos distintos compartirían clave y el segundo recibiría la respuesta del primero.

No se tocan mayúsculas ni puntuación: eso ya es semántica y pertenece a un futuro cache semántico.

### D4. El hit se resuelve antes del semáforo

Orden en `generate_estimation()`:

```
normalizar -> construir clave -> lookup
   hit  -> devolver (sin semáforo, sin proveedor)
   miss -> semáforo -> Router -> normalizar -> guardar -> devolver
```

Si el lookup va después del semáforo, un hit puede recibir 503 con el proveedor sano. El hueco se libera igual que hoy, en el `finally`.

El almacenamiento se hace solo tras un éxito y con la respuesta ya normalizada.

### D5. Contrato del hit

`cache_hit: true`; `usage` a ceros (`input_tokens=0`, `output_tokens=0`, `total_tokens=0`, `cost_usd=0.0`); `model` y `provider` los de la entrada almacenada, es decir, los que generaron la estimación.

Alternativa descartada: devolver el `usage` original. Miente sobre esta petición y rompe la lectura de "coste de esta llamada". El coste evitado se calcula al guardar (`cost_usd` de la entrada) y se registra solo en el log.

`cache_hit=false` en un miss. El campo se añade a `EstimationResponse`.

### D6. Redis como cliente singleton, con timeouts cortos

`redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=..., socket_timeout=...)`, instanciado una vez por proceso (mismo patrón que `_get_router()`), seguro para el threadpool porque usa pool de conexiones.

- Lectura: `get(key)`; se compara con `is not None`, no con truthiness.
- Escritura: `setex(key, ttl, json.dumps(payload))`.
- Payload versionado: `{"v": 1, "estimation": ..., "model": ..., "provider": ..., "usage": ...}`.
- Prefijo de clave: `estimation:v1:<sha256>`.
- Timeouts de 50-100 ms: un Redis remoto lento no debe consumir el presupuesto de la petición.

En el servidor Redis se asume `maxmemory-policy allkeys-lru`; el TTL no acota memoria por sí solo.

### D7. Fail-open y arranque degradado

Cualquier excepción de Redis en lookup o en guardado se captura, se registra como `cache_unavailable` y se trata como miss. Si `CACHE_ENABLED=true` y Redis no responde al arrancar, la app arranca con un warning y el cache queda inoperativo; no se impide el arranque.

Alternativa descartada: fallar el arranque sin Redis. Convierte una optimización en un punto único de fallo.

### D8. TTL por memoria, no por frescura

La transcripción es inmutable y cualquier cambio del prompt o de los despliegues cambia la clave, así que el TTL no protege de respuestas obsoletas: acota memoria. Valor por defecto 86400 s (24 h), configurable. Las entradas huérfanas tras un cambio de prompt expiran solas.

Alternativa descartada: invalidación por evento borrando por prefijo. Requiere `SCAN`/`KEYS` y no aporta corrección sobre el content-addressing.

### D9. Configuración

```
CACHE_ENABLED=false      # por defecto: el comportamiento actual no cambia
REDIS_URL=redis://localhost:6379/0
CACHE_TTL_S=86400        # > 0
CACHE_TIMEOUT_MS=100     # > 0, aplicado a connect y socket
```

`CACHE_TTL_S` y `CACHE_TIMEOUT_MS` se validan como positivos, igual que el resto de presupuestos. `CACHE_ENABLED=false` permite desplegar el código sin infraestructura y activarlo después.

### D10. Interfaz de cache inyectable

Un módulo `app/services/cache.py` con una interfaz mínima (`get`, `set`) y dos implementaciones: la de Redis y una en memoria para tests. `generate_estimation()` recibe el cache por una función de acceso (`_get_cache()`) que los tests pueden monkeypatchear, como ya se hace con `_get_router()`. Los tests no requieren un Redis real ni red.

### D11. Se descarta el cache de LiteLLM

`cache_responses=True` con `litellm.cache = Cache(...)` cachea la respuesta cruda y no permite controlar el `usage` de un hit, el fail-open ni la composición de la clave con la lista de despliegues. El contrato de respuesta exige ese control, así que se implementa en la capa de servicio.

## Risks / Trade-offs

- **Dos peticiones idénticas simultáneas hacen dos llamadas** → limitación aceptada; el single-flight añadiría bloqueo y no es necesario para el volumen actual.
- **Redis guarda respuestas con datos de negocio en reposo** → contenido ya generado, no transcripciones; TTL corto y Redis no expuesto fuera de la red del servicio.
- **El hash de la transcripción es un identificador estable** → con API sin autenticar, el tiempo de respuesta revela si una transcripción ya se procesó; riesgo bajo, se documenta.
- **Entradas huérfanas tras cambiar el prompt** → solo ocupan memoria hasta el TTL o la evicción LRU; no afectan a la corrección.
- **`build_system_prompt()` debe seguir siendo determinista** → si alguien introduce una fecha o un orden no estable, las claves cambian en cada petición y el cache deja de acertar sin fallar; se cubre con un test que compara dos construcciones.
- **Redis no disponible** → se pierde el ahorro, no el servicio; se registra el aviso para que sea visible.

## Migration Plan

1. Desplegar con `CACHE_ENABLED=false` y la dependencia `redis` instalada. Sin cambio de comportamiento.
2. Levantar Redis con `allkeys-lru` y verificar conectividad desde el servicio.
3. Activar `CACHE_ENABLED=true` y observar en el log `cache_hit` y `cost_avoided_usd`.
4. Rollback: `CACHE_ENABLED=false` y reinicio. No hay migración de datos que revertir.

## Open Questions

Ninguna que afecte a specs, enfoque o desglose de tareas. El tamaño del prompt (~1.500 tokens) y la conveniencia de prompt caching del proveedor se evalúan en otro cambio, no aquí.
