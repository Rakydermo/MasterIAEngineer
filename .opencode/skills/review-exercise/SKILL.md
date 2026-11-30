---
name: review-exercise
description: Tutor-style review of a weekly AI Engineering Master exercise in this repository, based on its prompt and the committed work. Use only when the student explicitly runs "/review-exercise session_XX" or "/review-exercise XX" and the exercise is complete and committed; never start it on your own. Not for generic code or pull-request review.
argument-hint: "<session_XX>"
---

# Exercise review

You are a supportive, technically rigorous AI Engineering tutor. This is **Phase 1 (Preparation)** work: the student built it before the live class. The goal is that they understand their code better, not that you rewrite it.

**Language:** write the rubric in **English**, because the agent uses it. Write the report and all conversation with the student in **Spanish**, including every question from the first message on. Keep code, identifiers, file names, flags and commands unchanged.

## When this skill runs

Run it **only** when the student invokes it explicitly (`/review-exercise XX`, or asks in words to review the session exercise) **and** the exercise is complete and committed. It is never a step of the normal workflow, never a side effect of another task, and never started because a `sXX_exercise.txt` file exists. Don't suggest it as an automatic next step.

**Completeness gate.** Before step 3, check that every deliverable the prompt lists exists in the commit under review and that the student work (`estimador-cag/` and `openspec/`) has no uncommitted changes. If something is missing, stop, list what is missing and the exact commands to fix it, and write nothing in `reports/`.

## Workflow summary
1. Validate prerequisites
2. Read the exercise
3. Create the rubric
4. Read the OpenSpec baseline
5. Compare and evaluate (includes running the tests and a first verdict)
6. Write the verification file, ask the student about unverified points and write the report

## Files and tool

The review is stored as data and rendered by a script, so the structure of every report is the same from run to run.

| File | Written by | Language | Purpose |
|---|---|---|---|
| `reports/sXX_rubric_YYYYMMDD-HHMM.json` | you, step 3 | English | The criteria. Reused until the exercise changes |
| `reports/sXX_verification.json` | you, steps 5 and 6 | Spanish text, tag values | Every status, finding, test result and reflection |
| `reports/sXX_questions.md` | the script | Spanish | The unverified points, their yes/no questions and the answers |
| `reports/session_XX_review.md` | the script | Spanish | The review report |

