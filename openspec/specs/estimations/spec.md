# estimations Specification

## Purpose
Expone una API HTTP que recibe una petición tipada con la descripción de un proyecto y sus parámetros, devuelve el texto de una estimación de software generada por un LLM junto con la versión del prompt, sin persistir datos ni recuperar contexto externo (arquitectura CAG).

## Requirements

### Requirement: Health check

El servicio DEBE (MUST) exponer `GET /health` y responder 200 con el estado, la versión y el entorno de la aplicación.

#### Scenario: Servicio operativo

- **WHEN** se solicita `GET /health`
- **THEN** responde 200 con `status: "healthy"`, `version` y `environment`

### Requirement: Estimación desde petición tipada

El servicio DEBE (MUST) aceptar `POST /api/v1/estimate` con un cuerpo JSON que contenga `description` (entre 20 y 2000 caracteres, con al menos un carácter no blanco), `project_type`, `detail_level` y `output_format`, siendo los tres últimos valores de listas cerradas, y DEBE (MUST) responder 200 con `{"result": {...}, "prompt_version": "..."}`, donde `result` cumple el requisito «Resultado estructurado validado». La respuesta NO DEBE (MUST NOT) incluir el texto markdown anterior, campos de proveedor, modelo, uso de tokens, coste, estado de cache ni duración.

#### Scenario: Petición tipada válida

- **WHEN** se envían los cuatro campos con valores válidos
- **THEN** responde 200 con `result` y `prompt_version`, y el resultado se ha generado con la plantilla de esa versión

#### Scenario: Descripción demasiado corta

- **WHEN** `description` tiene menos de 20 caracteres
- **THEN** responde 422 y no se invoca al proveedor

#### Scenario: Descripción demasiado larga

- **WHEN** `description` supera los 2000 caracteres
- **THEN** responde 422 indicando el límite y no se invoca al proveedor

#### Scenario: Descripción solo en blanco

- **WHEN** `description` contiene únicamente espacios en blanco
- **THEN** responde 422 y no se invoca al proveedor

#### Scenario: Valor de enum desconocido

- **WHEN** cualquiera de `project_type`, `detail_level` u `output_format` no pertenece a su lista cerrada
- **THEN** responde 422 y no se invoca al proveedor

#### Scenario: Campo ausente

- **WHEN** falta alguno de los cuatro campos
- **THEN** responde 422 y no se invoca al proveedor

### Requirement: Versión del prompt observable

Toda respuesta de estimación DEBE (MUST) incluir `prompt_version` con la versión de la plantilla efectivamente usada, tanto en una generación nueva como en una respuesta servida desde el cache, y la huella del prompt registrada en el log DEBE (MUST) identificar esa misma versión.

#### Scenario: Generación nueva

- **WHEN** la estimación se genera llamando al proveedor
- **THEN** `prompt_version` coincide con la versión de la plantilla renderizada y aparece en la huella del log

#### Scenario: Respuesta cacheada

- **WHEN** la estimación se sirve desde el cache
- **THEN** `prompt_version` sigue siendo la de la entrada cacheada y no se informa una versión distinta

### Requirement: Error controlado del LLM

Si la llamada al proveedor falla o el resultado obtenido no supera la validación estructurada, el servicio DEBE (MUST) responder con un código que distinga la causa, con un mensaje estable que no exponga el mensaje original del proveedor, secretos, el contenido generado ni detalles de la petición, y DEBE registrar el fallo completo con proveedor y modelo. El proveedor y modelo registrados DEBEN (MUST) ser los del despliegue que realmente falló, incluso cuando se agotó el principal y el error provino del de respaldo. La respuesta DEBE (MUST) incluir el identificador de petición para poder cruzar el error con el log. Cuando la causa sea `invalid_output`, el mensaje estable DEBE (MUST) incluir una acción recomendada genérica y neutral, sin atribuir el fallo a la descripción recibida ni exponer el resultado rechazado; el mismo detalle DEBE (MUST) emplearse en la respuesta HTTP y en el evento `error` del streaming.

#### Scenario: Tiempo de espera agotado

- **WHEN** el proveedor no responde dentro del presupuesto de tiempo configurado
- **THEN** responde 504 con un mensaje genérico y registra el timeout con proveedor y modelo

#### Scenario: Proveedor saturado

