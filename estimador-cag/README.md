# Estimador CAG

API FastAPI que recibe la transcripción de una reunión y devuelve una estimación de software generada por un LLM. Usa arquitectura CAG (Cache-Augmented Generation): sin base de datos, sin retrieval y sin persistir transcripciones; el contexto son ejemplos estáticos incluidos en el prompt. Opcionalmente cachea las estimaciones ya generadas para servirlas ante una petición idéntica.

La invocación al proveedor pasa por `litellm.Router` bajo un nombre lógico de modelo (`estimator`), con failover ordenado, tiempo acotado por intento y concurrencia limitada.

## Requisitos

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- Una API key por cada proveedor que aparezca en `LLM_MODEL` o `LLM_FALLBACK_MODEL`

## Puesta en marcha

1. Instala dependencias (incluye el grupo de desarrollo):

   ```bash
   uv sync --group dev
   ```

2. Crea el fichero de entorno:

   ```bash
   cp .env.example .env
   ```

3. Rellena `ANTHROPIC_API_KEY` y/o `OPENAI_API_KEY` en `.env` y ajusta `LLM_MODEL`.

4. Arranca el servidor:

   ```bash
   uv run uvicorn app.main:app --reload
   ```

La documentación interactiva queda en `http://127.0.0.1:8000/docs`.

## Variables de entorno

| Variable | Obligatoria | Por defecto | Descripción |
|---|---|---|---|
| `LLM_MODEL` | no | `anthropic/claude-haiku-4-5` | Modelo principal con prefijo de proveedor obligatorio: `anthropic/...` u `openai/...` |
| `LLM_FALLBACK_MODEL` | no | vacío | Modelo de respaldo, mismo formato `proveedor/modelo` |
| `ANTHROPIC_API_KEY` | si hay un modelo `anthropic/...` | — | Clave de Anthropic |
| `OPENAI_API_KEY` | si hay un modelo `openai/...` | — | Clave de OpenAI |
| `LLM_CONNECT_TIMEOUT_S` | no | `5` | Timeout de conexión por intento |
| `LLM_READ_TIMEOUT_S` | no | `120` | Timeout de lectura por intento |
| `LLM_WRITE_TIMEOUT_S` | no | `10` | Timeout de escritura por intento |
| `LLM_POOL_TIMEOUT_S` | no | `5` | Timeout de espera de conexión del pool |
| `LLM_MAX_RETRIES` | no | `0` | Reintentos contra el mismo despliegue; con `0` el fallback es el reintento |
| `LLM_MAX_CONCURRENCY` | no | `8` | Llamadas simultáneas al proveedor; al superarlo se responde `503` |
| `LLM_STREAM_MAX_DURATION_S` | no | `LLM_READ_TIMEOUT_S * (despliegues + reintentos)` | Presupuesto total de una petición en streaming; debe ser `> 0` |
| `CACHE_ENABLED` | no | `false` | Activa el cache exacto de estimaciones |
| `CACHE_BACKEND` | no | `redis` | `redis` (compartido entre procesos) o `memory` (local al proceso, sin Redis) |
| `REDIS_URL` | no | `redis://localhost:6379/0` | Conexión a Redis cuando el cache está activo |
| `CACHE_TTL_S` | no | `86400` | Vida de cada entrada del cache, en segundos |
| `CACHE_TIMEOUT_MS` | no | `100` | Tiempo máximo de acceso a Redis; al superarlo se actúa como miss |
| `APP_ENV` | no | `development` | `development`, `staging` o `production` |
| `LOG_LEVEL` | no | `DEBUG` | `DEBUG`, `INFO`, `WARNING` o `ERROR` |

`LLM_PROVIDER` ya no existe: el proveedor se deriva del prefijo del modelo. Un `.env` antiguo con `LLM_PROVIDER` y `LLM_MODEL` sin prefijo no arranca.

El servicio valida al arrancar el prefijo de cada modelo, la clave de cada proveedor configurado y que los timeouts, reintentos y concurrencia tengan valores válidos.

## Cache exacto

