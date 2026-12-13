# Design

## Context

El servicio ya resuelve proveedor mediante un alias lógico en un `Router` compartido, con failover ordenado, timeouts por intento, semáforo, cache exacto y trazabilidad por callbacks. La respuesta HTTP y el evento `done` del stream solo pueden contener texto, y la clave de cache deriva de mensajes, parámetros, despliegues y versión de plantilla. La documentación oficial de structured outputs de Anthropic describe el mecanismo nativo `output_config.format` y advierte que el API rechaza restricciones numéricas y de longitud en el esquema enviado. LiteLLM expone el mismo mecanismo mediante `response_format` con un modelo Pydantic. La motivación está en `proposal.md` y el contrato objetivo en los deltas de `specs/`.

## Goals / Non-Goals

**Goals:**

- El schema Pydantic es la única declaración del resultado: contrato HTTP, esquema enviado al proveedor y tipo usado por el servicio y la interfaz.
- El Router sigue siendo el único camino al proveedor, con las mismas garantías de failover, tiempo, concurrencia y registro.
- La forma del JSON está garantizada por el proveedor; la coherencia interna se valida en código con un número acotado de intentos.
- Las entradas de cache del contrato anterior no pueden servirse como resultado estructurado.
- Los tests siguen siendo deterministas, sin red, credenciales ni LLM real.

**Non-Goals:**

- Instructor, clientes directos de proveedor ni dependencias nuevas.
- Reintroducir metadatos de observabilidad en la respuesta HTTP o en el stream.
- Recuperar progreso legible en el streaming: con un objeto validado al final no hay `delta` útil.
- Persistencia, retrieval, historial ni envío de contexto desde la interfaz.
- Sustituir las plantillas `v1` ni sus golden tests; solo dejar de usarlas por defecto.

## Decisions

**1. Un modelo Pydantic, dos niveles de restricción.**

Los campos del esquema enviado son tipos simples (`str`, `int`, `list[str]`, objetos anidados) con `description` y `model_config = ConfigDict(extra="forbid")`, que produce `additionalProperties: false`. Los límites `ge`/`le` no se envían: la API de Anthropic responde 400 con `minimum`, `maximum`, `multipleOf`, `minLength` o `maxLength`. Esos límites y la coherencia de totales viven en validadores de Pydantic que se ejecutan al recibir la respuesta. Alternativa descartada: enviar `model_json_schema()` tal cual y confiar en la transformación del SDK de Anthropic, que no aplica cuando la llamada pasa por LiteLLM.

**2. La validación de totales es una regla de negocio, no una restricción de esquema.**

Se comprueba con tolerancia de una semana y un 5 % del coste, y se protege el caso `total_cost_eur == 0` para no dividir por cero. Un resultado que la incumple se considera salida inválida: no se devuelve ni se cachea. Alternativa descartada: confiar en que el modelo cuadre las cifras porque el prompt lo pide; eso reintroduce exactamente el parser silencioso que este change elimina.

**3. Transporte nativo de LiteLLM, sin Instructor.**

Se pasa `response_format=EstimationResult` a `Router.completion`, el mismo alias y la misma lista de despliegues de siempre. LiteLLM convierte el modelo a JSON Schema y, con `litellm.enable_json_schema_validation=True`, puede validar la forma por su cuenta; la validación definitiva, incluidas las reglas locales, se hace con el modelo Pydantic. Se descarta `instructor.from_litellm(router.completion, mode=Mode.TOOLS)`: añade dependencia, una segunda capa de reintentos sobre `LLM_MAX_RETRIES` y mensajes de retroalimentación que cambian la huella del prompt y la clave de cache. También se descarta `instructor.from_openai(OpenAI())`, que deja fuera al Router. Según la documentación consultada, la ruta nativa de Anthropic está disponible de forma estable para el modelo configurado.

**4. Fail-fast antes que degradación silenciosa.**

`litellm.drop_params = True` puede eliminar un parámetro no soportado sin aviso. Antes de la primera petición, el arranque comprueba con las utilidades de LiteLLM que cada despliegue configurado puede recibir el esquema; si no, falla con un mensaje que identifica el despliegue. Se pasa `response_format`, nunca `output_config` crudo, porque este último puede ser descartado por la transformación de chat.

**5. Reintentos acotados y separados de los del proveedor.**

