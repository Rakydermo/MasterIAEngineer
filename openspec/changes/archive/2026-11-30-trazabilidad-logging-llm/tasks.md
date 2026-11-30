# Tasks

## 1. Preparación y canonicalización

- [x] 1.1 Verificar contra `litellm==1.111.0` la firma de `success_callback`/`failure_callback` del `Router` y qué campos exponen (despliegue, modelo, proveedor, excepción); verificación: inspección con `.venv\Scripts\python.exe -c` y un spike que dispare ambos callbacks contra un `Router` simulado, dejando anotados los campos reales en `design.md` si difieren
- [x] 1.2 Extraer en `app/services/cache.py` una única función de canonicalización del prompt y añadir una versión declarada del system prompt; verificación: los tests actuales de `build_cache_key` pasan y un test nuevo comprueba que dos transcripciones que difieren solo en espacios producen la misma canonicalización

## 2. Parámetros y huella del prompt

- [x] 2.1 Emitir en las invocaciones normal y streaming los parámetros efectivos (`model_alias`, `max_tokens`, `temperature`, despliegues ordenados) y la huella del prompt (roles, longitudes, `sha256`, versión); verificación: test con `capture_logs` que afirma la presencia de todos los campos en ambos modos
- [x] 2.2 Garantizar que ningún evento incluya la transcripción ni la estimación literal; verificación: test que envía una transcripción con marcador único y afirma que el marcador no aparece en ningún log capturado

## 3. `finish_reason` e integridad de la respuesta

- [x] 3.1 Leer y normalizar `finish_reason` en la respuesta normal y en el último chunk del stream, registrarlo en los eventos de cierre y marcar `complete=false` cuando indique truncamiento; verificación: tests con respuestas simuladas de parada normal, truncamiento y campo ausente (ausente = desconocido, sin fallar)
- [x] 3.2 No almacenar en cache las respuestas truncadas y elevar `CACHE_PAYLOAD_VERSION` para invalidar entradas antiguas; verificación: test que tras una respuesta truncada repite la petición idéntica y comprueba un segundo llamado al proveedor, además de que los tests de cache siguen pasando

## 4. Trazabilidad de la ruta

- [x] 4.1 Registrar los callbacks del `Router` mediante un adaptador delgado que emita un evento por despliegue intentado con proveedor real, `fallback` y número de reintentos; verificación: test con `Router` simulado donde falla el principal y responde el respaldo, que afirma ambos eventos y `fallback=true`
- [x] 4.2 Cronometrar y registrar `cache_lookup_ms` y `provider_ms` en los eventos de éxito y fallo, omitiendo `provider_ms` en hits; verificación: test con `capture_logs` que comprueba las tres latencias en un miss y la ausencia de `provider_ms` en un hit
- [x] 4.3 Confirmar que el `request_id` de `contextvars` llega a los callbacks también durante el streaming; verificación: test que captura logs dentro de una petición SSE y afirma el mismo `request_id` en el evento de intento y en la cabecera `X-Request-ID`

## 5. Exactitud del proveedor en fallos

- [x] 5.1 Sustituir el origen de proveedor/modelo en `_log_failure` por el estado real del intento guardado en un `contextvar` por petición, con `unknown` explícito cuando no pueda resolverse; verificación: test de fallo en el despliegue de respaldo que afirma proveedor/modelo del respaldo, y test sin estado que afirma `unknown`
- [x] 5.2 Alinear el evento `estimation_endpoint_error` del router con la misma identidad del despliegue fallido; verificación: test de endpoint con error que comprueba `request_id` y proveedor/modelo reales en el log sin filtrarlos en la respuesta

## 6. Evento HTTP y documentación

- [x] 6.1 Emitir `request_completed` desde `RequestIDMiddleware` con `method`, `path`, `status_code`, `duration_ms` y `request_id`, al cerrar la respuesta y sin alterar el streaming SSE; verificación: tests para 200, 422, 404 y streaming que afirman el evento, el estado y la coincidencia del `request_id` con la cabecera
- [x] 6.2 Documentar en `estimador-cag/README.md` los eventos y campos nuevos, la invalidación de cache y el hecho de que no se registran transcripciones; verificación: revisión del diff y comprobación de que el README nombra `finish_reason`, `fallback`, `request_completed` y `cost_avoided_usd`

## 7. Verificación integral

- [x] 7.1 Ejecutar `uv run pytest` desde `estimador-cag/` y confirmar que toda la suite pasa sin red ni claves reales; verificación: salida de pytest sin fallos
- [x] 7.2 Ejecutar `uv run ruff check app tests` y corregir cualquier aviso nuevo; verificación: salida limpia de ruff
- [x] 7.3 Ejecutar `openspec validate --all` desde la raíz y confirmar que el cambio y las specs agregadas son válidos; verificación: salida de validación sin errores
