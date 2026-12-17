# Estimador CAG

API FastAPI que recibe una petición tipada con la descripción de un proyecto y devuelve una estimación de software estructurada y validada generada por un LLM. El prompt es un artefacto de software: plantillas Jinja2 versionadas en `app/prompts/estimation/v3/` (versión por defecto; `v1` y `v2` se conservan), renderizadas por un loader antes de llamar al proveedor. Usa arquitectura CAG (Cache-Augmented Generation): sin base de datos, sin retrieval y sin persistir descripciones; el contexto son ejemplos estáticos incluidos en la plantilla. Opcionalmente cachea las estimaciones ya generadas para servirlas ante una petición idéntica.

La invocación al proveedor pasa por `litellm.Router` bajo un nombre lógico de modelo (`estimator`), con failover ordenado, tiempo acotado por intento y concurrencia limitada. La salida es estructurada: se pasa `response_format=EstimationResult` al Router y la respuesta se valida con el mismo modelo Pydantic, sin Instructor ni SDK de proveedor. Los límites numéricos y la coherencia de totales se comprueban en validadores locales, no en el esquema enviado al proveedor. Si un despliegue configurado no puede recibir el esquema, el arranque falla con un error explícito en lugar de degradar a texto.

Los guardrails semánticos complementan la validación sintáctica: heurísticas locales de inyección y PII antes de la cache, un backend de moderación opcional y validadores de salida antes de entregar o cachear. Arrancan en `log_only` (solo métricas); `GUARDRAILS_MODE=enforce` aplica las políticas declaradas. Un guardrail de entrada dispara `input_rejected` (400) sin invocar al proveedor; un resultado fuera de alcance se devuelve con resumen prefijado, confianza cero y fases vacías. La versión de esta política forma parte de la clave de cache.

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

El Router se construye al arrancar: si algún despliegue configurado no soporta salida estructurada, el arranque falla (`llm_router_startup_failed`) en lugar de degradar a texto en silencio.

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
| `LLM_STRUCTURED_MAX_RETRIES` | no | `1` | Reintentos acotados cuando la respuesta no supera la validación estructurada; repiten la misma petición sin mensajes de corrección. Debe ser `>= 0` |
| `LLM_MAX_CONCURRENCY` | no | `8` | Llamadas simultáneas al proveedor; al superarlo se responde `503` |
| `LLM_STREAM_MAX_DURATION_S` | no | `LLM_READ_TIMEOUT_S * (despliegues + reintentos)` | Presupuesto total de una petición en streaming; debe ser `> 0` |
| `GUARDRAILS_MODE` | no | `log_only` | `log_only` solo emite métricas; `enforce` aplica las políticas declaradas |
| `GUARDRAILS_MODERATION_BACKEND` | no | `none` | `none` (sin llamada externa) u `openai` (exige `OPENAI_API_KEY`) |
| `GUARDRAILS_MODERATION_MODEL` | no | `omni-moderation-latest` | Modelo de moderación; su versión forma parte de la clave de cache |
| `GUARDRAILS_MODERATION_SCORE_THRESHOLD` | no | `0.5` | Umbral de score por categoría, entre `0` y `1` |
| `GUARDRAILS_CONFIDENCE_MIN_PCT` | no | `30` | Confianza mínima para aceptar una estimación sin marcador de fuera de alcance |
| `CACHE_ENABLED` | no | `false` | Activa el cache semántico de estimaciones |
| `CACHE_BACKEND` | no | `redis` | `redis` (índice vectorial compartido) o `memory` (coseno local, solo tests) |
| `REDIS_URL` | no | `redis://localhost:6379/0` | Conexión a Redis 8+ con búsqueda vectorial cuando el cache está activo |
| `CACHE_TTL_S` | no | `86400` | Vida de cada entrada del índice, en segundos |
| `CACHE_TIMEOUT_MS` | no | `100` | Tiempo máximo de acceso a Redis; al superarlo se actúa como miss |
| `EMBEDDING_MODEL` | no | `voyage/voyage-4-lite` | Modelo de embeddings, con prefijo de proveedor obligatorio; produce 1024 dimensiones |
| `VOYAGE_API_KEY` | si `CACHE_ENABLED=true` | — | Clave de Voyage; se exige solo cuando el cache está activo |
| `EMBEDDING_TIMEOUT_S` | no | `10` | Tiempo máximo de la llamada de embedding; al superarlo se actúa como miss |
| `SEMANTIC_CACHE_MODE` | no | `log_only` | `log_only` calcula y registra similitud sin servir hits; `enforce` sirve hits sobre el umbral |
| `SEMANTIC_CACHE_DISTANCE_THRESHOLD` | no | `0.08` | Distancia coseno máxima de Redis [0-2]; `0.08` equivale a similitud 0.92 |
| `SEMANTIC_CACHE_TOP_K` | no | `1` | Vecinos más cercanos que se consultan por bucket |
| `APP_ENV` | no | `development` | `development`, `staging` o `production` |
| `LOG_LEVEL` | no | `DEBUG` | `DEBUG`, `INFO`, `WARNING` o `ERROR` |

