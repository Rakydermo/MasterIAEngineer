# Estimador CAG — Servicio de estimación de software con IA

API FastAPI que convierte la transcripción de una reunión en una estimación de software en markdown, generada por un LLM. Arquitectura **CAG (Cache-Augmented Generation)**: el contexto son ejemplos estáticos incluidos en el prompt; no hay base de datos vectorial, retrieval ni persistencia de transcripciones. El **cache exacto** opcional reutiliza respuestas ya generadas como optimización, nunca como fuente de contexto.

**Documentación completa del servicio, contrato HTTP/SSE y configuración:** [`estimador-cag/README.md`](estimador-cag/README.md).

## Capacidades actuales

| Capacidad | Detalle |
|---|---|
| `GET /health` | Estado, versión y entorno |
| `POST /api/v1/estimate` | Estimación JSON con `estimation`, `model`, `provider`, `usage` (incluido `cost_usd`) y `cache_hit` |
| `POST /api/v1/estimate/stream` | Estimación progresiva por SSE: `meta` → `delta`* → `done`, o `error` tras el primer fragmento |
| Abstracción LLM | `litellm.Router` bajo el alias `estimator`, failover ordenado (`order` 1/2), timeouts, reintentos y concurrencia acotada |
| Cache exacto | Opcional, en Redis o en memoria; clave SHA-256 de mensajes, parámetros y despliegues; fail-open |
| Trazabilidad | `X-Request-ID` en toda respuesta, logs estructurados con huella del prompt, `finish_reason`, ruta de failover y latencias |
| Errores | Taxonomía estable: 422, 500, 502, 503 (con `Retry-After`) y 504, sin filtrar mensajes del proveedor |
| Interfaz web | `frontend/`: Streamlit con modos SSE y JSON, indicador `HIT`/`MISS` y métricas de sesión |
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
  -d '{"transcription": "Reunión: el cliente necesita una plataforma web de inventario con alertas de reposición y panel de métricas."}'
```

La transcripción debe tener entre 50 y 50.000 caracteres y contenido no blanco. Para ver el streaming, usa `POST /api/v1/estimate/stream` con el mismo cuerpo; el cliente debe usar `fetch` con `ReadableStream` (`EventSource` no permite POST). El ejemplo completo está en el README del servicio.

### Interfaz Streamlit

```bash
cd estimador-cag
uv sync --group ui
uv run --group ui streamlit run frontend/app.py
```

La UI consume el servicio por HTTP: no importa `app/`, no comparte estado y el historial visible no se envía al modelo. Lee la URL base de `UI_API_BASE_URL` (por defecto `http://127.0.0.1:8000`).

### Tests y calidad

```bash
cd estimador-cag
uv run pytest
uv run ruff check .
```

Los tests son sin red, sin Redis y sin claves reales: mockean el Router y usan un cache en memoria. Desde la raíz, `openspec validate --all` valida la planificación.

## Estructura del repositorio

```text
.
├── AGENTS.md                  # Convenciones para agentes
├── README.md                  # Esta vista general
├── s03_exercise.txt           # Enunciados de ejercicios (versionados)
├── estimador-cag/
│   ├── app/                   # FastAPI: routers, servicios, esquemas, middleware y contexto CAG
│   ├── frontend/              # Interfaz Streamlit (grupo de dependencias `ui`)
│   ├── tests/                 # Tests de health, estimación, streaming, cache, errores y UI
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

Specs canónicas en `openspec/specs/`: `estimations`, `llm-abstraction`, `streamlit-ui` y `exercise-review`. No hay cambios activos; todos los cambios están archivados en `openspec/changes/archive/`:

| Change | Aporte |
|---|---|
| `2026-11-26-estimador-cag` | Servicio base: `/health`, `POST /api/v1/estimate`, contexto CAG y tests |
| `2026-11-28-abstraccion-llm` | `litellm.Router`, alias lógico, failover, timeouts, concurrencia y taxonomía de errores |
| `2026-11-30-cache-exacto-redis` | Cache exacto opcional, normalización, `cache_hit` y degradación fail-open |
| `2026-11-30-streaming-sse-estimaciones` | Endpoint SSE, eventos `meta`/`delta`/`done`/`error` y presupuesto wall-clock |
| `2026-11-30-trazabilidad-logging-llm` | Huella del prompt, `finish_reason`, ruta de llamada, latencias y `request_completed` |
| `2026-11-30-ui-streamlit` | Interfaz web SSE/JSON con metadatos, cache visible y métricas de sesión |
| `2026-11-30-validacion-ejercicios-lab` | Skill `review-exercise`, helper `lab.sh` y salidas en `reports/` |

## Revisión de ejercicios

La skill `review-exercise` genera rúbrica, verificación, preguntas e informe en español. **Solo se ejecuta con orden explícita** y **solo con el ejercicio completo y commiteado**; nunca se inicia por iniciativa propia ni como paso automático de otra tarea. Detalles y reglas de sincronización de la copia canónica en [`AGENTS.md`](AGENTS.md).

---

Este proyecto forma parte del **Master en AI Engineering** y servirá de base para evolucionar hacia una arquitectura RAG con base de datos vectorial en módulos posteriores.
