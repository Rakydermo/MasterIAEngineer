# Spec Delta

## ADDED Requirements

### Requirement: Aislamiento de cache por política de guardrails

La entrada canónica de la clave de cache definida en «Cache exacto de estimaciones» DEBE (MUST) incluir una versión de política de guardrails formada por el modo, los umbrales, la versión de la plantilla y la versión del modelo de moderación. Un cambio en cualquiera de esos valores DEBE (MUST) producir claves nuevas y dejar inalcanzables las respuestas derivadas con decisiones anteriores. Solo resultados que hayan superado todas las capas activas y no estén truncados DEBEN (MUST) almacenarse; un resultado rechazado por un guardrail NO DEBE (MUST NOT) almacenarse.

#### Scenario: Cambio de modo o umbrales

- **WHEN** cambia el modo de los guardrails o cualquiera de sus umbrales
- **THEN** las peticiones posteriores producen claves nuevas y no reciben respuestas generadas con la política anterior

#### Scenario: Recalibración del modelo de moderación

- **WHEN** cambia la versión del modelo de moderación externa
- **THEN** la versión de política y la clave de cache cambian aunque el resto de parámetros sean idénticos

#### Scenario: Resultado rechazado no cacheado

- **WHEN** un guardrail de salida rechaza un resultado
- **THEN** no se escribe ninguna entrada de cache y una petición idéntica posterior vuelve a invocar al proveedor

#### Scenario: Resultado seguro cacheado

- **WHEN** un resultado marcado como fuera de alcance supera todas las capas activas y no está truncado
- **THEN** puede almacenarse y servirse como respuesta derivada con su versión de política

### Requirement: Validación semántica dentro del presupuesto de reintentos

Los validadores semánticos de salida DEBEN (MUST) ejecutarse dentro del mismo bucle acotado de reintentos que la validación estructurada, repitiendo los mismos mensajes sin añadir el error al prompt, de modo que la huella del prompt y la clave de cache permanezcan estables para la misma petición y versión. Agotados los intentos, el fallo DEBE (MUST) clasificarse como salida inválida con detalle genérico, y los registros NO DEBEN (MUST NOT) incluir el contenido rechazado ni los datos detectados.

#### Scenario: Reintento sin feedback

- **WHEN** un validador semántico falla y quedan intentos acotados
- **THEN** se repite la llamada con mensajes idénticos y la huella registrada no cambia

#### Scenario: Intentos agotados

- **WHEN** el fallo semántico persiste tras los intentos acotados
- **THEN** la petición termina con salida inválida y el mensaje expuesto es genérico

#### Scenario: Datos personales en la salida

- **WHEN** el contenido validado contiene datos personales detectados por las reglas locales
- **THEN** el fallo se clasifica como salida inválida, no se cachea y el registro no incluye los datos detectados

#### Scenario: Registro sin contenido rechazado

- **WHEN** se registran los reintentos semánticos
- **THEN** el log incluye categoría y número de intento, sin resumen, supuestos, nombres de fase ni fragmentos de `description`
