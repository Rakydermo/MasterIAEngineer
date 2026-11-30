# Tasks

## 1. Preparación

- [x] 1.1 Crear `estimador-cag/frontend/` con los módulos de cliente, parser y aplicación, y añadir el grupo `ui` con `streamlit` y `httpx` en `pyproject.toml`; verificación: `uv sync --group ui` instala sin errores y `frontend/` contiene los módulos previstos
- [x] 1.2 Definir la URL base del servicio desde variable de entorno con valor por defecto `http://127.0.0.1:8000`; verificación: una prueba comprueba el valor por defecto y el valor sobrescrito

## 2. Cliente y parser SSE

- [x] 2.1 Implementar el parser de frames SSE que produce eventos tipados `meta`, `delta`, `done` y `error`, uniendo las líneas `data:` de un mismo frame e ignorando `id:` y `retry:`; verificación: pruebas unitarias con frames sintéticos afirman el orden, la unión de líneas y el descarte de campos no usados
- [x] 2.2 Implementar el cliente HTTP de streaming que entrega fragmentos de texto y conserva el `X-Request-ID`; verificación: prueba con una respuesta SSE simulada que afirma los fragmentos recibidos en orden y la cabecera expuesta
- [x] 2.3 Implementar el cliente del modo JSON con lectura de `detail` y cabecera `X-Request-ID` en errores HTTP; verificación: pruebas con respuestas 200 y 422 simuladas que afirman el cuerpo devuelto y el mensaje de error

## 3. Interfaz

- [x] 3.1 Construir el selector de modo en la barra lateral con `SSE` por defecto y el aviso de que el historial no se envía al modelo; verificación: revisión manual de la interfaz y prueba del valor inicial del estado de sesión
- [x] 3.2 Renderizar la estimación progresivamente en modo SSE, mostrando el texto completo de una vez en los aciertos de caché; verificación: prueba con una secuencia simulada de varios `delta` y otra con un único `delta` de caché
- [x] 3.3 Mostrar por respuesta el badge `HIT`/`MISS`, modelo, proveedor, tokens, coste y `X-Request-ID`, indicando el coste nulo como no disponible; verificación: pruebas de presentación con `cache_hit` en `true` y en `false` y con `cost_usd: null`
- [x] 3.4 Mostrar errores HTTP previos al stream y eventos `error` durante el stream, marcando el texto parcial como incompleto y sin añadirlo al historial; verificación: pruebas con un error 422 y con `delta` seguido de `error`

## 4. Sesión y acciones

- [x] 4.1 Guardar en el estado de sesión el historial, la última transcripción y las métricas de peticiones, aciertos, tokens y coste, sin enviar el historial al servicio; verificación: prueba de dos envíos sucesivos que afirma la independencia de las peticiones y el acumulado de métricas
- [x] 4.2 Añadir «Repetir idéntica» para reenviar la última transcripción y comprobar el badge `HIT`; verificación: prueba que envía dos veces el mismo texto y afirma el segundo `cache_hit=true`
- [x] 4.3 Añadir copiar al portapapeles y descargar markdown de la estimación mostrada; verificación: revisión manual de ambas acciones sobre una estimación de ejemplo

## 5. Verificación y documentación

- [x] 5.1 Documentar en `estimador-cag/README.md` la instalación del grupo `ui`, el arranque de la interfaz y el significado de cada indicador; verificación: revisión del diff y comprobación de que aparecen `streamlit`, la URL base y `HIT`/`MISS`
- [x] 5.2 Ejecutar `uv run pytest` desde `estimador-cag/` y `uv run ruff check app frontend tests`; verificación: salida limpia de ambos comandos
- [x] 5.3 Ejecutar `openspec validate --all` desde la raíz; verificación: salida sin errores
