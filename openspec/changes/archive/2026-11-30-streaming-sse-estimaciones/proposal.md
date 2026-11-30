# Proposal

## Why

`POST /api/v1/estimate` entrega la estimación completa de una sola vez: el usuario ve un spinner durante 5-10 segundos sin ninguna señal de progreso y no sabe si el servicio está procesando, colgado o desconectado. Los clientes Streamlit ya resuelven esto con `st.write_stream`, pero un cliente HTTP no tiene forma de consumir la estimación mientras se genera. El streaming reduce el tiempo hasta el primer byte y permite empezar a leer el resumen antes de que termine el desglose detallado, sin cambiar el coste ni el tiempo total de generación.

## What Changes

- Añadir `POST /api/v1/estimate/stream` con Server-Sent Events (`text/event-stream`). `POST /api/v1/estimate` y su contrato JSON quedan intactos: no hay cambios rompientes.
- Definir el protocolo de eventos: `meta` (inicio y `cache_hit`), `delta` (fragmento de markdown, enviado como dato crudo), `done` (`model`, `provider`, `usage`, `cache_hit`) y `error` (código estable, mensaje genérico y `request_id`).
- Hacer la validación, la consulta de cache y la comprobación de capacidad **antes** de abrir el stream, para conservar los 422, el 503 con `Retry-After` y la cabecera `X-Request-ID` que hoy ofrece el endpoint JSON.
- Exponer la invocación en streaming en la capa de abstracción LLM, sobre el mismo `Router` de LiteLLM y el mismo alias lógico, con chunks uniformes para cualquier proveedor.
- Limitar el failover ordenado a la fase anterior al primer token. Después del primer token un fallo se notifica como evento `error`; el texto parcial no se almacena en cache ni se presenta como estimación completa.
- Acotar la duración total del stream con un presupuesto wall-clock, porque el timeout de lectura del proveedor solo limita el tiempo entre chunks.
- Mantener la plaza de concurrencia ocupada mientras dure el stream y liberarla en `finally`, también si el cliente se desconecta.
- No emitir los campos SSE `id` ni `retry`: el servicio es stateless y no puede reanudar un stream interrumpido.
- Añadir tests sin red que cubran orden de eventos, errores antes y después del primer token, hit de cache, agotamiento de capacidad, desconexión y liberación del semaphore; actualizar la documentación y el OpenAPI exportado.

## Capabilities

### New Capabilities

Ninguna: el streaming es una variante de transporte de una capacidad ya existente.

### Modified Capabilities

- `estimations`: añade el endpoint SSE y su contrato de eventos, preservando el endpoint JSON existente.
- `llm-abstraction`: añade la invocación en streaming, el límite de failover al periodo previo al primer token, el presupuesto wall-clock del stream y la duración de la plaza de concurrencia.

## Impact

- Código: `app/routers/estimations.py` (nuevo endpoint y dependency de preflight), `app/services/llm_service.py` (generador de chunks, normalización de uso y coste, frontera de error), nuevos esquemas de eventos y tests bajo `tests/`.
- Dependencias: ninguna nueva. FastAPI 0.162.5 incluye `fastapi.sse` (`EventSourceResponse`, `ServerSentEvent`) y LiteLLM 1.111.0 acepta `stream=True` en `Router.completion`.
- Clientes: `EventSource` del navegador no puede hacer POST ni enviar un cuerpo; el cliente HTTP debe usar `fetch` con `ReadableStream` y un parser SSE. `st.write_stream` de Streamlit no pasa por este endpoint.
- Contratos: `/estimate` no cambia. La taxonomía HTTP (422/503/504/502/500) y `X-Request-ID` se conservan mientras no se haya enviado el primer byte; después, los fallos se degradan a evento `error` con el mismo mensaje estable.
- Documentación: `README.md` y `docs/openapi.json`.
- Riesgo conocido: con `litellm.drop_params=True`, `stream_options={"include_usage": True}` puede descartarse en Anthropic, dejando `cost_usd: null` en el evento `done`; el contrato actual ya admite ese valor.
