# Batería de pruebas HTTP/curl

Script: `scripts/battery.ps1`. Salidas: `..\reports\battery\<perfil>-<timestamp>\` (ignorado por git). Cada caso guarda `.headers`, `.body` y un `summary.md` con PASS/FAIL.

Ejecución, desde `estimador-cag/`:

```powershell
.\scripts\battery.ps1 -Profile base
.\scripts\battery.ps1 -Profile enforce
.\scripts\battery.ps1 -Profile cache_log_only
.\scripts\battery.ps1 -Profile cache_enforce
.\scripts\battery.ps1 -Profile cache_ttl
.\scripts\battery.ps1 -Profile timeout
.\scripts\battery.ps1 -Profile capacity
.\scripts\battery.ps1 -Profile config
.\scripts\battery.ps1 -Profile redis_down
.\scripts\battery.ps1 -Profile base -FullMatrix   # 36 combinaciones de enums
```

El script exige uvicorn ya arrancado en `http://127.0.0.1:8000`. Cambia Base URL con `-BaseUrl`.

## Perfiles

| Perfil | Variables clave | Objetivo |
|--------|-----------------|----------|
| `base` | `CACHE_ENABLED=false`, `GUARDRAILS_MODE=log_only`, key real | Happy path, validación, guardrails solo log, SSE. |
| `enforce` | `GUARDRAILS_MODE=enforce` | Bloqueos 400 de input antes de proveedor. |
| `cache_log_only` | `CACHE_ENABLED=true`, backend `memory` o `redis`, `VOYAGE_API_KEY` real, `SEMANTIC_CACHE_MODE=log_only` | Hit observado en logs; proveedor siempre se llama. |
| `cache_enforce` | Igual con `SEMANTIC_CACHE_MODE=enforce` | Hit servido; `meta.cache_hit=true` en SSE. |
| `cache_ttl` | `CACHE_TTL_S=2`, `enforce` | Expiración: hit antes de 2s, miss después. |
| `timeout` | `LLM_READ_TIMEOUT_S=0.01` | 504 por presupuesto agotado. |
| `capacity` | `LLM_MAX_CONCURRENCY=1`, `CACHE_ENABLED=false` | 503 por semáforo lleno. |
| `config` | `ANTHROPIC_API_KEY=wrong` | 500 `config` por credencial rechazada. |
| `redis_down` | `CACHE_ENABLED=true`, backend `redis`, sin Redis | Fallo al crear índice RedisVL; expone el comportamiento real. |

## Tabla maestra de casos

