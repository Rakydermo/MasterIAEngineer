# Spec Delta

## ADDED Requirements

### Requirement: Presentación de resultado fuera de alcance

Cuando el servicio devuelve un resultado marcado como fuera de alcance, la interfaz DEBE (MUST) mostrar el resumen devuelto e indicar que no hay fases que tabular, sin presentar una tabla vacía como estimación completa, sin calcular totales propios y sin tratar la confianza cero como un error del servicio.

#### Scenario: Fuera de alcance con tabla de fases

- **WHEN** el usuario eligió «Tabla de fases» y el servicio devuelve un resultado fuera de alcance sin fases
- **THEN** la interfaz muestra el resumen e indica que no hay fases, sin mostrar una tabla vacía como estimación completa

#### Scenario: Fuera de alcance en otros formatos

- **WHEN** el usuario eligió «Partidas» o «Narrativa» y el resultado está marcado como fuera de alcance
- **THEN** la interfaz muestra el resumen devuelto sin añadir cifras calculadas por la interfaz

#### Scenario: Confianza cero no es error

- **WHEN** el resultado llega con confianza cero y el resumen prefijado
- **THEN** la interfaz lo presenta como una respuesta clara del servicio y no como un fallo ni como una estimación válida con datos

### Requirement: Rechazo de entrada visible

Cuando el servicio responde 400 con `input_rejected`, la interfaz DEBE (MUST) mostrar un mensaje genérico y el `request_id` disponible, NO DEBE (MUST NOT) presentar una estimación ni reenviar automáticamente la petición, y NO DEBE (MUST NOT) mostrar el patrón detectado, los scores ni fragmentos de la descripción.

#### Scenario: Rechazo mostrado

- **WHEN** el servicio responde 400 con `input_rejected`
- **THEN** la interfaz muestra el detalle genérico y el identificador de petición, y no muestra ninguna estimación

#### Scenario: Sin reenvío automático

- **WHEN** la interfaz recibe un rechazo de entrada
- **THEN** no vuelve a enviar la misma petición sin una nueva acción del usuario

#### Scenario: Sin filtración en pantalla

- **WHEN** el rechazo se origina en un patrón de inyección o en datos personales detectados
- **THEN** la interfaz no muestra el patrón, los scores ni fragmentos de la descripción rechazada
