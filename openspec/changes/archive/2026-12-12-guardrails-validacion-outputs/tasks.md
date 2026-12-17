# Tasks

## 1. Prerrequisito y configuración

- [x] 1.1 Sincronizar o archivar el change `2026-12-11-salida-estructurada-json-schema` y verificar con `openspec list --specs` y `openspec validate --all` que las specs canónicas describen el contrato `{result, prompt_version}` antes de aplicar estos deltas
- [x] 1.2 Añadir `GUARDRAILS_MODERATION_BACKEND` (`none|openai`, default `none`), `GUARDRAILS_MODE` (`log_only|enforce`, default `log_only`) y los umbrales a `Settings`, exigiendo `OPENAI_API_KEY` solo con `backend=openai`, y verificar con `uv run pytest tests/test_config.py` que el arranque sin clave funciona con `none` y falla con `openai`
- [x] 1.3 Documentar las claves nuevas en `.env.example` y `README.md` y verificar que no queda referencia a `GUARDRAILS_MODERATION_ENABLED`

## 2. Guardrails de entrada y moderación

- [x] 2.1 Crear `app/services/guardrails.py` con la interfaz `ModerationChecker`, las implementaciones nula y de OpenAI, las listas de patrones de inyección y PII, y el cálculo de decisión con política declarada; verificar con tests unitarios que usan un cliente mockeado y no hacen red
- [x] 2.2 Integrar los guardrails de entrada antes de la búsqueda en cache en `generate_estimation` y en `stream_preflight`, con solo métricas en `log_only` y rechazo en `enforce`; verificar que una descripción con inyección no invoca al proveedor ni escribe cache
- [x] 2.3 Añadir `input_rejected` al vocabulario estable de errores, asignarle HTTP 400 y conectarlo en JSON y en la validación previa del stream; verificar con tests que la respuesta incluye `X-Request-ID`, un `detail` genérico y no contiene patrón, scores ni fragmentos de `description`

## 3. Esquema y guardrails de salida

- [x] 3.1 Permitir totales y fases a cero solo con el marcador completo de fuera de alcance, añadiendo el invariante que exige resumen prefijado, confianza cero y fases vacías a la vez; verificar con `uv run pytest tests/test_result_schema.py` que las combinaciones parciales siguen siendo inválidas
- [x] 3.2 Integrar los validadores semánticos de salida en el bucle acotado de reintentos, repitiendo mensajes idénticos y sin exponer contenido rechazado; verificar que baja confianza agota los intentos y termina como `invalid_output`, y que PII en la salida no se cachea
- [x] 3.3 Emitir el evento `guardrail_triggered` con categoría, score, umbral, política, decisión y `request_id`; verificar con `capture_logs` que nunca aparece la `description` literal ni resumen, supuestos o nombres de fase

## 4. Plantilla v3 y aislamiento de cache

- [x] 4.1 Añadir `app/prompts/estimation/v3/` con la sección de scope, la restricción de conocimiento y el ejemplo de forma segura, y cambiar el default en `loader.py`; verificar con `uv run pytest tests/test_prompts.py` que los golden de `v1` y `v2` no cambian
- [x] 4.2 Incorporar la versión de política de guardrails —modo, umbrales, versión de plantilla y versión del modelo de moderación— a la entrada canónica de `build_cache_key`; verificar con tests de cache que un cambio de modo, de umbral o de modelo de moderación produce claves distintas

## 5. HTTP, streaming e interfaz

- [x] 5.1 Hacer que la interfaz muestre el rechazo `input_rejected` con mensaje genérico y `request_id`, y que presente el resultado fuera de alcance sin tabla vacía ni cifras inventadas; verificar con `uv run pytest tests/test_frontend.py tests/test_app_ui.py`
- [x] 5.2 Comprobar el recorrido completo en modo `log_only` por JSON y SSE, y que `enforce` solo cambia el comportamiento de los guardrails configurados; verificar con `uv run pytest tests/test_estimate.py tests/test_streaming.py tests/test_errors.py`

## 6. Evals de regresión y cierre

- [x] 6.1 Convertir los cuatro escenarios del enunciado —inyección, fuera de alcance, PII y fase inventada— en aserciones deterministas con proveedor y moderación mockeados; verificar que pasan sin red, credenciales reales ni LLM
- [x] 6.2 Ejecutar `uv run pytest` y `uv run ruff check .` desde `estimador-cag/` y `openspec validate --all` desde la raíz, y verificar que no hay regresiones en la taxonomía de errores ni en la huella del prompt
