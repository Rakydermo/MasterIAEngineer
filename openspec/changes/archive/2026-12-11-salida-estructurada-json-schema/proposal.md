# Proposal

## Why

El estimator devuelve markdown y la UI decide cómo presentarlo: cuando el usuario elige «tabla de fases», nadie le entrega datos, solo prosa de la que hay que extraer números con un parser frágil o un segundo LLM. El change anterior dejó la salida estructurada fuera de alcance y cerró con esa pregunta abierta. Los proveedores ya garantizan la forma del JSON, así que el contrato entre el modelo y el frontend puede ser un tipo, no texto que alguien tiene que adivinar.

## What Changes

- **BREAKING** La respuesta de `POST /api/v1/estimate` pasa de `{text, prompt_version}` a `{result, prompt_version}`, donde `result` es una instancia validada de `EstimationResult` (`summary`, totales, `confidence_pct` y `phases[]`). Desaparece `text` del contrato HTTP.
- **BREAKING** El evento `done` del streaming pasa a llevar `result` en lugar de `text`, y el stream deja de emitir eventos `delta`: el JSON debe acumularse completo antes de poderse deserializar, así que no hay progreso útil que entregar. `meta` y `error` se mantienen.
- Se define el schema con Pydantic como única fuente de verdad: genera el JSON Schema que viaja al proveedor, valida la respuesta y documenta la API. Los límites numéricos y la coherencia de totales se comprueban en validadores de Pydantic, no en el schema enviado, porque la API de Anthropic rechaza `minimum`/`maximum` en el wire.
- La invocación sigue pasando por el `Router` de LiteLLM con su nombre lógico, failover, timeouts, semáforo y trazabilidad. El schema se pasa como `response_format=EstimationResult`; no se añade Instructor ni cliente de proveedor nuevo. Si el parámetro no puede enviarse, el arranque falla con un error explícito en lugar de degradarse a texto en silencio.
- Aparece una categoría de fallo nueva: la respuesta válida en forma pero que incumple las reglas de negocio (totales, rangos). Se reintenta un número acotado de veces con la misma petición y, si persiste, se informa con un código estable sin exponer el contenido generado.
- La cache pasa a almacenar el resultado estructurado; su clave incorpora la versión del schema y del formato de respuesta, y se incrementa la versión del payload para que ninguna entrada anterior de texto se sirva como `result`.
- Se añade la versión `v2` de las plantillas, que pide los campos del schema en lugar de tablas markdown, y pasa a ser la versión por defecto. `v1` se conserva como histórico con sus tests golden.
- La interfaz renderiza `result`: tabla de fases cuando se pidió `phases_table`, resumen narrativo en los otros formatos, sin inventar datos ni reintroducir metadatos que el servicio no envía.

## Capabilities

### New Capabilities

- Ninguna. El patrón de salida estructurada se expresa como deltas de capacidades existentes.

### Modified Capabilities

- `estimations`: contrato de respuesta JSON y del evento `done` con `result` tipado, fin de los eventos `delta`, y taxonomía de error ampliada con salida inválida.
- `llm-abstraction`: invocación con `response_format` y validación Pydantic, nueva categoría de fallo, reintentos acotados, versión del schema en clave de cache, huella y registro, y resultado interno estructurado.
- `prompt-templates`: plantilla `v2` que describe los campos del schema y sustituye a `v1` como versión por defecto.
- `streamlit-ui`: presentación del resultado estructurado (tabla o narrativa) a partir de los datos devueltos.

## Impact

- Código: `app/schemas/estimation.py`, `app/schemas/stream.py`, `app/config.py`, `app/prompts/loader.py`, `app/prompts/estimation/v2/*`, `app/services/llm_service.py`, `app/services/cache.py`, `app/routers/estimations.py`, `frontend/presentation.py`, `frontend/app.py`, `frontend/client.py` y sus tests.
- Dependencias: ninguna nueva. Se mantiene `litellm==1.111.0` y el `openai` ya presente; no se instala Instructor ni SDK de proveedor adicional.
- API: cambio rompiente en `/api/v1/estimate` y `/api/v1/estimate/stream`; servicio e interfaz deben desplegarse juntos. No se conserva adaptador que devuelva `text`.
- Cache: las entradas escritas con el contrato anterior quedan aisladas por cambio de prefijo, de versión de payload y de versión del schema; no hace falta vaciar Redis.
- Seguridad y observabilidad: `description` y el contenido literal de la estimación siguen sin escribirse en logs; la huella registra versión del prompt y del schema, longitudes y hash, nunca el resultado.
- Documentación: `README.md` y `estimador-cag/README.md` deben reflejar el contrato `{result, prompt_version}` y el nuevo streaming.
