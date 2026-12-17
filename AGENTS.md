# AGENTS.md

> Responde siempre en castellano.

## Estructura y fuentes de verdad

- Repo git único en `C:\Repo\MasterIAEngineer`. `estimador-cag/` es un subdirectorio, no un repo propio: ejecuta git desde la raíz.
- Código: `estimador-cag/app/` (FastAPI) y `estimador-cag/frontend/` (Streamlit). Entrypoints: `app/main.py`, `streamlit_app.py` y `frontend/app.py` (ambos llaman a `render()`). Rutas: `GET /health`, `POST /api/v1/estimate`, `POST /api/v1/estimate/stream`.
- `openspec/` es la planificación. Skills/comandos `openspec-*` en `.agents/` (canónica) y copias en `.claude/`, `.opencode/` y `.github/`: edita `openspec/` o regenera con `openspec update`; nunca parchees una sola copia.
- Sin CI (`.github/workflows/` vacío) ni pre-commit. `reports/` está ignorado por git; los enunciados `sXX_exercise.txt` de la raíz sí se versionan.
- Los README conservan frases sobre «cache exacto» ya superadas. Manda el código: `app/config.py`, `app/services/cache.py` y `tests/`.

## Entorno y comandos

- Python 3.11 + uv. El entorno real es `estimador-cag/.venv`; `uv.lock` vive en `estimador-cag/`, no en la raíz. `uv sync --group dev`; la UI está en el grupo aparte `ui`.
- Ejecuta todo desde `estimador-cag/`: `app/config.py` carga `.env` por ruta relativa.
- Servidor: `uv run uvicorn app.main:app --reload`. UI: `uv run --group ui streamlit run streamlit_app.py`.
- Verificación: `uv run pytest`, `uv run ruff check .` y, desde la raíz, `openspec validate --all`. Con UI: `uv run --group dev --group ui pytest`. Puntual: `uv run pytest tests/test_cache.py -q` o `uv run ruff check app/services/cache.py`.
- Windows: `Start-Process uv ...` falla por el trampoline de uv; en segundo plano usa `.venv\Scripts\python.exe -m uvicorn app.main:app`.
- Ruff: `line-length=100`, reglas `E,F,I,UP,B,ASYNC`.
- Tests sin red, Redis ni claves reales: `tests/conftest.py` inyecta `ANTHROPIC_API_KEY=test`, `LLM_MODEL=anthropic/claude-haiku-4-5`, `CACHE_ENABLED=false`, un embedding falso y limpia `get_settings`/estado LLM en cada test. Para activar cache en un test usa `tests/helpers.py::enable_semantic_cache`.

## Configuración con fallo de arranque

- Proveedor derivado del prefijo de `LLM_MODEL`/`LLM_FALLBACK_MODEL`. `LLM_PROVIDER` no existe: `Settings` lo ignora aunque `docker-compose.yml` aún lo reenvía.
- API key no vacía por cada proveedor configurado. Con `CACHE_ENABLED=true` exige además `VOYAGE_API_KEY`, `EMBEDDING_MODEL` con prefijo soportado (`voyage/`, 1024 dimensiones), umbral de distancia en `[0,2]` y `EMBEDDING_TIMEOUT_S > 0`. `CACHE_BACKEND=memory` no exime de la clave.
- `Settings(extra="ignore")`: claves ajenas no rompen. `LLM_STREAM_MAX_DURATION_S` se deriva de `LLM_READ_TIMEOUT_S * (despliegues + reintentos)` si se omite.
- `.env.example` trae `CACHE_ENABLED=true`, Redis y claves `test`. Sin Redis: `CACHE_ENABLED=false` o `CACHE_BACKEND=memory`. Redis debe ser 8+ con búsqueda vectorial (compose usa `redis:8`); fallo o timeout de Redis/embedding degrada a miss con aviso `cache_unavailable`.
- `litellm==1.111.0` fijada con `==`: no añadas SDK de proveedor. Embeddings van por `litellm.embedding`; vectores, por RedisVL. El arranque aborta si algún despliegue no admite salida estructurada.

## Pipeline y comportamiento observable

- Orden: input guardrails → bucket + embedding + lookup → (hit solo en `enforce`) → semáforo → Router → validación → guardrails de salida → `finish_reason` → store. Un hit no consume plaza ni fase de proveedor; el store exige resultado válido, aceptado y no truncado; `duration_ms` no se cachea.
- CAG: el contexto son ejemplos estáticos de la plantilla versionada. La descripción solo puede vivir como `prompt` del índice vectorial con TTL; nunca como contexto ni en logs. La huella del prompt es un hash: no escribas descripción ni estimación literales.
- Bucket semántico: enums tipados, parámetros, despliegues ordenados, versiones de prompt/esquema/política de guardrails y modelo+dimensión de embeddings. Espacios en `description` no lo alteran; cualquier otro cambio lo invalida. Payload v5: las entradas del cache exacto anterior quedan inalcanzables.
- `SEMANTIC_CACHE_MODE=log_only` (por defecto) calcula y registra similitud pero siempre llama al proveedor; `enforce` sirve hits sobre el umbral. JSON no expone estado de cache; SSE conserva `meta.cache_hit`.
- SSE: sin eventos `delta`; `done` lleva `result` y la `prompt_version` de la entrada cacheada. El preflight resuelve cache y adquiere plaza antes de los headers; el generador libera en `finally`.
- `create_estimation` y `create_estimation_stream` son `def` síncronos con `Router.completion`: no los pases a `async def` sin migrar a `acompletion` y revisar semáforo/`contextvars`.
- La UI consume el servicio por HTTP: no importa `app/`, no comparte estado ni envía historial al modelo.

## OpenSpec

- CLI v1.13.1; valida con `openspec validate --all` desde la raíz.
- Specs canónicas: `estimations`, `llm-abstraction`, `prompt-templates`, `streamlit-ui`, `guardrails`, `exercise-review`.
- Cambios activos: `2026-12-12-guardrails-validacion-outputs` (15/15), `2026-12-13-diagnostico-coherencia-totales` (11/11) y `2026-12-13-coherencia-totales-estimacion` (0/9). Tres tocan `llm-abstraction`/`estimations` y `llm_service.py`: antes de sync/archive decide cuál prevalece.
- 11 cambios archivados en `openspec/changes/archive/` (el más reciente, `2026-12-13-cache-semantico-redis-voyage`, introdujo el cache semántico).
- Para desarrollo nuevo propón un change; no edites las specs canónicas a mano salvo que el change pase por sync/archive.

## Revisión de ejercicios

- Skill `review-exercise`: solo con orden explícita (`/review-exercise session_XX`) y solo con el ejercicio completo y commiteado. Nunca la inicies por iniciativa propia ni como paso automático.
- Requisitos: enunciado `sXX_exercise.txt` en la raíz; rama `session_XX` si existe; sin cambios sin commitear en `estimador-cag/` ni `openspec/`. Salidas en `reports/` (rúbrica, verificación, preguntas e informe).
- Copia canónica: `.agents/skills/review-exercise/`; OpenCode descubre `.opencode/skills/review-exercise/`. Tras editar la canónica sincroniza: `robocopy .agents\skills\review-exercise .opencode\skills\review-exercise /MIR` (o `cp -a .agents/skills/review-exercise/. .opencode/skills/review-exercise/`).
- Helper: `.agents/scripts/lab.sh local|secrets|snapshot ...` (también `lab.ps1`).
