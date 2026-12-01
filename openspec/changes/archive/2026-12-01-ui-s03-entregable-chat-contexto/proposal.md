# Proposal

## Why

La revisión de la sesión 03 dejó el veredicto en `almost_ready`: la interfaz funciona, pero el entregable exigido por el enunciado (`streamlit_app.py` en la raíz) no existe y la entrada usa `st.text_area` + `st.button` en lugar de `st.chat_input`. Además, el nivel opcional 3 pide visibilidad del system prompt, del contexto estático y del tiempo de respuesta, que hoy no aparece en el sidebar. El alumno pidió aplicar las tres propuestas con OpenSpec.

## What Changes

- Añadir `estimador-cag/streamlit_app.py` como punto de entrada delgado que delega en una función `render()` de `frontend/app.py`, sin duplicar lógica de UI. El comando del enunciado, `streamlit run streamlit_app.py`, pasa a funcionar desde `estimador-cag/`.
- Convertir `frontend/app.py` en un módulo con `render()`: la entrada de la transcripción pasa a ser `st.chat_input`, «Repetir idéntica» va al sidebar y el historial guarda turnos `user` y `assistant` con roles, visibles tras cada rerun.
- Exponer `GET /api/v1/context` de solo lectura con el system prompt activo y los ejemplos estáticos del CAG, sin invocar al LLM ni consumir el semáforo.
- Añadir el campo opcional `duration_ms` a la respuesta JSON y al evento `done` del streaming, medido por el servicio; la interfaz lo muestra como tiempo de la última llamada.
- Mostrar en el sidebar el system prompt y los ejemplos en solo lectura, y las métricas de la última llamada (modelo, tokens de entrada/salida y tiempo), manteniendo el historial fuera del payload enviado al modelo.
- Actualizar README y tests: entry point, `chat_input`, endpoint de contexto, `duration_ms` y persistencia del historial con roles.

No hay cambios breaking: los campos nuevos son opcionales y el entry point anterior `frontend/app.py` sigue siendo válido.

## Capabilities

### New Capabilities

_(ninguna)_

### Modified Capabilities

- `streamlit-ui`: punto de entrada en la raíz, entrada por `st.chat_input`, historial con roles y sidebar con contexto CAG y métricas de la última llamada.
- `estimations`: nuevo endpoint `GET /api/v1/context` y campo opcional `duration_ms` en la respuesta JSON y en el evento `done` del SSE.

## Impact

- Código: `estimador-cag/streamlit_app.py` (nuevo), `estimador-cag/frontend/app.py`, `frontend/client.py`, `frontend/presentation.py`, `app/routers/estimations.py`, `app/schemas/estimation.py`, `app/schemas/stream.py`, `app/services/llm_service.py`, `app/schemas/context.py` (nuevo).
- Tests: nuevos casos de entry point, UI con `AppTest`, contexto HTTP y `duration_ms`; los tests actuales de SSE, caché y errores deben seguir pasando.
- Documentación: `estimador-cag/README.md` y `README.md`.
- Dependencias: sin nuevas. `streamlit` ya está en el grupo `ui`; los tests de UI se ejecutan bajo `--group ui`.
- Seguridad: las claves siguen leyéndose solo en el backend desde `.env`; el prompt y los ejemplos son datos estáticos, no secretos; la transcripción y la estimación no se escriben en logs.
