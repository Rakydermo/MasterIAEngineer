# Estimador CAG — Servicio de estimación de software con IA

API FastAPI que convierte una petición tipada (descripción, tipo de proyecto, nivel de detalle y formato de salida) en una estimación de software estructurada y validada (`EstimationResult`), generada por un LLM vía salida estructurada del proveedor. El prompt vive en el backend como plantilla Jinja2 versionada, no en el textarea del usuario. Arquitectura **CAG (Cache-Augmented Generation)**: el contexto son ejemplos estáticos incluidos en la plantilla; no hay base de datos vectorial, retrieval ni persistencia de descripciones. El **cache exacto** opcional reutiliza respuestas ya generadas como optimización, nunca como fuente de contexto.

**Documentación completa del servicio, contrato HTTP/SSE y configuración:** [`estimador-cag/README.md`](estimador-cag/README.md).

## Capacidades actuales

| Capacidad | Detalle |
|---|---|
| `GET /health` | Estado, versión y entorno |
| `POST /api/v1/estimate` | Estimación JSON con `result` (objeto validado) y `prompt_version` |
| `POST /api/v1/estimate/stream` | Estimación por SSE sin fragmentos: `meta` → `done` (`result`, `prompt_version`), o `error` tras el primer evento; la validación ocurre antes del primer evento |
| Prompt versionado | `app/prompts/estimation/v3/*.j2` por defecto (`v1` y `v2` conservadas) + loader con `StrictUndefined`; la versión viaja en respuesta, log y cache |
| Guardrails semánticos | Heurísticas de inyección y PII antes de la cache, moderación externa opcional (`none` por defecto) y validadores de salida; `log_only` por defecto, `enforce` por configuración |
| Abstracción LLM | `litellm.Router` bajo el alias `estimator`, `response_format=EstimationResult` (sin Instructor ni SDK de proveedor), failover ordenado, timeouts, reintentos y concurrencia acotada; si un despliegue no soporta el esquema, el arranque falla |
| Cache exacto | Opcional, en Redis o en memoria; clave SHA-256 de mensajes, parámetros, despliegues, versión del prompt y versión del esquema, con payload v4; fail-open |
| Trazabilidad | `X-Request-ID` en toda respuesta, logs estructurados con huella del prompt y versiones de prompt/esquema, `finish_reason`, ruta de llamada y latencias |
| Errores | Taxonomía estable: 400 (`input_rejected`), 422, 500, 502 (fallo del proveedor o `invalid_output` tras agotar reintentos de validación), 503 (con `Retry-After`) y 504, sin filtrar mensajes del proveedor ni el resultado rechazado |
| Interfaz web | `streamlit_app.py`: formulario tipado con `st.form`, sin chat ni historial |
| Arnés de revisión | Skill `review-exercise` para revisar ejercicios semanales contra su enunciado |

## Puesta en marcha

