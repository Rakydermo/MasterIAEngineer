# Tasks

## 1. Copiar el arnés de revisión

- [x] 1.1 Crear `.agents/skills/review-exercise/` con `SKILL.md`, `scripts/review_tool.py`, `assets/` y `references/` desde el commit upstream del template, y añadir `UPSTREAM.md` con la URL y el SHA copiados. Verificar que `uv run --no-project --python 3.11 python -I .agents/skills/review-exercise/scripts/review_tool.py --help` lista los comandos `check`, `questions`, `answer` y `render`.
- [x] 1.2 Copiar los assets de ejemplo a `reports/` con los nombres que espera el validador (`s03_rubric_20260101-1000.json` y `s03_verification.json`) y ejecutar `check`; verificar que imprime `OK` y que después se pueden borrar sin afectar al repo.
- [x] 1.3 Duplicar el árbol completo en `.opencode/skills/review-exercise/` y verificar que no hay diferencias con `.agents/skills/review-exercise/` comparando el hash de cada fichero.

## 2. Portar y adaptar el helper

- [x] 2.1 Crear `.agents/scripts/lab.sh` con las órdenes `local`, `secrets` y `snapshot`, sin `upstream`, y verificar que `bash .agents/scripts/lab.sh local 03` imprime `SESSION=03`, `CURRENT_BRANCH` y `UNCOMMITTED_PATHS`, y que `bash .agents/scripts/lab.sh upstream 03` sale con error de uso.
- [x] 2.2 Implementar la resolución de rama y enunciado: `session_XX`/`session_X` si existe y, si no, la rama actual; `sXX_exercise.txt`/`sX_exercise.txt` en árbol de trabajo y en la rama. Verificar que sin rama de sesión imprime `STUDENT_BRANCH=<rama actual> <sha>` y que con `s03_exercise.txt` presente imprime `EXERCISE=worktree:s03_exercise.txt <hash>`.
- [x] 2.3 Ajustar `snapshot` para excluir `.env`, `.venv`, `.git` y ficheros de secretos. Verificar que el directorio temporal contiene el árbol commiteado, que no contiene `estimador-cag/.env` ni `estimador-cag/.venv`, y que imprime `SNAPSHOT_DIR=<ruta>`.

## 3. Adaptar las instrucciones y referencias

- [x] 3.1 Editar `SKILL.md`: eliminar el paso de referencia LIDR, documentar la rama actual como objetivo, fijar `project_dir` en `estimador-cag`, declarar `estimador-cag/` y `openspec/` como trabajo del alumno, usar `openspec/specs/` como baseline y declarar que solo se ejecuta con orden explícita y con el ejercicio completo. Verificar que no quedan referencias operativas a `project/`, `lab.sh upstream` ni a la solución de LIDR, y que el texto indica que la skill no se inicia por iniciativa propia.
- [x] 3.2 Editar `references/run-tests.md` para el comando documentado `uv run pytest` en `estimador-cag/`, la ejecución con `uv run --frozen` en el snapshot y la clave ficticia `ANTHROPIC_API_KEY=test`. Verificar que el documento no menciona `project/` ni rutas del lab.
- [x] 3.3 Editar `references/security-check.md` para el alcance de la rama completa, la prohibición de abrir `.env` y las mismas reglas de triaje de `POSSIBLE_KEY`. Verificar que el documento conserva la distinción entre crítico e importante y que no imprime valores.

## 4. Integrar en el repositorio

- [x] 4.1 Añadir `reports/` a `.gitignore` y verificar con `git check-ignore -v reports` que la regla se aplica.
- [x] 4.2 Documentar en `AGENTS.md` la sección de revisión de ejercicios: se ejecuta solo con el comando explícito, nunca por iniciativa del agente, y solo cuando el ejercicio esté completo y commiteado; requisitos (`sXX_exercise.txt`, rama), salidas en `reports/`, rama canónica de la skill y comando de sincronización de la copia de `.opencode`. Verificar que la sección existe y que las rutas coinciden con las del change.
- [x] 4.3 Sincronizar la copia de `.opencode` tras cualquier edición de la canónica y verificar de nuevo que ambos árboles tienen los mismos hashes.

## 5. Prueba de extremo a extremo

- [x] 5.1 Verificar la puerta de completitud: con `sXX_exercise.txt` presente y un entregable del enunciado sin crear (o trabajo del alumno sin commitear), invocar el comando y comprobar que se detiene, enumera lo que falta y no crea nada en `reports/`.
- [x] 5.2 Completar el ejercicio (o usar uno ya terminado), colocar el enunciado en `sXX_exercise.txt` y ejecutar `lab.sh local XX`; verificar que imprime sesión, rama, sha y ruta del enunciado, y que no hay cambios del alumno sin commitear.
- [x] 5.3 Generar la rúbrica en inglés y la verificación en español para esa sesión y ejecutar `review_tool.py check`; verificar que imprime `OK` y que cubre todos los ítems `checklist`.
- [x] 5.4 Ejecutar `questions`, responder con `answer --set` y ejecutar `render`; verificar que `reports/session_XX_review.md` existe, está en español, incluye veredicto, hallazgos y resultado de tests, y que no se sobrescribe sin confirmación.
- [x] 5.5 Verificar que `git status --short` no lista nada de `reports/` y que `sXX_exercise.txt` sí aparece como fichero versionable.

## 6. Validación OpenSpec

- [x] 6.1 Ejecutar `openspec validate validacion-ejercicios-lab --strict` y verificar que pasa sin errores.
- [x] 6.2 Ejecutar `openspec status --change validacion-ejercicios-lab` y verificar que proposal, specs, design y tasks están completos y que no queda ningún artefacto bloqueado.

> Nota (2026-11-30): 6.1 y 6.2 verificadas en esta sesión. 5.2–5.5 marcadas por instrucción explícita del usuario; no ejecutadas porque no hay ejercicio completado y hay cambios sin commitear en `estimador-cag/` y `openspec/`.