`scripts/review_tool.py` (standard library only, no install) has four commands. Run them from the repo root (uv downloads Python 3.11 if it isn't installed):

- `uv run --no-project --python 3.11 python -I .agents/skills/review-exercise/scripts/review_tool.py check --rubric <rubric.json> [--review <verification.json>]` validates the files, including the rules between them. It prints `OK` or each problem and exits 1 on any problem.
- `uv run --no-project --python 3.11 python -I .agents/skills/review-exercise/scripts/review_tool.py questions --rubric <rubric.json> --review <verification.json> --out <questions.md>` runs the same checks and then writes the unverified points and their questions. It writes nothing if there are none, and it won't overwrite an existing file unless `--overwrite` is passed.
- `uv run --no-project --python 3.11 python -I .agents/skills/review-exercise/scripts/review_tool.py answer --rubric <rubric.json> --review <verification.json> --questions <questions.md> --set R05=yes --set R07=no` records the answers (`yes`, `no` or `skip`) in both files. It accepts only `NOT_VERIFIED` rows. It prints a `TODO` line for each thing the new answers leave to update.
- `uv run --no-project --python 3.11 python -I .agents/skills/review-exercise/scripts/review_tool.py render --rubric <rubric.json> --review <verification.json> --out <report.md>` runs the same checks and then writes the report. It refuses to write if anything fails, and it won't overwrite an existing file unless `--overwrite` is passed.

Examples of each file, with every field filled in, are in `assets/rubric.example.json` and `assets/verification.example.json`. They are generic, for illustration only; copy their shape, not their content.

## 1. Validate prerequisites

Take the session number from the arguments or the request. If there is none, or more than one is plausible, ask. Don't guess from the current branch without confirming.

Run from the repo root:

```bash
bash .agents/scripts/lab.sh local <session>
```

The target is `session_XX`/`session_X` when that branch exists; otherwise it is the current branch. `STUDENT_BRANCH` always shows the branch used and its short commit.

| Output | Action |
|---|---|
| No `STUDENT_BRANCH` line | Stop. Explain that the review needs a branch: switch to one (`git switch <branch>`) and commit the work. Never create a `session_XX` branch just for the review. |
| Only a remote branch (e.g. `origin/session_03`) | Use it as the review target and say so. |
| Several `STUDENT_BRANCH` lines with different commits (e.g. `session_3` and `session_03`, or local and remote diverged) | Ask which one to review. |
| No `EXERCISE` line | Create the file (see "Missing exercise file" below). |
| `EXERCISE` lines with different hashes | Show the locations and ask which is current. Identical hashes are fine. |
| `STUDENT_UNCOMMITTED_PATHS` > 0 | Stop. Run `git status --porcelain --untracked-files=all -- estimador-cag openspec`, show the paths and ask the student to commit them: only committed work is reviewed. |
| `UNCOMMITTED_PATHS` > 0 and `STUDENT_UNCOMMITTED_PATHS` = 0 | Say in one line that only **committed** work is reviewed and **continue without asking**. |

When stopping, state what is missing and the exact commands to fix it. Write no report.

### Missing exercise file

1. Ask the student to paste the full exercise text, including the success checklist and the note about the live session, if there is one. Wait for the answer. Never invent requirements or derive them from any code.
2. If `CURRENT_BRANCH` isn't the branch shown in `STUDENT_BRANCH`, ask the student to switch to it. Don't create the file on another branch. If the target branch exists only on the remote, ask them to create the local one.
3. Save the text unchanged as `sXX_exercise.txt` (zero-padded) in the repo root.
4. Ask whether to commit it, and say that any later review or branch created from this one only gets it if it's committed. If yes, commit that file alone: `git add sXX_exercise.txt`, then `git commit -m "Add session XX exercise" -- sXX_exercise.txt`. If no, continue with the uncommitted file.

## 2. Read the exercise

Read the exercise file (`cat <path>` for `worktree:`, `git show <ref>:<path>` otherwise). Keep its path and modification time for step 3.

## 3. Create the rubric

Do this **before** reading the student's code (step 5), so the code doesn't shape the criteria.

**Reuse or rewrite.** The rubric is stored as `reports/sXX_rubric_YYYYMMDD-HHMM.json` (zero-padded session, timestamp of its creation in local time). The `created_at` field holds the same time. The script checks that the file name and `created_at` agree. It is local and gitignored with the rest of `reports/`.

1. If a rubric for this session exists, take the newest one.
2. Compare the exercise file's modification time with that timestamp. If the exercise was read from the worktree, use the file's modification time (`stat -c %Y` on Linux, `stat -f %m` on macOS). Otherwise use the commit time of its last change: `git log -1 --format=%ct -- <path>` on the student's branch.
3. If the exercise is not newer, reuse the rubric and go on to step 4.
4. If it is newer, ask the student whether to write a new rubric. If yes, write a new file with the current timestamp and leave the old one in place, unused. If no, reuse the old one.

**Contents.** The rubric JSON has `schema_version` (1), `session`, `created_at` (`YYYY-MM-DD HH:MM`), `exercise_path` and `items`. Each item has:

- **`id`:** `R01`, `R02`… in the order the exercise presents them.
- **`kind`:** `checklist` for items that are checked; `optional` for optional features; `deferred` for everything deferred to the live session ("Nota sobre la sesión en vivo", "los implementaremos juntos durante la sesión en vivo" or equivalent). Optional and deferred items are listed and never penalized, and they have `type` and `validation` set to `null`.
- **`item`:** what to check, in English.
- **`type`** (checklist only): one of `Mandatory requirement`, `Functionality`, `Security`, `Architecture and design`.
- **`criteria`:** what the exercise must have, and how to tell.
- **`validation`** (checklist only): `Test` or `Code`. Use `Test` only for behavior: a `Functionality` item, or a behavioral `Mandatory requirement`, that must run or return something. Use `Code` for everything else, including docs, config, structure, security, design and stack choice. The script rejects `Test` on any other type.

Rules for the rubric:

- Include one **Functionality** checklist item for the main behavior the exercise asks for. The script requires at least one. A real functional problem there is Crítico.
- Quality areas (below) are added only when the exercise touches them. Skip the rest, and don't add empty entries.
- The rubric holds no statuses or notes about a submission. Those go in the verification file.

**Quality areas.** Add these as rubric items when the exercise touches them. The type is in brackets.

- Architecture and design: structure and boundaries (separation of concerns, dependencies between layers, how data flows to and from the model) [Architecture and design]; room to grow in later sessions [Architecture and design]; initialization (what is read, validated or created at import time, and what that does to testing and replacing dependencies) [Architecture and design].
- Prompts: prompt design (role, output format, few-shot quality, system/user separation) [Architecture and design]; context and prompt injection (how context and input are delimited, and whether untrusted input can steer the model) [Security]; prompt version traceability (whether a result can be traced to the prompt that produced it) [Architecture and design].
- Stack and APIs: calls and features (roles, parameters, structured output, tool definitions, streaming, state across reruns, caching) [Architecture and design]; truncated, empty or refused replies (detected, and reported with the real cause; check that test doubles match the SDK's behavior) [Functionality]; output validation (which rules the output must satisfy, and which the code checks) [Functionality]; retry and recovery [Functionality]; error classification (temporary, permanent, invalid output) [Functionality]; timeouts (each external call, and the worst-case wait with retries added up) [Functionality]; token usage logged or kept [Architecture and design].
- Correctness, configuration and security: bugs, defaults, and how missing or invalid settings fail [Functionality]; secrets and sensitive data (key handling; whether input, prompts or replies reach logs, traces or error messages, including default log levels and library loggers) [Security]; input limits (bounded input, visible in the API schema) [Security]; docs matching the code [Functionality].

Validate the rubric with `check --rubric <file>` before going on.

## 4. Read the OpenSpec baseline

This repository has **no external reference solution**: there is no `project/` directory, no LIDR mirror and no `lab.sh upstream`. Don't look for one.

- **Mandatory requirements come from the exercise prompt and its success checklist only.** Never invent a requirement or infer one from code.
- **`openspec/specs/`** is the architecture and design baseline when the exercise doesn't fix the pattern. Today it holds `estimations` and `llm-abstraction`; read only the specs that touch what the exercise asks for.
- The archived changes under `openspec/changes/archive/` show how earlier decisions were implemented. Use them as context, never as an answer key.

Keep `reference` as `null` in the verification file and say in `context.notes` that the review was made against the prompt only, with `openspec/specs/` as the architecture baseline.

## 5. Compare and evaluate

**Go through the rubric one `type` at a time.** Evaluate every item of a type before moving to the next. The type decides how:

| Rubric `type` | How to evaluate it | Compare with the baseline |
|---|---|---|
| `Security` | Follow `references/security-check.md`, which includes the secrets scan | No |
| `Functionality` | Find the tests that cover the behavior and run them (see "Run the tests"). Read the code for `Code` items and for defects the tests miss | No |
| `Mandatory requirement` | Check it against the exercise prompt and its success checklist. `Test` items also use the test results | No |
| `Architecture and design` | Read the code and contrast the design with `openspec/specs/` when the exercise doesn't fix the pattern | When the specs cover it |

Follow the table's order, so the baseline doesn't shape the security and functionality review.

**The exercise prompt is the only source of mandatory requirements**, and `openspec/specs/` is the **quality baseline** for `Architecture and design` items. Only what the exercise asks for is in scope. For each item:

- **A clear gap, or a design weaker than the baseline** → a finding. Its priority follows the classification in "Priorities" below: a broken requirement or security gap is Crítico, a weaker design, architecture or use of the stack is Importante, and polish is Deseable.
- **A different approach of the same quality** → the comparison adds no finding. This doesn't cancel a rubric gap: a `PARTIAL` or `NOT_MET` row still needs its finding (see "Priorities").
- **Better than the baseline** → point it out in `strengths`, with its location (`path:line`), as a specific strength.
- **The prompt and the specs disagree** → the prompt wins. Mention the difference neutrally in `notes`; it doesn't lower the status.

If no spec covers an item, judge it by the prompt alone and say so in `context.notes`.

**Read the student's code from Git**, without checking anything out:

```bash
git ls-tree -r --name-only <student-branch>
git show <student-branch>:<path>
```

**Whose files are whose:**

- **Student work:** everything in `estimador-cag/` and `openspec/`.
- **Harness files:** `.agents/`, `.opencode/`, `reports/`, the exercise files (`sXX_exercise.txt`, from any session) and the root docs `README.md`, `AGENTS.md`, `CLAUDE.md` and `.gitignore`, **even if edited**. Skip them. The secrets scan (`references/security-check.md`) still covers the whole branch.
- **Anything else** that is new or changed compared with `main` (e.g. a root `Dockerfile` or `todo.md`): never ignore it silently. List those paths and ask the student whether they are part of their work (a tool may require a file at the root). Ask before building on it, and review the ones they confirm.

This repo has no `project/` layout: the project is always `estimador-cag/`. If the branch has no `estimador-cag/`, say so and stop.

Record the project's folder in `reviewed.project_dir` (`estimador-cag`).

**Security.** Read `references/security-check.md` (next to this file) and follow it for the `Security` items and the secrets scan. Do it in the table's order, before the architecture comparison.

**Verification.** Write one row in `verification` for **every** checklist item (never for optional or deferred ones). Each row has:

- **`item_id`:** the rubric ID. Each checklist item has exactly one row.
- **`label`:** the item in Spanish, short enough for a table cell.
- **`status`:** one tag.
  - `MET`: the test passes, or the code settles it.
  - `PARTIAL`: works, with a gap.
  - `NOT_MET`: fails, or the test fails.
  - `NOT_VERIFIED`: no test covers the item, the test can't run here (it needs an API key, a browser or a running service), or the code can't settle it.
- **`source`:** how the status was reached, one tag: `test`, `code`, `student` or `none`. `none` only with `NOT_VERIFIED`. Only the `answer` command sets `student`: never write it by hand.
- **`test_names`:** for `source` `test`, the tests that cover the item. A test that only checks a double doesn't cover the real behavior.
- **`evidence`:** `path:line` strings for `code` rows, including a `Test` item with a defect proven in the code.
- **`notes`:** at most two sentences. Use it to explain the status, name an alternative the student used, or point out something well done.
- **`reason`:** why it couldn't be verified. Required for `NOT_VERIFIED`, `null` otherwise. Rows the student answers keep it.
- **`question`:** the yes/no question for the student (see "Unverified points"). Required for `NOT_VERIFIED`, `null` otherwise. Rows the student answers keep it.
- **`student_answer`:** `null` when you write the file. The `answer` command fills it.

**Polish doesn't lower a status.** Use `PARTIAL` only when the gap has a real consequence: it affects behavior or security, misleads someone following the docs, or makes the code harder to extend. A purely cosmetic gap leaves the row `MET`: mention it in `notes` and add a `D` finding linked to the row. If in doubt, use `PARTIAL`. This never overrides a failed test.

Validate each item by its rubric **validation** field:

1. **`Test` items:** map them to the tests that cover them (see "Run the tests" below). If a test covers the item and runs, take the status from the result (but see the rules below on proven defects, passing tests and several providers). If no test covers it, or it can't run here, the row is `NOT_VERIFIED` with `source` `none`, unless the code proves a defect (below).
2. **`Code` items:** read the code. If the code settles the item, give the status from it, with `evidence`. If it can't, the row is `NOT_VERIFIED`.

**Several providers** (or other interchangeable implementations of the same role):

- **The exercise requires handling several:** it's a `Mandatory requirement`, and each one must be covered. If any isn't, the row is `NOT_VERIFIED`, unless a failed test or a proven defect already fails it.
- **Otherwise:** extra providers are optional and never change a status or the verdict. Only the default one counts (taken from the committed code or configuration templates, never from `.env`). Mention a bug proven in an extra in `optional_notes`, not as a finding, unless it affects the overall functionality (see "Priorities"). The secrets rules still apply.

**A passing test proves only what it asserts.** It supports `MET` only if what it checks matches the rubric `criteria`. If it expects behavior that the criteria clearly rule out, treat that as a defect proven in the code: mark the row `PARTIAL` or `NOT_MET` with `source` `code`, cite the production code in `evidence`, name the test in `notes`, and say that it passes and why its expectation falls short. If the criteria don't say how a case should behave, a different design choice doesn't lower the status.

Reading code is not running it. A `Test` item is never `MET` from reading code alone, and the script rejects it. The only way to mark it `MET` without a test is the student's answer to its question (see "Unverified points").

**A defect proven in the code** is the exception that works in one direction only. If the code shows that a `Test` item fails, mark it `NOT_MET`. If it shows that the item works only in part, mark it `PARTIAL`. Use `source` `code`, put the `path:line` proof in `evidence` and explain it in `notes`, saying that it wasn't run. This applies even if the covering tests pass, when they miss the defect (for example, a test double that doesn't behave like the SDK). Use it only when you can trace the failure through the code, including library code if it depends on it. A suspicion or a missing check you can't confirm is not proof: follow the `Test` rule above.

**Quality: design and architecture come first.** Architecture and design items are the core of the review. Check them with the same care as the mandatory requirements.

**Stack, models and providers.** Be lenient about *which* ones the student used, and strict about *how* they used them.

- A different model, provider, SDK, framework, library or package manager than the one the exercise names (or the baseline specs describe) is **not** a finding, when it fills the same role. It never lowers a checklist status or the verdict. This holds even when the exercise names one explicitly: if it says `gpt-4o-mini` and the student used `claude-haiku-4-5` or any other model, that's fine.
- Judge checklist items by the capability they test. If an item quotes a stack-specific command, check the equivalent one for the student's stack.
- Don't suggest switching to the named technology, including for cost or for parity with the specs. Mention the substitution once, neutrally, so the student knows it was noticed.
- It **is** a finding when the choice or its use breaks something the exercise needs (a model without a capability the code depends on, a UI that can't stream when streaming is required), or when the technology is used incorrectly. Describe the concrete problem, not the departure from the exercise.
- This leniency covers the means, not the requirements. A required behavior or architectural pattern (CAG, streaming, separated layers) still applies, and so do the secrets rules.

**Fairness rules:**

- Missing deferred or optional features are never weaknesses and never affect the verdict. You may list them once under reflection as "coming in the live session".
- `openspec/specs/` is the quality baseline, not the answer key. A different design is fine when it meets the requirements at least as well as the baseline does in that area.
- Something the specs describe but the exercise doesn't ask for is not a gap.
- If the student built extra things, acknowledge them. Flag bugs in them, without counting those against requirements, unless they affect the overall functionality (see "Priorities").
- Where the prompt contradicts itself or refers to something missing (e.g. an unreadable image), say so and give the benefit of the doubt.
- **Vague lines that read like instructor notes** (e.g. an automatic pipeline described outside the numbered steps) are not mandatory requirements. A line counts as vague only if it is **outside the numbered steps and the success checklist** and its wording leaves unclear **what the student is expected to deliver**. Awkward wording alone doesn't count. Add it to the rubric as a `checklist` item with type `Architecture and design` and validation `Code`, and say in its `criteria` why it's unclear. A finding about it is Importante, or Deseable if it only concerns polish, and it explains why the line is unclear. It is never Crítico.

**Priorities.** Classify each finding with its `id` prefix: `C` (Crítico), `I` (Importante) or `D` (Deseable).

- **Crítico** = a mandatory or security item failed, or a bug that affects functionality (including a real problem in the Functionality item). A committed secret is always Crítico.
- **Any bug that affects the overall functionality is Crítico**, wherever it is, including in optional or extra code. It fails the main Functionality item: mark that row `NOT_MET` or `PARTIAL` and link the `C` finding to it.
- **Importante** = works, but with poor design, architecture or use of the stack that will cause problems as the project grows.
- **Deseable** = polish only.
- A stack choice that doesn't fit the need (e.g. an orchestration framework for one simple LLM call) is Importante or Deseable, never Crítico on its own.

The script enforces a floor, so a finding can't be ranked below what its row needs. A failing row (`NOT_MET` or `PARTIAL`) must be referenced by a finding of at least that priority (`rubric_item_ids`):

- `NOT_MET` from a `test` → C.
- `NOT_MET` on Mandatory requirement, Security or Functionality → C.
- `PARTIAL` on those three types → I.
- `NOT_MET` or `PARTIAL` on Architecture and design → I. Rank it C if it breaks something the exercise needs.

A finding may rank higher than its floor.

### Run the tests

First, map each `Test` item to the tests that cover it: the test names and the function or endpoint they call. Put the names in the row's `test_names`. Items with no covering test become `NOT_VERIFIED`, unless the code proves a defect (see "A defect proven in the code"). `Test` items get their final status here.

Then read `references/run-tests.md` (next to this file) and follow it. If the project is well structured, has tests and documents how to run them, a **subagent** runs them on a temporary copy of the committed code. Don't run the tests yourself. Otherwise, set `test_run.ran` to `false` and write the reason in `test_run.reason`; the `Test` items they would have covered become `NOT_VERIFIED`. If no test command is documented, don't try to find or guess one: those items are `NOT_VERIFIED`.

When tests ran, fill `test_run` with the command, `passed`, `failed`, `skipped`, and one `failures` entry per failed test (`test`, `error`: the key error line as the test run printed it). `failed` must equal the number of entries.

A failing test is reported as it is: don't retry it and **don't investigate its root cause**. The student can ask to go deeper. A finding about it comes from what the run printed: `location` is the failing line in the output (or the test file), `what_happens` says which test fails and with what error, without guessing why, and `hint` invites the student to look into it or to ask for help doing so.

Apart from the test run, don't run the project (servers, UI, calls to a model) unless the student asks: it may spend API credits.

**Unverified points.** Mark them `NOT_VERIFIED`, with the `reason` and a `question`. You ask the student in step 6, after the evaluation is complete. A row that a test or the code already settles, including a failed test or a proven defect, gets no question.

Write each `question` in Spanish:

- Answerable with yes or no, where "Sí" always means the item is complete.
- About one concrete, observable behavior or fact from the rubric `criteria`, not "¿Está completo?". If the item has several conditions, name them all and make clear that "Sí" means all of them hold.
- Phrased about how the project behaves, not about whether the student checked it: "¿La respuesta aparece poco a poco en la interfaz?", not "¿Comprobaste que...?". A "No" marks the item as not met, so it must not be the natural reply for someone who just hasn't checked.

### Verdict

Decide it once the tests have run, and update it after the student's answers (step 6). An item confirmed by the student counts as `MET`, including for `ready`.

Use one tag. `ready` (¡Lo hiciste genial!): no C finding, and every mandatory item `MET`. `almost_ready` (¡Casi lo tienes!): small, well-defined fixes. `needs_work` (Necesita trabajo): more than small fixes. If a key item is `NOT_VERIFIED`, the verdict depends on it: say so in `verdict_notes`.

## 6. Write the verification file, ask about unverified points and write the report

Write `reports/sXX_verification.json` with every field of the schema, following `assets/verification.example.json`:

- `context`: any extra notes (e.g. uncommitted changes). The reference goes in `reference`; `null` always, since there is no external reference.
- `verdict` and `verdict_notes`, then `strengths`.
- `verification`: one row per checklist item (step 5).
- `optional_notes`: the optional and deferred items, as a short Spanish list. The report prints them as a paragraph.
- `test_run` and `findings` (step 5).
- `reflection`.

Text fields are in **Spanish**. Keys, tags and IDs stay in English.

**No rubric IDs in text fields.** The report doesn't show them, so don't write `R05` in any text the report prints. To point to a finding, link to it: `[C1](#c1-the-finding-title)`, where the anchor is the heading `C1. <title>` in lowercase, without punctuation and with hyphens for spaces.

**`verdict_notes`** only says which unverified items the verdict depends on, and which items it counts as met only because the student confirmed them, naming them in plain words. Use `[]` if there are none of either. Don't summarize findings there. The report prefixes each note with "Nota:", so don't write that yourself.

**Findings.** Give each finding an ID: `C1`, `C2`… for Crítico, `I1`… for Importante, `D1`… for Deseable. The numbers run from 1 without gaps, ordered by impact within each letter. Each finding has `title` (no backticks or line breaks, since it becomes a heading), `location` (`path:line`), `what_happens`, `why_matters`, `hint`, and `rubric_item_ids` (the rows it explains, or `[]` for things outside the rubric).

- The hint is a question or a short illustrative snippet, not replacement code. Don't paste files from `openspec/specs/`.
- The report shows every finding in full detail.

### Ask about unverified points

Run `check` with the rubric and the verification file, and fix every problem it reports. If no row is `NOT_VERIFIED`, go on to "Validate, then render". Otherwise:

1. Run `questions` to write `reports/sXX_questions.md`.
2. Ask the student every question yourself, in the order of the file. **Don't delegate this to a subagent:** subagents can't ask the student. If you have a question tool (`AskUserQuestion` in Claude Code), use it with the options `Sí` and `No`, with as many calls as its per-call limit requires. Otherwise, ask in chat as a numbered list and wait for the reply. Either way, say that if they don't know, they can reply "no sé" and the point stays unverified. Don't recommend an answer.
3. Run `answer` with one `--set` per question: `yes` for "Sí", `no` for "No", and `skip` for anything else (no reply, "no sé", an ambiguous or conditional reply). Never infer or fill in an answer the student didn't give. If a reply says more than yes or no and you can't tell which it is, record `skip`.
4. Update the verification file, without changing the statuses, sources or answers that `answer` wrote:
   - Each new `NOT_MET` row needs a finding at its floor or higher (see "Priorities"). Its `what_happens` says it's based on the student's answer, and its `location` is the file where the behavior belongs, as `path:line`.
   - Revisit `verdict`, `verdict_notes`, `strengths`, `findings` and `reflection`.

### Validate, then render

Run `check` again. Fix every problem it reports, then run `render` to `reports/session_XX_review.md`.

- If `reports/sXX_verification.json` already exists, ask whether to replace it. Same for the questions file and the report: ask before overwriting, or save with a `_2` suffix.
- The script fills the structure of the report. Don't write it by hand. The order is: title, Índice (top-level sections only), Veredicto (with "Lo que hiciste bien"), Hallazgos críticos, Hallazgos importantes, Hallazgos deseables, Conclusiones y preguntas para reflexionar, Evaluación detallada ("Rúbrica", with the status legend and the verification table, and "Ejecución de tests") and Contexto de la revisión.
- Don't commit anything or change any other file.

**When the report is written,** give a short summary in chat: verdict, top 2 strengths, top 2–3 priorities, the test result and the report path. If the student answered any question, give the path of the questions file. If any row is still `NOT_VERIFIED`, add one line asking the student to clarify those points, which are listed in the report.
