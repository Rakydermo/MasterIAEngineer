# Spec Delta

## ADDED Requirements

### Requirement: Registro discriminado de reintentos por validación

Cuando un intento falla por validación estructurada y quedan intentos disponibles, el evento de registro DEBE (MUST) identificar la causa concreta —desajuste de semanas, desajuste de costes, forma de fuera de alcance incompleta u otra causa de esquema— mediante valores numéricos y booleanos que no revelen el contenido. El evento DEBE (MUST) usar mensajes distintos para cada causa declarada, de modo que el registro permita diagnosticar el fallo sin leer la estimación rechazada. El registro NO DEBE (MUST NOT) incluir la `description` recibida, el resumen, los supuestos ni los nombres de fase. La huella del prompt y la clave de cache NO DEBEN (MUST NOT) cambiar como consecuencia de este registro.

#### Scenario: Desajuste de semanas

- **WHEN** la suma de semanas de las fases difiere de `total_duration_weeks` en más de una semana
- **THEN** el evento de reintento incluye la suma observada y el total declarado, con un mensaje propio de causa de semanas, distinto del de forma de fuera de alcance

#### Scenario: Forma de fuera de alcance incompleta

- **WHEN** el resultado declara totales a cero, fases vacías o confianza cero sin cumplir íntegramente el marcador de fuera de alcance
- **THEN** el evento de reintento incluye el número de fases, la confianza y si el resumen estaba marcado, con un mensaje propio de forma incompleta

#### Scenario: Registro sin contenido

- **WHEN** se registran reintentos por validación, en JSON y en streaming
- **THEN** el evento no contiene la descripción recibida, el resumen, los supuestos ni los nombres de fase del resultado rechazado

#### Scenario: Huella estable

- **WHEN** un reintento por validación añade campos numéricos al registro
- **THEN** la huella del prompt y la clave de cache permanecen idénticas a las de la petición original
