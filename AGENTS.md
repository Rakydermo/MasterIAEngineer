# AGENTS.md

> Responde siempre en castellano.

## Estructura / git

- **Un único repositorio git en la raíz** `C:\Repo\MasterIAEngineer`. `estimador-cag/` es un subdirectorio del mismo repo, no un repo propio: no tiene `.git` ni `.gitignore` independientes. Ejecuta los comandos git desde la raíz.
- `estimador-cag/` es el único código: servicio FastAPI + `frontend/` Streamlit. Punto de entrada `app/main.py`; rutas `/api/v1/estimate` y `/api/v1/estimate/stream` en `app/routers/estimations.py`; health en `GET /health`.
- `openspec/` (raíz) es la fuente de planificación: 4 specs canónicas y 7 cambios archivados, sin changes activos. Las skills/comandos `openspec-*` en `.agents/`, `.claude/`, `.gemini/`, `.github/`, `.opencode/`, `.vibe/` y `.zcode/` son copias generadas. Edita `openspec/` o regenera con `openspec update`; nunca parchees una sola copia.
- `reports/` guarda las salidas de la revisión de ejercicios y está ignorado por git. Los enunciados `sXX_exercise.txt` viven en la raíz y sí se versionan.
- Sin CI ni pre-commit. `.github/` contiene copias generadas de skills/prompts para el CLI OpenSpec; `.github/workflows/` está vacío.

## Entorno de Python

- Python 3.11 + `uv` (0.12.5). El entorno real es `estimador-cag/.venv`, gestionado por `pyproject.toml` (PEP 621) y `uv.lock` (raíz `estimador-cag`).
- `uv sync --group dev` instala el servicio y las herramientas de desarrollo; la UI está en el grupo aparte `ui` (`uv sync --group ui`). `uv run ...` ejecuta. El lock está sincronizado, así que `uv run` es seguro.
- Dependencias: fastapi 0.162.5, pydantic 2.14.3, uvicorn 0.54.0, **litellm 1.111.0** (fijada con `==`, no `>=`), openai 3.x, pydantic-settings, python-dotenv, structlog y **redis 8.2.0** (cache exacto). El grupo `dev` añade pytest, pytest-asyncio, httpx y ruff; el grupo `ui` añade streamlit 1.67.0 y httpx.
- `litellm` es la capa de transporte hacia los proveedores: no añadas SDKs de proveedor ni clientes propios. Arrastra `boto3`, `tokenizers`, `huggingface-hub`, `tiktoken` y `aiohttp`; el tamaño del entorno no es el de un servicio ligero.
- Hay configuración de ruff en `pyproject.toml` (`line-length=100`; `E,F,I,UP,B,ASYNC`).

## Ejecutar y verificar

- Ejecuta desde `estimador-cag/`: `app/config.py` carga `.env` por ruta relativa.
- Arranque: `uv run uvicorn app.main:app --reload`. UI: `uv run --group ui streamlit run frontend/app.py`.
- Tests: `uv run pytest` y `uv run ruff check .` desde `estimador-cag/`; `openspec validate --all` desde la raíz. Los tests mockean el LLM y usan un cache en memoria: no requieren red, Redis ni clave real. Cubren `/health`, el contrato JSON, el stream SSE, la validación 422, la taxonomía de errores, el semáforo, el cache exacto, los logs, `X-Request-ID` y la UI.
- La app exige una API key no vacía para **cada proveedor** que aparezca en `LLM_MODEL` o `LLM_FALLBACK_MODEL`; `.env` debe tener `ANTHROPIC_API_KEY` y/o `OPENAI_API_KEY`. Los tests inyectan `ANTHROPIC_API_KEY=test` desde `tests/conftest.py`.
- En Windows, `Start-Process uv ...` falla por el trampoline de uv. Para arrancar en segundo plano usa `.venv\Scripts\python.exe -m uvicorn app.main:app`.
- `.env.example` trae `CACHE_ENABLED=true` con backend Redis. Sin Redis, usa `CACHE_ENABLED=false` o `CACHE_BACKEND=memory`; con cache activo y Redis caído el servicio degrada a miss con aviso `cache_unavailable`.

## Contrato de configuración

- `LLM_MODEL` (con prefijo de proveedor obligatorio, `anthropic/...` u `openai/...`), `LLM_FALLBACK_MODEL` (opcional, mismo formato), `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `APP_ENV`, `LOG_LEVEL`.
- Presupuesto del LLM: `LLM_CONNECT_TIMEOUT_S` (5), `LLM_READ_TIMEOUT_S` (120), `LLM_WRITE_TIMEOUT_S` (10), `LLM_POOL_TIMEOUT_S` (5), `LLM_MAX_RETRIES` (0), `LLM_MAX_CONCURRENCY` (8).
- Streaming: `LLM_STREAM_MAX_DURATION_S` opcional; si se omite se deriva de `LLM_READ_TIMEOUT_S * (despliegues + reintentos)`. Debe ser `> 0`.
- Cache: `CACHE_ENABLED` (`false`), `CACHE_BACKEND` (`redis` o `memory`), `REDIS_URL` (`redis://localhost:6379/0`), `CACHE_TTL_S` (86400), `CACHE_TIMEOUT_MS` (100).
- **`LLM_PROVIDER` ya no existe**: el proveedor se deriva del prefijo del modelo. Un `.env` antiguo con `LLM_PROVIDER` y `LLM_MODEL` sin prefijo no arranca; `docker-compose.yml` todavía reenvía `LLM_PROVIDER`, pero `Settings` lo ignora.
- `Settings` usa `extra="ignore"`: claves ajenas en `.env` no rompen el arranque.
- Un modelo sin prefijo soportado, la falta de la clave de un proveedor configurado o un valor no positivo en timeouts, TTL, timeout de cache, reintentos o concurrencia hacen fallar el arranque.