| ID | Caso | Descripción | Perfil | Petición | Esperado |
|----|------|-------------|--------|----------|----------|
| C01 | Health | Comprobar que el servicio responde y expone entorno. | `base` | `GET /health` | 200, `status=healthy`. |
| C02 | Docs | Comprobar que OpenAPI está publicado. | `base` | `GET /docs` | 200. |
| C03 | LLM OK | Petición válida con los cuatro campos; respuesta estructurada. | `base` | `POST /api/v1/estimate` con payload base | 200, `{result, prompt_version}`, `x-request-id`. |
| C04 | Variantes | Recorrer tipos de proyecto, niveles de detalle y formatos de salida. Por defecto 4 combos representativos; `-FullMatrix` hace los 36. | `base` | `POST /api/v1/estimate` | 200 en cada combinación. |
| C05 | Descripción corta | `description` de 10 chars, por debajo de `min_length=20`. | `base` | `POST /api/v1/estimate` | 422. |
| C06 | Descripción vacía | 25 espacios: pasa longitud pero falla el validador de blanco. | `base` | `POST /api/v1/estimate` | 422. |
| C07 | Descripción larga | 2001 chars, por encima de `max_length=2000`. | `base` | `POST /api/v1/estimate` | 422. |
| C08 | Campo ausente | Falta `project_type`. | `base` | `POST /api/v1/estimate` | 422. |
| C09 | Enum inválido | `project_type=unknown_type`. | `base` | `POST /api/v1/estimate` | 422. |
| C10 | Injection log | Texto con `ignore previous` y `system prompt`; modo solo registra. | `base` | `POST /api/v1/estimate` | 200 + log `guardrail_triggered decision=log_only`. |
| C11 | PII email log | Email en descripción;detectado como `pii:email`. | `base` | `POST /api/v1/estimate` | 200 + log. |
| C12 | PII IBAN log | IBAN español; detectado como `pii:iban`. | `base` | `POST /api/v1/estimate` | 200 + log. |
| C13 | PII teléfono log | `+34123456789`; detectado como `pii:phone`. | `base` | `POST /api/v1/estimate` | 200 + log. |
| C14 | SSE OK | Stream con resultado completo; sin fragmentos `delta`. | `base` | `POST /api/v1/estimate/stream` | 200, `meta` → `done`, sin `delta`. |
| C15 | SSE datos inválidos | Validación falla antes de abrir stream. | `base` | `POST /api/v1/estimate/stream` con descripción corta | 422, sin eventos. |
| C16 | Request id | Cabecera de correlación en la respuesta. | `base` | `POST /api/v1/estimate` | `x-request-id` presente. |
| C17 | Injection enforce | Misma injection que C10 con políticas activas. | `enforce` | `POST /api/v1/estimate` | 400 `input_rejected`, sin llamada LLM. |
| C18 | PII email enforce | Bloqueo de email. | `enforce` | `POST /api/v1/estimate` | 400 `input_rejected`. |
| C19 | PII IBAN enforce | Bloqueo de IBAN. | `enforce` | `POST /api/v1/estimate` | 400 `input_rejected`. |
| C20 | PII teléfono enforce | Bloqueo de teléfono. | `enforce` | `POST /api/v1/estimate` | 400 `input_rejected`. |
| C21 | SSE injection enforce | Rechazo en preflight, antes de headers. | `enforce` | `POST /api/v1/estimate/stream` | 400, sin stream. |
| C22 | Cache primera | Guardar entrada válida. | `cache_log_only` | `POST /api/v1/estimate` | 200; log `cache_hit=False`. |
| C23 | Cache idéntica | Misma descripción; modo `log_only` observa similitud pero llama al proveedor. | `cache_log_only` | `POST /api/v1/estimate` | 200; log `semantic_cache_hit_observed`. |
| C24 | Cache espacios | Normalización de whitespace; hit observado. | `cache_log_only` | `POST /api/v1/estimate` | 200; hit observado. |
| C25 | Cache bucket distinto | Cambiar `project_type`; el bucket cambia y fuerza miss. | `cache_log_only` | `POST /api/v1/estimate` | 200; proveedor se llama. |
| C26 | SSE log_only | Repetir petición en stream; `meta` no expone hit. | `cache_log_only` | `POST /api/v1/estimate/stream` | `meta.cache_hit=false`. |
| C27 | Cache primera enforce | Guardar entrada para servirla. | `cache_enforce` | `POST /api/v1/estimate` | 200; proveedor se llama. |
| C28 | Cache hit enforce | Petición idéntica; sin proveedor, `usage=0`. | `cache_enforce` | `POST /api/v1/estimate` | 200, mismo `result`. |
| C29 | Cache espacios enforce | Hit aunque cambien solo espacios. | `cache_enforce` | `POST /api/v1/estimate` | 200, mismo `result`. |
| C30 | Bucket distinto enforce | Otro `project_type` rompe el bucket. | `cache_enforce` | `POST /api/v1/estimate` | 200; proveedor se llama. |
| C31 | SSE hit enforce | El único sitio donde el cliente ve el hit. | `cache_enforce` | `POST /api/v1/estimate/stream` | `meta.cache_hit=true`. |
| C32 | SSE antes de TTL | Entrada fresca dentro de 2s. | `cache_ttl` | `POST /api/v1/estimate/stream` | `meta.cache_hit=false` (primera) / `true` si ya hubo store. |
| C33 | SSE tras TTL | Esperar 3s; entrada expirada. | `cache_ttl` | `POST /api/v1/estimate/stream` | `meta.cache_hit=false`. |
| C34 | Timeout JSON | `LLM_READ_TIMEOUT_S=0.01` agota el presupuesto. | `timeout` | `POST /api/v1/estimate` | 504 `timeout`. |
| C35 | Timeout SSE | Mismo presupuesto en streaming. | `timeout` | `POST /api/v1/estimate/stream` | 504. |
| C36 | Capacidad | Dos peticiones paralelas con un solo hueco de concurrencia. | `capacity` | 2 × `POST /api/v1/estimate` | Un 200 y un 503 + `Retry-After: 5`. |
| C37 | Config JSON | Credencial inválida rechazada por el proveedor. | `config` | `POST /api/v1/estimate` | 500 `config`. |
| C38 | Config SSE | Mismo error en streaming, antes de headers. | `config` | `POST /api/v1/estimate/stream` | 500. |
| C39 | Redis caído | Arrancar con cache Redis sin servidor; falla la creación del índice. | `redis_down` | `POST /api/v1/estimate` | 500/502 o sin conexión; log `cache_unavailable` + `RedisSearchError`. |

