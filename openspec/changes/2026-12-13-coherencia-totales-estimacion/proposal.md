# Proposal

## Why

El 13 de diciembre de 2026 una petición válida (`request_id=7ca41befa9884f82b33e076d8244fbf7`) terminó en 502 `invalid_output`: el modelo devolvió fases coherentes en forma, pero con totales que no cuadraban, y los dos intentos acotados repitieron el mismo prompt con `temperature=0` hasta agotarse. El guardarraíl actuó según la spec «Resultado estructurado validado» —«Totales incoherentes»—, así que el fallo no es un bug del validador: es una instrucción de prompt ambigua (`v3/system.j2:25` dice solo *"allowing only rounding differences"*, sin definir la tolerancia de una semana ni dar regla constructiva), una observabilidad que no distingue entre totales descuadrados y forma de fuera de alcance incompleta (ambos comparten el mensaje `total_duration_weeks does not match the phases` en `estimation.py:137` y `:141`), y un detalle de error que no ofrece al usuario una acción útil. La causa es de prompt y de contrato visible, no de política de reintentos.

## What Changes

- La plantilla `v3` DEBE instruir al modelo para calcular `total_duration_weeks` como suma exacta de `duration_weeks` y `total_cost_eur` como suma exacta de `cost_eur`, declarando explícitamente la tolerancia ya vigente (una semana y un 5 % del coste). Se resuelve la contradicción interna entre *"adapt the content ... instead of copying the examples"* (`system.j2:3`) y *"Do not use general knowledge to invent ... figures"* (`system.j2:36`): recalcular totales al adaptar fases es una operación, no invención. `v1` y `v2` y sus golden permanecen intactos.
- El registro de reintentos por validación DEBE distinguir la causa concreta sin exponer contenido: `weeks_sum`, `total_weeks`, `phases_count`, `confidence_pct` y `marked` en el evento `llm_invalid_output_retry`, y mensajes de validación distintos para «suma de semanas descuadrada», «suma de costes descuadrada» y «forma de fuera de alcance incompleta». Hoy las tres comparten literal, por lo que el log no permite diagnosticar.
- El detalle del error `invalid_output` DEBE incluir una acción recomendada genérica y neutral, sin atribuir la causa a la descripción del usuario: el fallo observado fue aritmético, no falta de detalle. El texto sigue siendo estable, sin contenido rechazado ni mensaje del proveedor, y se comparte entre la respuesta HTTP 502 y el evento SSE como hoy.
- No se incluye: añadir mensajes de corrección al prompt entre intentos. Es una decisión registrada en `design.md:46-48` del change `2026-12-12-guardrails-validacion-outputs` y en dos requirements de `llm-abstraction`; además, `cache_key` y `prompt_fingerprint` se calculan antes del bucle (`llm_service.py:592-605`, `:613`), por lo que guardar bajo esa clave una respuesta generada con un prompt corregido violaría «Cache exacto de estimaciones». Tampoco se incluye recalcular totales en local y devolverlos: `estimations` exige tratar el resultado como inválido y `design.md:44` exige entregar solo lo validado.
- Sin dependencias nuevas, sin cambios en el esquema de salida, sin persistencia de descripciones y sin modificar la taxonomía de códigos de error.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `prompt-templates`: nuevo requirement sobre la regla constructiva y la tolerancia explícita de totales en la plantilla por defecto `v3`, con su scenario de golden.
- `llm-abstraction`: el registro de reintentos por validación DEBE conservar la causa discriminada con valores numéricos y booleanos, sin contenido del resultado rechazado.
- `estimations`: el mensaje estable de `invalid_output` DEBE incluir una acción recomendada genérica, manteniéndose sin filtración de contenido ni del mensaje del proveedor.

## Impact

- Código: `estimador-cag/app/prompts/estimation/v3/system.j2`, `app/schemas/estimation.py`, `app/services/llm_service.py` y `app/schemas/stream.py`.
- Tests: actualizar el golden SHA de `v3` en `tests/test_prompts.py:50`, añadir aserciones para la regla de totales, para los mensajes discriminados del validador y para el nuevo detalle de `invalid_output` en JSON y SSE. El resto de los golden (`v1`, `v2`) no cambia.
- Contrato HTTP: cambia el texto de `detail` del 502 `invalid_output` y del evento SSE `error` con el mismo código. El código, el `X-Request-ID` y la forma del cuerpo no cambian. Los clientes que comparen el literal en lugar del código deben migrar.
- Cache: cambiar el texto de `v3` altera la huella del prompt y, por tanto, la clave exacta; las entradas derivadas con la plantilla anterior quedan inalcanzables sin vaciar Redis, comportamiento ya previsto en «Cambio del contexto CAG».
- Logs: nuevos campos numéricos en `llm_invalid_output_retry`; ningún campo nuevo contiene `description`, resumen, supuestos ni nombres de fase.
- Secuencia: este change asume las specs canónicas ya sincronizadas de `2026-12-12-guardrails-validacion-outputs`, que está completo pero aún no archivado y sin commitear. No modifica sus decisiones sobre reintentos sin feedback.
