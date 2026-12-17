# Design

## Context

Los hallazgos de guardrails llevan `category`, `score`, `threshold` y `policy`, pero nunca el texto detectado; por eso pueden escribirse en logs. El error de entrada, en cambio, se construía solo con el texto base de `ERROR_DETAILS["input_rejected"]` y la excepción no transportaba las categorías. Ver `proposal.md` para la motivación.

## Goals / Non-Goals

**Goals:**

- Propagar las categorías que bloquean desde el guardrail hasta el detalle expuesto, con una única función de construcción compartida por HTTP y SSE.
- Mantener la garantía de no filtrar descripción, patrón, score ni dato detectado.

**Non-Goals:**

- Cambiar el vocabulario de códigos de error ni los estados HTTP.
- Añadir categorías a `invalid_output`, `timeout`, `upstream`, `capacity`, `rate_limit` o `config`.
- Cambiar la versión de política ni invalidar entradas de cache.
- Exponer scores o umbrales al cliente.

## Decisions

- **Categorías en el detalle, no en un campo nuevo**: se conserva la forma de `detail` que ya consumen `frontend/client.py` y `frontend/presentation.py`. Alternativa descartada: un campo estructurado `categories` exigía cambiar el contrato de error en dos transportes y en la UI.
- **Solo categorías con política `exception`**: son las que realmente causan el bloqueo; un hallazgo de `fix` o `filter` no debe aparecer como motivo de un rechazo.
- **Ordenadas y desduplicadas**: `sorted(set(...))` hace el detalle determinista y estable entre peticiones equivalentes.
- **Una sola función de formato**: `error_detail(code, categories=())` construye el texto; HTTP y SSE la invocan con el mismo argumento para que no divergan.
- **Sin contenido sensible**: la categoría es un identificador cerrado (`pii:iban`, `pii:phone`, `pii:email`, `prompt_injection`, `moderation`); el valor detectado nunca se incluye.

## Risks / Trade-offs

- [La UI muestra categorías técnicas] → se acepta: son estables y permiten corregir la descripción; el texto base sigue explicando el rechazo.
- [Un change futuro añade categorías con nombres internos] → el generador debe seguir usando identificadores cerrados, no mensajes libres.
- [Tests dependientes del `.env` local con `enforce`] → `tests/conftest.py` fija `GUARDRAILS_MODE=log_only` y `tests/test_config.py` fuerza `LLM_STREAM_MAX_DURATION_S=None`.

## Migration Plan

Sin migración: es un cambio aditivo en el texto de un error ya existente. Rollback: revertir los cinco módulos de código y los tests; el formato vuelve al detalle genérico sin categorías.

## Open Questions

Ninguna.
