# Estimador CAG

API FastAPI que recibe una petición tipada con la descripción de un proyecto y devuelve una estimación de software generada por un LLM. El prompt es un artefacto de software: plantillas Jinja2 versionadas en `app/prompts/estimation/v1/`, renderizadas por un loader antes de llamar al proveedor. Usa arquitectura CAG (Cache-Augmented Generation): sin base de datos, sin retrieval y sin persistir descripciones; el contexto son ejemplos estáticos incluidos en la plantilla. Opcionalmente cachea las estimaciones ya generadas para servirlas ante una petición idéntica.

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

`LLM_PROVIDER` ya no existe: el proveedor se deriva del prefijo del modelo.

## Prompts versionados

`app/prompts/loader.py` expone `render_estimation_prompt(request, version="v1") -> (system, user)`. Cada versión es un directorio con `system.j2`, `user.j2` y `examples.j2`. El loader usa `StrictUndefined`, `trim_blocks=True` y `lstrip_blocks=True`: una variable ausente provoca un error explícito en lugar de renderizar una cadena vacía. `system.j2` contiene bloques condicionales según `output_format` y `detail_level`, e incluye los ejemplos con `{% include "examples.j2" %}`.

Para añadir `v2`, copia el directorio `v1`, edita las plantillas y cambia la versión por defecto en una sola línea. La versión efectiva viaja en `prompt_version`, en la huella del log y en la clave de cache, así que dos versiones no pueden compartir una respuesta cacheada. Los `.j2` se empaquetan con el servicio y se resuelven desde el paquete, no desde el directorio de trabajo.

Los tests de plantilla comprueban el compilador: rama elegida por enum, inclusión de ejemplos, fallo ante variable ausente y texto golden por versión. No comprueban que el modelo obedezca el formato ni que la estimación sea correcta.

## Cache exacto

Con `CACHE_ENABLED=true` el servicio guarda cada estimación y la reutiliza cuando la petición es idéntica: misma descripción (ignorando diferencias de espacios), mismos parámetros tipados, mismo prompt renderizado, misma versión del prompt, mismo `max_tokens`, misma `temperature` y misma lista de despliegues. La clave es un hash de todo eso, así que cambiar las plantillas o el modelo invalida el cache automáticamente. El backend por defecto es Redis; con `CACHE_BACKEND=memory` el cache vive solo en el proceso, sin depender de Redis.

- La llamada fija `temperature=0` para que un hit devuelva el mismo contenido que generaría un miss.
- Un hit no consume concurrencia: se resuelve antes del semáforo.
- Si Redis falla o supera `CACHE_TIMEOUT_MS`, el servicio registra `cache_unavailable` y continúa como un miss. Con `CACHE_ENABLED=false` (por defecto) no se consulta Redis y el arranque no depende de él.
- Las respuestas truncadas por `max_tokens` no se almacenan.
- La versión del formato de cache se elevó a `3`; las entradas de contratos anteriores se ignoran.

## Logging y trazabilidad

`APP_ENV=production` emite JSON; el resto de entornos usa consola legible. Todas las líneas llevan `request_id`, el mismo valor de la cabecera `X-Request-ID`.

| Evento | Campos relevantes |
|---|---|
| `request_completed` | `method`, `path`, `status_code`, `duration_ms`, `request_id` |
| `generating_estimation` / `generating_estimation_stream` | `model_alias`, `models`, `max_tokens`, `temperature`, `prompt` |
| `llm_attempt_started` | `provider`, `model`, `deployment`, `retries`, `fallbacks` |
| `llm_response_received` | `provider`, `model`, tokens, `cost_usd`, `finish_reason` |
| `estimation_completed` | `outcome`, `cache_hit`, `duration_ms`, `prompt_version`, tokens, `cost_usd`, `finish_reason`, `complete`, `deployment`, `retries`, `fallback` |
| `estimation_failed` | `error_type`, `error`, `provider`, `model`, `deployment`, latencias |

El campo `prompt` es una huella: roles, longitudes de mensaje, `sha256` del contenido normalizado y versión de la plantilla. La descripción y la estimación **no se escriben en el log**.

## Endpoints

Toda respuesta incluye la cabecera `X-Request-ID`, generada por el servicio. El identificador enviado por el cliente se ignora.

### `GET /health`

```bash
curl http://127.0.0.1:8000/health
```

```json
{"status": "healthy", "version": "0.1.0", "environment": "development"}
```

### `POST /api/v1/estimate`

