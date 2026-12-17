# Spec Delta

## REMOVED Requirements

### Requirement: Cache exacto de estimaciones

**Reason**: La igualdad literal de mensajes no captura las reformulaciones habituales de una misma intención; la capa se sustituye por similitud semántica dentro de un bucket determinista. Mantener ambos requisitos produciría dos respuestas contradictorias para la misma petición.

**Migration**: Las entradas escritas con la clave exacta anterior no se sirven. Tras desplegar, la primera petición válida de cada bucket repuebla el índice. El contrato HTTP y el contrato SSE no cambian.

## ADDED Requirements

### Requirement: Cache semántico de estimaciones

El servicio DEBE (MUST) reutilizar la estimación almacenada cuando la similitud entre la descripción recibida y la de una entrada vigente supere un umbral configurable y ambas pertenezcan al mismo bucket determinista. El bucket DEBE (MUST) derivarse de todo lo que puede cambiar la respuesta salvo la descripción libre: parámetros de generación, lista ordenada de despliegues, versión de la plantilla, versión del esquema de salida, formato de respuesta declarado, versión de la política de guardrails y los valores tipados de `project_type`, `detail_level` y `output_format`. La similitud DEBE (MUST) medirse con vectores generados por el mismo modelo y dimensión tanto al indexar como al consultar. Solo resultados validados, que hayan superado todas las capas de guardrails activas y cuyo motivo de finalización no indique truncamiento, DEBEN (MUST) almacenarse. El contenido almacenado DEBE (MUST) corresponder al contrato vigente y las entradas de un contrato anterior NO DEBEN (MUST NOT) servirse como respuestas del nuevo contrato.

#### Scenario: Hit por reformulación

- **WHEN** llega una descripción con palabras distintas pero de la misma intención que una entrada vigente del mismo bucket, con similitud sobre el umbral
- **THEN** el servicio devuelve la estimación almacenada sin invocar al proveedor

#### Scenario: Hit entre idiomas

- **WHEN** una descripción en otro idioma expresa la misma intención que una entrada vigente del mismo bucket y supera el umbral
- **THEN** el servicio devuelve la estimación almacenada sin invocar al proveedor

#### Scenario: Miss por similitud insuficiente

- **WHEN** la mejor coincidencia dentro del bucket queda por debajo del umbral configurado
- **THEN** el servicio invoca al proveedor una sola vez, valida y almacena el resultado

#### Scenario: Miss por bucket distinto

- **WHEN** dos peticiones difieren en `output_format`, en la versión de la plantilla, en la versión del esquema, en la política de guardrails o en la lista ordenada de despliegues
- **THEN** no comparten entrada y la segunda invoca al proveedor aunque las descripciones sean idénticas

#### Scenario: Diferencias de espacios

- **WHEN** la segunda petición repite `description` con espacios adicionales al inicio, al final o entre palabras
- **THEN** se resuelve como un hit dentro del mismo bucket y no se invoca al proveedor

#### Scenario: Cambio del modelo de embeddings

- **WHEN** cambia el modelo o la dimensión de los vectores entre despliegues
- **THEN** las entradas indexadas con el modelo anterior dejan de ser alcanzables y la siguiente petición invoca al proveedor

#### Scenario: Entrada caducada

- **WHEN** una entrada supera el tiempo de vida configurado
- **THEN** deja de servirse y la siguiente petición se comporta como un miss

#### Scenario: Resultado rechazado o truncado

- **WHEN** un resultado es rechazado por un guardrail de salida o su motivo de finalización indica truncamiento
- **THEN** no se almacena ninguna entrada y una petición equivalente posterior vuelve a invocar al proveedor

#### Scenario: Contrato anterior aislado

- **WHEN** el índice contiene una entrada escrita con un contrato de resultado anterior
- **THEN** la petición actual la trata como miss y nunca la devuelve como resultado del contrato vigente

## MODIFIED Requirements

### Requirement: Registro de consumo y coste con cache exacto

El servicio DEBE (MUST) registrar en el log, por cada petición, el proveedor, el modelo, los tokens de entrada y salida, el coste estimado y si la respuesta se sirvió desde el cache, junto con el bucket y la similitud del vecino cuando el origen sea el cache. En una llamada al proveedor, los tokens y el coste son los de esa llamada; en un hit no hay llamada y el registro DEBE (MUST) indicar el coste evitado.

#### Scenario: Registro de una llamada al proveedor

- **WHEN** una llamada al proveedor termina con éxito
- **THEN** el log incluye proveedor, modelo, tokens de entrada, tokens de salida, coste estimado y `cache_hit=false`

#### Scenario: Registro de un hit

- **WHEN** la respuesta se sirve desde el cache
- **THEN** el log incluye `cache_hit=true`, el proveedor y modelo que generaron la entrada y el coste que se ha evitado, sin tokens de esta petición

#### Scenario: Registro de un hit semántico

- **WHEN** la respuesta se sirve por similitud semántica
- **THEN** el log incluye el bucket, la similitud observada y un identificador opaco del vecino, sin incluir la descripción literal ni el resultado

### Requirement: Degradación ante fallo del cache

El cache DEBE (MUST) ser opcional en el camino de la petición: si el almacén o el proveedor de embeddings no responde, responde con error o supera el tiempo máximo de acceso, el servicio DEBE (MUST) registrar un aviso y continuar como un miss, sin hacer fallar la petición.

