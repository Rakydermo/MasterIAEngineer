# Design

## Context

El servicio ya valida `EstimationResult` con Pydantic dentro de un bucle acotado de `LLM_STRUCTURED_MAX_RETRIES + 1` intentos: la ruta JSON y la SSE comparten `Router`, semáforo, cache exacta y trazabilidad. La validación de totales (`abs(sum(weeks) - total) > 1`) es correcta y está cubierta por `estimations` → «Resultado estructurado validado». El fallo del 13 de diciembre no fue del validador: `v3/system.j2` pide que los totales coincidan «allowing only rounding differences» sin cuantificar la tolerancia, y contradice «adapt the content ... instead of copying the examples» con «Do not use general knowledge to invent ... figures». Con `temperature=0`, los dos intentos repitieron el mismo mensaje y el mismo error. `cache_key` y `prompt_fingerprint` se calculan una sola vez, antes del bucle, y el resultado se guarda con esa clave. El detalle de `invalid_output` se define una sola vez en `ERROR_DETAILS` y se reutiliza en HTTP y SSE. Ver `proposal.md` para la motivación y los deltas de `specs/` para el contrato.

## Goals / Non-Goals

**Goals:**

- Dar al modelo una regla aritmética constructiva y una tolerancia explícita, sin tocar el esquema enviado al proveedor.
- Hacer diagnosticable el reintento con datos numéricos y mensajes distintos por causa, sin escribir contenido del resultado en el log.
- Dar al usuario una acción recomendada neutral en el detalle de `invalid_output`, con un único origen compartido por HTTP y SSE.
- Mantener estables la huella del prompt y la clave de cache dentro del bucle de reintentos.

**Non-Goals:**

- Añadir mensajes de corrección al prompt entre intentos; revertir la Decisión 5 de `2026-12-12-guardrails-validacion-outputs`.
- Reparar totales localmente y devolver el resultado corregido.
- Cambiar `v1`/`v2`, sus golden, el esquema de salida, la taxonomía de códigos ni la configuración.
- Afirmar que el texto de la plantilla garantiza la obediencia del modelo: los golden acreditan solo renderizado.

## Decisions

**1. Editar `v3` en el sitio, no crear `v4`.**

`v3` es la versión por defecto y aún no está commiteada; `v1` y `v2` tienen golden que garantizan reversión. Crear `v4` duplicaría directorios y exigiría otro golden sin aportar una opción de rollback que `v2` ya ofrece. Alternativa descartada: nueva versión `v4` con la regla de totales.

**2. La regla va en el system prompt, no en el JSON Schema.**

`llm-abstraction` → «Salida estructurada por nombre lógico» prohíbe enviar límites numéricos y reglas de coherencia como restricciones del esquema; los validadores locales ya aplican la tolerancia. Se sustituye la frase ambigua por dos instrucciones: totales como suma exacta de fases y tolerancia máxima declarada. Alternativa descartada: `minimum`/`maximum` en el esquema enviado, que además es rechazado por Anthropic.

**3. Causa discriminada en el registro, nunca contenido rechazado.**

`LLMInvalidOutputError.from_validation_error` construye hoy un mensaje a partir de mensajes estáticos de nuestros validadores. Se separan los mensajes por causa y se añaden campos numéricos al evento `llm_invalid_output_retry`. El error expuesto al cliente sigue siendo `ERROR_DETAILS["invalid_output"]`, sin cambios de código. Alternativa descartada: loguear el JSON rechazado —rompe «Registro sin contenido sensible en el log» y «Sin filtración del resultado rechazado»—.

**4. El feedback al modelo queda fuera.**

Además de ser una decisión registrada en el change anterior, `cache_key` se calcula antes del bucle (`llm_service.py:592-605`) y se guarda al final (`:681-682`). Un segundo intento con un prompt corregido se almacenaría bajo la clave del primer prompt, violando «Cache exacto de estimaciones» y dejando una huella que no corresponde al prompt que generó la respuesta. Hacerlo bien exigiría mover el cálculo de clave y huella dentro del bucle, revisar tres specs y el design anterior, y revertir dos requirements. Alternativas descartadas: `instructor` y la reparación local de totales.

**5. El detalle accionable se centraliza en `ERROR_DETAILS`.**

`stream.py` es la única fuente de `detail` para la respuesta HTTP 502 y el evento SSE `error`; los tests ya comparan contra la clave del diccionario. Cambiar ese único valor mantiene ambos transportes sincronizados. La pista será neutral (*"revisa el resultado y vuelve a intentarlo; si se repite, comunica el request_id"*), no una atribución a la descripción. Alternativa descartada: concatenar texto en `frontend/presentation.py`, cuyo contrato es «renderizar sin inventar detalle».

## Risks / Trade-offs

- **Riesgo:** cambiar `v3` altera su golden y la huella del prompt. → Mitigación: actualizar el hash en `tests/test_prompts.py` en la misma tarea; las claves antiguas quedan inalcanzables, comportamiento previsto.
- **Riesgo:** clientes que comparan el literal del `detail` en lugar del código. → Mitigación: el código `invalid_output` y la forma del cuerpo no cambian; documentar el cambio literal en el impacto del proposal.
- **Riesgo:** el prompt no garantiza obediencia del modelo. → Mitigación: los golden siguen acreditando solo renderizado; la observabilidad discriminada permite medir si el fallo persiste tras el despliegue.
- **Riesgo:** nuevos campos de log puedan exponer contenido por accidente. → Mitigación: solo números y booleanos derivados del objeto validado, con test que prohíbe resumen, supuestos y nombres de fase.
- **Trade-off:** se conserva el reintento ciego, aceptando que un fallo de totales puede agotarse; se compensa atacando la causa en el prompt y haciendo el fallo diagnosticable.

## Migration Plan

1. Confirmar que `2026-12-12-guardrails-validacion-outputs` está sincronizado en specs canónicas; no hace falta archivarlo para este change.
2. Desplegar servicio e interfaz juntos: el detalle cambia en HTTP y SSE a la vez y el front solo muestra lo que devuelve el servicio.
3. No vaciar Redis: el cambio de texto de `v3` genera claves nuevas; las entradas antiguas quedan inalcanzables por la huella.
4. Rollback: revertir el texto de `v3` y el literal de `ERROR_DETAILS`; mantener la observabilidad discriminada, que no altera el contrato. Las claves derivadas del prompt revertido vuelven a ser las anteriores.
