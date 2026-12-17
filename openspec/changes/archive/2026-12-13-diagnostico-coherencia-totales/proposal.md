# Proposal

## Why

El 13 de diciembre de 2026 la petición `a728b81624ec4d78a6764ee9cba56c4f` terminó en 502 `invalid_output`: el modelo devolvió totales descuadrados y los dos intentos repitieron el mismo prompt con `temperature=0`. La causa del prompt ya se corrigió en `v3/system.j2` (regla de sumas exactas y tolerancia explícita), pero siguen sin implementar el registro discriminado de la causa y el detalle accionable del error. Este change captura ese trabajo pendiente y su verificación antes de pasar a `apply`.

## What Changes

- Separar los mensajes del validador de totales en cuatro causas —desajuste de semanas, desajuste de costes, coste cero con fases con coste y forma de fuera de alcance incompleta— conservando invariantes y tolerancia actuales (una semana y un 5 %).
- Propagar diagnósticos numéricos y booleanos (`cause`, `weeks_sum`, `total_weeks`, `phases_count`, `confidence_pct`, `marked`) desde la excepción de validación hasta el evento `llm_invalid_output_retry`, tanto en JSON como en streaming, sin exponer contenido rechazado y sin alterar `cache_key` ni `prompt_fingerprint`.
- Incluir una acción recomendada genérica y neutral en el literal `invalid_output`, compartido por la respuesta HTTP 502 y el evento `error` del streaming, sin atribuir el fallo a la descripción recibida.
- Añadir tests para causas discriminadas, campos de registro, ausencia de contenido sensible, huella estable entre reintentos e igualdad del detalle en HTTP y SSE.
- No se incluye: reintentos con mensajes de corrección al modelo, reparación local de totales, cambios en el esquema enviado al proveedor ni cambios en la taxonomía de códigos de error.
- La corrección de `v3/system.j2` y su golden ya están aplicadas en el árbol de trabajo; se registran aquí solo como antecedente, no como trabajo por hacer.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `estimations`: el mensaje estable de `invalid_output` DEBE incluir una acción recomendada genérica y neutral, idéntica en HTTP y SSE.
- `llm-abstraction`: el registro de reintentos por validación DEBE identificar la causa con valores numéricos y booleanos, sin contenido sensible y con huella estable.
- `prompt-templates`: la regla constructiva de totales y la tolerancia explícita en la plantilla por defecto `v3` quedan registradas como texto ya aplicado.

## Impact

- Código: `estimador-cag/app/schemas/estimation.py`, `app/services/llm_service.py` y `app/schemas/stream.py`. La plantilla `v3/system.j2` ya está modificada; no se vuelve a tocar.
- Tests: `tests/test_result_schema.py`, `tests/test_llm_service.py`, `tests/test_streaming.py` y, si hace falta, `tests/test_estimate.py`. El golden de `v3` ya está actualizado.
- Contrato HTTP/SSE: cambia solo el literal de `detail` de `invalid_output`; el código 502, el `X-Request-ID` y la forma del cuerpo no cambian. Los clientes que comparen literales en lugar del código deben migrar.
- Logs: nuevos campos numéricos y booleanos en `llm_invalid_output_retry`; ninguno contiene `description`, resumen, supuestos ni nombres de fase.
- Cache: sin cambios. El texto de `v3` ya cambió la huella del prompt en el trabajo previo; este change no altera la clave.
- Solapamiento: el change `2026-12-13-coherencia-totales-estimacion` cubre el mismo alcance. Este change se creó por decisión explícita para capturar la exploración; antes de archivar cualquiera de los dos hay que decidir cuál se sincroniza para no duplicar requirements en las specs canónicas.
