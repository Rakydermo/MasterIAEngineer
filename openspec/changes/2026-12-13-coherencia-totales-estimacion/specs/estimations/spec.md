# Spec Delta

## MODIFIED Requirements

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
