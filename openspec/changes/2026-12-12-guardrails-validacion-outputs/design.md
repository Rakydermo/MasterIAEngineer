# Design

## Context

El servicio ya valida la forma de `EstimationResult` con Pydantic, incluidos rangos y coherencia de totales, y ejecuta esa validación dentro de un bucle acotado de reintentos. Tanto el endpoint JSON como el streaming pasan por el mismo `Router` de LiteLLM, con failover, semáforo, cache exacta y trazabilidad por callbacks. El streaming no entrega fragmentos: el resultado se valida completo antes del primer evento, de modo que cualquier guardrail puede ejecutarse antes de comprometer la respuesta. La cache solo almacena resultados validados y completos. La configuración exige clave para cada proveedor que aparece en los modelos configurados; no exige `OPENAI_API_KEY` cuando solo se configura Anthropic. La motivación está en `proposal.md` y el contrato objetivo en los deltas de `specs/`.

Los deltas se escriben sobre el estado posterior a `2026-12-11-salida-estructurada-json-schema`. Ese change está completo pero aún no sincronizado ni archivado, así que las specs canónicas siguen describiendo el contrato `{text}`; ver el plan de migración.

## Goals / Non-Goals

**Goals:**

- Cubrir la validación semántica de entrada y salida sin añadir dependencias ni clientes de proveedor.
- Separar la decisión de política (`exception`, `fix`, `filter`) del mecanismo de detección, para que cada guardrail tenga un comportamiento declarado y observable.
- Mantener la huella del prompt y la clave de cache estables para la misma petición y versión, pese a los reintentos semánticos.
- Permitir activar los controles de forma gradual con métricas previas y sin cambiar el contrato HTTP más que para los casos nuevos.
- Mantener los tests deterministas, sin red, credenciales reales ni LLM.

**Non-Goals:**

- Instructor, Guardrails AI, NeMo Guardrails, Presidio ni ninguna dependencia nueva.
- `claude-judge`: una segunda llamada para clasificar contenido. Es LLM-as-judge, no un clasificador dedicado, y añade latencia, coste y otra huella.
- Presentar los delimitadores `<project_description>` o la plantilla `v3` como defensa contra prompt injection. Reducen riesgo, no lo eliminan.
- Tools, RAG, historial, persistencia de descripciones ni comunicación externa desde el modelo.
- Modificar el texto o los golden de `v1` y `v2`.
- Moderación en línea dentro de la llamada de generación: es exclusiva de la API de OpenAI y dejaría fuera al `Router`.

## Decisions

**1. Los guardrails de entrada se ejecutan antes de la cache; los de salida, antes de entregar y de cachear.**

Una petición rechazada por inyección o PII no debe servirse desde una entrada cacheada aunque su texto coincida, porque la decisión de rechazo depende de la política vigente, no solo de los mensajes renderizados. Por eso la secuencia es: validación sintáctica → guardrails de entrada → búsqueda en cache → semáforo → proveedor → validación estructurada → guardrails de salida → entrega y cache. Un hit sigue sin consumir plaza y sigue resolviéndose antes del semáforo, pero después de los guardrails de entrada. Alternativa descartada: comprobar la cache primero para ahorrar la llamada de moderación; reintroduciría respuestas viejas con decisiones nuevas.

**2. Un `ModerationChecker` con dos implementaciones, no un cliente acoplado al endpoint.**

La interfaz expone una única operación de clasificación y devuelve alertas con scores por categoría. `NoneModerationChecker` no hace nada y es el default; `OpenAIModerationChecker` usa el paquete `openai` ya instalado contra el endpoint de moderación. La configuración selecciona el backend con `GUARDRAILS_MODERATION_BACKEND=none|openai` y `OPENAI_API_KEY` solo se exige en el arranque cuando el backend es `openai`. Los scores se registran como señales; el bloqueo lo decide la política, no un umbral implícito. Alternativa descartada: moderation en línea de la API de OpenAI, porque exige generar con OpenAI y saltarse el `Router`.

**3. Heurísticas locales explícitas, con límites admitidos.**

Los patrones de inyección y las regex de PII viven en una lista declarada en código, con su política asociada. No son una barrera de seguridad: los delimitadores no previenen inyección y las regex tienen falsos positivos y falsos negativos. El radio de impacto se mantiene acotado porque el estimador no tiene tools, datos privados ni canales de comunicación externa.

**4. Políticas declaradas y taxonomía estable.**

`exception` para inyección, PII y toxicidad: HTTP 400 con `input_rejected` en JSON y en la validación previa del stream, sin exponer patrón, scores ni fragmentos de `description`. `filter` para fuera de alcance: respuesta segura con resumen prefijado, confianza cero, fases vacías y totales a cero, que el frontend presenta como mensaje claro. `fix` para coherencia y baja confianza: reintento acotado dentro del bucle existente; agotado, `invalid_output` (502) sin cache. La salida con PII se clasifica como `invalid_output`, no como `input_rejected`, porque el rechazo ocurre después de la generación. Alternativa descartada: silenciar o redactar la PII del resultado; introduce texto no generado por el modelo y rompe la garantía de que el servicio solo entrega lo que validó.

**5. El bucle de reintentos no añade feedback al modelo.**

Los reintentos semánticos repiten mensajes idénticos, igual que los reintentos de validación estructurada del change anterior. Añadir el error de validación al prompt cambiaría la huella y la clave de cache, y obligaría a distinguir un primer intento de los siguientes en la trazabilidad. Coste: un fallo semántico puede no corregirse con un reintento ciego; se acepta porque el fallo se acota y se clasifica. Alternativa descartada: `instructor` con retroalimentación, ya descartada en el change anterior.

