# Tasks

## 1. Plantilla v3 y golden

- [ ] 1.1 Reescribir `estimador-cag/app/prompts/estimation/v3/system.j2` para instruir totales como suma exacta de fases y declarar la tolerancia de una semana y un 5 %, resolviendo la contradicción entre adaptar ejemplos y no inventar cifras, sin tocar `v1` ni `v2`; verificar con `git diff --stat` que solo cambia el directorio `v3`.
- [ ] 1.2 Recalcular el hash del system renderizado, actualizar el golden de `v3` en `tests/test_prompts.py` y añadir aserciones de presencia de la regla constructiva y de la tolerancia; verificar con `uv run pytest tests/test_prompts.py -q` en verde y con los golden de `v1` y `v2` intactos.

## 2. Validación discriminada y registro

- [ ] 2.1 Separar en `app/schemas/estimation.py` los mensajes del validador de totales para desajuste de semanas, desajuste de costes, coste cero con fases con coste y forma de fuera de alcance incompleta, conservando invariantes y tolerancia; verificar con `uv run pytest tests/test_result_schema.py -q` en verde.
- [ ] 2.2 Añadir al evento `llm_invalid_output_retry` en `app/services/llm_service.py`, tanto en JSON como en streaming, los campos `cause`, `weeks_sum`, `total_weeks`, `phases_count`, `confidence_pct` y `marked`, sin alterar `cache_key` ni `prompt_fingerprint`; verificar con tests de `tests/test_llm_service.py` y `tests/test_streaming.py` que los campos aparecen y que la huella no cambia entre reintentos.
- [ ] 2.3 Añadir un test que verifique que el evento de reintento no contiene `description`, resumen, supuestos ni nombres de fase; verificar que el test pasa y que el test existente de reintento sin contenido sigue en verde.

## 3. Detalle de error accionable

- [ ] 3.1 Cambiar `ERROR_DETAILS["invalid_output"]` en `app/schemas/stream.py` por un mensaje con acción recomendada genérica y neutral, sin atribuir el fallo a la descripción; verificar que el test existente que compara `response.json()["detail"]` con `ERROR_DETAILS["invalid_output"]` sigue pasando.
- [ ] 3.2 Añadir aserciones de que el detalle del 502 JSON y del evento SSE `error` son idénticos, contienen la acción recomendada y no exponen contenido rechazado; verificar con `uv run pytest tests/test_estimate.py tests/test_streaming.py -q` en verde.

## 4. Verificación integral

- [ ] 4.1 Ejecutar `uv run pytest` y `uv run ruff check .` desde `estimador-cag/` y verificar que ambos terminan sin errores.
- [ ] 4.2 Ejecutar `openspec validate --all` desde la raíz y verificar que el change `2026-12-13-coherencia-totales-estimacion` y las seis specs canónicas pasan sin errores.
