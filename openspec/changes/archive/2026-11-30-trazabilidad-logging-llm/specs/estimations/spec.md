# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Error controlado del LLM

Si la llamada al proveedor LLM falla, el servicio DEBE (MUST) responder con un código que distinga la causa, con un mensaje estable que no exponga el mensaje original del proveedor, secretos ni detalles de la petición, y DEBE registrar el fallo completo con proveedor y modelo. El proveedor y modelo registrados DEBEN (MUST) ser los del despliegue que realmente falló, incluso cuando se agotó el principal y el error provino del de respaldo. La respuesta DEBE (MUST) incluir el identificador de petición para poder cruzar el error con el log.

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
- **THEN** el campo `detail` de la respuesta no contiene el texto original del proveedor, identificadores de organización ni fragmentos de la petición

#### Scenario: Fallo del despliegue de respaldo

- **WHEN** el despliegue principal se agota y el error final proviene del despliegue de respaldo
- **THEN** la respuesta mantiene la taxonomía de error correspondiente y el log identifica al proveedor y modelo del respaldo como origen del fallo
