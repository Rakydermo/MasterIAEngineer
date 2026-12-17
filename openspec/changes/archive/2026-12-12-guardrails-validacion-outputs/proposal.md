# Proposal

## Why

El change `2026-12-11-salida-estructurada-json-schema` garantizó la **forma** de `EstimationResult`: tipos, rangos, campos prohibidos y coherencia de totales. No garantiza el **contenido**. Hoy pasan la validación y se sirven como estimación válida una descripción con prompt injection, una reforma de baño, datos personales pegados por accidente o una fase inventada. La fila sintáctica de la matriz está cubierta; este change cubre la semántica con defensa en profundidad, no con una única capa.

## What Changes

- Se introduce la capacidad `guardrails`: matriz input/output × sintáctico/semántico, capas sucesivas y una política de fallo **declarada** por cada guardrail (`exception`, `fix` con reintento acotado, `filter`). Ningún guardrail queda sin política explícita.
- **Guardrail de input semántico**: heurísticas locales de prompt injection y PII más un backend de moderación seleccionable y desactivado por defecto (`GUARDRAILS_MODERATION_BACKEND=none|openai`, default `none`). Política `exception`: rechazo con HTTP 400 y código estable `input_rejected`, sin invocar al proveedor ni escribir cache. Elegir `openai` exige `OPENAI_API_KEY`; los despliegues solo-Anthropic arrancan sin esa clave. El backend queda detrás de una interfaz `ModerationChecker`, sin acoplar el endpoint ni la configuración a un proveedor. `flagged` y `category_scores` son señales para la decisión de producto y la auditoría, nunca bloqueo automático por score.
- **No-goal explícito**: `claude-judge` —segunda llamada a Claude para clasificar el input— queda fuera de este change: es LLM-as-judge, no un clasificador dedicado, y añade latencia, coste y otra huella que trazar. La interfaz `ModerationChecker` lo deja como extensión futura sin cambiar contratos.
- **Prompt de contención, no defensa**: versión `v3` con sección de scope, permiso explícito para declarar "fuera de alcance", un ejemplo del patrón `filter` y restricción explícita de conocimiento: usar solo `description`, ejemplos y tarifas, sin inventar con conocimiento general. Los delimitadores `<project_description>` no frenan prompt injection; `v3` reduce riesgo, no lo elimina. El radio de impacto es acotado: sin tools, datos privados ni comunicación externa. Pasa a ser la versión por defecto; `v2` y sus tests golden se conservan intactos. Coste de runtime: cero.
- **Guardrail de output semántico**: validadores de Pydantic para baja confianza y coherencia del resultado fuera de alcance, más comprobaciones locales de PII y contenido sobre el resultado ya estructurado. Políticas: `filter` para fuera de alcance (resumen explícito, `confidence_pct=0`, `phases=[]`, totales a cero), reintento acotado sin feedback al modelo para fallos recuperables —misma decisión que el change anterior, para no alterar la huella del prompt ni la clave de cache— y `exception` para PII filtrada en la respuesta.
- **BREAKING** El dominio de `EstimationResult` se amplía: `total_duration_weeks=0`, `total_cost_eur=0` y `phases=[]` pasan a ser válidos **solo** como respuesta fuera de alcance, con resumen prefijado y confianza cero. Los consumidores que asuman `total_duration_weeks >= 1` deben adaptarse. Se añade el invariante que prohíbe esa combinación fuera del caso marcado.
- **Activación gradual**: todos los guardrails arrancan en modo `log_only`; emiten métricas de disparo, no bloquean. `GUARDRAILS_MODE=enforce` se activa por configuración después de revisar muestras. Umbrales conservadores, declarados en código y configurables; las decisiones de threshold son de producto.
- Taxonomía de error ampliada con `input_rejected` (400), reutilizada por JSON y streaming antes del primer evento, con `detail` genérico y `X-Request-ID`. Sin exponer mensaje del guardrail, fragmentos de `description` ni resultado rechazado.
- La clave de cache incorpora una versión de política de guardrails —modo, umbrales, plantilla y versión del modelo de moderación—, de modo que cualquier recalibración del proveedor deje inalcanzables las respuestas derivadas con decisiones antiguas.
- Observabilidad: evento `guardrail_triggered` con categoría, score, umbral, política y decisión, correlacionado por `request_id`. Nunca se registra la `description` literal ni el resultado literal, incluidos resumen, supuestos y nombres de fase.
- Sin dependencias nuevas: `openai` ya está presente para el backend `openai` de moderación. Se descartan Guardrails AI, Instructor y detectores externos de PII. Tests deterministas con cliente de moderación y proveedor mockeados; sin red, credenciales reales ni LLM. Los cuatro escenarios del enunciado se convierten en aserciones de regresión antes de activar `enforce`; los validadores semánticos sirven también como evals reference-free, con expectativa realista: la inconsistencia factual no se elimina por completo.

