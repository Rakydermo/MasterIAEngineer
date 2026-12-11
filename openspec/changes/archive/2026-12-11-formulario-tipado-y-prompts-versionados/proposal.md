# Proposal

## Why

El prompt del estimador vive hoy en el textarea del usuario y en un f-string del endpoint: no se puede versionar, revisar ni testear, y dos usuarios con la misma intención obtienen prompts distintos. El espacio de tareas del estimador es acotado, así que la variabilidad legítima está en los parámetros, no en las instrucciones. Este change mueve el prompt al backend como artefacto de software versionado y convierte la entrada en un formulario tipado.

## What Changes

- **BREAKING** El cuerpo de `POST /api/v1/estimate` y `POST /api/v1/estimate/stream` deja de ser `{"transcription": ...}` y pasa a ser `EstimationRequest`: `description` (20..2000 caracteres), `project_type`, `detail_level` y `output_format`, los tres últimos como enums.
- **BREAKING** La respuesta pasa a ser `EstimationResponse{text, prompt_version}`. Salen del contrato HTTP `estimation`, `model`, `provider`, `usage`, `cache_hit` y `duration_ms`, también del evento `done` del stream. La capa interna conserva esos datos para logs y cache.
- **BREAKING** La interfaz sustituye `st.chat_input` y el historial por un `st.form` con los cuatro campos; cada envío es una petición independiente. Desaparecen el panel de contexto CAG, «Repetir idéntica», las métricas de sesión y la exportación, que dependían del contrato anterior.
- El prompt sale del endpoint: `app/prompts/estimation/v1/system.j2`, `user.j2` y `examples.j2`, con `render_estimation_prompt(request, version="v1") -> (system, user)` usando `Environment` de Jinja2 con `StrictUndefined`, `trim_blocks=True` y `lstrip_blocks=True`.
- `system.j2` define el rol, un bloque condicional por `output_format`, otro por `detail_level` e incluye `examples.j2`; `user.j2` envuelve `description`.
- `prompt_version` viaja en la respuesta, en la huella del prompt registrada en logs, en el evento de cierre `estimation_completed` (tanto en éxito como en hit de cache, en JSON y en SSE) y en la clave de cache, de modo que dos versiones no puedan compartir una entrada cacheada.
- Se migran los ejemplos existentes en `app/context/examples.py` a `examples.j2`, dejando una sola fuente de verdad.
- Se añaden tests de renderizado de plantillas (rama por enum, include, variable no definida, golden por versión) y se ajustan los tests HTTP y de UI al contrato nuevo.

## Capabilities

### New Capabilities

- `prompt-templates`: el prompt como artefacto de software: plantillas Jinja2 versionadas, loader con renderizado estricto, inclusión de ejemplos y tests del compilador de plantillas.

### Modified Capabilities

- `estimations`: request tipada y respuesta `{text, prompt_version}` en JSON y SSE; retirada de los campos del contrato anterior.
- `streamlit-ui`: formulario `st.form` en lugar de chat e historial; envío independiente con parámetros tipados.
- `llm-abstraction`: la versión del prompt pasa a ser la versión de la plantilla (`v1`, `v2`) y entra en la huella y en la clave de cache; la normalización de espacios se aplica a `description`.

## Impact

- Código: `estimador-cag/app/schemas/estimation.py`, nuevo `estimador-cag/app/prompts/loader.py` y `estimador-cag/app/prompts/estimation/v1/*.j2`, `app/services/llm_service.py`, `app/services/cache.py`, `app/routers/estimations.py`, `app/context/examples.py`, `frontend/app.py`, `frontend/client.py`, `frontend/presentation.py`.
- Dependencias: nueva dependencia `jinja2` en el proyecto y actualización de `uv.lock`.
- Tests: nuevos tests del loader y de las plantillas; adaptación de los tests de validación, estimación, streaming, cache y UI al contrato tipado.
- Documentación: `README.md` y `estimador-cag/README.md`, incluido el contrato HTTP y el comando de arranque de la interfaz.
- Seguridad: las claves siguen solo en el backend; la plantilla y los ejemplos son datos estáticos; ni `description` ni la estimación literal se escriben en logs.
