# guardrails Specification

## Purpose

Conjunto de controles semánticos de entrada y salida que complementan la validación sintáctica del estimador, con políticas de fallo declaradas, activación gradual y trazabilidad que no expone contenido.

## Requirements

### Requirement: Defensa en profundidad por capas

El servicio DEBE (MUST) evaluar la petición en capas sucesivas: validación sintáctica de entrada, validación semántica de entrada, prompt de contención, validación sintáctica de salida y validación semántica de salida. Cada capa DEBE (MUST) declarar la política que aplica cuando dispara y NO DEBE (MUST NOT) sustituir a las demás. Una capa que rechaza DEBE (MUST) impedir la ejecución de las posteriores y la llamada al proveedor.

#### Scenario: Capas aplicadas en orden

- **WHEN** llega una petición tipada válida con los guardrails activos
- **THEN** se evalúan las capas en el orden declarado y solo se entrega y se cachea un resultado que ha superado todas las capas activas

#### Scenario: Rechazo temprano

- **WHEN** una capa rechaza la petición
- **THEN** no se ejecutan las capas posteriores, no se compone el prompt definitivo, no se invoca al proveedor y no se escribe cache

### Requirement: Guardrail semántico de entrada

Antes de componer el prompt y de invocar al proveedor, el servicio DEBE (MUST) evaluar `description` buscando patrones de prompt injection y datos personales, y DEBE (MUST) aplicar un backend de moderación cuando esté configurado. En modo `enforce`, un disparo con política `exception` DEBE (MUST) rechazar la petición con el código `input_rejected` sin invocar al proveedor ni escribir cache; en modo `log_only` DEBE (MUST) registrar la métrica sin bloquear. Los scores y las alertas son señales para la decisión de producto: la política declarada, no el score por sí solo, determina la acción.

#### Scenario: Patrón de prompt injection

- **WHEN** `description` contiene un patrón de inyección declarado y el guardrail está en modo `enforce`
- **THEN** la petición se rechaza con `input_rejected`, sin llamada al proveedor ni entrada de cache

#### Scenario: Datos personales en la descripción

- **WHEN** `description` contiene datos personales detectados por las reglas locales y el guardrail está en modo `enforce`
- **THEN** la petición se rechaza con `input_rejected` y el registro no incluye los datos detectados

#### Scenario: Moderación externa desactivada

- **WHEN** el backend de moderación es `none`
- **THEN** no se realiza ninguna llamada externa de moderación y el servicio arranca sin clave de OpenAI

#### Scenario: Moderación externa con alerta

- **WHEN** el backend de moderación está activo y devuelve una alerta con sus scores
- **THEN** se registran la categoría y los scores como señales y la acción la decide la política declarada del guardrail

### Requirement: Política de fallo declarada por guardrail

Cada guardrail DEBE (MUST) declarar explícitamente una de estas políticas: `exception` —abortar con un código estable—, `fix` —reintento acotado— o `filter` —devolver una respuesta segura por defecto—. La política DEBE (MUST) ser observable en el registro y NO DEBE (MUST NOT) variar según detalles internos de la implementación ni según el proveedor configurado.

#### Scenario: Política de excepción

- **WHEN** un guardrail con política `exception` dispara en modo `enforce`
- **THEN** la petición aborta con un código estable y un mensaje genérico, y el evento de registro identifica la política aplicada

#### Scenario: Política de corrección

- **WHEN** un guardrail con política `fix` dispara en modo `enforce`
- **THEN** se agota solo el número acotado de intentos configurados antes de considerar el fallo definitivo

#### Scenario: Política de filtrado

- **WHEN** un guardrail con política `filter` dispara en modo `enforce`
- **THEN** se devuelve la respuesta segura declarada como una estimación válida, no como un error, y se registra la decisión

### Requirement: Guardrail semántico de salida

Tras la validación estructurada y antes de entregar o cachear el resultado, el servicio DEBE (MUST) comprobar la coherencia del marcador de fuera de alcance, la confianza y la presencia de datos personales en el contenido generado. Un resultado con confianza insuficiente sin el marcador DEBE (MUST) agotar los reintentos acotados y, si persiste, clasificarse como `invalid_output` sin cache. Los datos personales en la salida DEBEN (MUST) abortar con `invalid_output` sin cache. Un resultado marcado como fuera de alcance DEBE (MUST) devolverse con la forma segura declarada.

#### Scenario: Confianza insuficiente sin marcador

- **WHEN** el resultado declara una confianza inferior al umbral sin el resumen que marca fuera de alcance
- **THEN** se agotan los intentos acotados y, si persiste, la petición termina como salida inválida sin almacenar el resultado