#### Scenario: Almacén no disponible

- **WHEN** el almacén de cache no responde al consultar o al guardar
- **THEN** la petición se atiende llamando al proveedor y termina con éxito

#### Scenario: Almacén lento

- **WHEN** el almacén de cache supera el tiempo máximo de acceso configurado
- **THEN** la petición deja de esperar, se comporta como un miss y no supera el presupuesto de tiempo por la espera del cache

#### Scenario: Proveedor de embeddings no disponible

- **WHEN** el proveedor de embeddings falla al consultar o al guardar
- **THEN** la petición se atiende llamando al proveedor de LLM, se registra el aviso y termina con éxito

#### Scenario: Proveedor de embeddings lento

- **WHEN** el proveedor de embeddings supera su tiempo máximo configurado
- **THEN** la petición deja de esperar, se comporta como un miss y no supera el presupuesto de tiempo por esa espera

### Requirement: Validación de configuración al arranque

El servicio DEBE (MUST) impedir el arranque si el modelo configurado no incluye el proveedor, si falta la clave del proveedor de algún despliegue configurado, si algún tiempo máximo, número de reintentos o límite de concurrencia no es válido, si algún despliegue no puede recibir el esquema de salida estructurado, o si el modelo de embeddings no incluye un proveedor soportado, falta su clave, el umbral de distancia no es válido o el tiempo máximo de embedding no es positivo.

#### Scenario: Modelo sin proveedor

- **WHEN** el modelo configurado no incluye el prefijo de proveedor
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Falta la clave del despliegue secundario

- **WHEN** hay un despliegue secundario configurado y falta su clave de API
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Valor de configuración inválido

- **WHEN** un tiempo máximo, el número de reintentos o el límite de concurrencia tiene un valor negativo o cero donde no corresponde
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Despliegue sin soporte de esquema

- **WHEN** un despliegue configurado no admite el envío del esquema
- **THEN** el arranque falla con un error explícito que identifica el despliegue, sin esperar a la primera petición

#### Scenario: Modelo de embeddings sin proveedor

- **WHEN** el modelo de embeddings no incluye el prefijo de un proveedor soportado
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Falta la clave del proveedor de embeddings

- **WHEN** el cache está habilitado y falta la clave del proveedor de embeddings configurado
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Umbral o tiempo de embedding inválido

- **WHEN** el umbral de distancia del cache o el tiempo máximo de embedding tiene un valor no válido
- **THEN** el arranque falla con un error de configuración explícito

### Requirement: Aislamiento de cache por política de guardrails

El bucket determinista del cache semántico definido en «Cache semántico de estimaciones» DEBE (MUST) incluir una versión de política de guardrails formada por el modo, los umbrales, la versión de la plantilla y la versión del modelo de moderación. Un cambio en cualquiera de esos valores DEBE (MUST) producir un bucket nuevo y dejar inalcanzables las respuestas derivadas con decisiones anteriores. Solo resultados que hayan superado todas las capas activas y no estén truncados DEBEN (MUST) almacenarse; un resultado rechazado por un guardrail NO DEBE (MUST NOT) almacenarse.

#### Scenario: Cambio de modo o umbrales

- **WHEN** cambia el modo de los guardrails o cualquiera de sus umbrales
- **THEN** las peticiones posteriores producen buckets nuevos y no reciben respuestas generadas con la política anterior

#### Scenario: Recalibración del modelo de moderación

- **WHEN** cambia la versión del modelo de moderación externa
- **THEN** la versión de política y el bucket cambian aunque el resto de parámetros sean idénticos

#### Scenario: Resultado rechazado no cacheado

- **WHEN** un guardrail de salida rechaza un resultado
- **THEN** no se escribe ninguna entrada de cache y una petición equivalente posterior vuelve a invocar al proveedor

#### Scenario: Resultado seguro cacheado

- **WHEN** un resultado marcado como fuera de alcance supera todas las capas activas y no está truncado
- **THEN** puede almacenarse y servirse como respuesta derivada con su versión de política

### Requirement: Trazabilidad de la ruta de la llamada

El log DEBE (MUST) permitir reconstruir la ruta de cada invocación: despliegue intentado, proveedor real de cada intento, número de reintentos realizados, si hubo fallback, latencia de cada fase -- consulta de cache, generación del vector, llamada al proveedor y duración total -- y, en un hit, la similitud y el bucket del vecino. En un hit de cache NO DEBE (MUST NOT) registrarse una fase de proveedor.

#### Scenario: Éxito sin fallback

- **WHEN** responde el despliegue principal sin reintentos
- **THEN** el log identifica el despliegue intentado, indica `fallback=false` y `retries=0`, e incluye latencia de cache, de proveedor y total

#### Scenario: Fallback entre despliegues

- **WHEN** el despliegue principal falla y responde el de respaldo
- **THEN** el log registra el intento fallido y el intento que respondió con el proveedor real de cada uno, e indica `fallback=true`

#### Scenario: Reintentos agotados

- **WHEN** se configuran reintentos y se agotan antes de responder
- **THEN** el log registra el número de reintentos efectivamente realizados junto al resultado final

#### Scenario: Respuesta servida desde cache

- **WHEN** la petición se resuelve desde el cache
- **THEN** el log incluye latencia de cache y de embedding, similitud, bucket y duración total, y no incluye fase de llamada al proveedor