```bash
curl -X POST http://127.0.0.1:8000/api/v1/estimate \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Plataforma web para gestionar el inventario de almacenes con alertas de reposición",
    "project_type": "web_saas",
    "detail_level": "medium",
    "output_format": "phases_table"
  }'
```

`description` tiene entre 20 y 2000 caracteres y contenido no blanco. Los enums válidos son:

- `project_type`: `mobile_app`, `web_saas`, `internal_tool`, `data_pipeline`
- `detail_level`: `summary`, `medium`, `detailed`
- `output_format`: `phases_table`, `line_items`, `narrative`

La respuesta solo contiene `text` (markdown) y `prompt_version`:

```json
{
  "text": "## Plataforma de inventario\n\n| Fase | Tareas | Horas | Coste (EUR) |\n...",
  "prompt_version": "v1"
}
```

Un cuerpo inválido devuelve 422 sin invocar al proveedor.

### `POST /api/v1/estimate/stream`

Entrega la misma estimación de forma progresiva con `Content-Type: text/event-stream`. El cuerpo es idéntico al de `/api/v1/estimate`.

| Evento | `data` | Cuándo |
|---|---|---|
| `meta` | `{"cache_hit": false}` (o `true`) | Siempre, antes de cualquier texto |
| `delta` | fragmento de markdown en texto plano | A medida que el proveedor genera tokens |
| `done` | `{"text": "...", "prompt_version": "v1"}` | Al terminar correctamente |
| `error` | `code`, `detail`, `request_id` | Solo si el proveedor falla después del primer `delta` |

`EventSource` no es válido aquí: solo hace GET y no puede enviar el cuerpo. Usa `fetch` con `ReadableStream` y parsea los campos `event:` y `data:` de cada frame. No se emiten `id` ni `retry`. Antes del primer evento los fallos son HTTP normales (422, 503 con `Retry-After`, 504, 502 o 500); después llegan como evento `error` y el texto parcial no se cachea.

### Errores

El campo `detail` es un mensaje fijo: nunca incluye el texto original del proveedor, secretos ni fragmentos de la petición.

| Código | Causa | `Retry-After` |
|---|---|---|
| `422` | Cuerpo inválido o `description` fuera de rango | no |
| `500` | Credenciales o configuración rechazadas, o fallo no clasificado | no |
| `502` | El proveedor falla o no se puede conectar | no |
| `503` | El proveedor limita la tasa o se agota la concurrencia local | sí, `5` |
| `504` | El proveedor no responde dentro del presupuesto de tiempo | no |

## Interfaz Streamlit

`streamlit_app.py` es el entry point; `frontend/app.py` sigue siendo válido y ambos llaman a la misma función `render()`. La UI consume el servicio por HTTP: no importa `app/`, no comparte estado y no envía historial al modelo.

```bash
uv sync --group ui
# Terminal 1: servicio
uv run uvicorn app.main:app --reload
# Terminal 2: interfaz
uv run --group ui streamlit run streamlit_app.py
```

La URL base se lee de `UI_API_BASE_URL` y el timeout de `UI_TIMEOUT_S`. El formulario pide la descripción y tres selectores; el envío produce una única petición JSON. La respuesta muestra el markdown y la versión del prompt. Los campos son: descripción entre 20 y 2000 caracteres, tipo de proyecto, nivel de detalle y formato de salida. Cada envío es independiente: no hay historial, panel de contexto, métricas ni repetición.

## Tests

```bash
uv run pytest
uv run --group dev --group ui pytest
uv run ruff check .
```

Los tests no llaman a proveedores reales ni necesitan Redis: mockean el Router y usan un cache en memoria. Cubren el renderizado de plantillas, el contrato tipado, la validación 422, el mapeo de errores, el semáforo, el streaming, los logs, `X-Request-ID`, el cache exacto y el formulario con `AppTest`.

## Estructura

```
estimador-cag/
├── app/
│   ├── main.py          # FastAPI, CORS, middleware de request id y /health
│   ├── middleware.py    # X-Request-ID por petición
│   ├── config.py        # Settings (.env)
│   ├── routers/         # /api/v1/estimate, /estimate/stream y errores HTTP
│   ├── services/        # Router de LiteLLM, semáforo y cache exacto
│   ├── schemas/         # modelos Pydantic
│   └── prompts/         # loader.py y plantillas .j2 por versión
├── streamlit_app.py     # entry point de la interfaz Streamlit
├── frontend/            # interfaz Streamlit (grupo `ui`)
├── docs/                # openapi.json exportado
├── tests/
└── pyproject.toml
```