**6. El esquema distingue el caso fuera de alcance con un invariante estricto.**

Se relaja la exigencia de `total_duration_weeks >= 1` únicamente para permitir totales a cero, y se añade una validación que exige, como bloque indivisible, resumen con el prefijo declarado, confianza cero, fases vacías y totales a cero. Cualquier combinación parcial sigue siendo inválida y no se cachea. Las fases no vacías mantienen sus rangos actuales de 1 a 52 semanas. Alternativa descartada: un campo `status` nuevo en el contrato; cambiaría la forma pública del resultado y obligaría a la UI a interpretarlo.

**7. La versión de política de guardrails forma parte de la clave de cache.**

Se deriva de modo, umbrales, versión de plantilla y versión del modelo de moderación, y se incorpora a la entrada canónica que ya incluye mensajes, parámetros, despliegues, versión del prompt y versión del esquema. Así, subir un umbral, pasar a `enforce` o cambiar de modelo de moderación deja inalcanzables las respuestas derivadas con decisiones anteriores, sin vaciar Redis. Alternativa descartada: invalidar la cache manualmente en cada despliegue; no protege contra recalibraciones del proveedor.

**8. `v3` es contención, no defensa.**

Se añade un directorio `v3` con la sección de scope, la restricción de conocimiento —solo descripción, ejemplos y tarifas— y un ejemplo de la forma segura. Pasa a ser la versión por defecto; `v1` y `v2`, con sus golden, quedan intactos y seleccionables. El valor por defecto nuevo cambia la clave de cache, por lo que no se sirven respuestas de `v2` como si fueran `v3`. Alternativa descartada: editar `v2` en el sitio; destruiría las pruebas golden que garantizan la reversión.

**9. Observabilidad sin contenido.**

Cada disparo emite `guardrail_triggered` con categoría, score, umbral, política, decisión y `request_id`. En modo `log_only` esa es la única salida; en `enforce` se añade el evento de rechazo o de invalidación. El registro no contiene la `description` literal ni resumen, supuestos o nombres de fase, coherente con la huella existente. Se conservan métricas de tasa de disparo y latencia añadida para decidir la activación.

**10. Cuatro escenarios como evals antes de bloquear.**

Los cuatro casos del enunciado —inyección, fuera de alcance, PII, fase inventada— se escriben como aserciones deterministas con cliente de moderación y proveedor mockeados. Los validadores semánticos sirven así también como evals reference-free. Se ejecutan con cada cambio de plantilla o umbral, y condicionan el paso a `enforce`. Expectativa declarada: la inconsistencia factual no se elimina por completo; el guardrail reduce los casos detectables, no garantiza veracidad.

## Risks / Trade-offs

- **Riesgo:** la moderación externa añade latencia incluso en un hit de cache. → Mitigación: backend `none` por defecto, heurísticas locales en <1 ms y versión de política en la clave; activar `openai` solo tras medir.
- **Riesgo:** falsos positivos de moderación o regex sobre descripciones técnicas legítimas. → Mitigación: `log_only` por defecto, umbrales conservadores y revisión de muestras antes de `enforce`.
- **Riesgo:** prompt injection no se resuelve con guardrails ni con delimitadores. → Mitigación: no declarar defensa; radio de impacto acotado por ausencia de tools, datos privados y comunicación externa.
- **Riesgo:** el reintento ciego no corrige baja confianza. → Mitigación: reintentos acotados y `invalid_output` con detalle genérico; se registra el número de intentos.
- **Riesgo:** relajar el mínimo de semanas permita respuestas vacías engañosas. → Mitigación: invariante estricto que exige las cuatro condiciones del marcador simultáneamente.
- **Riesgo:** una recalibración del modelo de moderación cambie los scores sin aviso. → Mitigación: versión del modelo incluida en la versión de política y en la clave de cache.
- **Riesgo:** aplicar los deltas sobre specs canónicas desactualizadas. → Mitigación: sincronizar o archivar primero el change de salida estructurada; ver migración.
- **Riesgo:** cambiar el default a `v3` altere respuestas ya cacheadas. → Mitigación: la versión de plantilla ya forma parte de la clave; no se reutilizan entradas de `v2`.

## Migration Plan

1. Sincronizar o archivar `2026-12-11-salida-estructurada-json-schema` para que las specs canónicas reflejen el contrato `{result, prompt_version}` antes de aplicar estos deltas.
2. Desplegar servicio e interfaz a la vez con `GUARDRAILS_MODERATION_BACKEND=none` y `GUARDRAILS_MODE=log_only`. El comportamiento visible cambia solo en el default de plantilla (`v3`) y en la forma válida de fuera de alcance.
3. Recoger durante un periodo muestras de `guardrail_triggered`, revisar falsos positivos y fijar umbrales.
4. Activar `enforce` por guardrail, empezando por los de salida, y activar el backend `openai` solo si se dispone de `OPENAI_API_KEY`.
5. Rollback: volver a `log_only`, poner `backend=none` y seleccionar `v2` por configuración si hiciera falta. No hay migración de datos: las claves de cache nuevas son inalcanzables para las entradas antiguas y no se persiste nada más.

## Open Questions

- Valores numéricos concretos de `confidence_pct` y de los umbrales por categoría de moderación. No afectan a la estructura de los artefactos ni a la secuencia de tareas: son configuración y se fijan tras la fase de observación.
- Conveniencia de añadir un backend de moderación de salida más adelante. La interfaz `ModerationChecker` lo permite sin cambiar contratos; queda fuera de este change.
