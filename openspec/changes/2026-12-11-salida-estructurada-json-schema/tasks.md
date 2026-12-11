# Tasks

## 1. Schema de salida y contrato

- [x] 1.1 Definir `Phase` y `EstimationResult` en `app/schemas/estimation.py` con `extra="forbid"`, campos simples, descripciones y validadores de rangos y coherencia de totales; verificar con tests que aceptan un resultado coherente y rechazan rangos, totales incoherentes, coste cero con fases y campos adicionales
- [x] 1.2 Comprobar que el JSON Schema generado no contiene `minimum`, `maximum`, `minLength` ni `maxLength`; verificar con un test sobre `model_json_schema()`
- [x] 1.3 Sustituir `text` por `result: EstimationResult` en `EstimationResponse` y `StreamDone`; verificar que los tests del contrato JSON y del evento `done` solo aceptan la forma nueva
- [x] 1.4 Añadir `invalid_output` al vocabulario de errores, su detalle genérico y su código HTTP 502; verificar con tests de taxonomía que no expone el resultado rechazado

## 2. Plantillas versionadas

- [x] 2.1 Crear `app/prompts/estimation/v2/` con `system.j2`, `user.j2` y `examples.j2` que pidan los campos del esquema en semanas, coste y confianza; verificar con tests golden de la rama por `output_format` y `detail_level` y con la inclusión de ejemplos
- [x] 2.2 Cambiar `DEFAULT_PROMPT_VERSION` a `v2` conservando `v1` y sus golden; verificar que una petición sin versión renderiza `v2` y que una petición explícita con `v1` sigue produciendo su texto anterior

## 3. Capa LLM

- [x] 3.1 Pasar `response_format=EstimationResult` en las dos llamadas al Router (JSON y streaming) y validar la respuesta con el modelo Pydantic; verificar con un Router falso que captura los kwargs y devuelve un JSON válido
- [x] 3.2 Activar la validación client-side de esquema y comprobar en el arranque que todos los despliegues configurados soportan el parámetro; verificar que un despliegue sin soporte hace fallar el arranque con error explícito y que no se pasa `output_config` crudo
- [x] 3.3 Añadir `LLM_STRUCTURED_MAX_RETRIES` a la configuración con validación de valor y un bucle acotado que repita mensajes y esquema sin mensajes de corrección; verificar con tests que el número de llamadas coincide con el ajuste y que la huella del prompt no cambia entre intentos
- [x] 3.4 Clasificar la validación agotada como `invalid_output`, sin cachear el resultado rechazado ni filtrar su contenido; verificar con tests de error que la respuesta y el log no contienen el resultado ni la descripción

## 4. Contrato HTTP y streaming

- [x] 4.1 Devolver el resultado validado desde `create_estimation` y conservar proveedor, modelo, uso y coste en el registro interno; verificar con tests que la respuesta contiene `result` y `prompt_version` y ningún campo de proveedor
- [x] 4.2 Redefinir el stream como `meta` seguido de `done` con `result`, sin eventos `delta`, validando antes del primer evento; verificar con tests de streaming el orden de eventos, el acierto de cache y los fallos antes del primer evento
- [x] 4.3 Incluir la versión del esquema en la huella y en `estimation_completed` sin registrar resumen, supuestos ni nombres de fase; verificar con tests de logging que aparecen las versiones y no aparece contenido literal

## 5. Cache

- [x] 5.1 Elevar la versión del payload, cambiar el prefijo de las claves y añadir versión del esquema y formato de respuesta a la entrada canónica; verificar con tests que dos esquemas distintos no comparten entrada y que una entrada del contrato anterior se trata como miss

## 6. Interfaz Streamlit

- [x] 6.1 Adaptar `frontend/presentation.py` para leer `result` y convertir las fases en filas sin calcular totales propios; verificar con tests que la tabla usa solo campos devueltos y que una respuesta sin fases avisa en lugar de dibujar una tabla vacía
- [x] 6.2 Renderizar la tabla de fases cuando se eligió `phases_table` y el resumen en los demás formatos, manteniendo `prompt_version` y los errores visibles; verificar con `AppTest` que no se envía historial y que un error no se muestra como estimación

## 7. Verificación y documentación

- [x] 7.1 Actualizar `README.md` y `estimador-cag/README.md` con el contrato `{result, prompt_version}`, el streaming sin `delta` y la ausencia de Instructor; verificar que ambos documentos describen el contrato nuevo
- [x] 7.2 Ejecutar `uv run pytest`, `uv run ruff check .` y `openspec validate --all`; verificar que pasan sin errores y que no queda ninguna referencia a `text` en el contrato de la respuesta