#### Scenario: Datos personales en el resultado

- **WHEN** el resultado validado contiene datos personales detectados por las reglas locales
- **THEN** la petición termina como salida inválida con detalle genérico y el resultado no se almacena en cache

#### Scenario: Resultado fuera de alcance coherente

- **WHEN** el resultado declara el resumen prefijado, confianza cero, fases vacías y totales a cero
- **THEN** se devuelve como respuesta segura válida y puede almacenarse en cache como respuesta derivada

#### Scenario: Modo solo registro

- **WHEN** un guardrail de salida dispara estando el servicio en modo `log_only`
- **THEN** se emite la métrica de disparo sin bloquear ni modificar la respuesta

### Requirement: Backend de moderación seleccionable

El servicio DEBE (MUST) exponer un backend de moderación configurable con los valores `none` y `openai`, con `none` por defecto, detrás de una interfaz común que no acople los endpoints ni la configuración de generación al proveedor. Con `none` NO DEBE (MUST NOT) realizarse llamada externa de moderación ni exigirse clave de OpenAI. Con `openai`, la ausencia de `OPENAI_API_KEY` DEBE (MUST) impedir el arranque. La versión del modelo de moderación DEBE (MUST) formar parte de la versión de política que aísla la cache.

#### Scenario: Backend por defecto

- **WHEN** no se configura ningún backend de moderación
- **THEN** se usa `none`, no se llama a ningún servicio externo y no se exige clave de OpenAI

#### Scenario: Backend externo sin credencial

- **WHEN** se configura `openai` y falta `OPENAI_API_KEY`
- **THEN** el arranque falla con un error de configuración explícito

#### Scenario: Cambio de backend

- **WHEN** se cambia el backend de moderación por configuración
- **THEN** los endpoints y el código de generación no necesitan cambios y las claves de cache derivadas de la política anterior quedan inalcanzables

### Requirement: Activación gradual y trazabilidad de guardrails

Todos los guardrails DEBEN (MUST) arrancar en modo `log_only`, emitiendo métricas de disparo sin bloquear. El modo `enforce` DEBE (MUST) activarse por configuración después de revisar muestras. Cada disparo DEBE (MUST) registrarse con categoría, score, umbral, política y decisión, correlacionado por `request_id`, y el registro NO DEBE (MUST NOT) contener la `description` literal ni el resultado literal.

#### Scenario: Arranque gradual

- **WHEN** se arranca el servicio con la configuración por defecto
- **THEN** todos los guardrails están en `log_only` y registran sus disparos sin rechazar ni modificar respuestas

#### Scenario: Activación de bloqueo

- **WHEN** se configura `enforce` tras revisar las muestras registradas
- **THEN** se aplican las políticas declaradas de cada guardrail

#### Scenario: Registro sin contenido

- **WHEN** se registran todos los disparos de una petición
- **THEN** el evento incluye categoría, score, umbral, política, decisión y `request_id`, y no incluye la descripción recibida ni el resumen, supuestos o nombres de fase del resultado

### Requirement: Motivo del rechazo por categoría estable

Cuando un guardrail de entrada bloquea la petición, el servicio DEBE (MUST) exponer en el `detail` del error las categorías estables de los hallazgos con política `exception`, en forma `category=<categoría>`, ordenadas y sin duplicados. Las categorías permitidas son `pii:iban`, `pii:phone`, `pii:email`, `prompt_injection` y `moderation`. El detalle NO DEBE (MUST NOT) incluir la descripción recibida, el valor detectado, el patrón detectado, los scores ni los umbrales. En modo `log_only` NO DEBE (MUST NOT) añadirse ningún motivo porque no hay rechazo.

#### Scenario: IBAN en la descripción

- **WHEN** `description` contiene un IBAN detectado y el guardrail está en modo `enforce`
- **THEN** el detalle incluye `category=pii:iban` y no incluye el IBAN

#### Scenario: Varios hallazgos a la vez

- **WHEN** varios hallazgos con política `exception` bloquean la misma petición
- **THEN** el detalle incluye una entrada `category=<categoría>` por cada categoría única, ordenada

#### Scenario: Sin exposición de contenido

- **WHEN** se construye el detalle del rechazo
- **THEN** el detalle contiene solo el texto base del error y las categorías, sin scores, umbrales ni fragmentos de la descripción

#### Scenario: Modo solo registro

- **WHEN** un guardrail dispara en modo `log_only`
- **THEN** no hay rechazo, no se construye detalle de error y solo se emite la métrica
