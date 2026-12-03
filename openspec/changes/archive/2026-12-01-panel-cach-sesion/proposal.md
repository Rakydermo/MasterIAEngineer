# Proposal

## Why

El panel de caché solicitado debe poder consultarse y reutilizarse sin tocar el servicio: la cache exacta ya funciona y cualquier cambio en su payload, claves o endpoints ampliaría la superficie de una arquitectura CAG que hoy no persiste transcripciones. La interfaz ya conserva en sesión cada transcripción enviada y su estimación completa, así que basta con exponer ese historial como panel lateral y reenviar la transcripción original por los endpoints existentes.

## What Changes

- Añadir un panel lateral derecho, colapsado por defecto, que liste las estimaciones completas de la sesión actual con título derivado del encabezado H2 de la estimación, fecha local de generación, tokens y coste originales, y un identificador corto local.
- Añadir una acción «Regenerar» por entrada que reenvía la transcripción guardada en sesión mediante el mismo endpoint que ya usa el modo seleccionado (SSE o JSON). La respuesta se inyecta en el chat como un turno nuevo del asistente y muestra el estado de caché real devuelto por el servicio.
- Hacer que el panel se reconstruya automáticamente tras cada estimación, sin polling ni servicios nuevos.
- Añadir `.streamlit/config.toml` con tema oscuro y acento naranja para que el aspecto no dependa de la configuración del navegador.
- El panel NO lista la caché del servidor: solo el historial estimable de la sesión. Un identificador local NO es la clave interna de caché. No se modifica el payload cacheado, las claves, los endpoints ni las specs del servicio.
- Sin cambios breaking.

## Capabilities

### New Capabilities

_(ninguna)_

### Modified Capabilities

- `streamlit-ui`: nuevo panel lateral derecho de entradas reutilizables de la sesión, acción de regeneración desde el historial y tema oscuro con acento naranja.

## Impact

- Código: `estimador-cag/frontend/app.py` y `estimador-cag/frontend/presentation.py`; nuevo `estimador-cag/.streamlit/config.toml`. Sin cambios en `estimador-cag/app/`, esquemas, endpoints ni Redis.
- Tests: nuevos casos en `estimador-cag/tests/test_app_ui.py` para listado, toggle, regeneración y badge; los tests existentes de envío, historial y contexto deben seguir pasando.
- Documentación: `estimador-cag/README.md` y `README.md` para describir el panel y su alcance de sesión.
- Dependencias: ninguna. Streamlit y httpx ya están en el grupo `ui`.
- Seguridad/privacidad: la transcripción permanece en `st.session_state` del navegador, igual que hoy; no se persiste en un backend nuevo ni se escribe en logs. La UI sigue sin mostrar la clave interna de caché.
