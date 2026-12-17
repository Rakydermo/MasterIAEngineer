# Tasks

## 1. Antecedente ya aplicado

- [x] 1.1 Confirmar que `estimador-cag/app/prompts/estimation/v3/system.j2` contiene la regla de sumas exactas, la tolerancia explícita de una semana y un 5 % y la aclaración de que recalcular totales no es inventar cifras; verificar con `git diff -- estimador-cag/app/prompts/estimation/v3/system.j2`.
- [x] 1.2 Confirmar que el golden de `tests/test_prompts.py:50` es `04bd9f658d1a315e43a62e03e61ea6acb549b37d7b40e29dda06cade5b5a8d85` y que `uv run pytest tests/test_prompts.py -q` termina en verde.

## 2. Causas discriminadas en el validador

- [x] 2.1 Añadir en `app/schemas/estimation.py` una excepción de coherencia que distinga desajuste de semanas, desajuste de costes, coste cero con fases con coste y forma de fuera de alcance incompleta, conservando la tolerancia vigente; verificar con `uv run pytest tests/test_result_schema.py -q` que los cuatro mensajes son distintos y que los tests existentes siguen pasando.
- [x] 2.2 Hacer que el validador de totales adjunte `weeks_sum`, `total_weeks`, `phases_count`, `confidence_pct` y `marked` a la excepción; verificar con un test que lea `error["ctx"]["error"]` de `ValidationError` y compruebe los valores sin texto de la descripción.

## 3. Registro discriminado de reintentos

- [x] 3.1 Extender `LLMInvalidOutputError` con los campos de diagnóstico y poblarlos en `from_validation_error` desde la excepción del validador, usando `cause=schema` para JSON inválido y `cause=semantic_guardrail` para el guardarraíl; verificar con `uv run pytest tests/test_llm_service.py -q`.
- [x] 3.2 Ampliar `_log_invalid_output_retry`, tanto en la ruta JSON como en la SSE, con `cause`, `weeks_sum`, `total_weeks`, `phases_count`, `confidence_pct` y `marked`; verificar con tests de `tests/test_llm_service.py` y `tests/test_streaming.py` que los campos aparecen y que `messages` y la huella son idénticos entre reintentos.
- [x] 3.3 Añadir un test que compruebe que el evento de reintento no contiene `description`, resumen, supuestos ni nombres de fase; verificar que pasa junto con el test existente de reintento sin contenido.

## 4. Detalle accionable de `invalid_output`

- [x] 4.1 Cambiar `ERROR_DETAILS["invalid_output"]` en `app/schemas/stream.py` por un mensaje con acción recomendada genérica y neutral, sin atribuir el fallo a la descripción; verificar que el test que compara `detail` con la clave del diccionario sigue pasando.
- [x] 4.2 Añadir aserciones de que el detalle del 502 JSON y del evento SSE `error` son idénticos, incluyen la acción recomendada y no exponen contenido rechazado; verificar con `uv run pytest tests/test_estimate.py tests/test_streaming.py -q`.

## 5. Verificación integral

- [x] 5.1 Ejecutar `uv run pytest` y `uv run ruff check .` desde `estimador-cag/` y verificar que ambos terminan sin errores.
- [x] 5.2 Ejecutar `openspec validate --all` desde la raíz y verificar que los dos changes activos y las seis specs canónicas pasan sin errores.
