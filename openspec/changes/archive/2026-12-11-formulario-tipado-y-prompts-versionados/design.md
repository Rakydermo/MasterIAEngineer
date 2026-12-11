# Design

## Context

El servicio construye hoy el system prompt con un f-string en `build_system_prompt()` a partir de ejemplos estáticos en Python; el cuerpo de petición es una transcripción libre y la respuesta HTTP incluye metadatos de proveedor, uso, cache y duración. El cache deriva su clave de los mensajes, los parámetros y los despliegues, y la huella del log lleva una versión de prompt fija en código. La interfaz Streamlit es un chat que envía esa transcripción. El proyecto no tiene `jinja2` entre sus dependencias. La motivación está en `proposal.md` y el contrato objetivo en los deltas de `specs/`.

## Goals / Non-Goals

**Goals:**

- El prompt es un artefacto versionado, renderizado con parámetros tipados y con fallo explícito ante variables ausentes.
- La frontera HTTP es un objeto con cuatro campos de entrada y `text` + `prompt_version` de salida.
- La versión del prompt viaja por respuesta, huella de log y clave de cache, sin depender de que el texto renderizado sea distinto.
- El patrón de abstracción LLM existente (alias lógico, failover ordenado, timeouts, semáforo, errores normalizados, cache fail-open) permanece intacto.
- Los tests del renderizado son deterministas y no necesitan red ni credenciales.

**Non-Goals:**

- Salida estructurada con JSON Schema: corresponde a una fase posterior.
- Base de datos, retrieval, persistencia de descripciones ni historial.
- Gestión dinámica de versiones: solo se selecciona entre directorios de plantillas presentes en el despliegue.
- SDKs de proveedor ni claves en la interfaz.
- Compatibilidad con el contrato de transcripción: se sustituye, tal como declara `proposal.md`.

## Decisions

**1. El schema es la frontera, no una validación decorativa.**

`EstimationRequest` define `description` con límites y tres enums cerrados; el cliente envía exactamente ese JSON y el servicio rechaza cualquier desviación con 422 antes de tocar el proveedor. Un textarea libre más validación ad hoc fue descartado: sin parámetros finitos no hay variables que interpolar y el prompt seguiría vivo en la interfaz.

**2. Formulario en lugar de chat, por el espectro y no por estética.**

La interfaz usa `st.form` con los cuatro campos y un único envío; cada envío es una petición independiente. Se retiran el historial con roles, el selector de modo, «Repetir idéntica», las métricas de sesión y el panel de contexto, porque dependen del contrato anterior. Alternativa descartada: chat con parámetros, que mantiene al usuario escribiendo instrucciones. La UI consume el endpoint JSON; el SSE sigue existiendo como API con el mismo cuerpo tipado.

**3. Plantillas Jinja2 con un loader versionado, no un f-string en el endpoint.**

`Environment(loader=FileSystemLoader(...), undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)` y una única función de renderizado parametrizada por versión que devuelve `(system, user)`. `system.j2` contiene los bloques condicionales de `output_format` y `detail_level` e incluye `examples.j2`; `user.j2` delimita `description`. El f-string queda descartado porque no ofrece inclusión, condicionales declarativos ni fallo rápido por variable ausente sin convertir el prompt en código Python. Las plantillas se empaquetan como datos del paquete y se resuelven respecto al paquete, no al directorio de trabajo; un camino relativo al cwd fue descartado porque falla al ejecutar el servicio desde otro directorio.

**4. `prompt_version` es un identificador que atraviesa el sistema.**

La versión elegida se informa en la respuesta JSON y en `done` del SSE, entra en la huella del log y en el evento de cierre `estimation_completed` (éxito e hit de cache), y forma parte de la clave de cache. Dos peticiones idénticas salvo por la versión producen claves distintas aunque el texto renderizado coincida: confiar solo en el hash de los mensajes fue descartado porque permitiría colisiones silenciosas entre versiones.

**5. Los ejemplos migran a la plantilla; una sola fuente de verdad.**

Los tres ejemplos de `app/context/examples.py` pasan a `examples.j2` y desaparece el formateador Python. Mantener los ejemplos en los dos sitios fue descartado: cualquier cambio en uno solo haría que el prompt y la documentación divergieran. El endpoint `GET /api/v1/context` se retira porque ya no existe un único system prompt estático que exponer.

**6. Proyección HTTP mínima, resultado interno rico.**

La capa de servicio sigue produciendo modelo, proveedor, uso, coste, `cache_hit` y latencia para logs y cache; el router proyecta solo `text` y `prompt_version` en JSON y en el evento `done`. Conservar los campos anteriores en paralelo fue descartado porque contradice el contrato de `EstimationResponse` del enunciado y deja dos contratos conviviendo. Es un cambio rompiente declarado en la propuesta.

**7. Pruebas en tres niveles, sin LLM.**

Tests del loader y de las plantillas (rama por enum, include, variable ausente, golden por versión), tests HTTP del contrato tipado y del streaming, y tests de UI con `AppTest`. Las pruebas de plantilla verifican el compilador: no acreditan que el modelo obedezca el formato ni que la estimación sea correcta.

## Risks / Trade-offs

- **Riesgo:** `jinja2` no está instalado. → Mitigación: añadir la dependencia y sincronizar `uv.lock` antes de ejecutar tests.
- **Riesgo:** los ficheros `.j2` no se incluyen en el wheel y el loader falla en despliegue. → Mitigación: configurar el empaquetado para incluirlos y resolverlos desde el paquete; verificar con una prueba que importa el loader sin cwd especial.
- **Riesgo:** `StrictUndefined` revienta en producción por una variable no prevista en la plantilla. → Mitigación: las plantillas solo usan los cuatro campos del schema y hay un test que exige fallo ante cualquier variable ausente.
- **Riesgo:** contrato rompiente: clientes antiguos reciben 422. → Mitigación: desplegar servicio e interfaz juntos y documentar el cambio; no se mantiene un adaptador de transcripción.
- **Riesgo:** entradas antiguas de cache con distinta semántica. → Mitigación: la versión entra en la clave y se incrementa la versión del payload almacenado, de modo que no se sirvan respuestas del contrato anterior.
- **Riesgo:** reducción de observabilidad en la interfaz al retirar métricas y `cache_hit`. → Mitigación: esos datos siguen en los logs del servicio; la versión del prompt es el único metadato nuevo visible.
- **Riesgo:** `description` o la estimación literal acaben en logs. → Mitigación: la huella solo registra roles, longitudes, hash y versión, como en la fase anterior.

## Migration Plan

No hay datos que migrar. Desplegar el servicio primero y la interfaz a continuación: durante la ventana intermedia, los clientes que aún envíen `transcription` recibirán 422. Las entradas de cache quedan aisladas por la versión del prompt y la del payload, así que no hace falta vaciar Redis. Rollback: revertir ambos despliegues; las plantillas y el esquema nuevo no escriben en disco ni modifican el estado del servicio.

## Open Questions

- ¿Debe reintroducirse el streaming como modo de la interfaz en un change posterior, ahora con el cuerpo tipado?
- ¿Debe exponerse de nuevo algún metadato de observabilidad en la respuesta cuando se aborde la salida estructurada?
