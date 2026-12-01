# Tasks

## 1. Servicio: contexto CAG consultable

- [x] 1.1 Crear `app/schemas/context.py` con `ContextExample` y `ContextResponse`, y añadir `GET /api/v1/context` al router existente devolviendo `build_system_prompt()` y `ESTIMATION_EXAMPLES` sin llamar al LLM, al semáforo ni a la caché; verificar con `tests/test_context.py` que responde 200, trae `X-Request-ID` y no contiene claves.
- [x] 1.2 Comprobar que el endpoint no consume concurrencia ni caché con dobles que fallan si se llaman; verificar que el test pasa sin red.

## 2. Servicio: duración de la estimación

- [x] 2.1 Añadir `duration_ms: float | None = None` a `EstimationResponse` y `StreamDone`; verificar que los modelos y los dobles actuales siguen pasando sin el campo.
- [x] 2.2 Medir `duration_ms` desde el inicio de la petición en éxito, hit de caché y cierre del stream, propagando el instante inicial desde el preflight; verificar con tests de JSON y SSE en miss e hit que el valor es numérico y mayor o igual que cero.
- [x] 2.3 Confirmar que la entrada de caché sigue sin almacenar `duration_ms` y que un fallo de medición deja el campo en `null` sin romper la respuesta; verificar con tests dedicados.

## 3. Interfaz: render() y entrada de chat

- [x] 3.1 Refactorizar `frontend/app.py` para exponer `render()` con `setdefault` en el estado, radio con `key="mode"` y sin reasignación manual ni clave `draft`; verificar que el entry point alternativo sigue funcionando y que no hay llamadas `st.*` antes de `set_page_config`.
- [x] 3.2 Sustituir `st.text_area` y `st.button` por `st.chat_input` con `submit_mode="disable"` y mover «Repetir idéntica» al sidebar; verificar con `AppTest` que un envío produce una petición SSE y que un rerun por cambio de modo no reenvía.
- [x] 3.3 Guardar turnos `user` y `assistant` con roles en el historial persistente, añadiendo el asistente solo cuando `is_complete(...)`; verificar con `AppTest` que dos envíos seguidos dejan cuatro mensajes visibles y que un stream con `error` no añade el texto parcial.

## 4. Interfaz: contexto y última llamada

- [x] 4.1 Añadir `fetch_context()` a `frontend/client.py` y los helpers `duration_text` y `last_call_text` a `frontend/presentation.py`; verificar con tests sin red la URL, el manejo de errores y el texto con `duration_ms` nulo.
- [x] 4.2 Mostrar en `st.sidebar` el system prompt y los ejemplos en solo lectura mediante `st.cache_data`, y las métricas de la última llamada (modelo, tokens de entrada/salida y tiempo); verificar con `AppTest` que el panel aparece y que un fallo del endpoint no bloquea los envíos.

## 5. Punto de entrada del enunciado

- [x] 5.1 Crear `estimador-cag/streamlit_app.py` con solo el docstring, `from frontend.app import render` y `render()`; verificar con un test AST que existe, delega en `render()` y no define lógica propia.
- [x] 5.2 Verificar manualmente que `uv run --group ui streamlit run streamlit_app.py` abre la interfaz desde `estimador-cag/`.

## 6. Documentación y verificación final

- [x] 6.1 Actualizar `estimador-cag/README.md` y `README.md` con el nuevo comando de arranque y la nota de que `frontend/app.py` sigue siendo válido; verificar que no queda documentación que recomiende solo el antiguo entry point.
- [x] 6.2 Ejecutar `uv run pytest` y `uv run --group dev --group ui pytest` desde `estimador-cag/`, y `openspec validate --all` desde la raíz; verificar que no hay fallos y que el change valida.
