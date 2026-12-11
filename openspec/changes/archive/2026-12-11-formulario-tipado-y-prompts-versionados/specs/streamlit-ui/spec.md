# Spec Delta

## REMOVED Requirements

### Requirement: Modos de estimación

**Reason**: La interfaz deja de ofrecer modos de petición: el formulario envía siempre el cuerpo tipado al endpoint JSON.

**Migration**: El envío del formulario sustituye al selector de modo.

### Requirement: Renderizado progresivo

**Reason**: La interfaz ya no consume el stream del proveedor; muestra la respuesta completa del endpoint JSON.

**Migration**: No aplica; el streaming sigue disponible como API pero no como modo de la interfaz.

### Requirement: Indicador de caché y metadatos

**Reason**: `cache_hit`, modelo, proveedor, tokens y coste salen del contrato HTTP, por lo que la interfaz no puede mostrarlos.

**Migration**: La versión del prompt pasa a ser el metadato visible de cada respuesta.

### Requirement: Repetición y exportación

**Reason**: «Repetir idéntica» y la exportación dependían de la transcripción y del historial de la interfaz de chat.

**Migration**: No se sustituyen en este change.

### Requirement: Entrada nativa de chat e historial con roles

**Reason**: El prompt deja de escribirlo el usuario en un textarea; la interfaz captura parámetros, no instrucciones.

**Migration**: Sustituir por el formulario tipado del nuevo requisito.

### Requirement: Visibilidad del contexto CAG y de la última llamada

**Reason**: El prompt es ahora una plantilla parametrizada por versión; el panel de prompt estático y de métricas de la llamada anterior no representa ese estado.

**Migration**: La versión del prompt se muestra junto a cada respuesta.

## ADDED Requirements

### Requirement: Formulario de parámetros de estimación

La interfaz DEBE (MUST) sustituir la entrada de chat por un formulario con un campo de descripción y selectores para `project_type`, `detail_level` y `output_format`. El envío DEBE (MUST) producir una única petición al endpoint JSON con esos cuatro campos y NO DEBE (MUST NOT) enviar historial, prompt escrito por el usuario ni parámetros distintos de los cuatro declarados.

#### Scenario: Envío del formulario

- **WHEN** el usuario completa los cuatro campos y envía el formulario
- **THEN** se realiza una única petición `POST /api/v1/estimate` cuyo cuerpo contiene exactamente `description`, `project_type`, `detail_level` y `output_format`

#### Scenario: Descripción inválida

- **WHEN** la descripción tiene menos de 20 caracteres, supera los 2000 o está vacía
- **THEN** la interfaz impide el envío o muestra el rechazo del servicio sin presentar una estimación

#### Scenario: Sin reenvío por rerender

- **WHEN** la interfaz se vuelve a dibujar por cambiar un selector o por cualquier interacción que no sea el envío
- **THEN** no se realiza ninguna petición adicional

### Requirement: Resultado con versión del prompt

La interfaz DEBE (MUST) mostrar el texto de la estimación devuelto por el servicio y la versión del prompt informada en la respuesta, sin reconstruir ni inventar metadatos que el servicio no envía.

#### Scenario: Respuesta correcta

- **WHEN** el servicio responde 200 con `text` y `prompt_version`
- **THEN** la interfaz muestra ambos valores juntos

#### Scenario: Respuesta sin versión

- **WHEN** una respuesta conforme al contrato anterior no incluye `prompt_version`
- **THEN** la interfaz indica que la versión no está disponible sin interrumpir la visualización del texto

## MODIFIED Requirements

### Requirement: Errores visibles

La interfaz DEBE (MUST) mostrar el mensaje de error devuelto por el servicio y el identificador de petición cuando esté disponible, y NO DEBE (MUST NOT) presentar una respuesta fallida como una estimación válida.

#### Scenario: Validación rechazada

- **WHEN** el servicio responde 422 por un campo del formulario inválido
- **THEN** la interfaz muestra el motivo sin mostrar una estimación

#### Scenario: Fallo del proveedor

- **WHEN** el servicio responde con un error controlado del proveedor
- **THEN** la interfaz muestra el detalle genérico y el identificador de petición, y no muestra texto de estimación

#### Scenario: Fallo durante el streaming

- **WHEN** una integración que consume el stream recibe un evento `error` tras varios fragmentos
- **THEN** la interfaz no presenta el texto parcial como estimación completada ni lo añade como respuesta válida

### Requirement: Sesión sin contexto compartido con el modelo

La interfaz DEBE (MUST) tratar cada envío del formulario como una petición independiente que contiene solo los cuatro parámetros del envío. La interfaz NO DEBE (MUST NOT) acumular en la sesión un historial de estimaciones para enviarlo como contexto adicional, y DEBE (MUST) indicar que cada envío es una petición nueva.

#### Scenario: Envíos sucesivos

- **WHEN** el usuario envía dos combinaciones distintas de parámetros
- **THEN** la segunda petición contiene solo los parámetros de ese envío

#### Scenario: Aviso de independencia

- **WHEN** se muestra el formulario
- **THEN** la interfaz indica que cada envío es una petición nueva y que no se envía historial al modelo
