# Proposal

## Why

El rechazo de contenido (`input_rejected`) devolvía un texto genérico sin indicar qué regla disparó, así que el usuario de la UI no podía corregir su descripción y el soporte necesitaba el `request_id` y el log para saber si fue IBAN, teléfono, email, inyección o moderación. La categoría del guardrail ya existe y es segura para exponer: es estable y no contiene el dato detectado.

## What Changes

- El detalle de `input_rejected` incluye las categorías de los hallazgos que bloquearon, en forma `category=<categoría>`, ordenadas y sin duplicados.
- El mismo detalle se usa en la respuesta HTTP 400 y en cualquier evento `error` del stream posterior al primer evento.
- La UI muestra ese detalle junto al `request_id`, sin mostrar el valor detectado ni el patrón.
- Los códigos de error distintos de `input_rejected` conservan su texto actual.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `guardrails`: se añade el requisito de comunicar al cliente las categorías estables que causaron el bloqueo, sin exponer contenido.
- `estimations`: el detalle de `input_rejected` pasa de ser solo genérico a genérico con categorías; el contrato HTTP y SSE comparten el mismo texto.
- `streamlit-ui`: el mensaje visible ante un rechazo de entrada incluye las categorías devueltas por el servicio.

## Impact

- Código: `app/schemas/stream.py`, `app/services/guardrails.py`, `app/services/llm_service.py`, `app/routers/estimations.py`.
- UI: consume el `detail` existente de `ApiError`; no cambia el cliente HTTP ni el formulario.
- Tests: `tests/test_guardrails_integration.py` (JSON y SSE con IBAN, teléfono y email), más ajustes de hermeticidad en `tests/conftest.py` y `tests/test_config.py`.
- Sin dependencias nuevas, sin cambios de configuración y sin migración de cache: la versión de política de guardrails no cambia.
