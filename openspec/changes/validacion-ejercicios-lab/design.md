# Design

## Context

Ver `proposal.md` — Why. El repo es un único proyecto git con el servicio en `estimador-cag/` y la planificación en `openspec/`; no existe `project/`, no hay ramas `session_XX` y no hay acceso a la solución de LIDR. El arnés del lab asume ese layout y un upstream de referencia, así que se porta solo la capa de revisión y se adaptan las costuras.

Restricciones relevantes:

- Windows como entorno principal, con Git Bash disponible para scripts `bash`.
- `review_tool.py` es de biblioteca estándar y se ejecuta con `uv run --no-project --python 3.11`.
- Los tests del servicio están documentados como `uv run pytest` en `estimador-cag/README.md` y no requieren red ni clave real.
- `openspec/specs/` ya contiene el contrato de `estimations` y `llm-abstraction`, útil como baseline de arquitectura.

## Goals / Non-Goals

**Goals**

- Repetir la revisión de una sesión con el mismo formato de rúbrica, verificación e informe que el lab.
- Reutilizar `review_tool.py` y los esquemas JSON sin modificarlos.
- Resolver rama, enunciado y proyecto con las convenciones de este repo.
- Ejecutarse solo bajo demanda y sobre un ejercicio terminado, nunca durante su construcción.

**Non-Goals**

- Adoptar el layout `project/` ni las ramas `session_XX` del lab.
- Sincronizar automáticamente con LIDR ni ejecutar `lab.sh upstream`.
- Evaluar requisitos que no estén en el enunciado usando la solución de referencia.
- Cambiar el runtime, las dependencias o el contrato del servicio de estimación.

## Decisions

### D1 — Portar solo la capa de revisión

Se copian `SKILL.md`, `scripts/review_tool.py`, `assets/` y `references/`, más un `lab.sh` reducido. Se descarta adoptar el template completo: rompería rutas de OpenSpec, `pyproject.toml`, Docker y `AGENTS.md` sin aportar nada a la revisión. También se descarta generar la rúbrica desde OpenSpec sin el arnés: perdería el flujo de preguntas y el informe reproducible.

### D2 — `review_tool.py` y los esquemas JSON se mantienen intactos

El script es la fuente de verdad del formato y no se toca. La adaptación vive en `SKILL.md` (instrucciones al agente) y en `lab.sh` (detección de rama, secretos y snapshot). Así, una actualización upstream del script se puede adoptar comparando un solo fichero. Se mantienen los cuatro comandos (`check`, `questions`, `answer`, `render`) y la validación cruzada entre rúbrica y verificación.

### D3 — Copia canónica en `.agents` y copia de descubrimiento en `.opencode`

La copia canónica es `.agents/skills/review-exercise/`; `.opencode/skills/review-exercise/` es una copia idéntica para que OpenCode descubra la skill. Se descarta un symlink porque no es fiable en Windows ni en git. Una tarea de verificación compara ambos árboles; si divergen, la canónica manda.

No se añade copia en `.claude/skills/` en este change: no hay consumidor que la necesite hoy y añadiría una tercera copia que sincronizar. Si aparece, se copia el mismo árbol.

### D4 — `lab.sh` conserva `local`, `secrets` y `snapshot`; se elimina `upstream`

`upstream` solo sirve para el mirror de LIDR y no aplica. Las otras tres órdenes son independientes y ya están probadas:

- `local`: resuelve sesión, rama, enunciado y cambios sin commitear.
- `secrets`: busca ficheros de secretos rastreados o en historial y posibles claves, con contexto enmascarado.
- `snapshot`: copia los ficheros commiteados a un directorio temporal sin `.env`, `.venv` ni `.git`.

Se mantiene bash en lugar de reescribirlo en Python: son ~180 líneas estables, Git Bash está disponible y una reescritura introduciría divergencia con el upstream sin mejorar el resultado. Si `bash` no está en `PATH`, el script falla con un mensaje explícito.

### D5 — Rama objetivo: `session_XX` si existe; si no, la rama actual

`local` busca `session_XX` y `session_X` (locales y remotas, excluyendo `refine/`). Si no hay ninguna, usa `git branch --show-current` y lo declara como rama revisada. Esto encaja con ramas de trabajo como `abracionLLM` sin renombrarlas. Si hay varias candidatas con commits distintos, se detiene y pregunta.

### D6 — Enunciado en la raíz y proyecto en `estimador-cag/`

El enunciado se busca como `sXX_exercise.txt` (y `sX_exercise.txt` para sesiones de un dígito) en el árbol de trabajo y, si no está, en la rama objetivo. No se mueve a `exercises/` para mantener el contrato del skill y permitir pegar el texto tal cual.

El trabajo del alumno es `estimador-cag/` más `openspec/`; el resto de rutas del repo son arnés o documentación raíz. `reviewed.project_dir` se registra como `estimador-cag`, de modo que el informe y el snapshot apuntan al servicio y no a la raíz.

