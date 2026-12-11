# Spec Delta

## MODIFIED Requirements

### Requirement: Resultado con versión del prompt

La interfaz DEBE (MUST) mostrar el resultado estructurado devuelto por el servicio y la versión del prompt informada en la respuesta, sin reconstruir ni inventar datos o metadatos que el servicio no envía. Cuando el formulario pidió `phases_table`, DEBE (MUST) presentar las fases como una tabla con el nombre de la fase, su duración en semanas, su coste y su confianza. En los demás formatos DEBE (MUST) mostrar el resumen devuelto. La interfaz NO DEBE (MUST NOT) extraer números del texto, calcular totales propios ni mostrar un resultado como válido cuando el servicio informó un error.

#### Scenario: Respuesta correcta

- **WHEN** el usuario eligió «Tabla de fases» y el servicio responde 200 con un resultado que incluye fases
- **THEN** la interfaz muestra una tabla con una fila por fase y las columnas fase, semanas, coste y confianza, junto con la versión del prompt

#### Scenario: Respuesta correcta con narrativa

- **WHEN** el usuario eligió «Partidas» o «Narrativa» y el servicio responde 200 con un resultado estructurado
- **THEN** la interfaz muestra el resumen devuelto sin convertirlo en tabla ni añadir cifras calculadas por la interfaz

#### Scenario: Respuesta sin fases

- **WHEN** el servicio responde 200 con un resultado válido pero sin fases
- **THEN** la interfaz muestra el resumen e indica que no hay fases que tabular, sin mostrar una tabla vacía como estimación completa

#### Scenario: Respuesta sin versión

- **WHEN** una respuesta conforme al contrato anterior no incluye `prompt_version`
- **THEN** la interfaz indica que la versión no está disponible sin interrumpir la visualización del resultado

#### Scenario: Resultado ausente

- **WHEN** el servicio responde 200 sin el objeto de resultado
- **THEN** la interfaz avisa de que la respuesta no contiene una estimación y no presenta la respuesta como válida