Con `CACHE_ENABLED=true` el servicio guarda cada estimación y la reutiliza cuando la petición es idéntica: misma transcripción (ignorando diferencias de espacios), mismo system prompt, mismo `max_tokens`, misma `temperature` y misma lista de despliegues. La clave es un hash de todo eso, así que cambiar los ejemplos CAG o el modelo invalida el cache automáticamente. El backend por defecto es Redis; con `CACHE_BACKEND=memory` el cache vive solo en el proceso, sin depender de Redis. `.env.example` trae el cache activado con Redis; para arrancar sin Redis pon `CACHE_ENABLED=false` o `CACHE_BACKEND=memory`.

- La llamada fija `temperature=0` para que un hit devuelva el mismo contenido que generaría un miss.
- Un hit responde `cache_hit: true` con `usage` a cero y `cost_usd: 0.0`; `model` y `provider` son los que generaron la entrada.
- Un hit no consume concurrencia: se resuelve antes del semáforo.
- Si Redis falla o supera `CACHE_TIMEOUT_MS`, el servicio registra `cache_unavailable` y continúa como un miss. Con `CACHE_ENABLED=false` (por defecto) no se consulta Redis y el arranque no depende de él.

Las entradas caducan por `CACHE_TTL_S`; el TTL acota memoria, no frescura, porque cualquier cambio que afecte a la respuesta cambia la clave. En Docker Compose, el servicio `redis` arranca con `maxmemory-policy allkeys-lru`.

Las respuestas truncadas por `max_tokens` (`finish_reason` de longitud) no se almacenan. La versión del formato de cache se elevó a `2`, así que las entradas escritas por versiones anteriores se ignoran.

## Logging y trazabilidad

`APP_ENV=production` emite JSON; el resto de entornos usa consola legible. `LOG_LEVEL` fija el umbral. Todas las líneas llevan `request_id`, el mismo valor de la cabecera `X-Request-ID`, y `timestamp`, `level` y `event`.

Eventos principales:

| Evento | Campos Relevantes |
| --- | --- |
| `request_completed` | `method`, `path`, `status_code`, `duration_ms`, `request_id` |
| `generating_estimation` / `generating_estimation_stream` | `model_alias`, `models`, `max_tokens`, `temperature`, `prompt` |
| `llm_attempt_started` | `provider`, `model`, `deployment`, `retries`, `fallbacks` |
| `llm_response_received` | `provider`, `model`, tokens, `cost_usd`, `finish_reason` |
| `estimation_completed` | `outcome`, `cache_hit`, `duration_ms`, `cache_lookup_ms`, `provider_ms`, tokens, `cost_usd`, `finish_reason`, `complete`, `deployment`, `retries`, `fallback` |
| `estimation_failed` | `error_type`, `error`, `provider`, `model`, `deployment`, latencias |
| `estimation_completed` en hit | `cache_hit=true`, `cost_avoided_usd`, `cache_lookup_ms`, sin `provider_ms` |

El campo `prompt` es una huella: roles, longitudes de mensaje, `sha256` del contenido normalizado y versión del system prompt. La transcripción y la estimación **no se escriben en el log**; los logs son datos, no almacenamiento de conversaciones. Los errores de cálculo de coste registran solo el tipo de excepción, porque el mensaje original puede incluir la respuesta literal.

`fallback=true` indica que el despliegue principal falló y respondió otro; `retries` acumula los reintentos de la petición. Si no puede resolverse qué despliegue produjo un fallo, `provider`, `model` y `deployment` valen `unknown`.

## Endpoints

Toda respuesta incluye la cabecera `X-Request-ID`, un identificador generado por el servicio y presente en todas las líneas de log de esa petición. El identificador enviado por el cliente se ignora.

### `GET /health`

```bash
curl http://127.0.0.1:8000/health
```

```json
{"status": "healthy", "version": "0.1.0", "environment": "development"}
```

### `GET /api/v1/context`

Devuelve el system prompt activo y los ejemplos estáticos que alimentan el CAG, en solo lectura. No invoca al proveedor, no consume el límite de concurrencia y no consulta la caché.

```bash
curl http://127.0.0.1:8000/api/v1/context
```

```json
{
  "system_prompt": "You are a senior software consultant ...",
  "examples": [
    {"meeting_summary": "Reunión de ejemplo ...", "estimation": "## Estimación de ejemplo ..."}
  ]
}
```