- **WHEN** el proveedor responde 429 tras agotar los intentos permitidos
- **THEN** responde 503 con la cabecera `Retry-After` y registra la saturación

#### Scenario: Fallo del proveedor

- **WHEN** el proveedor responde 5xx o falla la conexión tras agotar los intentos permitidos
- **THEN** responde 502 con un mensaje genérico y registra el error con el proveedor y modelo que fallaron

#### Scenario: Error de configuración o credenciales

- **WHEN** el proveedor rechaza las credenciales o la configuración es inválida
- **THEN** responde 500 con un mensaje genérico y registra el error completo sin exponer la clave

#### Scenario: Sin filtración del mensaje del proveedor

- **WHEN** se produce cualquier fallo del proveedor
- **THEN** el campo `detail` de la respuesta no contiene el texto original del proveedor, identificadores de organización, fragmentos de la petición ni el contenido de la estimación rechazada

#### Scenario: Fallo del despliegue de respaldo

- **WHEN** el despliegue principal se agota y el error final proviene del despliegue de respaldo
- **THEN** la respuesta mantiene la taxonomía de error correspondiente y el log identifica al proveedor y modelo del respaldo como origen del fallo

#### Scenario: Salida estructurada inválida

- **WHEN** el resultado no supera la validación de campos, rangos o coherencia de totales tras agotar los intentos acotados
- **THEN** responde 502 con un mensaje genérico, sin incluir el resultado rechazado, y registra el motivo de validación en el log

#### Scenario: Detalle accionable de salida inválida

- **WHEN** una petición termina con `invalid_output` en el endpoint JSON o en el streaming
- **THEN** el detalle incluye una acción recomendada genérica y neutral, no atribuye el fallo a la descripción recibida, no expone el resultado rechazado ni el mensaje del proveedor, y es idéntico en la respuesta HTTP y en el evento `error`

### Requirement: Sin persistencia ni retrieval (CAG)

El servicio DEBE (MUST) no guardar historial de peticiones ni usar la descripción de una petición anterior como contexto para construir el prompt. El contexto DEBE (MUST) limitarse a los ejemplos estáticos incluidos en la plantilla versionada. El servicio PUEDE (MAY) conservar la descripción como prompt del índice de cache semántico con un tiempo de vida configurado, únicamente para localizar respuestas derivadas; ese índice NO DEBE (MUST NOT) considerarse una fuente de contexto ni modificar los ejemplos que alimentan el prompt. Toda respuesta servida desde el índice DEBE (MUST) corresponder a la versión de plantilla de la entrada y derivar de una estimación validada previamente.

#### Scenario: Peticiones independientes

- **WHEN** se envían dos estimaciones con descripciones o parámetros distintos
- **THEN** la segunda se genera con el mismo contexto estático y la misma versión de plantilla que la primera, sin usar la descripción de la primera como contexto

#### Scenario: El cache no es retrieval

- **WHEN** una petición se resuelve desde el cache semántico
- **THEN** la respuesta no incorpora contexto adicional: es la estimación previamente generada con la misma plantilla versionada

#### Scenario: Descripción con tiempo de vida acotado

- **WHEN** una entrada del índice supera el tiempo de vida configurado
- **THEN** deja de servirse y la descripción almacenada como prompt del índice deja de conservarse

### Requirement: Identificador de petición

Toda respuesta HTTP del servicio DEBE (MUST) incluir la cabecera `X-Request-ID` con un identificador generado por el servicio, y el mismo valor DEBE (MUST) aparecer en todas las líneas de log de esa petición. El servicio DEBE (MUST NOT) reutilizar un identificador enviado por el cliente.

#### Scenario: Petición sin identificador

- **WHEN** se envía una petición sin la cabecera `X-Request-ID`
- **THEN** la respuesta incluye un `X-Request-ID` no vacío y los logs de la petición usan ese mismo valor

#### Scenario: Identificador enviado por el cliente

- **WHEN** el cliente envía un `X-Request-ID`
- **THEN** el servicio genera uno nuevo y no reutiliza el valor recibido

#### Scenario: Respuesta de error controlado

- **WHEN** la petición termina con un error controlado del LLM
- **THEN** la respuesta incluye `X-Request-ID` y el log del error usa el mismo valor

### Requirement: Registro de request HTTP completada

