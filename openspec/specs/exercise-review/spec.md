# exercise-review Specification

## Purpose
Revisar de forma reproducible el ejercicio semanal de una sesión contra su enunciado, produciendo una rúbrica, una evaluación del trabajo commiteado, las preguntas que quedan sin verificar y un informe en español, sin depender de una solución externa ni de infraestructura adicional.

## Requirements

### Requirement: Revisión solo por orden explícita

El sistema NUNCA DEBE (MUST NOT) iniciar una revisión por iniciativa propia, como efecto secundario de otra tarea ni mientras el ejercicio se está construyendo. Solo DEBE (MUST) ejecutarla cuando el usuario lo pida con el comando de la skill y el ejercicio esté completo y commiteado.

#### Scenario: Sin orden del usuario

- **WHEN** el usuario trabaja en el ejercicio o pide cualquier otra tarea sin invocar la revisión
- **THEN** el sistema no genera rúbrica, verificación, preguntas ni informe, y no sugiere ejecutarla como paso automático

#### Scenario: Ejercicio incompleto

- **WHEN** el usuario pide revisar pero falta algún entregable del enunciado o hay trabajo del alumno sin commitear
- **THEN** el sistema se detiene, enumera lo que falta y no escribe ninguna salida en `reports/`

#### Scenario: Ejercicio completo y orden explícita

- **WHEN** el usuario invoca el comando y todos los entregables del enunciado existen en el commit revisado
- **THEN** el sistema comienza la revisión con la rúbrica

### Requirement: Preparación de la revisión

El sistema DEBE (MUST) resolver la sesión a revisar a partir de un identificador que acepte `3`, `03`, `s3`, `s03`, `session_3` o `session_03`, y DEBE detenerse sin escribir informe si falta el enunciado, si la rama objetivo es ambigua o si hay trabajo del alumno sin commitear.

#### Scenario: Sesión y rama resueltas

- **WHEN** el usuario invoca la revisión con `03` y existe `s03_exercise.txt` en la raíz
- **THEN** el sistema informa de la sesión `03`, de la rama revisada con su commit corto y de que solo se revisa trabajo commiteado

#### Scenario: Rama de sesión ausente

- **WHEN** no existe ninguna rama `session_XX` ni `session_X`
- **THEN** el sistema usa la rama actual como rama revisada y lo indica explícitamente

#### Scenario: Falta el enunciado

- **WHEN** no se encuentra `sXX_exercise.txt` ni en el árbol de trabajo ni en la rama objetivo
- **THEN** el sistema se detiene, pide el texto completo del enunciado y no genera rúbrica ni informe

#### Scenario: Trabajo sin commitear

- **WHEN** el árbol de trabajo tiene cambios sin commitear en `estimador-cag/` u `openspec/`
- **THEN** el sistema se detiene y pide commitearlos antes de revisar

#### Scenario: Solo cambios del arnés

- **WHEN** los cambios sin commitear afectan solo a ficheros del arnés de revisión
- **THEN** el sistema avisa de que solo se revisa lo commiteado y continúa

### Requirement: Rúbrica generada desde el enunciado

El sistema DEBE (MUST) generar una rúbrica en inglés a partir del enunciado, con identificadores únicos, tipos de requisito y un método de validación por ítem, y DEBE reutilizarla mientras el enunciado no cambie.

#### Scenario: Rúbrica inicial

- **WHEN** el enunciado de la sesión se lee por primera vez
- **THEN** el sistema escribe `reports/sXX_rubric_YYYYMMDD-HHMM.json` con ítems `checklist`, `optional` o `deferred` y tipos `Mandatory requirement`, `Functionality`, `Security` o `Architecture and design`

#### Scenario: Enunciado sin cambios

- **WHEN** ya existe una rúbrica para la sesión y el enunciado no ha cambiado
- **THEN** el sistema reutiliza la rúbrica existente en lugar de generar otra

### Requirement: Evaluación del trabajo commiteado

El sistema DEBE (MUST) evaluar seguridad, funcionalidad, requisitos obligatorios y arquitectura sobre el trabajo commiteado, citando `ruta:línea` como evidencia y asignando a cada ítem el estado `MET`, `PARTIAL`, `NOT_MET` o `NOT_VERIFIED`.

#### Scenario: Separación entre trabajo y arnés

- **WHEN** la rama contiene `estimador-cag/`, `openspec/` y los ficheros del arnés de revisión
- **THEN** el sistema considera trabajo del alumno `estimador-cag/` y `openspec/`, considera ficheros del arnés `.agents/`, `.opencode/`, `reports/`, los enunciados y los ficheros raíz de documentación, y registra `project_dir` como `estimador-cag`

