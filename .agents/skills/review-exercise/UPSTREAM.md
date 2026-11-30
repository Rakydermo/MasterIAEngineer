# Upstream

Origen del arnés de revisión:

- Repositorio: https://github.com/EstephaniaCalvoC/ai-engineering-master-lab-template
- Commit copiado: `82a804a6e21dbbe5b4915a68dbcfffce7a77bd70` (2026-11-27)
- Rutas originales: `.agents/skills/review-exercise/**` y `.agents/scripts/lab.sh`

## Qué se mantiene intacto

- `scripts/review_tool.py` (biblioteca estándar, sin cambios).
- `assets/rubric.example.json` y `assets/verification.example.json` (solo como ejemplo de forma).
- El flujo de seis pasos, los estados y la severidad de hallazgos de `SKILL.md`.

## Qué se adaptó

- `SKILL.md`: sin referencia LIDR, rama actual como objetivo, `project_dir` en `estimador-cag`, trabajo del alumno en `estimador-cag/` y `openspec/`, baseline en `openspec/specs/`, invocación solo bajo orden explícita y con el ejercicio completo.
- `references/run-tests.md`: comando `uv run pytest` de `estimador-cag/` y ejecución con `uv run --frozen` en el snapshot.
- `references/security-check.md`: alcance de este repo, sin abrir `.env`.
- `.agents/scripts/lab.sh`: solo `local`, `secrets` y `snapshot`; sin `upstream` ni caché de LIDR.

Al actualizar desde upstream, comparar `scripts/review_tool.py` y los assets, y reaplicar las adaptaciones anteriores sobre `SKILL.md`, las referencias y `lab.sh`.