El servicio DEBE (MUST) emitir un evento de log estructurado por cada respuesta HTTP, incluidas las respuestas de validación fallida, las rutas no encontradas y las respuestas streaming, con `request_id`, `method`, `path`, `status_code` y `duration_ms`. El `request_id` registrado DEBE (MUST) coincidir con la cabecera `X-Request-ID` devuelta en esa respuesta.

#### Scenario: Estimación completada

- **WHEN** una petición a `POST /api/v1/estimate` termina con éxito
- **THEN** se emite un evento con `status_code=200`, `method`, `path`, `duration_ms` y el mismo `request_id` de la cabecera de la respuesta

#### Scenario: Validación fallida

- **WHEN** una petición termina con un error de validación 422
- **THEN** se emite el evento de request completada con `status_code=422` y el `request_id` de la respuesta

#### Scenario: Ruta no encontrada

- **WHEN** se solicita una ruta inexistente
- **THEN** se emite el evento de request completada con `status_code=404`, aunque la petición no haya llegado a ningún endpoint de estimación

#### Scenario: Respuesta streaming

- **WHEN** una petición a `POST /api/v1/estimate/stream` cierra su respuesta
- **THEN** se emite el evento de request completada con `status_code=200` y una duración que cubre toda la emisión del stream

### Requirement: Estimación en streaming por SSE

El servicio DEBE (MUST) aceptar `POST /api/v1/estimate/stream` con el mismo cuerpo tipado y las mismas reglas de validación que `POST /api/v1/estimate`, y DEBE (MUST) responder `Content-Type: text/event-stream` cuando la petición sea válida. La respuesta DEBE (MUST) emitir, en orden, un evento `meta` con el estado de cache y un evento `done` final con `result` y `prompt_version`. La respuesta NO DEBE (MUST NOT) emitir eventos `delta`: el resultado estructurado se valida íntegramente antes del primer evento y no existe progreso parcial presentable. Los eventos NO DEBEN (MUST NOT) incluir los campos SSE `id` ni `retry`. Toda respuesta DEBE (MUST) incluir la cabecera `X-Request-ID` generada por el servicio.

#### Scenario: Flujo completo de streaming

- **WHEN** se envía una petición tipada válida al endpoint de streaming
- **THEN** responde 200 con `Content-Type: text/event-stream`, emite `meta` antes que `done`, no emite `delta` y cierra con un evento `done` que contiene `result` y `prompt_version`

#### Scenario: Transcripción inválida

- **WHEN** falta un campo, `description` está fuera de longitud o un enum no es válido
- **THEN** responde 422 antes de iniciar el stream, incluye `X-Request-ID` y no llama al proveedor

#### Scenario: Coste no disponible en streaming

- **WHEN** el modelo que responde no figura en la tabla de precios
- **THEN** el stream termina con éxito y el evento `done` contiene `result` y `prompt_version`, sin campo de coste en el contrato

#### Scenario: Estimación servida desde el cache

- **WHEN** la petición tipada coincide con una estimación cacheada vigente
- **THEN** emite `meta` con `cache_hit=true` y `done` con el mismo `result` y `prompt_version`, sin invocar al proveedor ni emitir `delta`

#### Scenario: Versión en el cierre del stream

- **WHEN** el stream termina con éxito
- **THEN** el evento `done` informa la versión de la plantilla usada, tanto en generación nueva como en acierto de cache

### Requirement: Errores controlados durante el streaming

Antes de enviar el primer evento, el servicio DEBE (MUST) responder con la taxonomía HTTP del endpoint JSON: 422 por validación, 503 con `Retry-After` por capacidad agotada y 504, 502, 500 según la clasificación del fallo del proveedor o de la validación de la salida. Una vez enviado el primer evento, el servicio DEBE (MUST) notificar cualquier fallo mediante un evento `error` con un `code` estable entre `timeout`, `rate_limit`, `upstream`, `capacity`, `config` e `invalid_output`, un campo `detail` genérico y el `request_id` de la petición, y DEBE (MUST) cerrar el stream. El evento `error` NO DEBE (MUST NOT) contener el mensaje original del proveedor, secretos, fragmentos de `description` ni el resultado rechazado. El resultado validado NO DEBE (MUST NOT) almacenarse en el cache cuando el stream termina con error.

#### Scenario: Fallo antes del primer evento

- **WHEN** el proveedor falla antes de que se envíe el primer evento
- **THEN** la respuesta usa el código HTTP estable correspondiente (504 por tiempo agotado, 502 por fallo del proveedor, 500 por configuración), incluye `X-Request-ID` y registra el detalle completo en el log

