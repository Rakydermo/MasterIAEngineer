# Tasks

## 1. Contrato de error

- [x] 1.1 Añadir `error_detail(code, categories=())` en `app/schemas/stream.py`: sufijo `(category=<categoría>)` solo para `input_rejected`, ordenado y sin duplicados; verificado con tests de IBAN.
- [x] 1.2 Exponer `InputVerdict.blocking_categories` en `app/services/guardrails.py`, filtrando solo hallazgos con política `exception`; verificado con los tests de rechazo.
- [x] 1.3 Transportar `categories` en `LLMInputRejectedError` y rellenarlo en `check_input_guardrails`; verificado con `tests/test_guardrails_integration.py`.

## 2. Transportes HTTP y SSE

- [x] 2.1 Usar `error_detail_for(exc, code)` en los dos eventos `error` de `open_estimation_stream`; verificado con los casos parametrizados de stream.
- [x] 2.2 Usar `error_detail_for(exc, code)` en `_http_error` del router; verificado con los casos parametrizados de JSON.
- [x] 2.3 Comprobar que la UI existente muestra el detalle sin cambios en el cliente; verificado leyendo `frontend/client.py` y `frontend/presentation.py`.

## 3. Tests y hermeticidad

- [x] 3.1 Ajustar el test de rechazo por inyección para exigir `category=prompt_injection` sin filtrar el patrón.
- [x] 3.2 Añadir casos parametrizados para JSON y SSE con IBAN, teléfono y email; verificado con `pytest tests/test_guardrails_integration.py`.
- [x] 3.3 Fijar `GUARDRAILS_MODE=log_only` en `tests/conftest.py` y `LLM_STREAM_MAX_DURATION_S=None` en `tests/test_config.py` para ignorar el `.env` local; verificado con la suite completa.

## 4. Verificación

- [x] 4.1 `uv run pytest`: 273 passed, 0 failed.
- [x] 4.2 `uv run ruff check .`: All checks passed.
- [x] 4.3 `openspec validate --all`: 6 specs canónicas válidas antes del sync.
