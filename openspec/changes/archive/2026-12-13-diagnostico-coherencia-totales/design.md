# Design

## Context

Ver `proposal.md` para la motivación. El servicio valida `EstimationResult` con Pydantic dentro de un bucle acotado de `LLM_STRUCTURED_MAX_RETRIES + 1` intentos; las rutas JSON y SSE comparten `Router`, semáforo, cache exacta y trazabilidad. `cache_key` y `prompt_fingerprint` se calculan una sola vez, antes del bucle, y el resultado se guarda con esa clave. `ERROR_DETAILS` es la única fuente del `detail` tanto de la respuesta HTTP 502 como del evento SSE `error`. La corrección de `v3/system.j2` y su golden ya están aplicadas en el árbol de trabajo; este change no la repite.

## Goals / Non-Goals

**Goals:**

- Dar al registro de reintentos una causa discriminada y datos numéricos/booleanos sin exponer contenido del resultado rechazado.
- Mantener la huella del prompt y la clave de cache inalteradas durante los reintentos.
- Dar al usuario una acción recomendada neutral y única para `invalid_output` en los dos transportes.

**Non-Goals:**

- Añadir mensajes de corrección al prompt entre intentos; no se revisa la decisión registrada en `2026-12-12-guardrails-validacion-outputs`.
- Reparar totales localmente ni devolver un resultado corregido.
- Cambiar el esquema enviado al proveedor, la taxonomía de códigos de error, la configuración ni `v1`/`v2`.
- Volver a editar `v3/system.j2` ni su golden.

## Decisions

**1. El validador lleva la causa, no el mensaje del log.**

El `model_validator` de `EstimationResult` lanza una excepción propia con cuatro causas: desajuste de semanas, desajuste de costes, coste cero con fases con coste y forma de fuera de alcance incompleta. Pydantic v2 conserva esa excepción en `error["ctx"]["error"]`, así que `LLMInvalidOutputError.from_validation_error` puede copiar los diagnósticos sin parsear texto. Alternativa descartada: adivinar la causa desde `error["msg"]`, frágil ante cambios de redacción.

**2. Campos acotados en el evento de reintento.**

`llm_invalid_output_retry` añade `cause`, `weeks_sum`, `total_weeks`, `phases_count`, `confidence_pct` y `marked`. Solo números, booleanos y una etiqueta de causa. JSON inválido usa `cause=schema`; el guardarraíl semántico usa `cause=semantic_guardrail`. Alternativa descartada: loguear el JSON rechazado, que rompería «Registro sin contenido sensible en el log» y «Sin filtración del resultado rechazado».

**3. Un único punto de emisión del evento.**

`_log_invalid_output_retry` ya se invoca desde el bucle JSON y desde el bucle SSE. Se amplía esa función en lugar de tocar los dos loops. La huella y la clave se calculan fuera y no se recalculan: el registro no tiene efecto sobre el cache. Alternativa descartada: construir un mensaje nuevo por transporte, que divergiría.

**4. El detalle accionable se centraliza en `ERROR_DETAILS`.**

Se cambia solo `ERROR_DETAILS["invalid_output"]`. El texto sugiere revisar el resultado y volver a intentarlo, y comunica el `request_id` si se repite; no atribuye el fallo a la descripción. HTTP y SSE leen el mismo literal. Alternativa descartada: concatenar la pista en `frontend/presentation.py`, cuyo contrato es renderizar sin inventar detalle.

**5. La regla aritmética del prompt se trata como antecedente.**

El texto ya corregido en `v3/system.j2` se documenta en el delta de `prompt-templates` solo para trazabilidad. No se edita ni se recalcula su golden en este change.

## Risks / Trade-offs

- **Riesgo:** los nuevos campos del log expongan contenido por accidente. → Mitigación: solo números, booleanos y etiquetas fijas; test que prohíbe resumen, supuestos, nombres de fase y `description`.
- **Riesgo:** clientes que comparan el literal de `invalid_output` en lugar del código. → Mitigación: el código 502, el `X-Request-ID` y la forma del cuerpo no cambian; se documenta en el impacto del proposal.
- **Riesgo:** el prompt no garantiza obediencia del modelo. → Mitigación: la causa discriminada permite medir si el fallo de totales persiste tras desplegar.
- **Trade-off:** se conserva el reintento ciego, aceptando que un fallo de totales puede agotarse; se compensa con la causa en el log.
- **Riesgo:** solapamiento con `2026-12-13-coherencia-totales-estimacion`. → Mitigación: decidir antes de archivar cuál de los dos changes se sincroniza a las specs canónicas.

## Migration Plan

1. No hace falta vaciar Redis: este change no altera la huella del prompt. El cambio previo de `v3` ya generó claves nuevas.
2. Desplegar servicio e interfaz juntos: el detalle cambia en HTTP y SSE a la vez y el front muestra solo lo que devuelve el servicio.
3. Rollback: revertir el literal de `ERROR_DETAILS` y los campos del evento de reintento; las specs canónicas no se tocan hasta que se decida la sincronización.

## Open Questions

- ¿Cuál de los dos changes con deltas solapados (`2026-12-13-coherencia-totales-estimacion` y este) se sincroniza y se archiva? No afecta a la implementación, pero sí al cierre.
