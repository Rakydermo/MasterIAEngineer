# Spec Delta

## ADDED Requirements

### Requirement: Regla de coherencia de totales en la plantilla v3

La versión por defecto `v3` DEBE (MUST) instruir al modelo para calcular `total_duration_weeks` como suma exacta de las `duration_weeks` de todas las fases y `total_cost_eur` como suma exacta de las `cost_eur`, en lugar de estimar los totales de forma independiente. El texto DEBE (MUST) declarar explícitamente la tolerancia ya vigente —como máximo una semana de diferencia y un 5 % del coste total— y DEBE (MUST) evitar la expresión ambigua «diferencias de redondeo» sin cuantificarla. Recalcular los totales al adaptar los ejemplos a una descripción concreta NO DEBE (MUST NOT) presentarse como invención de datos: es una operación sobre las fases devueltas. Las versiones `v1` y `v2`, con sus textos y pruebas golden, DEBEN (MUST) permanecer intactas. Este requisito acredita solo el texto renderizado: NO DEBE (MUST NOT) presentarse como evidencia de obediencia del modelo ni de precisión de la estimación.

#### Scenario: Regla constructiva de totales

- **WHEN** se renderiza la plantilla `v3` para cualquier petición tipada válida
- **THEN** el mensaje de sistema indica que los totales se calculan como suma exacta de las fases, sin estimarlos por separado

#### Scenario: Tolerancia declarada

- **WHEN** se renderiza la plantilla `v3`
- **THEN** el mensaje de sistema declara la tolerancia máxima de una semana y un 5 % del coste, sin remitirse solo a «diferencias de redondeo»

#### Scenario: Versiones anteriores intactas

- **WHEN** se selecciona `v1` o `v2` tras introducir la regla en `v3`
- **THEN** su texto renderizado y su valor golden siguen siendo idénticos a los anteriores al cambio