Requisitos: Python 3.11+, [uv](https://docs.astral.sh/uv/) y una API key por cada proveedor configurado en `LLM_MODEL` o `LLM_FALLBACK_MODEL`.

```bash
cd estimador-cag
cp .env.example .env          # rellena ANTHROPIC_API_KEY y/u OPENAI_API_KEY
uv sync --group dev
uv run uvicorn app.main:app --reload
```

El servicio queda en `http://127.0.0.1:8000`; Swagger UI en `/docs` y ReDoc en `/redoc`.

- El fichero `.env.example` activa el cache (`CACHE_ENABLED=true`) con backend Redis. Para arrancar sin Redis, pon `CACHE_ENABLED=false` o `CACHE_BACKEND=memory`.
- Con Docker Compose se levanta también Redis con `allkeys-lru`:

  ```bash
  cd estimador-cag
  docker compose up --build
  ```

### Probarlo

```bash
curl -X POST http://127.0.0.1:8000/api/v1/estimate \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Plataforma web para gestionar inventarios con alertas y panel de metricas",
    "project_type": "web_saas",
    "detail_level": "medium",
    "output_format": "phases_table"
  }'
```

Respuesta: `{"result": {"summary": "...", "total_duration_weeks": 10, "total_cost_eur": 12000, "confidence_pct": 80, "phases": [{"name": "Design", "duration_weeks": 4, "cost_eur": 4000, "confidence_pct": 90, "assumptions": []}]}, "prompt_version": "v2"}`. `description` va de 20 a 2000 caracteres; los enums son `project_type` (`mobile_app`, `web_saas`, `internal_tool`, `data_pipeline`), `detail_level` (`summary`, `medium`, `detailed`) y `output_format` (`phases_table`, `line_items`, `narrative`). Para streaming, usa `POST /api/v1/estimate/stream` con el mismo cuerpo y `fetch` con `ReadableStream` (`EventSource` no permite POST); el stream emite `meta` y `done`, sin eventos `delta`, porque el JSON se valida completo antes del primer evento.

### Interfaz Streamlit

```bash
cd estimador-cag
uv sync --group ui
uv run --group ui streamlit run streamlit_app.py
```

`frontend/app.py` sigue siendo válido como entry point alternativo: ambos llaman a la misma función `render()`. La UI consume el servicio por HTTP: no importa `app/`, no comparte estado y cada envío del formulario es una petición independiente. Lee la URL base de `UI_API_BASE_URL` (por defecto `http://127.0.0.1:8000`). El formulario captura descripción, tipo de proyecto, nivel de detalle y formato de salida, y muestra el resultado estructurado junto a `prompt_version`: tabla de fases si se pidió `phases_table`, resumen en los demás formatos, sin calcular totales propios.

### Tests y calidad

```bash
cd estimador-cag
uv run pytest
uv run --group dev --group ui pytest
uv run ruff check .
```

Los tests son sin red, sin Redis y sin claves reales: mockean el Router y usan un cache en memoria. Cubren el renderizado de plantillas, el contrato tipado, la validación 422, el stream SSE, la taxonomía de errores, el semáforo, el cache exacto, los logs, `X-Request-ID` y el formulario con `AppTest`. Desde la raíz, `openspec validate --all` valida la planificación.

## Estructura del repositorio

```text
.
├── AGENTS.md                  # Convenciones para agentes
├── README.md                  # Esta vista general
├── s03_exercise.txt           # Enunciados de ejercicios (versionados)
├── estimador-cag/
│   ├── app/                   # FastAPI: routers, servicios, esquemas, prompts y middleware
│   ├── streamlit_app.py      # Entry point de la interfaz Streamlit
│   ├── frontend/              # Interfaz Streamlit (grupo de dependencias `ui`)
│   ├── tests/                 # Tests de prompts, contrato, streaming, cache, errores y UI
│   ├── docs/openapi.json      # Esquema OpenAPI exportado
│   ├── pyproject.toml         # Dependencias (`dev`, `ui`) y configuración de ruff/pytest
│   └── docker-compose.yml     # Servicio + Redis
├── openspec/                  # Specs canónicas y cambios archivados
├── reports/                   # Salidas de la revisión de ejercicios (ignorado por git)
├── .agents/                   # Skills canónicas y helper `lab.sh`
└── .opencode/, .claude/, .github/, ...   # Copias generadas de skills/comandos
```

## OpenSpec

`openspec/` es la fuente de planificación. Las skills y comandos `openspec-*` repartidos por `.agents/`, `.claude/`, `.github/`, `.opencode/` y otros directorios son copias generadas: edita `openspec/` o regenera con `openspec update`.

Specs canónicas en `openspec/specs/`: `estimations`, `llm-abstraction`, `prompt-templates`, `streamlit-ui` y `exercise-review`. Los cambios archivados están en `openspec/changes/archive/`. Hay un change activo, `2026-12-11-salida-estructurada-json-schema`, que sustituye la salida markdown por un resultado estructurado validado con JSON Schema y elimina los eventos `delta` del streaming.

## Revisión de ejercicios

La skill `review-exercise` genera rúbrica, verificación, preguntas e informe en español. **Solo se ejecuta con orden explícita** y **solo con el ejercicio completo y commiteado**; nunca se inicia por iniciativa propia ni como paso automático de otra tarea. Detalles y reglas de sincronización de la copia canónica en [`AGENTS.md`](AGENTS.md).

---

Este proyecto forma parte del **Master en AI Engineering** y servirá de base para evolucionar hacia una arquitectura RAG con base de datos vectorial en módulos posteriores.
