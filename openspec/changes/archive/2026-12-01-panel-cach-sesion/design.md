# Design

## Context

Ver `proposal.md` para la motivación y `specs/streamlit-ui/spec.md` para el contrato. Estado real del código:

- `frontend/app.py` guarda en `st.session_state.messages` cada turno `user` y `assistant` completo. El turno del asistente guarda `text` y `metadata`, pero no `usage` estructurado ni fecha; ambos pueden añadirse en el mismo dict sin tocar el servicio.
- `_estimate()` ya reenvía una transcripción al endpoint JSON o SSE, renderiza el mensaje y devuelve `cache_hit`, `usage` y `duration_ms`. La acción de regeneración puede llamar a esa misma función.
- El payload de la cache exacta contiene `{estimation, model, provider, usage}`: ni transcripción ni fecha de creación. La clave es un SHA-256 irreversible. Por tanto el servicio no puede listar entradas ni reconstruir el prompt original sin cambiar su contrato.
- `st.chat_input` admite anidarse en columnas o contenedores (verificado en el docstring de Streamlit 1.67, `elements/widgets/chat.py`), así que el panel derecho no obliga a mover la entrada de chat.
- La interfaz usa `st.sidebar` a la izquierda para ajustes, métricas y contexto CAG. No hay `.streamlit/config.toml` ni estilos propios: el tema depende del navegador.
- Los tests de UI usan `AppTest` con un `FakeClient` de `httpx`; no hay red ni proveedor real.

## Goals / Non-Goals

**Goals:**

- Exponer como panel el historial ya disponible en la sesión, sin ampliar la API del servicio.
- Reutilizar la ruta de envío existente para que una regeneración produzca un hit real cuando la entrada siga vigente.
- Mantener la arquitectura CAG: no persistir transcripciones en un backend nuevo y no mostrar la clave interna de caché.
- Fijar el aspecto oscuro/naranja mediante configuración de la propia interfaz.

**Non-Goals:**

- Listar la caché global del servidor, compartida entre sesiones o workers.
- Modificar claves, payload, TTL, endpoints ni specs del servicio.
- Añadir dependencias, polling ni components externos.
- Cache semántica, búsqueda por similitud ni reconstrucción del prompt original desde el hash.

## Decisions

### D1. El panel se deriva del estado de sesión, no del servicio

Las entradas se construyen recorriendo `st.session_state.messages` y emparejando cada turno `user` con su asistente completo. No hay `GET /api/v1/cache/entries`.

Alternativa descartada: exponer las entradas desde el backend con `SCAN` sobre Redis e inspeccionar `_entries` en el backend en memoria. Obliga a ampliar el protocolo `Cache`, a añadir metadatos al payload y a decidir qué hacer con las entradas que no guardan transcripción; además rompe el alcance "solo front" acordado.

Consecuencia aceptada: el panel muestra solo lo generado por este navegador en esta sesión. Se dice explícitamente en la interfaz y en la documentación.

### D2. La regeneración reutiliza `_estimate()`

El botón de una entrada toma la transcripción guardada en el turno `user` y la pasa por la misma función que el envío normal, respetando el modo SSE/JSON seleccionado. No existe un endpoint de replay.

El badge NO se fuerza a "caché": se deriva del `cache_hit` real de la respuesta. Si es falso, se muestra el consumo real y un aviso de que la entrada ya no estaba vigente. El front no puede consultar `CACHE_ENABLED` sin tocar el servicio, así que no intenta adivinarlo.

Alternativa descartada: un `POST /api/cache/{id}/replay` que leyera directamente el payload. Requiere backend nuevo y, si la entrada expiró, no puede reconstruir la transcripción original.

### D3. Metadatos de la entrada, todos locales

- **Título**: primera línea que empiece por `## ` en la estimación; si no existe, un texto genérico con el identificador corto. El system prompt ya obliga a ese encabezado, así que no se guarda la transcripción para obtener el título.
- **Fecha**: timestamp local registrado al completar la estimación, en el dict del mensaje. Es la fecha de la sesión, no la del backend.
- **Tokens y coste**: el `usage` devuelto por la generación original, también en el dict del mensaje. En un hit el `usage` es cero, así que el panel sigue mostrando el coste de generación en lugar del de la regeneración.
- **Identificador corto**: `sha256` de la transcripción normalizada, truncado, calculado en el front. Es local y distinto de la clave del servicio; la UI continúa sin mostrar la clave interna.