## Capabilities

### New Capabilities

- `guardrails`: validación semántica de input y output, defensa en profundidad, políticas de fallo declaradas, backend de moderación seleccionable, umbrales, modo `log_only`/`enforce` y trazabilidad sin contenido.

### Modified Capabilities

- `estimations`: rechazo de input con código `input_rejected`, contrato del resultado fuera de alcance con totales y fases a cero, taxonomía ampliada y aislamiento de cache por política de guardrails.
- `llm-abstraction`: validadores semánticos integrados en el bucle de reintentos acotados, sin exponer contenido del guardrail en errores ni en logs.
- `prompt-templates`: plantilla `v3` con scope, permiso de declarar fuera de alcance y ejemplo del patrón `filter`; `v2` queda como histórico.
- `streamlit-ui`: presentación del rechazo de input y del resultado fuera de alcance sin tabla vacía, totales inventados ni conversión en error de un filtro legítimo.

## Impact

- Código: `app/config.py`, `app/schemas/estimation.py`, `app/schemas/stream.py`, `app/services/guardrails.py` (nuevo), `app/services/llm_service.py`, `app/routers/estimations.py`, `app/prompts/estimation/v3/*`, `app/prompts/loader.py`, `frontend/app.py`, `frontend/client.py`, `frontend/presentation.py` y sus tests.
- Configuración: `GUARDRAILS_MODERATION_BACKEND` (`none|openai`, default `none`), `GUARDRAILS_MODE` (`log_only|enforce`, default `log_only`) y umbrales. `OPENAI_API_KEY` solo se exige con `backend=openai`; `Settings` mantiene `extra="ignore"` y la validación de claves por proveedor configurado.
- API: nuevo 400 con `input_rejected`; nuevo shape válido de `EstimationResult` para fuera de alcance. El resto del contrato `{result, prompt_version}` y del stream `meta`/`done`/`error` no cambia.
- Dependencias: ninguna nueva. Se usa el `openai` ya instalado solo si el backend de moderación es `openai`; las regex locales cubren injection y PII con cualquier proveedor.
- Cache: entrada canónica ampliada con versión de política; no hace falta vaciar Redis porque las claves nuevas son inalcanzables para las entradas antiguas.
- Seguridad y observabilidad: el contenido sospechoso se evalúa pero nunca se escribe en logs ni se devuelve en `detail`; los scores y umbrales sí se registran.
- Dependencia de secuencia: este change asume el estado estructurado de `2026-12-11-salida-estructurada-json-schema`. Ese change está completo pero aún no sincronizado ni archivado, así que `openspec/specs/estimations` sigue describiendo el contrato `{text}` antiguo: conviene sincronizarlo o archivarlo antes de escribir los deltas de aquí.
- Documentación: `README.md` y `.env.example` deben reflejar `GUARDRAILS_MODERATION_BACKEND=none` por defecto, `GUARDRAILS_MODE=log_only` y el rechazo de input.
