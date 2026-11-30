# Proposal: ui-streamlit

## Why

El servicio `estimador-cag` expone `/health`, `/api/v1/estimate`, `/api/v1/estimate/stream`, caché exacta, taxonomía de errores y `X-Request-ID`, pero solo se puede ejercitar con curl, Postman o Swagger. Para que una persona no técnica lo use —y para depurar el propio desarrollo— falta una interfaz web que muestre el texto progresivamente y haga visible el comportamiento de la caché sin obligar a leer logs.

## What Changes

- Añadir una aplicación Streamlit dentro del repositorio que consume el servicio por HTTP, sin importar su código ni compartir estado con él.
- Selector de modo en la barra lateral: `SSE` por defecto y `JSON` como alternativa, con el mismo cuerpo `{"transcription": ...}`.
- Modo `SSE`: consumo progresivo de los eventos `meta`, `delta`, `done` y `error`, con renderizado incremental del markdown y manejo de errores HTTP previos al stream.
- Modo `JSON`: petición a `/api/v1/estimate` y presentación de la respuesta completa en la misma tarjeta de metadatos.
- Indicador de caché derivado de `cache_hit` (`HIT`/`MISS`) y del `usage` a cero, junto con `model`, `provider`, tokens, `cost_usd` y el `X-Request-ID` de la respuesta. No se expone la clave interna de caché.
- Botón «Repetir idéntica» para reenviar la misma transcripción y demostrar el hit de caché; acumulado de peticiones, aciertos, tokens y coste de la sesión; copiar y descargar la estimación en markdown.
- Historial de la interfaz como registro de estimaciones independientes: cada envío es una petición nueva y el historial visible no se envía al modelo, porque el servicio es CAG y no acepta mensajes previos.
- Dependencias nuevas solo para la UI (`streamlit`, `httpx`) en un grupo de dependencias separado; el contrato HTTP/SSE del servicio y el cambio `trazabilidad-logging-llm` quedan intactos.

## Capabilities

### New Capabilities

- `streamlit-ui`: interfaz web conversacional sobre el servicio de estimaciones, con modos SSE y JSON, streaming progresivo, indicador de caché, metadatos de la petición y métricas de sesión.

### Modified Capabilities

Ninguna. El comportamiento observable del servicio HTTP existente no cambia.

## Impact

- Código: nuevo directorio `estimador-cag/frontend/` con la aplicación Streamlit y un módulo cliente/parser de SSE; sin cambios en `estimador-cag/app/`.
- Dependencias: nuevo grupo `ui` en `estimador-cag/pyproject.toml` (`streamlit`, `httpx`), con el consiguiente reajuste de `uv.lock`.
- Documentación: `estimador-cag/README.md` explica cómo arrancar la UI y qué muestra cada indicador.
- Tests: pruebas del parser SSE y de la lógica de presentación con respuestas simuladas, sin red ni claves reales.
- Riesgo acotado: Streamlit re-ejecuta el script en cada interacción, así que el historial y las métricas viven en `st.session_state`; el streaming se realiza en Python para no introducir JavaScript.
