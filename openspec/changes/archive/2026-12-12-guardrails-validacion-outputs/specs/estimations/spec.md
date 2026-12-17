# Spec Delta

## ADDED Requirements

### Requirement: Rechazo de entrada por guardrail

El servicio DEBE (MUST) responder 400 con el código estable `input_rejected` cuando un guardrail semántico de entrada dispare en modo `enforce`, tanto en `POST /api/v1/estimate` como antes de abrir `POST /api/v1/estimate/stream`. El campo `detail` DEBE (MUST) ser genérico y NO DEBE (MUST NOT) contener la descripción recibida, el patrón detectado, los scores ni el resultado. La respuesta DEBE (MUST) incluir `X-Request-ID`, NO DEBE (MUST NOT) invocar al proveedor y NO DEBE (MUST NOT) escribir cache. En modo `log_only` NO DEBE (MUST NOT) rechazar la petición.

#### Scenario: Rechazo en el endpoint JSON

- **WHEN** un guardrail de entrada dispara en modo `enforce` durante una petición a `POST /api/v1/estimate`
- **THEN** responde 400 con `input_rejected`, `X-Request-ID` y un detalle genérico, sin llamada al proveedor ni entrada de cache

#### Scenario: Rechazo antes del stream

- **WHEN** un guardrail de entrada dispara en modo `enforce` durante la validación previa de `POST /api/v1/estimate/stream`
- **THEN** responde 400 antes de emitir el primer evento, sin abrir el stream ni invocar al proveedor

#### Scenario: Sin filtración en el rechazo

- **WHEN** se construye la respuesta de rechazo
- **THEN** `detail` no contiene fragmentos de `description`, patrones detectados ni scores del guardrail

#### Scenario: Modo solo registro

- **WHEN** un guardrail de entrada dispara estando el servicio en modo `log_only`
- **THEN** la petición sigue su curso normal y solo se emite la métrica de disparo

## MODIFIED Requirements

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