### `POST /api/v1/estimate`

```bash
curl -X POST http://127.0.0.1:8000/api/v1/estimate \
  -H "Content-Type: application/json" \
  -d '{"transcription": "Reunión: el cliente necesita una plataforma web de inventario con alertas de reposición y panel de métricas."}'
```

La transcripción debe tener entre 50 y 50.000 caracteres y contener al menos un carácter no blanco. La respuesta incluye `estimation` (markdown), `model` (modelo físico que respondió), `provider`, `cache_hit` (si se sirvió desde el cache), `duration_ms` (tiempo total en milisegundos, o `null`) y `usage` con los tokens de entrada, salida y total, más `cost_usd`, el coste estimado en USD de esa llamada (`null` si el modelo no está en la tabla de precios).

```json
{
  "estimation": "## Plataforma de inventario\n\n| Tarea | Horas | Coste (EUR) |\n...",
  "model": "claude-haiku-4-5-20251001",
  "provider": "anthropic",
  "usage": {
    "input_tokens": 1754,
    "output_tokens": 959,
    "total_tokens": 2713,
    "cost_usd": 0.006555
  },
  "cache_hit": false,
  "duration_ms": 18.4
}
```

En un hit, `usage` llega a cero (`input_tokens`, `output_tokens`, `total_tokens` y `cost_usd: 0.0`) porque esa petición no consumió tokens.

### `POST /api/v1/estimate/stream`

Entrega la misma estimación de forma progresiva con `Content-Type: text/event-stream`. El cuerpo es el mismo JSON que en `/api/v1/estimate`. Los eventos, en orden, son:

| Evento | `data` | Cuándo |
|---|---|---|
| `meta` | `{"cache_hit": false}` (o `true`) | Siempre, antes de cualquier texto |
| `delta` | fragmento de markdown en texto plano | A medida que el proveedor genera tokens |
| `done` | `model`, `provider`, `usage`, `cache_hit`, `duration_ms` | Al terminar correctamente |
| `error` | `code`, `detail`, `request_id` | Solo si el proveedor falla después del primer `delta` |

`EventSource` no es válido aquí: solo hace GET y no puede enviar la transcripción en el cuerpo. Usa `fetch` con `ReadableStream`:

```javascript
const response = await fetch('/api/v1/estimate/stream', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ transcription }),
});
if (!response.ok) {
  const problem = await response.json();
  throw new Error(problem.detail);
}

const reader = response.body.getReader();
const decoder = new TextDecoder();
let buffer = '';
let estimation = '';

while (true) {
  const { value, done } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });

  let boundary;
  while ((boundary = buffer.indexOf('\n\n')) !== -1) {
    const frame = buffer.slice(0, boundary);
    buffer = buffer.slice(boundary + 2);

    let event = 'message';
    const lines = [];
    for (const line of frame.split('\n')) {
      if (line.startsWith('event: ')) event = line.slice(7);
      else if (line.startsWith('data: ')) lines.push(line.slice(6));
    }
    const payload = lines.join('\n');

    if (event === 'meta' || event === 'done' || event === 'error') {
      const data = JSON.parse(payload);
      if (event === 'error') throw new Error(data.detail);
    } else if (event === 'delta') {
      estimation += payload;
    }
  }
}
```

Antes del primer evento, los fallos siguen siendo HTTP normales (422, 503 con `Retry-After`, 504, 502 o 500). Después, el status ya no puede cambiar y el fallo llega como evento `error`; el texto parcial no se cachea. No se emiten los campos SSE `id` ni `retry`: el servicio es stateless y no puede reanudar un stream.

### Errores

El campo `detail` es un mensaje fijo: nunca incluye el texto original del proveedor, secretos ni fragmentos de la petición. El detalle completo queda en el log, junto con `X-Request-ID`, proveedor y modelo.

| Código | Causa | `Retry-After` |
|---|---|---|
| `422` | Cuerpo inválido o transcripción fuera de rango | no |
| `500` | Credenciales o configuración rechazadas, o fallo no clasificado | no |
| `502` | El proveedor falla o no se puede conectar | no |
| `503` | El proveedor limita la tasa o se agota la concurrencia local | sí, `5` |
| `504` | El proveedor no responde dentro del presupuesto de tiempo | no |

