# Tasks

## 1. Configuración y contrato de eventos

- [x] 1.1 Añadir `LLM_STREAM_MAX_DURATION_S` a `app/config.py` y `.env.example`, positivo y con valor por defecto derivado de `LLM_READ_TIMEOUT_S * (despliegues + reintentos)`; verificar con un test que el valor por defecto arranca y que `0` o negativo falla con error explícito.
- [x] 1.2 Definir los payloads de `meta`, `done` y `error` y los códigos estables `timeout`, `rate_limit`, `upstream`, `capacity`, `config` reutilizando los mensajes genéricos actuales; verificar con un test que el `detail` del evento `error` coincide con el `detail` HTTP de la misma categoría.

## 2. Capa LLM en streaming

- [x] 2.1 Implementar la generación de fragmentos sobre el alias lógico con `stream=True`, extrayendo `delta.content` de forma uniforme; verificar con un `FakeRouter` de chunks que el orden de fragmentos se preserva y que el proveedor no aparece en el código de negocio.
- [x] 2.2 Normalizar el cierre del stream con `model`, `provider`, `usage` (entrada, salida, total y `cost_usd`, nullable); verificar con tests de coste conocido y desconocido que el evento `done` respeta el contrato actual.
- [x] 2.3 Aplicar el presupuesto wall-clock con reloj monotónico y clasificar su agotamiento como tiempo agotado; verificar con un test de proveedor que emite fragmentos de forma continua y supera el límite.
- [x] 2.4 Limitar el failover al periodo anterior al primer fragmento; verificar con tests de fallo del primario antes y después del primer chunk: solo el primero prueba el secundario.
- [x] 2.5 Recibir la plaza de concurrencia ya adquirida, mantenerla hasta el cierre y liberarla en `finally` en éxito, error y desconexión; verificar con tests que la plaza queda libre tras cada caso y que el texto parcial nunca se escribe en cache.

## 3. Endpoint SSE y preflight

- [x] 3.1 Crear la dependency de preflight con validación del cuerpo, consulta de cache y adquisición no bloqueante del semaphore; verificar con `TestClient` que una transcripción inválida da 422, capacidad agotada da 503 con `Retry-After`, y ambas incluyen `X-Request-ID` sin abrir el stream.
- [x] 3.2 Añadir `POST /api/v1/estimate/stream` con `EventSourceResponse`, secuencia `meta` --> `delta`* --> `done`, fragmentos en `raw_data` y sin campos `id` ni `retry`; verificar con `TestClient` que `Content-Type` es `text/event-stream`, que `meta` precede a los `delta` y que el texto del `delta` no tiene comillas JSON.
- [x] 3.3 Traducir fallos previos al primer evento a los códigos HTTP existentes y fallos posteriores al evento `error` con `code`, `detail` genérico y `request_id`; verificar con tests que tras un `delta` no se envía `done` y que el mensaje del proveedor no aparece en el evento.

## 4. Integración y regresión

- [x] 4.1 Cubrir los escenarios de los deltas de specs —hit de cache con un único `delta` y uso cero, coste no disponible, error sin filtración y texto parcial no cacheado—; verificar con `uv run pytest tests/test_streaming.py` en verde sin red.
- [x] 4.2 Comprobar que el endpoint JSON existente no cambia; verificar con `uv run pytest` completo, incluidos los tests actuales de `/api/v1/estimate`, cache y errores.
- [x] 4.3 Pasar los controles del proyecto; verificar con `uv run ruff check .` y `openspec validate --all` sin errores.

## 5. Documentación y esquema público

- [x] 5.1 Documentar en `README.md` el cliente `fetch` con `ReadableStream`, el porqué de no usar `EventSource` en POST y el manejo del evento `error`; verificar revisando el diff y que el ejemplo usa el cuerpo JSON con la transcripción.
- [x] 5.2 Regenerar `docs/openapi.json` con la nueva ruta y la descripción del protocolo de eventos; verificar que el diff incluye `/api/v1/estimate/stream` y que la respuesta declara `text/event-stream`.