#### Scenario: Capacidad agotada antes del primer evento

- **WHEN** el límite de concurrencia está agotado al iniciar una petición de streaming
- **THEN** responde 503 con `Retry-After` y `X-Request-ID`, sin abrir el stream ni invocar al proveedor

#### Scenario: Salida inválida antes del primer evento

- **WHEN** el resultado no supera la validación estructurada tras agotar los intentos acotados
- **THEN** responde 502 con un mensaje genérico que no incluye el resultado rechazado, incluye `X-Request-ID` y no abre el stream

#### Scenario: Fallo después del primer evento

- **WHEN** el proveedor falla después de haberse entregado al menos un evento
- **THEN** el servicio emite un evento `error` con `code`, `detail` genérico y `request_id`, cierra el stream y no envía evento `done`

#### Scenario: Sin filtración en el evento de error

- **WHEN** se produce un fallo del proveedor durante el streaming
- **THEN** el campo `detail` del evento `error` no contiene el mensaje original del proveedor, identificadores de organización, secretos ni fragmentos de `description`

#### Scenario: Texto parcial no se cachea

- **WHEN** un stream termina con evento `error` después de haberse entregado el evento `meta`
- **THEN** no se almacena ningún resultado y una petición idéntica posterior no se sirve desde el cache

#### Scenario: Resultado rechazado no se cachea

- **WHEN** un stream termina con error por validación
- **THEN** el resultado rechazado no se almacena y una petición idéntica posterior vuelve a invocar al proveedor

### Requirement: Resultado estructurado validado

El servicio DEBE (MUST) devolver como dato de la estimación un objeto con `summary`, `total_duration_weeks`, `total_cost_eur`, `confidence_pct` y una lista `phases`; cada fase DEBE (MUST) contener `name`, `duration_weeks`, `cost_eur`, `confidence_pct` y `assumptions`. Todos los campos DEBEN (MUST) respetar el tipo declarado, los valores numéricos DEBEN (MUST) estar en rangos válidos y el objeto NO DEBE (MUST NOT) admitir campos adicionales. El servicio DEBE (MUST) tratar como estimación inválida un resultado cuyos totales difieran de la suma de fases en más de una semana o en más de un 5 % del coste total, y NO DEBE (MUST NOT) devolverlo como estimación válida ni almacenarlo en el cache. Un resultado marcado como fuera de alcance —resumen con el prefijo declarado, `confidence_pct=0`, `phases=[]` y totales a cero— DEBE (MUST) considerarse válido como forma segura, sin aplicarle la exigencia de al menos una semana ni la coherencia de totales con fases no vacías. Cualquier otro resultado con totales a cero, fases vacías o confianza cero sin ese marcador NO DEBE (MUST NOT) devolverse como válido ni cachearse.

#### Scenario: Resultado coherente

- **WHEN** el modelo devuelve fases cuyas semanas y costes coinciden con los totales dentro de la tolerancia declarada
- **THEN** el servicio devuelve el objeto estructurado completo con sus fases y totales

#### Scenario: Campos obligatorios sin adicionales

- **WHEN** falta cualquier campo obligatorio del resultado o de una fase, o aparece un campo no declarado
- **THEN** el servicio no devuelve la estimación como válida y termina con el error controlado correspondiente

#### Scenario: Totales incoherentes

- **WHEN** la suma de semanas de las fases difiere de `total_duration_weeks` en más de una semana, o la suma de costes difiere de `total_cost_eur` en más de un 5 %
- **THEN** el servicio no devuelve la estimación como válida, no la almacena en el cache y agota solo el número acotado de intentos configurados

#### Scenario: Coste total cero

- **WHEN** `total_cost_eur` es cero y alguna fase declara un coste distinto de cero
- **THEN** el resultado se considera incoherente sin realizar una división por cero y termina con el error controlado correspondiente

#### Scenario: Rangos válidos

- **WHEN** una fase declara semanas, coste o confianza fuera de rango
- **THEN** el resultado se considera inválido y no se devuelve como estimación válida

#### Scenario: Resultado fuera de alcance

- **WHEN** el modelo devuelve el resumen con el prefijo declarado, confianza cero, fases vacías y totales a cero
- **THEN** el servicio devuelve esa forma segura como estimación válida sin aplicar la tolerancia de totales

