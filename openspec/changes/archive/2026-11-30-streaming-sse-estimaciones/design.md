# Design

## Context

`POST /api/v1/estimate` es un endpoint `def` que llama a `Router.completion` de forma síncrona en el threadpool, con un `Router` singleton, un `threading.BoundedSemaphore` fail-fast, un cache exacto opcional y una taxonomía de errores traducida a 422/503/504/502/500. La respuesta es un JSON único con `estimation`, `model`, `provider`, `usage` y `cache_hit`. Ver `proposal.md` para la motivación y los deltas de specs para el contrato observable.

Restricciones verificadas en el entorno instalado (FastAPI 0.162.5, LiteLLM 1.111.0):

- `fastapi.sse` existe: `EventSourceResponse` y `ServerSentEvent` son nativos. FastAPI añade `Cache-Control: no-cache`, `X-Accel-Buffering: no` y comentarios `: ping` cada 15 s, y acepta generadores síncronos ejecutándolos en threadpool.
- `ServerSentEvent(data="texto")` serializa el string a JSON y emite `data: "texto"` con comillas; el texto markdown debe enviarse con `raw_data`.
- En un endpoint generador, el código anterior al primer `yield` se ejecuta después de `http.response.start`. Verificado: lanzar un `HTTPException(503)` dentro del generador produce 200 con cuerpo vacío en el cliente. Los `Depends` sí se resuelven antes de abrir la respuesta: verificado 503 con `Retry-After`.
- `Router.completion(..., stream=True)` devuelve chunks con `delta.content`. `stream_options={"include_usage": True}` aporta el uso en un chunk, pero `litellm.drop_params=True` puede descartarlo en Anthropic.
- `EventSource` del navegador solo soporta GET y no permite enviar cuerpo.

## Goals / Non-Goals

**Goals:**

- Añadir un endpoint SSE que entregue el primer fragmento antes de que termine la generación, sin cambiar `/api/v1/estimate`.
- Conservar la validación, la taxonomía de errores, `X-Request-ID`, el alias lógico, el failover pre-token, el cache y el límite de concurrencia existentes.
- Definir un protocolo de eventos determinista y verificable sin red.
- Acotar la duración total del stream aunque el proveedor siga emitiendo fragmentos.

**Non-Goals:**

- Frontend Streamlit: `st.write_stream` consume el stream del SDK directamente y no pasa por FastAPI.
- WebSockets, migración a `acompletion`, reconexión o reanudación de streams, y cambio del contrato JSON existente.
- Resolver la contradicción documental entre AGENTS.md ("sin cache") y el código/specs (cache exacto opcional). Se trata aparte.

## Decisions

**1. SSE sobre `StreamingResponse` plano o WebSockets.** SSE permite separar `meta`, `delta`, `done` y `error`, conservando en `done` el mismo `model`/`provider`/`usage`/`cache_hit` del endpoint JSON. `StreamingResponse` de texto plano obligaría al cliente a adivinar dónde termina la estimación y cómo interpretar un fallo. WebSocket añade bidireccionalidad y gestión de conexiones que este caso de uso no necesita.

**2. POST con `fetch` en el cliente, sin `EventSource`.** El endpoint recibe hasta 50.000 caracteres en el cuerpo; `EventSource` no puede hacer POST y una query con la transcripción filtraría datos en logs y proxies. El cliente lee `response.body.getReader()` y parsea el formato SSE. Se documenta ese ejemplo en el README.

**3. Preflight en una dependency antes de abrir el stream.** Validación de cuerpo (Pydantic), consulta de cache y adquisición del semaphore ocurren en `Depends(...)`. Así los 422 y el 503 con `Retry-After` siguen siendo respuestas HTTP reales. Alternativa descartada: hacer las comprobaciones dentro del generador (verificado: se pierde el status) o duplicarlas en middleware.

**4. Protocolo de eventos y dato crudo.** Secuencia `meta` --> `delta`* --> `done`, o `meta` --> `error` si el fallo llega antes de cualquier fragmento. Los fragmentos van en `raw_data` para no añadir comillas JSON. `done` reutiliza los mismos nombres de campos que `EstimationResponse`. No se emiten `id` ni `retry`: el servicio es stateless y no puede honrar una reanudación. En un hit de cache se emite un único `delta` con el texto completo y `done` con uso cero; la secuencia del cliente no cambia.

**5. Frontera de error en el primer fragmento.** Antes del primer `delta`, un fallo se traduce al código HTTP habitual y el Router puede agotar el failover. Después, el único canal posible es un evento `error` con `code` estable (`timeout`, `rate_limit`, `upstream`, `capacity`, `config`), `detail` genérico y `request_id`; no se prueba otro despliegue y el texto parcial se descarta. Alternativa descartada: bufferizar los primeros N tokens para conservar failover, porque anula la reducción del tiempo hasta el primer byte. Los mensajes estables se comparten con la traducción HTTP actual para que no divergan.

**6. Presupuesto wall-clock.** Se añade `LLM_STREAM_MAX_DURATION_S` (debe ser positivo; por defecto se deriva de `LLM_READ_TIMEOUT_S * (número de despliegues + LLM_MAX_RETRIES)`). Un reloj monotónico aborta el generador al agotarse y clasifica el fallo como tiempo agotado. El timeout de lectura del proveedor no basta: limita el tiempo entre fragmentos, no el total.

**7. Vida del semaphore y del cache.** La plaza se adquiere en el preflight y se libera en un `finally` que cubre éxito, error y cancelación. El cache lookup ocurre antes de abrir el stream y un hit nunca toma plaza. El almacenamiento solo ocurre tras un `done` completo; un `error` tras fragmentos parciales no escribe en cache. Se mantiene la misma clave de cache que el endpoint JSON: el streaming es transporte, no cambia el contenido generado, y un hit se replaya como un único `delta`.

**8. Sin dependencias nuevas.** Se usan `fastapi.sse` y el `Router` existente con `stream=True`. Los modelos de evento se documentan en OpenAPI mediante la descripción del endpoint, porque `ServerSentEvent` se excluye del esquema.

## Risks / Trade-offs

- [El cliente no puede cambiar el status tras el primer byte] --> El evento `error` y su `code` forman parte del contrato; README y OpenAPI lo documentan como parte del protocolo.
- [El proveedor no entrega uso con `stream=True` si se descarta `stream_options`] --> `done` expone `cost_usd: null`, ya permitido por el contrato; se registra aviso en log.
- [Un stream gotea tokens y supera el tiempo total] --> Presupuesto wall-clock con reloj monotónico y clasificación como tiempo agotado.
- [Desconexión del cliente con generador síncrono en threadpool] --> `finally` en el generador más test explícito de cancelación; si el hilo tarda en cerrarse, la plaza se libera al finalizar la iteración.
- [El keepalive de 15 s enmascara un stream detenido] --> El reloj wall-clock, no el keepalive, define el límite real.
- [No hay reanudación de stream] --> No se emiten `id`/`retry`; el cliente debe reintentar la petición completa si quiere una nueva estimación.

## Migration Plan

El cambio es aditivo: desplegar no afecta a `/api/v1/estimate` ni a sus clientes. No hay migración de datos: el formato cacheado no cambia. Para revertir, basta con retirar la ruta `/api/v1/estimate/stream` y la configuración nueva; no hay que tocar entradas de cache existentes. Regenerar `docs/openapi.json` tras el despliegue.

## Open Questions

Ninguna que pueda diferirse sin cambiar el contrato o las tareas.
