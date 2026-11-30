# Design

## Context

El servicio `estimador-cag` ya expone `/health`, `/api/v1/estimate`, `/api/v1/estimate/stream`, caché exacta opcional, taxonomía de errores y `X-Request-ID`. La respuesta SSE entrega `meta` con `cache_hit`, fragmentos `delta`, `done` con `model`, `provider`, `usage` y `cache_hit`, y `error` con `code`, `detail` y `request_id`. La clave de caché solo existe en logs; el contrato HTTP no la expone. El cambio activo `trazabilidad-logging-llm` exige mantener ese contrato intacto. Ver `proposal.md` para la motivación y `specs/streamlit-ui/spec.md` para el comportamiento exigido.

## Goals / Non-Goals

**Goals:**

- Consumir el servicio existente exclusivamente por HTTP, sin importar `app/` ni compartir procesos.
- Mostrar la estimación progresivamente en el modo SSE y correctamente en el modo JSON.
- Hacer visible `cache_hit`, `usage`, `model`, `provider`, `cost_usd` y `X-Request-ID` por respuesta.
- Mantener la UI y sus pruebas ejecutables sin proveedor real, sin Redis y sin claves.

**Non-Goals:**

- Modificar el contrato HTTP/SSE, el sistema de caché ni el cambio `trazabilidad-logging-llm`.
- Exponer la clave interna de caché, el TTL ni el backend de caché.
- Añadir historial como contexto del modelo: el servicio es CAG y solo acepta `transcription`.
- Sustituir FastAPI ni servir la UI desde el mismo proceso.

## Decisions

### Cliente SSE en Python, no componente JavaScript

El cliente abre la petición con un cliente HTTP de Python en modo streaming, lee las líneas del cuerpo `text/event-stream`, agrupa los frames separados por línea vacía y expone un generador de fragmentos de texto. Ese generador se entrega directamente al mecanismo de escritura progresiva de la UI.

Alternativa descartada: un componente web propio con `fetch` y `ReadableStream` en el navegador. Da SSE nativo y evita el hilo del servidor, pero exige escribir JavaScript y rompe el objetivo de una UI en Python puro. Además duplicaría la lógica de manejo de errores en dos lenguajes.

Consecuencia: la UI necesita `httpx` como dependencia de ejecución, no solo de desarrollo.

### Parser de eventos separado de la presentación

La lógica que interpreta `event:`, `data:` y los límites de frame vive en un módulo propio que devuelve eventos tipados: meta, delta, done y error. La capa de presentación solo decide qué pintar. Así el parser se prueba con texto SSE simulado, sin abrir sockets ni arrancar FastAPI.

Un frame sin `event:` se trata como `message` y se ignora, igual que los campos `id:` y `retry:` que el servicio no emite. Las líneas `data:` de un mismo frame se unen con salto de línea, como exige el formato SSE.

### Único estado de sesión, sin contexto para el modelo

El historial visible, las métricas acumuladas y la última transcripción viven en el estado de la sesión de la UI, porque la interfaz se re-ejecuta por completo en cada interacción. El servicio recibe únicamente el cuerpo `{"transcription": ...}`. La UI incluye una nota visible que lo explica.

Alternativa descartada: enviar los mensajes anteriores como si el servicio mantuviera conversación. Requiere un cambio de contrato y contradice el requisito CAG de peticiones independientes.

### Acierto de caché sin teatro de streaming

El servicio envía un único `delta` con la estimación completa en un hit. La UI lo muestra íntegro y no introduce pausas artificiales para simular token a token. El badge `HIT` y el `usage` a cero son la señal visible.

### Errores en dos fases

Antes del primer evento, el servicio responde HTTP normal con un cuerpo JSON de error; la UI lee `detail` y la cabecera `X-Request-ID`. Después del primer evento, el error llega como evento `error`; la UI conserva el texto parcial, lo marca como incompleto y no lo cuenta como estimación válida ni lo añade al historial.

### Empaquetado

La aplicación y sus pruebas se colocan en `estimador-cag/frontend/`. Se añade un grupo de dependencias `ui` en `pyproject.toml` con `streamlit` y `httpx`, de modo que la instalación habitual del servicio no cambie. La URL base del servicio se lee de una variable de entorno con valor por defecto local.

## Risks / Trade-offs

- [La escritura progresiva depende de que el generador se consuma en el hilo de la petición] → El parser entrega fragmentos pequeños y no realiza trabajo pesado entre yield; se verifica con una prueba que comprueba el orden de los eventos.
- [Timeouts del cliente más cortos que el presupuesto del servidor] → El cliente usa un timeout de lectura amplio, derivado del presupuesto de streaming del servicio, y distingue el agotamiento del tiempo como error visible.
- [Re-ejecución de la UI al interactuar] → Todo lo que debe sobrevivir se guarda en el estado de sesión; el envío de la petición solo ocurre en la rama disparada por el formulario de envío.
- [Streamlit no ofrece un widget nativo de markdown con copia y descarga] → Se usan botones que entregan el texto markdown, sin dependencias de componentes externos.
- [Cambios futuros en el contrato SSE] → El parser y las pruebas toman los nombres de evento del servicio como única fuente; un cambio de contrato se detecta en las pruebas del parser.

## Migration Plan

No hay datos ni esquemas que migrar. La UI se añade como código nuevo: instalar el grupo `ui`, arrancar el servicio FastAPI y luego la interfaz con el comando documentado. Rollback: eliminar el directorio `frontend/`, el grupo `ui` y el apartado del README; el servicio queda intacto.

## Open Questions

Ninguna. Las decisiones que afectan al alcance ya están resueltas en la conversación y reflejadas en el proposal.