`LLM_MAX_RETRIES` sigue gobernando los fallos de red y de proveedor dentro del Router. Un nuevo ajuste `LLM_STRUCTURED_MAX_RETRIES` acota los reintentos por validación y entra en el presupuesto wall-clock. Cada reintento repite los mismos mensajes y el mismo esquema: no se añade el error de validación al prompt, para que la huella y la clave de cache sigan siendo estables. Agotados los intentos, el fallo se clasifica como `invalid_output` (HTTP 502) con mensaje genérico; el contenido rechazado nunca se expone.

**6. Contrato único y streaming sin fragmentos.**

`EstimationResponse` y `StreamDone` pasan a contener `result` y `prompt_version`. La validación ocurre antes de emitir el primer evento, así que los fallos de formato y coherencia se informan con código HTTP, no con un stream a medias. El stream queda reducido a `meta` y `done`; se conservan `error`, `meta.cache_hit` y `X-Request-ID`. Alternativa descartada: mantener `text` en paralelo; deja dos contratos y obliga a la interfaz a elegir.

**7. Cache aislada por versión de contrato y de esquema.**

Se incrementa la versión del payload, se cambia el prefijo de las claves y se añaden la versión del esquema y el formato de respuesta a la entrada canónica que se hashaza. Las entradas antiguas de texto quedan inalcanzables sin vaciar Redis. El resultado rechazado por validación nunca se almacena, igual que ocurre hoy con una respuesta truncada.

**8. Plantilla `v2` por defecto, `v1` conservada.**

La versión nueva pide campos en lugar de tablas markdown y reescribe los ejemplos para que usen semanas, coste y confianza en lugar de horas y equipo. Cambiar la versión por defecto es necesario porque `v1` instruye al modelo a producir el formato que precisamente se quiere eliminar. `v1` sigue disponible con sus golden tests, de modo que la reversión por versión sigue siendo posible.

**9. La interfaz solo presenta, no calcula.**

`frontend` obtiene el mismo objeto que el servicio y decide: tabla de fases si se pidió `phases_table`, resumen en los otros casos. No extrae cifras del texto, no calcula totales y no envía historial. El cuerpo de la petición sigue teniendo exactamente los cuatro parámetros tipados.

**10. Pruebas en tres niveles.**

Tests del schema (campos, rangos, coherencia, coste cero) sin LLM; tests de la capa LLM con un `Router` falso que comprueba `response_format`, reintentos y métricas; tests HTTP, SSE y de UI sobre el contrato nuevo. Ningún test requiere red, credenciales ni Instructor.

## Risks / Trade-offs

- **Riesgo:** el proveedor rechaza el esquema por incluir restricciones no soportadas. → Mitigación: campos simples en el wire y validadores en código; test que comprueba que el esquema generado no contiene `minimum`, `maximum`, `minLength` ni `maxLength`.
- **Riesgo:** `drop_params=True` elimina el parámetro y la respuesta vuelve a ser texto. → Mitigación: comprobación de soporte en el arranque y validación Pydantic estricta en la respuesta; ante cualquier desviación, error explícito, nunca conversión silenciosa.
- **Riesgo:** el modelo de respaldo no figure entre los modelos con structured output estable. → Mitigación: la comprobación de arranque se aplica a todos los despliegues configurados; la documentación consultada incluye el modelo por defecto del proyecto.
- **Riesgo:** los reintentos de validación inflan latencia y coste. → Mitigación: `LLM_STRUCTURED_MAX_RETRIES` acotado y dentro del presupuesto wall-clock; cada intento se registra con su uso.
- **Riesgo:** el esquema inyectado aumenta los tokens de entrada. → Mitigación: el coste lo calcula LiteLLM y se registra como hoy; la cache exacta evita llamadas repetidas.
- **Riesgo:** cambio rompiente para clientes que esperan `text`. → Mitigación: despliegue conjunto de servicio e interfaz, documentado; no se mantiene adaptador de compatibilidad.
- **Riesgo:** `description` o el resultado literal acaben en logs mediante mensajes de validación. → Mitigación: los reintentos no añaden mensajes y el registro solo incluye longitudes, hash, versiones y métricas.

## Migration Plan

No hay datos que migrar. Desplegar servicio e interfaz a la vez: durante la ventana intermedia, un cliente antiguo que espere `text` dejará de encontrarlo. Las claves de cache cambian por prefijo, versión de payload y versión del esquema, así que no hace falta vaciar Redis. Rollback: revertir ambos despliegues y, si se vuelve temporalmente a `v1`, seleccionarla por versión; el servicio no escribe estado nuevo aparte de las entradas de cache, que el contrato antiguo ignorará.