`LLM_PROVIDER` ya no existe: el proveedor se deriva del prefijo del modelo.

## Prompts versionados

`app/prompts/loader.py` expone `render_estimation_prompt(request, version="v3") -> (system, user)`. Cada versión es un directorio con `system.j2`, `user.j2` y `examples.j2`. El loader usa `StrictUndefined`, `trim_blocks=True` y `lstrip_blocks=True`: una variable ausente provoca un error explícito en lugar de renderizar una cadena vacía. `system.j2` contiene bloques condicionales según `output_format` y `detail_level`, e incluye los ejemplos con `{% include "examples.j2" %}`. La versión `v2` pide los campos del `EstimationResult`; la versión `v3` añade la sección de contención —solo descripción, ejemplos y tarifas, sin inventar— y el ejemplo de respuesta fuera de alcance. `v3` es la versión por defecto; `v1` y `v2` permanecen intactas con sus tests golden. El texto renderizado no prueba que el modelo obedezca ni que la estimación sea correcta.

Para añadir una versión nueva, copia el directorio, edita las plantillas y cambia la versión por defecto en una sola línea. La versión efectiva viaja en `prompt_version`, en la huella del log y en el bucket del cache, así que dos versiones no pueden compartir una respuesta cacheada. Los `.j2` se empaquetan con el servicio y se resuelven desde el paquete, no desde el directorio de trabajo.

Los tests de plantilla comprueban el compilador: rama elegida por enum, inclusión de ejemplos, fallo ante variable ausente y texto golden por versión. No comprueban que el modelo obedezca el formato ni que la estimación sea correcta.

## Cache semántico

Con `CACHE_ENABLED=true` el servicio calcula el embedding de la descripción y busca el vecino más cercano dentro de un bucket determinista: parámetros tipados, prompt renderizado, versión del prompt, versión del esquema, formato de respuesta, política de guardrails, lista de despliegues y modelo de embeddings. Dos descripciones distintas que expresan la misma intención comparten bucket y pueden servir la misma estimación. La descripción se conserva como `prompt` del índice con TTL; no se usa como contexto para construir el prompt.

- El modo por defecto es `log_only`: se calcula la similitud y se registra, pero siempre se llama al proveedor. Cambiar a `enforce` activa los hits sobre `SEMANTIC_CACHE_DISTANCE_THRESHOLD`.
- Un hit no consume concurrencia: se resuelve antes del semáforo y no registra fase de proveedor.
- Si Redis o el proveedor de embeddings fallan o superan su timeout, el servicio registra `cache_unavailable` y continúa como un miss. Con `CACHE_ENABLED=false` (por defecto) no se consulta Redis ni Voyage.
- Solo se almacenan resultados validados, que superaron los guardrails de salida y no están truncados.
- El TTL se fija al escribir (`refresh_ttl_on_hit=false`): un hit no lo extiende.
- La respuesta JSON no incluye estado de cache; el streaming conserva `meta.cache_hit`.
- Las entradas del cache exacto anterior quedan inalcanzables y desaparecen por TTL; no hace falta borrarlas.

## Logging y trazabilidad

`APP_ENV=production` emite JSON; el resto de entornos usa consola legible. Todas las líneas llevan `request_id`, el mismo valor de la cabecera `X-Request-ID`.

| Evento | Campos relevantes |
|---|---|
| `request_completed` | `method`, `path`, `status_code`, `duration_ms`, `request_id` |
| `generating_estimation` / `generating_estimation_stream` | `model_alias`, `models`, `max_tokens`, `temperature`, `prompt` |
| `llm_attempt_started` | `provider`, `model`, `deployment`, `retries`, `fallbacks` |
| `llm_response_received` | `provider`, `model`, tokens, `cost_usd`, `finish_reason`, `result_schema_version` |
| `llm_invalid_output_retry` | `attempt`, `max_attempts`, `error` (solo `loc:type`, nunca el contenido rechazado), `result_schema_version` |
| `llm_router_startup_failed` | `error_type`, `error` (arranque abortado por despliegue sin soporte de salida estructurada) |
| `estimation_completed` | `outcome`, `cache_hit`, `bucket`, `similarity`, `neighbor_id`, `cache_lookup_ms`, `embedding_ms`, `duration_ms`, `prompt_version`, `result_schema_version`, `structured_attempts` (1 = válido al primer intento), tokens, `cost_usd`, `finish_reason`, `complete`, `deployment`, `retries`, `fallback` |
| `estimation_failed` | `error_type`, `error`, `provider`, `model`, `deployment`, latencias |