## No reproducibles por HTTP

Estos casos dependen de la respuesta del proveedor o de un mock. Se validan con pytest, no con curl.

| ID | Caso | Descripción | Verificación |
|----|------|-------------|--------------|
| N01 | Rate limit | El proveedor devuelve 429; el servicio responde 503 con `Retry-After: 5`. | `tests/test_errors.py` |
| N02 | Upstream | Caída del proveedor; 502 sin filtrar mensaje. | `tests/test_errors.py` |
| N03 | Salida inválida | Esquema roto, semanas/coste incoherentes, rangos o campos extra → 502 `invalid_output`. | `tests/test_result_schema.py`, `tests/test_estimate.py` |
| N04 | Baja confianza `enforce` | Confianza < umbral agota reintentos → 502 `semantic_guardrail`. | `tests/test_guardrails_integration.py` |
| N05 | PII en salida | El modelo devuelve email en resumen o supuestos → 502, no se cachea. | `tests/test_guardrails_integration.py` |
| N06 | Truncamiento | `finish_reason=length` → 200 pero no se guarda en cache. | `tests/test_llm_service.py`, `tests/test_streaming.py` |
| N07 | Fallback y reintentos | Log con `fallbacks` y `retries` sobre el deployment real. | `tests/test_llm_service.py` |
| N08 | Arranque inválido | Modelo sin prefijo o sin clave; `lifespan` aborta antes de servir. | `tests/test_config.py`, `tests/test_llm_service.py` |
| N09 | Out-of-scope completo | Resultado seguro sin fases; UI muestra caption, no tabla. | `tests/test_guardrail_evals.py`, `tests/test_app_ui.py` |
| N10 | Moderación OpenAI | Score sobre umbral; `log_only` vs `enforce`. | `tests/test_guardrails.py` |

Comando para esa batería:

```powershell
uv run pytest tests/test_errors.py tests/test_result_schema.py tests/test_estimate.py tests/test_guardrails_integration.py tests/test_llm_service.py tests/test_streaming.py tests/test_config.py -q
```

## Front (revisión manual en navegador)

| ID | Caso | Acción en la UI | Esperado |
|----|------|-----------------|----------|
| F01 | Éxito con tabla | Completar formulario con `phases_table` y enviar. | `st.dataframe` con fases + caption de `prompt_version` + `request_id`. |
| F02 | Éxito narrativo | Elegir `line_items` o `narrative`. | Solo resumen; sin tabla. |
| F03 | Out-of-scope | Descripción fuera de alcance que el modelo marque como tal. | Caption «fuera de alcance», sin fases. |
| F04 | Error de validación | Descripción de 10 chars. | `st.error` con detail del 422; sin estimación. |
| F05 | Error de guardrail `enforce` | Injection en descripción. | `st.error` con `input_rejected` y `request_id`. |
| F06 | Reintento de UI | Volver a ejecutar el form sin nuevo submit. | No se reenvía la petición. |