## Interfaz Streamlit

`streamlit_app.py` es el entry point de la interfaz; `frontend/app.py` sigue siendo válido y ambos llaman a la misma función `render()`. La UI consume el servicio por HTTP: no importa `app/`, no comparte estado y no envía el historial visible al modelo, porque el servicio es CAG y solo acepta `transcription`.

```bash
uv sync --group ui
# Terminal 1: servicio
uv run uvicorn app.main:app --reload
# Terminal 2: interfaz
uv run --group ui streamlit run streamlit_app.py
```

La URL base se lee de `UI_API_BASE_URL` (por defecto `http://127.0.0.1:8000`) y el timeout de lectura de `UI_TIMEOUT_S` (por defecto `300`, holgado para un stream completo).

La transcripción se introduce con `st.chat_input` y el historial conserva los turnos `user` y `assistant`. La barra lateral muestra, en solo lectura, el system prompt y los ejemplos obtenidos de `GET /api/v1/context`, y las métricas de la última llamada (modelo, tokens de entrada/salida y tiempo). Si el contexto no está disponible, la interfaz lo indica sin bloquear los envíos.

La barra lateral permite elegir `SSE` (por defecto) o `JSON`. Con `SSE` el markdown aparece fragmento a fragmento; en un acierto de caché llega de una vez, sin simular escritura progresiva. Bajo cada estimación se muestran:

- `HIT` o `MISS` según `cache_hit`, nunca la clave interna de caché.
- Proveedor, modelo, tokens de entrada y salida, `cost_usd` (o «no disponible» si es nulo) y `request_id`.
- En un hit, `usage` a cero. Un error durante el stream deja el texto parcial marcado como incompleto y no lo añade al historial.

«Repetir idéntica» reenvía la última transcripción para provocar un hit; la barra lateral acumula peticiones, aciertos, tokens y coste de la sesión. El markdown se puede copiar y descargar como `estimacion.md`.

El botón de la esquina superior derecha abre un panel a la derecha del chat, colapsado por defecto. El panel **no lista la caché del servidor**: muestra las estimaciones completas generadas en la sesión actual del navegador, con título derivado del encabezado H2, fecha local, tokens y coste de la generación original, e identificador corto local (nunca la clave interna de caché). Se actualiza solo con completar otra estimación, sin recargar ni sondear el servicio.

Cada entrada tiene «Regenerar»: reenvía su transcripción original por el mismo endpoint SSE o JSON que esté en uso y añade la respuesta al chat como un turno nuevo. El badge de caché refleja el `cache_hit` real; si la entrada ya no está vigente, se avisa de que hubo una generación nueva. El tema oscuro con acento naranja se fija en `.streamlit/config.toml`, así que no depende del tema configurado en el navegador.

## Tests

```bash
uv run pytest
uv run --group dev --group ui pytest
uv run ruff check .
```

Los tests de la interfaz usan `AppTest` y necesitan el grupo `ui`. El resto no llama a ningún proveedor real ni necesita Redis: mockean el Router con `mock_response` para verificar el failover por `order` y usan un cache en memoria. Cubren `/health`, el contrato de estimación, la validación 422, el mapeo de errores, el semáforo, la resolución de proveedor, los logs, `X-Request-ID` y el cache exacto (hit, miss, expiración, clave y fail-open).

## Estructura

```
estimador-cag/
├── app/
│   ├── main.py          # FastAPI, CORS, middleware de request id, logging y /health
│   ├── middleware.py    # X-Request-ID por petición
│   ├── config.py        # Settings (.env)
│   ├── routers/         # /api/v1/estimate, /estimate/stream y errores HTTP
│   ├── services/        # Router de LiteLLM, semáforo, cache exacto y normalización
│   ├── schemas/         # modelos Pydantic
│   └── context/         # ejemplos few-shot (CAG)
├── streamlit_app.py     # entry point de la interfaz Streamlit
├── frontend/            # interfaz Streamlit (grupo `ui`)
├── docs/                # openapi.json exportado
├── tests/
└── pyproject.toml
```