### D7 — Sin LIDR: baseline en OpenSpec

Se elimina el paso de fetch de la referencia. Los requisitos obligatorios se evalúan solo contra el enunciado; la arquitectura y el diseño se contrastan con `openspec/specs/` cuando el enunciado no fije el patrón. `reference` queda en `null` en la verificación (el esquema lo permite). Esto evita inventar requisitos y mantiene el informe honesto sobre lo que no se puede comparar.

### D8 — Tests en snapshot con `uv run --frozen pytest`

El comando documentado se ejecuta en la copia temporal desde `estimador-cag/`, con `ANTHROPIC_API_KEY=test` y sin `.env`. `--frozen` impide que la ejecución modifique `uv.lock`; si la caché de `uv` no permite resolver sin red, se reporta como limitación de entorno y los ítems dependientes quedan `NOT_VERIFIED`, no `NOT_MET`. No se reintenta un test fallido ni se activan tests de integración.

### D9 — Salidas en `reports/`, ignoradas por git

Rúbrica, verificación, preguntas e informe van a `reports/`. Se añade `reports/` a `.gitignore`. Los enunciados `sXX_exercise.txt` sí se versionan: son la entrada de la revisión, no una salida.

### D10 — Adaptación de `SKILL.md` sin reescribir el método

Se conservan el flujo de seis pasos, los idiomas (rúbrica en inglés, informe y conversación en español), los estados y la severidad de hallazgos. Se sustituyen únicamente: el paso de referencia LIDR, la invocación de `lab.sh`, la lista de ficheros del alumno/arnés, el `project_dir`, el comando de tests y las rutas de enunciado. Las referencias `run-tests.md` y `security-check.md` se ajustan a los mismos puntos.

### D11 — Invocación explícita, nunca automática

La skill no se registra como un paso del flujo normal ni se engancha a hooks, `git commit` o al final de una sesión. Solo se ejecuta cuando el usuario escribe el comando (`/review-exercise XX`) y `AGENTS.md` lo declara así: el agente no la propone como siguiente paso automático ni la lanza al detectar que hay un enunciado. Alternativas descartadas: revisión automática al cerrar una sesión (genera informes de trabajo a medias y ruido), y hook de git (acopla la revisión al commit y no controla la completitud).

### D12 — Puerta de ejercicio completo antes de escribir

Antes de crear la rúbrica, la skill comprueba que el ejercicio está terminado: los entregables que enumera el enunciado existen en el commit revisado y el trabajo del alumno (`estimador-cag/` y `openspec/`) no tiene cambios sin commitear. Si falta algo, se detiene, enumera lo que falta y no escribe nada en `reports/`. Si el enunciado no trae checklist explícita, la puerta exige que exista trabajo commiteado en el ámbito del alumno y que no queden entregables identificables sin crear. Alternativa descartada: permitir una revisión parcial (produce veredictos engañosos y un informe que parece definitivo).

## Risks / Trade-offs

- **Divergencia con el upstream del lab** → se guarda el commit upstream del que se copió el árbol en `.agents/skills/review-exercise/UPSTREAM.md`; actualizar es comparar y aplicar, no mezclar.
- **`bash` ausente en Windows** → `lab.sh` comprueba el intérprete y falla con instrucciones; el resto del flujo puede ejecutarse a mano si el usuario lo pide.
- **Caché de `uv` vacía en el snapshot** → los tests quedan `NOT_VERIFIED` con motivo de entorno; nunca se marcan como fallo del alumno.
- **Falsos positivos en el escaneo de secretos** → se aplican las reglas de triaje de `references/security-check.md` y nunca se abre ni imprime la línea marcada.
- **Copias de la skill desincronizadas** → tarea de verificación que compara `.agents` y `.opencode`; la canónica es `.agents`.
- **Rama actual con trabajo de varias sesiones** → la revisión se limita al commit y al enunciado indicados; el informe declara rama y sha para que la trazabilidad sea explícita.
- **El agente olvida la puerta y revisa un ejercicio a medias** → la regla se repite en `SKILL.md` y `AGENTS.md`, y la tarea 5.1 prueba explícitamente el caso incompleto.

## Migration Plan

1. Copiar el árbol de la skill y el helper reducido.
2. Añadir `reports/` a `.gitignore` y documentar el flujo en `AGENTS.md`.
3. Probar la puerta con un ejercicio incompleto y, después, con una sesión real completa (enunciado + rama actual) validando los JSON con `review_tool.py check`.
4. Rollback: borrar `.agents/skills/review-exercise/`, `.opencode/skills/review-exercise/` y `.agents/scripts/lab.sh`, y revertir las dos líneas de `.gitignore`/`AGENTS.md`. No hay cambios en producción ni migración de datos.

## Open Questions

Ninguna que bloquee el diseño. La primera revisión real necesita el enunciado de la sesión; sin él, el flujo se detiene tal como especifica el requisito de preparación.
