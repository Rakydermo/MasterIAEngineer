# Spec Delta

## MODIFIED Requirements

### Requirement: Rechazo de entrada visible

Cuando el servicio responde 400 con `input_rejected`, la interfaz DEBE (MUST) mostrar el `detail` devuelto —texto genérico con las categorías `category=<categoría>` que bloquearon— y el `request_id` disponible, NO DEBE (MUST NOT) presentar una estimación ni reenviar automáticamente la petición, y NO DEBE (MUST NOT) mostrar el valor detectado, el patrón, los scores ni fragmentos de la descripción.

#### Scenario: Rechazo mostrado

- **WHEN** el servicio responde 400 con `input_rejected`
- **THEN** la interfaz muestra el detalle con las categorías devueltas y el identificador de petición, y no muestra ninguna estimación

#### Scenario: Sin reenvío automático

- **WHEN** la interfaz recibe un rechazo de entrada
- **THEN** no vuelve a enviar la misma petición sin una nueva acción del usuario

#### Scenario: Sin filtración en pantalla

- **WHEN** el rechazo se origina en un patrón de inyección o en datos personales detectados
- **THEN** la interfaz no muestra el valor detectado, el patrón, los scores ni fragmentos de la descripción rechazada
