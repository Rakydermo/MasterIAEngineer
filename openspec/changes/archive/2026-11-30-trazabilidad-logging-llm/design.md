# Design

## Context

El servicio ya usa `structlog` con render dual en `app/main.py`, vincula `request_id` por `contextvars` en `app/middleware.py` y registra consumo/coste en `app/services/llm_service.py`. El failover lo resuelve internamente `litellm.Router` con despliegues ordenados; la capa de aplicación solo ve la respuesta final. Los tests capturan logs con `structlog.testing.capture_logs` y `merge_contextvars`, y desactivan `cache_logger_on_first_use`.

Restricciones: la spec `estimations` prohíbe guardar transcripciones (arquitectura CAG); el contrato HTTP y SSE no cambia; no se añaden dependencias. Ver `proposal.md` para la motivación y las specs del change para el comportamiento exigido.

## Goals / Non-Goals

**Goals:**

- Hacer reconstruible la llamada al proveedor sin persistir contenido sensible.
- Distinguir respuestas completas de truncadas y evitar que las truncadas se cacheen.
- Exponer la ruta real de cada llamada: despliegue intentado, reintentos, fallback y latencias por fase.
- Atribuir cada fallo al proveedor y modelo que realmente fallaron.
- Correlacionar el ciclo HTTP completo con los eventos del LLM mediante `request_id`.

**Non-Goals:**

- Integrar Logfire, Langfuse u otro backend de observabilidad externo.
- Registrar la transcripción o la estimación en texto literal en los logs.
- Añadir campos a `EstimationResponse`, a los eventos SSE ni nuevas variables de entorno.
- Cambiar la semántica del cache más allá de rechazar respuestas truncadas.

## Decisions

### 1. Huella del prompt en lugar del prompt literal

Se registra una huella: roles, longitud de cada mensaje, `sha256` del contenido canónico y una versión declarada del system prompt. La canonicalización se extrae a una única función en `app/services/cache.py` y se reutiliza en `build_cache_key` y en el log, para que la huella y la clave de cache no se contradigan.

- Alternativa descartada: loguear `messages` completos. Máxima fidelidad, pero convierte los logs en persistencia de transcripciones y rompe la spec CAG.
- Alternativa descartada: loguear solo el fragmento corto de la clave de cache. No permite distinguir cambios concretos del prompt y mezcla parámetros y despliegues en un solo valor.

### 2. `finish_reason` como señal de integridad

Se lee `choices[0].finish_reason` en la respuesta normal y el último valor disponible en los chunks del stream. Se normaliza a una cadena estable; los valores de truncamiento por límite de tokens marcan la respuesta como incompleta. En ese caso no se llama a `_cache_store` y el evento `estimation_completed` incluye `finish_reason` y `complete=false`. El cuerpo de la respuesta HTTP/SSE no cambia.

Se incrementa `CACHE_PAYLOAD_VERSION` para que las entradas escritas antes del cambio, que pudieron ser truncadas, dejen de servirse.

Si `finish_reason` no está presente (respuestas simuladas en tests o proveedores que lo omiten), se registra como desconocido y no se trata ni como éxito confirmado ni como truncamiento.

### 3. Trazabilidad de la ruta mediante callbacks de entrada del Router

Verificado contra `litellm==1.111.0`: `Router.__init__` no acepta `success_callback`/`failure_callback`, y esos callbacks no se disparan de forma fiable en la primera llamada. El punto de integración estable es `litellm.input_callback`, registrado con `litellm.logging_callback_manager.add_litellm_input_callback`. Se ejecuta una vez por intento y expone `model`, `custom_llm_provider` y, en `litellm_params.metadata`, `deployment`, `attempted_retries` y `attempted_fallbacks`.

El adaptador delgado emite `llm_attempt_started` por intento con esos campos y guarda el último intento en un `contextvar`; el wrapper emite por su parte el resultado final (éxito o fallo) usando ese estado. El `request_id` procede de `contextvars`, que se propaga al threadpool y al generador de streaming.

- Alternativa descartada: callbacks de éxito/fallo globales. No se disparan en la primera llamada y pueden entregarse diferidos.
- Alternativa descartada: deducir los intentos desde la excepción final. No distingue reintentos de fallback y pierde el despliegue que falló primero.
- Alternativa descartada: parchear el logging interno de LiteLLM. Acoplamiento frágil a la versión fijada.

Si un campo no está presente, se registra `unknown` con un marcador explícito en lugar de inventar un valor.

### 4. Estado por llamada, nunca global

El despliegue que falló se guarda en un `contextvar` por petición, no en una variable de módulo: el endpoint es `def` y corre en threadpool, y las peticiones se solapan. `_log_failure` consume ese estado y, si está vacío, escribe `provider="unknown"` y `model="unknown"` conforme a la spec. Se mantiene el mensaje completo del error en el log, sin reproducirlo en la respuesta.

### 5. Latencias por fase

Se cronometra con `time.perf_counter` la consulta de cache, la llamada al proveedor (o la iteración completa del stream) y el total ya existente. Los eventos `estimation_completed` y `estimation_failed` incorporan `cache_lookup_ms` y `provider_ms` cuando la fase ocurrió. Un hit de cache no registra `provider_ms`.

### 6. Evento HTTP en el middleware ASGI

`RequestIDMiddleware` envuelve `send`, captura el `status_code` de `http.response.start` y emite `request_completed` al cerrar el cuerpo (`more_body` falso o ausente), dentro del `bound_contextvars` existente. Se mantiene ASGI puro: `BaseHTTPMiddleware` añade grupos de tareas y puede alterar el streaming SSE.

## Risks / Trade-offs

- [La API de callbacks de LiteLLM varía entre versiones] → adaptador delgado, verificación de la firma contra la versión fijada antes de codificar y degradación explícita a `unknown`.
- [El `request_id` no llega a los callbacks en streaming] → prueba específica que capture logs dentro de una petición SSE; si no propaga, se pasa el valor al adaptador de forma explícita.
- [No cachear truncados aumenta el gasto en proveedor] → decisión intencional; se documenta en el README y se eleva `CACHE_PAYLOAD_VERSION`.
- [Más campos por evento] → huella en lugar de texto literal; el incremento es acotado y no añade PII.
- [Tests con respuestas simuladas sin `finish_reason`] → tratar el campo ausente como desconocido para no romper la suite existente.

## Migration Plan

Sin migración de base de datos ni de contrato. Despliegue directo; los eventos nuevos son aditivos para los consumidores de logs existentes. La única invalidación es la de entradas de cache con la versión anterior. Rollback: revertir el cambio; los eventos adicionales desaparecen y las respuestas vuelven a su forma previa.