## Estado del código

- Implementado: `/health`, `POST /api/v1/estimate` (JSON) y `POST /api/v1/estimate/stream` (SSE con `meta`/`delta`/`done`/`error`); wrapper LLM sobre `litellm.Router` con fallback ordenado (`order` 1/2), semáforo fail-fast, taxonomía de errores, `X-Request-ID`, cache exacto y coste estimado en `usage.cost_usd` y en el log (nullable si la tabla de precios no conoce el modelo).
- CAG puro: sin BD, retrieval ni persistencia de transcripciones. El cache propio guarda **respuestas derivadas**, no contexto: cambiar el system prompt, los ejemplos o los despliegues cambia la clave; es independiente de `cache_responses=False` del Router de LiteLLM. La huella del prompt es un hash; no escribas la transcripción ni la estimación literal en los logs.
- Concurrencia: el semáforo es compartido por JSON y streaming. En streaming la plaza se adquiere en el preflight, se mantiene hasta el cierre y se libera en `finally`, también al desconectar el cliente. Un hit de caché se resuelve antes del semáforo y no consume plaza.
- Fallback: antes del primer `delta` el streaming puede probar el despliegue secundario; después, un fallo se notifica como evento `error` y el texto parcial no se cachea. El presupuesto wall-clock acota el stream aunque el proveedor siga emitiendo fragmentos.
- Trazabilidad: los eventos incluyen parámetros efectivos, huella del prompt, `finish_reason`, `fallback`, `retries`, `deployment`, latencias por fase y `request_completed` desde el middleware. `finish_reason` de truncamiento implica respuesta incompleta y exclusion del cache; el proveedor/modelo en fallos es el real, o `unknown` si no se puede resolver.
- `create_estimation` y `create_estimation_stream` son `def` (threadpool) y usan API síncrona (`Router.completion` y un iterador de eventos). No los cambies a `async def` sin migrar a `acompletion`/stream asíncrono y revisar semáforo y `contextvars`.
- La UI de `frontend/` consume el servicio por HTTP: no importa `app/`, no comparte estado y no envía el historial visible al modelo. Cada envío es una petición independiente.

## OpenSpec

- CLI v1.13.1. Valida con `openspec validate --all`.
- Specs canónicas en `openspec/specs/`: `estimations`, `llm-abstraction`, `streamlit-ui` y `exercise-review`.
- Cambios archivados en `openspec/changes/archive/`:
  - `2026-11-26-estimador-cag`: servicio base, endpoint JSON y contexto CAG.
  - `2026-11-28-abstraccion-llm`: Router de LiteLLM, failover, timeouts, concurrencia y errores.
  - `2026-11-30-cache-exacto-redis`: cache exacto opcional, `cache_hit` y fail-open.
  - `2026-11-30-streaming-sse-estimaciones`: endpoint SSE y presupuesto wall-clock.
  - `2026-11-30-trazabilidad-logging-llm`: huella del prompt, `finish_reason`, ruta de llamada y evento HTTP.
  - `2026-11-30-ui-streamlit`: interfaz Streamlit SSE/JSON con metadatos y métricas de sesión.
  - `2026-11-30-validacion-ejercicios-lab`: arnés `review-exercise` y helper `lab.sh`; la prueba extremo a extremo queda pendiente de un ejercicio completado y commiteado.
- No hay changes activos. Para un desarrollo nuevo, propón un change; no edites las specs canónicas a mano salvo que el change pase por sync/archive.

## Revisión de ejercicios

- La skill `review-exercise` (spec en `openspec/specs/exercise-review/spec.md`) revisa el ejercicio semanal contra su enunciado. **Solo se ejecuta con orden explícita** (`/review-exercise session_XX` o petición equivalente) y **solo cuando el ejercicio esté completo y commiteado**. Nunca la inicies por iniciativa propia, como paso automático de otra tarea ni mientras el ejercicio se está construyendo.
- Requisitos: enunciado en la raíz como `sXX_exercise.txt` (o `sX_exercise.txt`); rama objetivo `session_XX`/`session_X` si existe y, si no, la rama actual; sin cambios sin commitear en `estimador-cag/` ni en `openspec/`.
- Salidas en `reports/` (ignorado por git): rúbrica, verificación, preguntas e informe `reports/session_XX_review.md`. El enunciado sí se versiona.
- Copia canónica: `.agents/skills/review-exercise/`. OpenCode descubre `.opencode/skills/review-exercise/`, que debe ser idéntica. Tras cualquier edición de la canónica, sincroniza y compara los dos árboles:
  - `cp -a .agents/skills/review-exercise/. .opencode/skills/review-exercise/`
  - Windows: `robocopy .agents\skills\review-exercise .opencode\skills\review-exercise /MIR`
- Helper: `bash .agents/scripts/lab.sh local|secrets|snapshot ...` (`local` resuelve sesión, rama y enunciado; `secrets` escanea sin imprimir valores; `snapshot` copia lo commiteado sin secretos).
