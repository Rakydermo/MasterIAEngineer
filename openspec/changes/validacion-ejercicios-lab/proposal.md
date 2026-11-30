# Proposal

## Why

El máster entrega ejercicios semanales con un enunciado y unos criterios de éxito, pero el repositorio no tiene una forma repetible de contrastar el trabajo con ese enunciado. El template del lab (`ai-engineering-master-lab-template`) ya resuelve ese problema con un arnés de revisión que genera rúbrica, verificación e informe; portamos solo esa capa, adaptada a nuestro layout, para no evaluar a mano ni improvisar criterios en cada sesión.

## What Changes

- Añadir la skill `review-exercise` con su guion (`SKILL.md`), el validador/renderizador `review_tool.py`, los assets de ejemplo y las referencias de tests y seguridad.
- Mantener una copia canónica en `.agents/skills/review-exercise/` y una copia para OpenCode en `.opencode/skills/review-exercise/`.
- Portar un subconjunto del helper `lab.sh` (`local`, `secrets`, `snapshot`); se elimina `upstream` y toda dependencia del repositorio LIDR.
- Adaptar la revisión a este repo: `estimador-cag/` es el proyecto, `openspec/` es trabajo del alumno, la rama actual puede ser el objetivo y `openspec/specs/` es la referencia de arquitectura cuando no hay solución externa.
- Guardar enunciados como `sXX_exercise.txt` en la raíz y las salidas en `reports/`, que pasa a `.gitignore`.
- Ejecutar la revisión **solo con un comando explícito del usuario** y **solo cuando el ejercicio esté completo y commiteado**; el agente no la inicia por iniciativa propia ni durante el desarrollo.
- Documentar ese contrato en `AGENTS.md`. No cambia el runtime del servicio ni sus dependencias.

## Capabilities

### New Capabilities

- `exercise-review`: revisión reproducible de un ejercicio semanal contra su enunciado, con rúbrica, evaluación del trabajo commiteado, verificación de lo no comprobable e informe en español.

### Modified Capabilities

Ninguna. El servicio de estimación y la abstracción LLM no cambian.

## Impact

- Ficheros nuevos: `.agents/skills/review-exercise/**`, `.opencode/skills/review-exercise/**`, `.agents/scripts/lab.sh`, `reports/` (ignorado).
- Ficheros modificados: `.gitignore`, `AGENTS.md`.
- Sin cambios en `estimador-cag/app/`, `pyproject.toml` ni `uv.lock`; `review_tool.py` usa solo la biblioteca estándar y se ejecuta con `uv run --no-project`.
- Dependencia de entorno: `bash` (Git Bash en Windows) para `lab.sh` y `uv` para los tests del proyecto revisado.
