# Proposal: trazabilidad-logging-llm

## Why

El servicio ya logea consumo y coste, pero un incidente en producción no permite reconstruir **qué se envió al proveedor** ni **qué camino siguió la llamada**: no se registra `finish_reason`, los parámetros de generación ni el prompt efectivo; el failover y los reintentos de LiteLLM son invisibles; y `_log_failure` atribuye el fallo al modelo principal incluso cuando respondió/falló el secundario. Sin esos datos, una respuesta truncada puede cachearse como completa y una factura anómala no puede explicarse.

## What Changes

- Registrar los parámetros efectivos de generación y una huella del prompt (roles, longitudes, hash del contenido, versión del system prompt), sin volcar la transcripción ni la respuesta literal en el log, para respetar la regla CAG de no persistir transcripciones.
- Registrar `finish_reason` en cada respuesta del proveedor, tanto en la llamada normal como en streaming; tratar un `finish_reason` de truncamiento como respuesta incompleta que no se cachea.
- Registrar la ruta de la llamada: despliegue intentado, proveedor que respondió, si hubo fallback, número de reintentos y latencia por fase (cache, proveedor, total).
- Corregir el registro de fallos para que identifiquen el proveedor y modelo que realmente falló, no el configurado como principal.
- Emitir un evento de request HTTP completada con `status_code`, duración y `request_id`, de modo que el ciclo request/response pueda correlacionarse con los eventos del LLM.
- Mantener el contrato HTTP y SSE intacto: ningún campo nuevo en respuestas, ni dependencias nuevas.

## Capabilities

### New Capabilities

Ninguna. La trazabilidad es una propiedad transversal de las capacidades existentes.

### Modified Capabilities

- `llm-abstraction`: nuevos requisitos sobre registro de parámetros/huella del prompt, `finish_reason`, ruta de failover/reintentos, latencia por fase y exactitud del proveedor/modelo en fallos, en modos normal y streaming.
- `estimations`: nuevo requisito de evento de request completada con `status_code` y duración correlacionado con `X-Request-ID`; refuerzo del requisito de error controlado para que el log identifique al proveedor real que falló.

## Impact

- Código: `estimador-cag/app/main.py`, `estimador-cag/app/middleware.py`, `estimador-cag/app/services/llm_service.py`, `estimador-cag/app/routers/estimations.py`, `estimador-cag/app/services/cache.py` (solo si hace falta exponer la latencia de lookup).
- Tests: `test_llm_service.py`, `test_streaming.py`, `test_request_id.py`, nuevos casos para `finish_reason`, fallback y evento HTTP.
- Sin cambios en `EstimationResponse`, en los eventos SSE ni en el contrato de configuración. `structlog` y `litellm` ya están instalados; no se añaden dependencias.
- Riesgo: instrumentar callbacks del `Router` de LiteLLM puede acoplar el código a la API interna de la librería; la mitigación se decide en `design.md`.
