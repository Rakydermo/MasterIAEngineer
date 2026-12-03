# Tasks

## 1. Tema oscuro con acento naranja

- [x] 1.1 Crear `estimador-cag/.streamlit/config.toml` con `[theme]`, `base = "dark"`, `primaryColor` naranja y colores de fondo y texto coherentes; verificar que el archivo existe y que Streamlit lo lee al arrancar sin errores de configuración.

## 2. Metadatos de entrada y helpers puros

- [x] 2.1 Añadir en `frontend/presentation.py` una función que derive entradas de la lista de mensajes de sesión: par usuario/asistente completo, título desde la primera línea `## ` con fallback, fecha local, `usage` e identificador corto local; verificar con tests unitarios que devuelve una entrada por par completo y ninguna para estimaciones incompletas.
- [x] 2.2 Añadir helpers para el identificador local (`sha256` de la transcripción normalizada truncado) y para el texto del badge de regeneración; verificar que el identificador es estable, distinto entre transcripciones y distinto de cualquier clave `estimation:v1:` del servicio.
- [x] 2.3 Ampliar en `frontend/app.py` el dict guardado por cada estimación completada con `usage` estructurado y fecha local; verificar con `AppTest` que el mensaje del asistente contiene ambos campos y que los tests existentes de historial siguen pasando.

## 3. Panel lateral derecho

- [x] 3.1 Añadir en `frontend/app.py` el estado `cache_panel_open` en `st.session_state`, colapsado por defecto, y un control visible para alternarlo; verificar con `AppTest` que el valor inicial es falso y que el control lo invierte sin enviar peticiones.
- [x] 3.2 Dividir el render en columnas: ancho completo cuando el panel está cerrado y columna izquierda de chat más columna derecha de panel cuando está abierto, sin superposición; verificar con `AppTest` que el historial y `st.chat_input` siguen renderizándose en ambos estados y que no se envían peticiones por el cambio de columnas.
- [x] 3.3 Renderizar la lista de entradas en la columna derecha con título, fecha, tokens, coste e identificador corto, más el mensaje de estado vacío «Aún no hay estimaciones en caché»; verificar con `AppTest` el caso vacío y el caso con dos estimaciones completas, comprobando que no aparece la clave interna de caché.
- [x] 3.4 Añadir el CSS de transición del panel como mejora visual, sin depender de él para el ancho; verificar que la hoja de estilos se inyecta y que los tests de layout no fallan si el navegador no anima.

## 4. Regeneración desde el panel

- [x] 4.1 Añadir un botón «Regenerar» por entrada que guarde la transcripción original como petición pendiente y provoque un rerun sin tocar el último envío manual; verificar con `AppTest` que pulsarlo una vez produce exactamente una petición nueva.
- [x] 4.2 Reenviar la transcripción pendiente mediante `_estimate()` con el modo SSE/JSON vigente y añadir el turno del usuario y la respuesta del asistente al historial; verificar que la URL y el cuerpo coinciden con los de un envío manual en cada modo.
- [x] 4.3 Derivar el badge del `cache_hit` real de la respuesta y mostrar un aviso cuando sea falso; verificar con `AppTest` los dos casos (hit y miss) y que el mensaje nunca afirma que vino de caché cuando el servicio no lo indicó.
- [x] 4.4 Limpiar la petición pendiente después de usarla y garantizar que los reruns por toggle, cambio de modo o despliegue no reenvían; verificar que un segundo rerun sin pulsar «Regenerar» no añade peticiones.

## 5. Verificación integral y documentación

- [x] 5.1 Ejecutar `uv run pytest` desde `estimador-cag/` con el grupo `ui` instalado y comprobar que pasan los tests nuevos y los existentes de envío, historial, contexto y errores parciales.
- [x] 5.2 Ejecutar `uv run ruff check .` desde `estimador-cag/` y corregir cualquier aviso introducido en los archivos de la interfaz.
- [x] 5.3 Documentar en `estimador-cag/README.md` y `README.md` que el panel refleja el historial de la sesión, no la caché del servidor, y que «Regenerar» usa los endpoints existentes con el badge real; verificar que la sección de interfaz menciona ambos puntos.
- [x] 5.4 Validar el change con `openspec validate --all` desde la raíz y comprobar que no aparecen cambios en specs canónicas ni en la capa `app/`.
