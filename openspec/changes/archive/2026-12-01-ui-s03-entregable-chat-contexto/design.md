# Design

## Context

La revisión de la sesión 03 (`reports/session_03_review.md`) encontró dos incumplimientos bloqueantes y un nivel opcional sin implementar. La interfaz actual es un script de Streamlit en `estimador-cag/frontend/app.py` que consume el servicio FastAPI por HTTP: no importa `app/`, no envía el historial al modelo y usa `st.write_stream` sobre los eventos SSE. El servicio ya construye el system prompt en `build_system_prompt()` con los ejemplos estáticos de `app/context/examples.py`, y el middleware registra `duration_ms` en el log de cada petición. La motivación está en `proposal.md` y el contrato en los specs del change.

## Goals / Non-Goals

**Goals:**
- Un único renderizado de la interfaz, alcanzable desde `streamlit_app.py` y desde `frontend/app.py`.
- Entrada por `st.chat_input` con historial persistente que incluya turnos del usuario y del asistente.
- Exponer el contexto CAG estático y la duración de la última llamada sin acoplar la UI a la capa de aplicación.
- Mantener el comportamiento actual de SSE/JSON, caché, errores parciales, exportación y métricas de sesión.

**Non-Goals:**
- Cambiar el contrato existente de `POST /api/v1/estimate` y `POST /api/v1/estimate/stream` más allá de añadir un campo opcional.
- Persistir transcripciones, historial ni contexto del usuario en el servicio.
- Añadir autenticación, limitación de tasa ni SDKs de proveedor.
- Cambiar la arquitectura CAG ni el manejo de claves desde `.env`.

## Decisions

**1. Entry point delgado con `render()` en lugar de mover o copiar la app.**
`streamlit_app.py` contiene solo el docstring, `from frontend.app import render` y `render()`. La UI se refactoriza a una función `render()`; el fichero antiguo queda como entry point alternativo con `if __name__ == "__main__": render()`. Un `import frontend.app` directo sería incorrecto porque `sys.modules` cachea el módulo y el código de nivel superior no se repetiría en los reruns de Streamlit. Copiar el código al root crearía dos fuentes de verdad, y moverlo rompería docs y tests. Alternativa descartada: `runpy.run_path`, que oculta el límite de renderizado y complica los tests. `st.set_page_config` debe ser la primera llamada `st.*` dentro de `render()`.

**2. `st.chat_input` con historial con roles y replay en el sidebar.**
Se eliminan `draft` y el botón «Enviar»; `st.chat_input` devuelve texto solo en el rerun del envío, por lo que no hacen falta estados `pending` ni `st.rerun()` adicionales. El estado se inicializa con `setdefault` y el radio lleva `key="mode"` sin reasignación manual, para evitar `StreamlitWidgetAlreadyInstantiatedError`. El turno del usuario se guarda al enviar y se dibuja desde el bucle de historial con `role`; la respuesta del asistente solo se guarda si `is_complete(...)`. «Repetir idéntica» pasa a `st.sidebar.button` y alimenta la misma variable de transcripción. `submit_mode="disable"` evita solapes durante `st.write_stream`. Alternativa descartada: burbuja de usuario efímera, que no cumple la persistencia visible pedida en Nivel 1.

**3. Contexto CAG mediante endpoint de solo lectura.**
Nuevo `GET /api/v1/context` en el router existente, con un esquema `ContextResponse` que devuelve `build_system_prompt()` y `ESTIMATION_EXAMPLES`. No llama al Router, al semáforo ni a la caché, y hereda el middleware de `X-Request-ID`. La UI añade `fetch_context()` en `frontend/client.py` y lo memoiza con `st.cache_data`. Alternativa descartada: importar `app/` desde Streamlit, que rompería la separación de capas y obligaría a compartir configuración de claves con la UI. El prompt incluye ya los ejemplos formateados; los ejemplos se devuelven también como datos estructurados para el panel.

**4. `duration_ms` opcional y medido en el servicio.**
Se añade `duration_ms: float | None` con default `None` a `EstimationResponse` y `StreamDone`. El servicio toma `time.perf_counter()` al iniciar la petición y calcula la duración en el hit de caché, en el éxito y antes del evento `done`; en streaming el `started` se propaga desde el preflight para incluir espera de semáforo y cache. El middleware ya mide la duración HTTP; el campo de la respuesta reutiliza el mismo origen conceptual sin duplicar almacenamiento. La entrada de caché sigue guardando solo estimación, modelo, proveedor y uso: la latencia se mide fresca en cada hit. Alternativa descartada: medir solo en la UI, que incluiría renderizado y no sería comparable con los logs. El default `None` mantiene compatibilidad con dobles y clientes actuales.

**5. Pruebas en dos niveles.**
Tests AST y de existencia para el entry point, sin importar Streamlit, para que `uv run pytest` (grupo `dev`) siga funcionando. Tests de UI con `streamlit.testing.v1.AppTest` bajo el grupo `ui`, con dobles de `httpx.Client` para verificar envío, no reenvío en rerun, replay, modo JSON y error parcial. Tests HTTP para el contexto y para `duration_ms` en miss e hit, JSON y SSE.

## Risks / Trade-offs

- **Riesgo:** los tests `AppTest` necesitan `streamlit` en el entorno de test. → Mitigación: ejecutarlos con `uv run --group dev --group ui pytest`; el resto de la suite no depende de Streamlit.
- **Riesgo:** cualquier llamada `st.*` antes de `render()` rompe `set_page_config`. → Mitigación: el entry point contiene únicamente import y llamada; test AST que prohíbe definiciones y otras llamadas.
- **Riesgo:** dos entry points pueden divergir. → Mitigación: ambos delegan en `render()` y la documentación lo indica explícitamente.
- **Riesgo:** `st.chat_input` pierde el borrador editable de 130 px. → Mitigación: «Repetir idéntica» conserva la última transcripción; la edición enriquecida queda fuera de este change.
- **Riesgo:** el endpoint de contexto expone el prompt estático. → Mitigación: contiene solo datos públicos y estáticos; nunca claves ni contenido de usuarios.
- **Riesgo:** campo `duration_ms` ausente en despliegues anteriores. → Mitigación: widget y esquema toleran `None`; desplegar primero el backend.

## Migration Plan

Sin migración de datos. Desplegar el servicio antes que la UI para que `GET /api/v1/context` y `duration_ms` existan cuando la interfaz los solicite; si no están, la UI muestra «no disponible» y sigue enviando estimaciones. Rollback: conservar `frontend/app.py` como entry point alternativo y revertir los cambios del servicio; los campos opcionales no rompen a clientes anteriores.

## Open Questions

_(ninguna)_