Alternativa descartada: guardar los primeros caracteres de la transcripción como título. Persistiría texto del cliente en un estado adicional y acercaría el panel a un listado de transcripciones.

### D4. Columna derecha en lugar de mover el sidebar

`render()` crea dos columnas cuando el panel está abierto y deja el ancho completo cuando está cerrado. El toggle vive en `st.session_state` y empieza desactivado. La entrada de chat puede anidarse en la columna izquierda; el sidebar izquierdo existente no se toca.

Alternativa descartada: mover `section[data-testid="stSidebar"]` mediante CSS a la derecha. Depende de selectores internos de Streamlit y puede romperse con actualizaciones de versión.

La transición suave de ~200 ms se aplica como adorno CSS al contenedor del panel. No es una garantía funcional: `st.columns` se reconstruye en cada rerun, así que lo observable y exigible es el cambio de ancho sin superposición.

### D5. Tema mediante `.streamlit/config.toml`

Nuevo `estimador-cag/.streamlit/config.toml` con `[theme]`, `base = "dark"`, `primaryColor` naranja y colores de fondo/texto coherentes.

Alternativa descartada: CSS inline solo para el panel. Cumpliría el acento local pero dejaría el fondo y el texto dependientes del tema del navegador, que es justo lo que el requisito quiere evitar. El config.toml es nativo, no añade dependencias y afecta a toda la interfaz de forma consistente.

### D6. Reactividad por rerun, sin polling

Streamlit ya ejecuta el script completo después de cada interacción. Guardar los metadatos nuevos en el estado y reconstruir el panel en cada render basta para que aparezca una entrada nueva sin recarga.

Alternativa descartada: `st.fragment(run_every=...)` o un componente de autorefresco. Añadiría peticiones periódicas y consumo de Redis para observar una caché que este panel, por diseño, no consulta.

### D7. Helpers puros y tests sin red

La lógica de derivación de entradas va en `frontend/presentation.py` como funciones puras sobre la lista de mensajes, igual que `metadata_text()` y `record_estimation()`. `frontend/app.py` solo orquesta columnas, toggle y botones.

Los tests de `AppTest` amplían el `FakeClient` existente para comprobar listado, toggle, regeneración y badge. Como no hay peticiones GET nuevas, el fake actual sigue sirviendo para el contexto CAG.

## Risks / Trade-offs

- **El panel no ve entradas de otros navegadores ni workers** → se documenta como historial de sesión; si se necesita alcance global, será un change separado con endpoint backend.
- **Con `CACHE_ENABLED=false` o entrada expirada, «Regenerar» llama al modelo de verdad** → el badge usa el `cache_hit` real y se avisa cuando no hubo hit; nunca se afirma falsamente que la respuesta vino de caché.
- **El identificador corto no es la clave de caché** → se presenta como identificador local de la sesión; se mantiene la prohibición de mostrar la clave interna.
- **Animación de deslizamiento no garantizada con columnas** → se conserva el requisito funcional (ancho y sin superposición) y la transición CSS queda como mejora visual.
- **El tema config.toml afecta a toda la app** → decisión explícita del alcance; es nativo y reversible borrando el archivo.
- **El estado de sesión crece con metadatos por mensaje** → son unos pocos campos por estimación; no se añade la transcripción porque ya está en el turno `user`.

## Migration Plan

1. Añadir `.streamlit/config.toml` y verificar el aspecto con el tema del navegador en claro y oscuro.
2. Ampliar los mensajes guardados con `usage` y fecha; las sesiones ya abiertas simplemente muestran entradas sin esos campos hasta la siguiente estimación.
3. Añadir el panel y la acción de regeneración; ejecutar `uv run pytest` con el grupo `ui` instalado.
4. Rollback: retirar el panel y el archivo de tema. No hay datos que migrar en el servicio ni en Redis.

## Open Questions

Ninguna que afecte a specs, enfoque o desglose de tareas.
