# Spec Delta

## ADDED Requirements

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