#### Scenario: Ceros sin marcador

- **WHEN** el resultado tiene totales a cero, fases vacías o confianza cero sin el resumen prefijado
- **THEN** el resultado se considera inválido, no se devuelve ni se almacena en cache, y agota solo los intentos acotados

### Requirement: Rechazo de entrada por guardrail

El servicio DEBE (MUST) responder 400 con el código estable `input_rejected` cuando un guardrail semántico de entrada dispare en modo `enforce`, tanto en `POST /api/v1/estimate` como antes de abrir `POST /api/v1/estimate/stream`. El campo `detail` DEBE (MUST) ser genérico, e incluir las categorías estables que causaron el bloqueo en forma `category=<categoría>`, pero NO DEBE (MUST NOT) contener la descripción recibida, el valor detectado, el patrón detectado, los scores ni el resultado. El mismo `detail` DEBE (MUST) emplearse en la respuesta HTTP y en el evento `error` del streaming. La respuesta DEBE (MUST) incluir `X-Request-ID`, NO DEBE (MUST NOT) invocar al proveedor y NO DEBE (MUST NOT) escribir cache. En modo `log_only` NO DEBE (MUST NOT) rechazar la petición.

#### Scenario: Rechazo en el endpoint JSON

- **WHEN** un guardrail de entrada dispara en modo `enforce` durante una petición a `POST /api/v1/estimate`
- **THEN** responde 400 con `input_rejected`, `X-Request-ID`, un detalle genérico con las categorías que bloquearon, sin llamada al proveedor ni entrada de cache

#### Scenario: Rechazo antes del stream

- **WHEN** un guardrail de entrada dispara en modo `enforce` durante la validación previa de `POST /api/v1/estimate/stream`
- **THEN** responde 400 antes de emitir el primer evento, sin abrir el stream ni invocar al proveedor

#### Scenario: Sin filtración en el rechazo

- **WHEN** se construye la respuesta de rechazo
- **THEN** `detail` no contiene fragmentos de `description`, valores detectados, patrones detectados ni scores del guardrail

#### Scenario: Detalle idéntico en HTTP y SSE

- **WHEN** un rechazo de entrada se produce después de que el stream haya emitido su primer evento
- **THEN** el evento `error` contiene el mismo `detail` que habría devuelto la respuesta HTTP para esa misma causa

#### Scenario: Modo solo registro

- **WHEN** un guardrail de entrada dispara estando el servicio en modo `log_only`
- **THEN** la petición sigue su curso normal y solo se emite la métrica de disparo

### Requirement: Respuesta cacheada por similitud semántica

El servicio DEBE (MUST) servir una estimación cacheada cuando la petición pertenezca al mismo bucket determinista que una entrada vigente y la similitud con su descripción supere el umbral configurado, tanto en `POST /api/v1/estimate` como en `POST /api/v1/estimate/stream`. La respuesta DEBE (MUST) informar `prompt_version` de la entrada cacheada. La respuesta JSON NO DEBE (MUST NOT) incluir un campo de estado de cache. En streaming, el evento `meta` DEBE (MUST) informar `cache_hit=true` y el evento `done` DEBE (MUST) contener el resultado y la versión de la entrada, sin invocar al proveedor.

#### Scenario: Hit en el endpoint JSON

- **WHEN** una petición válida supera el umbral de similitud dentro de un bucket vigente
- **THEN** responde 200 con el resultado y la `prompt_version` de la entrada, sin campo `cached` y sin invocar al proveedor

#### Scenario: Hit en el endpoint de streaming

- **WHEN** una petición válida al endpoint de streaming supera el umbral de similitud dentro de un bucket vigente
- **THEN** emite `meta` con `cache_hit=true` y `done` con el resultado y la `prompt_version` de la entrada, sin invocar al proveedor ni emitir `delta`

#### Scenario: Miss y almacenamiento

- **WHEN** no existe una entrada suficientemente similar dentro del bucket
- **THEN** el servicio invoca al proveedor, valida el resultado y almacena la pareja descripción-respuesta para peticiones equivalentes posteriores

#### Scenario: Versión de la entrada cacheada

- **WHEN** una estimación se sirve desde el cache semántico
- **THEN** `prompt_version` es la de la entrada cacheada y no una versión distinta calculada en el momento de la petición
