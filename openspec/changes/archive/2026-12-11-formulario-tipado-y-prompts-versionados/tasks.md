# Tasks

## 1. Dependencia y empaquetado de plantillas

- [x] 1.1 Añadir `jinja2` a las dependencias del proyecto y sincronizar `uv.lock`; verificar que `uv sync --group dev` termina sin errores y que `uv run python -c "import jinja2"` funciona.
- [x] 1.2 Configurar el empaquetado para incluir los ficheros `.j2` como datos del paquete `app`; verificar que una prueba importa el loader y renderiza desde un directorio de trabajo distinto sin fallar por ruta.

## 2. Contrato tipado

- [x] 2.1 Definir `ProjectType`, `DetailLevel`, `OutputFormat`, `EstimationRequest` con `description` de 20 a 2000 caracteres no blanca y `EstimationResponse` con `text` y `prompt_version`; verificar con tests que los valores válidos se aceptan y que los campos ausentes, fuera de rango, en blanco o con enums desconocidos fallan.
- [x] 2.2 Retirar `transcription` del esquema y del payload del cliente; verificar que no queda ninguna referencia al campo antiguo en `app/` ni en `frontend/` mediante búsqueda y tests.

## 3. Plantillas versionadas y loader

- [x] 3.1 Crear `app/prompts/estimation/v1/system.j2` con el rol, el bloque condicional por `output_format`, el bloque condicional por `detail_level` y la inclusión de `examples.j2`; verificar con un test que cada combinación de enums produce la rama esperada.
- [x] 3.2 Crear `app/prompts/estimation/v1/user.j2` con `description` en un bloque delimitado y `examples.j2` con tres ejemplos propios; verificar que el render incluye los ejemplos una sola vez y que no hay texto de ejemplo duplicado en Python.
- [x] 3.3 Implementar `app/prompts/loader.py` con `Environment` de Jinja2, `StrictUndefined`, `trim_blocks=True`, `lstrip_blocks=True` y `render_estimation_prompt(request, version="v1") -> (system, user)`; verificar con golden tests por petición y versión, con un test de variable ausente y con un test que selecciona otra versión disponible sin cambiar el llamador.
- [x] 3.4 Migrar los tres ejemplos de `app/context/examples.py` a `examples.j2` y eliminar el formateador Python; verificar que el contenido renderizado coincide con los ejemplos anteriores y que no queda una segunda fuente de verdad.

## 4. Servicio, huella y cache

- [x] 4.1 Sustituir la construcción del system prompt en `llm_service.py` por los mensajes devueltos por el loader a partir de la petición tipada, manteniendo el resultado interno con modelo, proveedor, uso, coste, `cache_hit` y latencia; verificar que el doble del Router recibe los mensajes renderizados de `v1`.
- [x] 4.2 Propagar `prompt_version` al resultado y a la huella del log; verificar con tests que la huella incluye la versión de la plantilla y que ni `description` ni la estimación literal aparecen en los eventos.
- [x] 4.3 Incluir la versión del prompt en la clave de cache y elevar la versión del payload almacenado; verificar que dos peticiones que solo difieren en la versión producen claves distintas, que los espacios en `description` siguen normalizándose y que las entradas del contrato anterior no se sirven.

## 5. Contrato HTTP

- [x] 5.1 Cambiar `POST /api/v1/estimate` para responder `EstimationResponse` con solo `text` y `prompt_version`; verificar con tests HTTP que el cuerpo contiene exactamente esos campos, que las peticiones inválidas devuelven 422 sin llamar al proveedor y que se conserva `X-Request-ID`.
- [x] 5.2 Adaptar `POST /api/v1/estimate/stream` al mismo cuerpo tipado y hacer que el evento `done` contenga `text` y `prompt_version`; verificar con tests SSE el orden `meta`/`delta`/`done`, el hit de cache, el error parcial y la ausencia de los campos retirados.
- [x] 5.3 Retirar `GET /api/v1/context` y su esquema; verificar que la ruta devuelve 404 y que no queda código que importe el antiguo formateador de ejemplos.

## 6. Interfaz Streamlit

- [x] 6.1 Sustituir `st.chat_input` y el historial por un `st.form` con descripción y los tres selectores, y cambiar el payload del cliente a los cuatro campos tipados; verificar con `AppTest` que un envío produce una única petición JSON y que un rerender no reenvía.
- [x] 6.2 Mostrar el texto y `prompt_version` de la respuesta y los errores con su `request_id`; verificar con `AppTest` que una respuesta 422 no muestra estimación y que una respuesta sin versión indica «no disponible» sin romper la vista.
- [x] 6.3 Retirar el selector de modo, el panel de contexto, las métricas, «Repetir idéntica», la exportación y el aviso de historial; verificar que la interfaz indica que cada envío es independiente y que no quedan llamadas al endpoint de contexto.

## 7. Documentación y verificación final

- [x] 7.1 Actualizar `README.md` y `estimador-cag/README.md` con el nuevo contrato, el formulario, la dependencia `jinja2` y la convención `v1/`; verificar que no queda documentación que recomiende enviar `transcription` ni usar el chat.
- [x] 7.2 Adaptar los tests existentes de estimación, validación, streaming, cache, trazabilidad y UI al contrato tipado; verificar que `uv run pytest` y `uv run --group dev --group ui pytest` pasan sin red, Redis ni claves reales.
- [x] 7.3 Ejecutar `uv run ruff check .` desde `estimador-cag/` y `openspec validate --all` desde la raíz; verificar que ambos terminan sin errores.
- [x] 7.4 Añadir `prompt_version` al evento de cierre `estimation_completed` en éxito, hit de cache y streaming; verificar con tests que el campo aparece en los logs de cierre y que `openspec validate --all` sigue pasando.