El campo `prompt` es una huella: roles, longitudes de mensaje, `sha256` del contenido normalizado, versión de la plantilla y versión del esquema de salida. La descripción y la estimación **no se escriben en el log**.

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

La respuesta solo contiene `result` (objeto `EstimationResult` validado: `summary`, `total_duration_weeks`, `total_cost_eur`, `confidence_pct` y `phases`, cada fase con `name`, `duration_weeks`, `cost_eur`, `confidence_pct` y `assumptions`) y `prompt_version`:

```json
{
  "result": {
    "summary": "Plataforma de inventario con alertas",
    "total_duration_weeks": 10,
    "total_cost_eur": 12000,
    "confidence_pct": 80,
    "phases": [
      {"name": "Design", "duration_weeks": 4, "cost_eur": 4000, "confidence_pct": 90, "assumptions": ["..."]},
      {"name": "Build", "duration_weeks": 6, "cost_eur": 8000, "confidence_pct": 70, "assumptions": ["..."]}
    ]
  },
  "prompt_version": "v2"
}
```

Un resultado cuyos totales no cuadren con las fases (tolerancia de una semana y un 5 % del coste), con valores fuera de rango o con campos no declarados se rechaza: se reintenta un número acotado de veces (`LLM_STRUCTURED_MAX_RETRIES`) con la misma petición y, si persiste, se responde `502` con código `invalid_output` sin exponer el contenido rechazado ni cachearlo. Un cuerpo inválido devuelve 422 sin invocar al proveedor.

### `POST /api/v1/estimate/stream`

Entrega la misma estimación con `Content-Type: text/event-stream`, sin fragmentos de texto: el resultado estructurado se valida íntegramente antes del primer evento y no hay progreso parcial presentable. El cuerpo es idéntico al de `/api/v1/estimate`.

| Evento | `data` | Cuándo |
|---|---|---|
| `meta` | `{"cache_hit": false}` (o `true`) | Siempre, antes de cualquier resultado |
| `done` | `{"result": {...}, "prompt_version": "v2"}` | Al terminar correctamente, con el objeto validado |
| `error` | `code`, `detail`, `request_id` | Solo si el proveedor falla después del primer evento (`meta`) |

No se emiten eventos `delta`. `EventSource` no es válido aquí: solo hace GET y no puede enviar el cuerpo. Usa `fetch` con `ReadableStream` y parsea los campos `event:` y `data:` de cada frame. No se emiten `id` ni `retry`. Antes del primer evento los fallos son HTTP normales (422, 503 con `Retry-After`, 504, 502 —incluido `invalid_output`— o 500); después llegan como evento `error` y el resultado no se cachea.

### Errores

El campo `detail` es un mensaje fijo: nunca incluye el texto original del proveedor, secretos ni fragmentos de la petición.

| Código | Causa | `Retry-After` |
|---|---|---|
| `422` | Cuerpo inválido o `description` fuera de rango | no |
| `500` | Credenciales o configuración rechazadas, o fallo no clasificado | no |
| `502` | El proveedor falla o no se puede conectar, o la salida no supera la validación (`invalid_output`) tras agotar los reintentos acotados | no |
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

La URL base se lee de `UI_API_BASE_URL` y el timeout de `UI_TIMEOUT_S`. El formulario pide la descripción y tres selectores; el envío produce una única petición JSON. La respuesta muestra el resultado estructurado y la versión del prompt: tabla de fases (fase, semanas, coste y confianza, solo con los campos devueltos) cuando se pidió `phases_table`, y el resumen en los demás formatos; si se pidieron fases y el resultado no trae ninguna, se muestra el resumen y se avisa de que no hay fases que tabular. La interfaz no calcula totales propios. Los campos son: descripción entre 20 y 2000 caracteres, tipo de proyecto, nivel de detalle y formato de salida. Cada envío es independiente: no hay historial, panel de contexto, métricas ni repetición.

## Tests

```bash
uv run pytest
uv run --group dev --group ui pytest
uv run ruff check .
```

Los tests no llaman a proveedores reales ni necesitan Redis: mockean el Router y usan un cache en memoria. Cubren el esquema de salida (`EstimationResult`: rangos, coherencia de totales, ausencia de restricciones en el wire), el renderizado de plantillas, el contrato tipado, la validación 422, el mapeo de errores (incluido `invalid_output`), el semáforo, el streaming sin `delta`, los logs, `X-Request-ID`, el cache exacto y el formulario con `AppTest`.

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