#### Scenario: Sin referencia externa

- **WHEN** no existe una solución de referencia de LIDR
- **THEN** el sistema evalúa los requisitos obligatorios solo contra el enunciado y usa `openspec/specs/` como baseline de arquitectura y diseño, sin inventar requisitos

#### Scenario: Evidencia insuficiente

- **WHEN** un ítem no se puede comprobar con el código ni con los tests
- **THEN** el sistema lo marca `NOT_VERIFIED` con el motivo y una pregunta de sí/no para el alumno

### Requirement: Ejecución aislada de los tests

El sistema DEBE (MUST) ejecutar los tests del proyecto sobre una copia temporal de los ficheros commiteados, sin secretos y sin acceso al árbol de trabajo, y DEBE reportar solo lo que devuelva la ejecución.

#### Scenario: Tests ejecutados en la copia

- **WHEN** el proyecto declara `uv run pytest` en `estimador-cag/README.md` y los tests no requieren servicios externos
- **THEN** el sistema copia el commit a un directorio temporal, ejecuta los tests allí con una clave ficticia y registra comando, código de salida y recuento de pasados, fallidos y omitidos

#### Scenario: Ejecución no segura

- **WHEN** los tests requieren una clave real, servicios externos o instalar software global
- **THEN** el sistema no los ejecuta, explica el motivo y deja los ítems dependientes como `NOT_VERIFIED`

#### Scenario: Fallo de test

- **WHEN** un test falla
- **THEN** el sistema lo reporta una sola vez con su nombre y las líneas clave del error, sin reintentarlo ni investigar la causa

### Requirement: Escaneo de secretos

El sistema DEBE (MUST) buscar ficheros de secretos rastreados o presentes en el historial y posibles claves escritas en el código, y NUNCA DEBE mostrar el valor de una clave.

#### Scenario: Clave posible en el código

- **WHEN** el escaneo encuentra una posible clave en una línea del código
- **THEN** el sistema reporta la ubicación con el contexto enmascarado y la clasifica como hallazgo importante, no como crítico, salvo que sea un fichero de secretos rastreado o en el historial

#### Scenario: Secreto commiteado

- **WHEN** el escaneo detecta un fichero de secretos rastreado o en el historial
- **THEN** el sistema lo clasifica como crítico y recomienda revocar la credencial, indicando que borrar el fichero no la elimina del historial

### Requirement: Verificación de los puntos no comprobables

El sistema DEBE (MUST) registrar en `reports/sXX_verification.json` el estado de cada ítem, los hallazgos, el resultado de los tests y las notas de contexto, y DEBE generar preguntas de sí/no para los ítems `NOT_VERIFIED`.

#### Scenario: Preguntas pendientes

- **WHEN** la verificación contiene ítems `NOT_VERIFIED`
- **THEN** el sistema escribe `reports/sXX_questions.md` con una pregunta por ítem y espera respuestas `yes`, `no` o `skip`

#### Scenario: Respuestas registradas

- **WHEN** el alumno responde a las preguntas
- **THEN** el sistema guarda las respuestas en la rúbrica y en la verificación y enumera los campos que quedan por actualizar

### Requirement: Informe reproducible

El sistema DEBE (MUST) renderizar el informe con el script del arnés, en español, a partir de la rúbrica y la verificación validadas, y DEBE negarse a escribirlo si la validación falla.

#### Scenario: Informe generado

- **WHEN** la rúbrica y la verificación pasan la validación
- **THEN** el sistema escribe `reports/session_XX_review.md` con veredicto, fortalezas, hallazgos, resultado de tests y reflexión

#### Scenario: Ficheros inválidos

- **WHEN** la validación detecta identificadores duplicados, estados incoherentes o campos obligatorios vacíos
- **THEN** el sistema muestra cada problema, no escribe el informe y permite corregir los datos

#### Scenario: Informe ya existente

- **WHEN** el informe o las preguntas ya existen
- **THEN** el sistema pide confirmación antes de sobrescribirlos o guarda una copia con sufijo `_2`

### Requirement: Salidas fuera del control de versiones

El sistema DEBE (MUST) mantener las rúbricas, verificaciones, preguntas e informes en `reports/`, fuera de git, para que la revisión no se mezcle con el trabajo entregado.

#### Scenario: Reports ignorado

- **WHEN** se genera cualquier fichero de revisión
- **THEN** `git status` no muestra `reports/` porque está en `.gitignore`

#### Scenario: Enunciado versionado

- **WHEN** se añade el enunciado de una sesión
- **THEN** el fichero `sXX_exercise.txt` permanece versionado en la raíz y no se trata como salida de la revisión
