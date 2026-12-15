# Roadmap maestro: comprensión semántica de turnos — 2026-11-21

**Prioridad:** máxima prioridad técnica del proyecto hasta completar la aceptación v3 y la primera integración real con SillyTavern.  
**Fuente de verdad:** este documento.  
**Estado actualizado — 2026-12-16:** `main` en `c3e7b7c596270f44a7421ade5c4cc77442133369` (merge de PR #317). PRs #305–#317 están integradas; CI y CodeQL de #317 correctos. El shadow posterior a #317 con Gemma 4 12B sube de 1/12 a 6/12 respuestas V3 válidas por contrato y el F1 de slots a 0,5467 (precision 0,6723; recall 0,4606); sin embargo, los seis casos decodificados mantienen discrepancias y ningún escenario coincide exactamente con el gold. Desaparecen los errores de contrato de `discourse_links`; quedan cuatro `invalid_fact_shape` en casos donde el gold espera `world_facts=[]`, una mención no fundamentada de `attributed_source` y un `predicate_surface` no fundamentado en eventos citados. Los 61 spans se realinearon en los 12 escenarios. El informe no conserva completions ni literales rechazados, por lo que la causa exacta de cada string no se puede reconstruir. PR #318 añade ejemplos negativos de abstención para hechos y precisa la atribución/evidencia de eventos citados; no cambia schema, decoder ni autoridad. V3 sigue shadow-only, default-off y sin autoridad; V2 continúa como única ruta de producción. V3 full acceptance y SillyTavern no se han ejecutado. Véanse [auditoría técnica 2026-12-14](comprehensive-technical-audit-2026-12-14.md), [baseline V3 Gemma 4 12B](../quality/v3-shadow-baseline-2026-12-14-gemma4-12b.md), [shadow posterior a #314](../quality/v3-shadow-post-pr314-2026-12-14.md), [shadow posterior a #315](../quality/v3-shadow-post-pr315-2026-12-15.md), [shadow posterior a #316](../quality/v3-shadow-post-pr316-2026-12-15.md) y [shadow posterior a #317](../quality/v3-shadow-post-pr317-2026-12-16.md).
**Baseline histórica del diseño:** main, commit 9b62d8f2e3a991d06a29b31930357588a00a6571 (PR #300 integrada).

> Este roadmap reemplaza como prioridad activa de NLU cualquier secuencia anterior que terminase en PR #288/#289. Las PR #285–#288 entregaron building blocks importantes; no activaron v3 en producción. Las auditorías y reportes fechados conservan su valor histórico y no deben reescribirse para aparentar que el trabajo futuro ya estaba implementado.

## 1. Decisión ejecutiva

La máxima prioridad actual es conseguir que Campaign-Manager reconstruya de forma fiable el significado de los mensajes reales del jugador, especialmente cuando combinan varios actos, eventos, actores, referencias, condiciones y hechos de mundo.

No se autoriza una reescritura general del backend. Se conserva:
- El monolito modular y sus límites de paquetes.
- Una única interpretación LLM holística por turno; no dividir una misma semántica en llamadas independientes para actor, verbo, argumentos, discurso y relaciones.
- La autoridad determinista del backend para identidad canónica, visibilidad, selección de acciones, adjudicación, persistencia y commit.
- Los límites durables existentes: idempotencia, lease fencing, revisión de campaña, compare-and-swap, atomicidad y recuperación.
- El camino de compatibilidad para v1/v2 y los registros históricos.

La transformación principal es sustituir progresivamente la representación de intención v2 por una interpretación semántica v3 que separe:
1. Actos comunicativos.
2. Eventos y proposiciones.
3. Estatus epistémico, fase de acción y polaridad.
4. Enlaces discursivos y dependencias.
5. Candidatos de hechos del mundo.
6. Selección backend de acciones jugables.

**No activar v3 en producción por tener DTOs, pruebas deterministas o un test shadow verde.** La promoción exige aceptación semántica, seguridad de persistencia y validación integrada.

## 2. Baseline verificada

### 2.1 Ejecución local compartida — 21/11/2026

| Indicador | Resultado |
|---|---:|
| Commit | 9bf33899b3505dfd99c8f76087d89b1fcbbce885 |
| Modelo | gemma4:12b-it-q4_K_M |
| Ollama | 0.40.17 |
| Thinking | false |
| Suite live | 23 pruebas |
| Passed / failed | 16 / 7 |
| Errors / skipped | 0 / 0 |
| Duración suite Ollama | 2664,61 s (44 min 24,61 s) |
| Duración total del runner | 2676,19 s |
| Procedencia SHA | PASS; cinco informes comprobados |
| A/B Intent vs. Stanza | Omitido |
| Procesadores Stanza Spanish | Etapa de descarga fallida |

La procedencia del run es coherente: el SHA del resumen y el commit inspeccionado coinciden; el runner declara la validación de procedencia como PASS. La antigua discrepancia de metadatos documentada en ejecuciones anteriores no debe repetirse como diagnóstico de este run.

### 2.2 Siete pruebas live fallidas

- test_real_ollama_updates_a_known_npc_only_with_a_new_explicit_fact
- test_real_ollama_meets_shared_player_intent_corpus_v1
- test_real_ollama_compound_intent_understanding_holdout
- test_real_ollama_meets_held_out_discourse_intent_and_resolution_corpus
- test_real_ollama_operation_quality_and_critical_negative_controls
- test_real_ollama_meets_held_out_language_understanding_corpus_v1
- test_real_ollama_meets_held_out_semantic_frame_corpus_v1

Los nombres anteriores identifican la superficie de fallo, no la causa exacta. La causa por escenario debe obtenerse de las aserciones, reportes y salidas estructuradas de cada evaluación; no debe deducirse solo del nombre del test.

### 2.3 Métricas de evaluaciones live

| Evaluación | Escenarios | Llamadas | Tiempo | Resultado relevante |
|---|---:|---:|---:|---|
| Compound intent | 14 | 32 | 185,00 s | 9 fallos críticos, 3 discrepancias observacionales; slot F1 0,9453 |
| Discourse holdout | 24 | 60 | 277,43 s | 1 fallo crítico, 2 discrepancias; callback exact accuracy 56/56 |
| Language intent holdout | 35 | 75 | 995,88 s | slot F1 0,9710; recall 0,9764 |
| Player-turn v3 shadow | 12 | 24 | 156,43 s | F1 0,3150; precision 0,8684; recall 0,1924 |
| Semantic-frame predicate holdout | 20 | 36 | 526,72 s | slot F1 0,9424; precision 0,9170; recall 0,9693 |

Las cifras de diferentes corpus no son combinables en un score general. Un F1 de slots alto no equivale a exactitud de escenarios completos.

El recall v3 de 0,1924 es una señal especialmente grave: la salida del modelo es relativamente precisa en los elementos que emite, pero omite gran parte de los elementos esperados. V3 permanece en shadow y no tiene autoridad de producción.

El callback exact accuracy 56/56 es una señal positiva de un control concreto; no demuestra por sí sola que la resolución de antecedentes, la selección de acciones y la persistencia integrada estén resueltas. No se debe comparar con resultados antiguos de 3/12 sin verificar el mismo denominador y contrato.

### 2.4 Coste de la evaluación

Los ocho tests más lentos acumulan aproximadamente 2470,36 segundos, alrededor del 92,7 % del tiempo de la suite live. Las principales duraciones son language understanding (1000 s), semantic-frame holdout (530,84 s), discourse holdout (285,65 s), compound intent (193,24 s) y v3 shadow (164,68 s).

Se necesitan perfiles rápidos, completos y de aceptación. No se debe acelerar el runner mediante concurrencia agresiva de llamadas al mismo Ollama sin medir la contención y demostrar que las comparaciones siguen siendo válidas.

## 3. Diagnóstico principal

### P0 — Representación semántica

V2 concentra dentro de steps, modality y active_step_index conceptos que pertenecen a planos distintos: fuerza comunicativa, procedencia epistémica, polaridad, fase de acción, condición y selección jugable. Esta mezcla explica por qué el sistema puede acertar actores, verbos o slots aislados y fallar el significado conjunto.

### P0 — Composición y dependencias

El sistema debe distinguir hechos independientes, intentos, resultados, condiciones y acciones sucesoras. Una secuencia gramatical no implica que todos sus fragmentos sean acciones ejecutables. Las dependencias deben ser explícitas y validadas por el backend.

### P0 — Hechos persistentes

Los hechos visibles y explícitos sobre un NPC deben evaluarse independientemente de una acción fallida del mismo mensaje. Participar en una transferencia no demuestra propiedad. Citas, rumores, hipótesis, negaciones y acciones no adjudicadas no deben convertirse en escrituras duraderas.

### P0 — V3 no aceptado

El contrato, prompt, selector y política de hechos existen como building blocks; no son todavía una ruta completa de producción. El shadow test es diagnóstico y declara expresamente que no aplica thresholds live.

### P1 — Normalización

Los normalizadores de superficie han crecido y contienen numerosas reparaciones de patrones específicos. Se deben inventariar reglas, medir activaciones, cubrir negativos y reducir inferencias solapadas. Una regla determinista puede retirar información no fundamentada o normalizar una construcción inequívoca; no debe inventar una lectura ambigua.

### P1 — Discurso y recuperación

La selección histórica y los callbacks son predominantemente léxicos y basados en patrones. Se debe evaluar el recall de antecedentes y su integración, no solo la presencia de hints.

### P1 — Runtime y reproducibilidad

Los parámetros efectivos de generación, la versión del prompt, el schema, el modelo, el contexto y el coste de cada llamada deben quedar identificados para reproducir comparaciones. La telemetría debe seguir excluyendo texto privado de jugador y campaña.

## 4. Building blocks ya integrados

| PR / artefacto | Entregado | Lo que NO significa |
|---|---|---|
| #282 | Auditoría y diseño semántico v3 | No implementa v3 |
| #284 | Hardening v2: tipo obligatorio de entidad, predicados de habla, callbacks y relaciones sombra | No elimina limitaciones de v2 |
| #285 | DTOs v3, decoder estricto, evidence spans, IDs locales y separación de tipos | No activa runtime ni prompt v3 |
| #286 | Prompt holístico y runner v2/v3 shadow con corpus inicial de 12 casos | No hay aceptación live ni autoridad v3 |
| #287 | Selector backend, dependencias, checkpoint durable y recibos | El selector no ejecuta acciones ni autoriza mutaciones |
| #288 | Política backend de elegibilidad y operaciones de hechos | La política no está conectada al runtime |
| #289 | Runner y agregación del informe shadow | No mejora la comprensión |
| #290 | Reparaciones puntuales de regresiones v2 de semántica/discurso | No sustituye la representación v2 |
| #291 | Procedencia SHA y gate de cobertura exacta del 85 % | No valida calidad semántica |

La PR #293 quedó fusionada el 2026-11-21 en c05550ea2ba16b8dca0de7d578d8c001202b6e32. La primera entrega del corpus adicional, originalmente planificada como PR #294, se integró dentro de #293 y no consumió un número real de GitHub. La PR #294 real (prompt v3 y alineación conservadora de spans) quedó fusionada el 2026-11-21 en a457799c357e73018fa943171a8c032708a199a5. Su CI terminó con 2.489 tests passed, 25 deselected y coverage 85,04 %, además de Ruff, Pyright, CodeQL, JavaScript y PowerShell. La expansión del corpus hacia 100–300 escenarios sigue abierta y se replanificará a partir de errores medidos. La implementación y el estado real deben comprobarse en código al empezar cada PR.

## 5. Roadmap de PRs: secuencia principal

Los números siguientes son la secuencia reservada/propuesta después de la PR documental #292. Antes de abrir cada PR, se debe comprobar que el número y la rama siguen libres. Si aparece una PR intermedia ajena al programa, actualizar las referencias sin alterar el orden lógico.

Estados:
- [ ] PLANNED: no implementada.
- [~] IN PROGRESS: rama/PR abierta.
- [x] MERGED + VERIFIED: fusionada y con evidencias de aceptación registradas.
- [!] BLOCKED: bloqueada por dependencia o gate fallido.

Una PR no se considera completada porque su código esté escrito, porque CI pase o porque esté abierta. La finalización requiere merge y evidencia correspondiente.

### Track A — Medición fiable y comprensión v3

| PR | Prioridad | Estado | Objetivo y entregables | Dependencias |
|---|---|---|---|---|
| #292 | P0 | [x] MERGED + VERIFIED | Roadmaps, arquitectura objetivo, evaluación, proceso de entrega e instrucciones obligatorias. Merge: 2026-11-21, SHA 6754d41a53a766a1dbc928c2c9c31f16064e49a8 | #291 |
| #293 | P0 | [x] MERGED + CI VERIFIED | Scorer semántico de grafo, métricas por nodos/aristas, 20 escenarios graph-gold y evaluación live opt-in. Merge: 2026-11-21, SHA c05550ea2ba16b8dca0de7d578d8c001202b6e32; CI: 2.482 passed, 25 deselected, coverage 85,04 %, lint/Pyright/CodeQL/test-js/PowerShell success | #292 |
| #294 | P0 | [x] MERGED + CI VERIFIED | Prompt v3 holístico orientado a cobertura completa, alineación exacta conservadora de spans y manifiestos/telemetría versionados; v2 sigue en producción. Merge: 2026-11-21, SHA a457799c357e73018fa943171a8c032708a199a5; CI: 2.489 passed, 25 deselected, coverage 85,04 %, lint/Pyright/CodeQL/test-js/PowerShell success | #293 |
| #295 | P0 | [x] MERGED + CI VERIFIED | Validador de consistencia del grafo v3 y regresiones cross-record. Merge: 2026-11-21, SHA 445253e1efc1b6745bdda9b666ec884bf39f079c; CI: 2.499 passed, 25 deselected, coverage 85,07 %, Ruff/Pyright/CodeQL/JS/PowerShell success | #293–#294 |
| #296 | P0 | [x] MERGED + CI VERIFIED | Contrato de aceptación de 20 escenarios, ≥3 repeticiones, gates estructurales/grafo/precision-recall/estabilidad, ablations one-factor-at-a-time y runner/report opt-in; nunca autoriza cutover automático. Merge: 2026-11-22, SHA 6563fad5328d8465f3e32aaf225dcdef94954c95 | #293–#295 |

### Track B — Integración durable del significado

| PR | Prioridad | Estado | Objetivo y entregables | Dependencias |
|---|---|---|---|---|
| #297 | P0 | [x] MERGED + CI VERIFIED | Conectar interpretación v3, resolución visible de referencias, selección de una acción y checkpoint CAS bajo feature flag opt-in; v2 sigue siendo autoridad y no hay ejecución de acciones. Merge: 2026-11-22, SHA 5b2e890f607a64b9f4a572cf73175ef1f7f27f1a; CI sobre head 03563cc: 2.535 passed, 26 deselected, coverage 85,03 %, lint/Pyright/CodeQL/JS/PowerShell success | #287, #295–#296 |
| #298 | P0 | [x] MERGED + CI VERIFIED | Evaluar hechos v3 solo contra entidades visibles, adjuntar recibos exactos al checkpoint y persistir operaciones tipadas junto al prepared proposal en una transacción CAS; segundo opt-in separado; tolerar fallo de adjudicación mecánica sin perder hechos independientes. Merge: 2026-11-22, SHA 657000b6cdfb27e19acfcd6339343c42d1ba0efb | #288, #297 |
| #299 | P0 | [x] MERGED + CI VERIFIED (CORE ONLY) | Core de orquestación secuencial, adaptador de planificación por evento, codec/progreso staged, recuperación sin proveedor y persistencia checkpoint+progreso con CAS. Merge: 2026-11-23, SHA 556feeb17ff227448bc159aa5c823f7441bb5c03; CI run 2054: 2.635 passed, 26 deselected, coverage 85,01 %, Ruff/Pyright/JS/PowerShell/CodeQL success. No incluye cableado del executor en DurableTurnExecutionService, proyección virtual ni continuación real de tiradas/aclaraciones | #297–#298 |
| #300 | P0 | [x] MERGED + CI VERIFIED (LIVE GATES PENDING) | Gate de release con evidencia semántica Ollama, integración durable y prueba manual SillyTavern; CLI/plantillas/checklist y decisión HOLD V2. Merge: 2026-11-23, SHA `9b62d8f2e3a991d06a29b31930357588a00a6571`; head `e686b7208751c83cb471675f7a2baade3b6f3710`; Tests run 45205908975: 2.658 passed, 26 deselected, cobertura 85,01 %; CodeQL run 45205909004 verde. Ollama y SillyTavern NOT RUN; la aceptación durable sigue bloqueada hasta completar la integración | #296–#299 |

| #301 | P0 | [!] SUPERSEDED BY #302 (DRAFT STILL OPEN) | Primera rama de cableado durable V3; sus cambios fueron incorporados a la siguiente candidata. No integrar por separado | #299–#300 |
| #302 | P0 | [!] SUPERSEDED BY #303 (DRAFT STILL OPEN) | Consolida la integración automática: DurableTurnExecutionService, lease/CAS, proyección virtual de operaciones de mundo, recuperación staged, plan agregado y prueba service-level. No integra las continuaciones siguientes ni completa Gate B | #299–#301 |
| #303 | P0 | [!] SUPERSEDED BY #304 (DRAFT STILL OPEN) | Consolida el runtime durable y añade cobertura de sus invariantes; quedó sustituida por la siguiente candidata de aclaración | #302 |
| #304 | P0 | [!] SUPERSEDED BY #305 (DRAFT STILL OPEN) | Añade continuación durable de aclaración de objetivo en el mismo nodo/checkpoint. Su trabajo está incluido en la candidata posterior | #302–#303 |
| #305 | P0 | [x] MERGED + CI VERIFIED | Runtime durable V3 consolidado; incluye ejecución por grafo, progreso staged y continuación same-node de aclaraciones/tiradas manuales. Merge: 2026-12-10, SHA `31a5df351381b0f577fb523638568f6a97318996`. V3 sigue default-off; no completa Gate B ni autoriza cutover: proyección de operaciones de personaje, lease expiry/replacement, crash/rollback/negativos, replay histórico y gates live siguen pendientes | #299–#304 |
### Track C — Robustez y calidad del pipeline y del runtime (V2 sigue en producción; V3 default-off)

**Reconciliación de numeración — 2026-12-11:** las filas antiguas #306–#310 eran una reserva de roadmap, no issues ya creadas. Los números reales se consumieron por una actualización Dependabot (#306), mejoras de NLU (#307), auditoría (#308) y correctiva (#309). La tabla refleja ahora las entregas efectivamente fusionadas y el siguiente trabajo real.

| PR | Prioridad | Estado | Objetivo y entregables | Dependencias |
|---|---|---|---|---|
| #306 | — | [x] MERGED; OUTSIDE NLU TRACK | Actualización automatizada de dependencias Python de desarrollo. Merge: 2026-12-10, SHA `5fac5e032775ad0e6673b616ac3da24b9323cb60`. No entrega el trabajo de normalización que el borrador anterior reservaba para #306 | Dependabot |
| #307 | P0 | [x] MERGED; DETERMINISTIC CI VERIFIED | Mejoras de interpretación V2: prompt con pasos explícitos, ejemplos por categoría, `IntentConfidence` declarativa, reparación estructural JSON y utilidad `IntentFeedbackCollector`. Merge: 2026-12-10, SHA `2a31ec48a1fecc16450dc5ff97dc3b2240a990a4`. La confianza emitida por el modelo es no calibrada y nunca autoriza mecánicas, identidad ni escrituras; el collector no está conectado al flujo de producción y no debe activarse sin revisión de privacidad/retención | #305 |
| #308 | — | [x] MERGED | Auditoría técnica global de código/documentación; merge 2026-12-11, SHA `766b98a11f5215276855f0aff15c4d78e68e56da` | #307 |
| #309 | — | [x] MERGED + CI VERIFIED | Corrección de la auditoría: restaurados 15 casos negativos/regresión de continuación V3 y reconciliados los hallazgos con el main real. CI: 2.760 passed, 26 deselected, 85,04 % cobertura; Ruff, Pyright, JS, PowerShell y CodeQL correctos. Merge: 2026-12-11, SHA `29fabd462adc3e5d3a93719295d3f46308816c88` | #308 |
| #310 | P0 | [x] MERGED + CI VERIFIED | Extraer la construcción del prompt v2 a `IntentPromptBuilder`, conservando los prompts, contexto/discurso acotados, few-shot, presupuesto UTF-8 y fachadas. Merge: 2026-12-11, SHA `a795fa00cf821166680a48f01a452028a0f8603a`. CI completa: Tests/cobertura, Ruff, JavaScript, Pyright (ambos), PowerShell y CodeQL correctos. Ollama/SillyTavern: NOT RUN; gates live siguen separados | #307–#309 |
| #311 | P0 | [x] MERGED + CI VERIFIED | Extraer validación de respuesta estructurada y protocolo de correcciones pendientes: JSON/top-level contract, normalización estricta, diagnósticos seguros, selección de slots desde catálogo inmutable, evidencia literal, aplicación atómica y rechazo de reanálisis con cambios no tipados. Merge: 2026-12-11, SHA `3edf63a235ce4bfec78bd768efe2690cda8d98f6`. CI: 2.775 passed, 26 deselected, 85,10 % cobertura; Ruff, JS, ambos Pyright, PowerShell y CodeQL correctos | #310 |
| #312 | P1 | [x] MERGED + CI VERIFIED | Threat model de prompt injection y codificación JSON reversible de datos dinámicos en prompts de intención, mecánicas, propuestas, reparación y narración; pruebas adversariales no destructivas, sin sanitización de evidencia ni cambios de autoridad backend. Merge: 2026-12-13, SHA `97a501fdebd75831b84ef0c37c223cb66ec0c2c5`; CI: 2.803 passed, 26 deselected, 85,14 % cobertura; Ruff, Pyright, JavaScript, PowerShell y CodeQL correctos. Live Ollama/SillyTavern NOT RUN; V2 sigue siendo la autoridad | #308–#311 |
| #314 | P1 | [x] MERGED + CI VERIFIED | Diagnósticos seguros de payload V3: errores tipados, rutas de colección/registro/campo, separación de fallos de grafo y regresiones deterministas. No relaja el contrato ni cambia prompt/autoridad. Merge: 2026-12-14, SHA `b61374f0fee0f69557b8cda34909b07f01df293f`; Tests y CodeQL correctos. Shadow posterior: 12/12 fallan como `invalid_record_value` en `events/0`; véase el informe de seguimiento | #313, #295–#296 |
| #315 | P1 | [x] MERGED + CI VERIFIED | Diagnósticos anidados de `EventFrame`: IDs locales, textos, roles/menciones de argumentos, duplicados y grounding de evidencia con códigos/rutas seguras. Merge: 2026-12-14, SHA `8d2687449800db8b79c4ea155eb99292c5bfa84c`; Tests y CodeQL correctos. Shadow posterior: 12/12 inválidos con rutas de campo concretas; véase el informe de seguimiento | #314 |
| #316 | P1 | [x] MERGED + CI VERIFIED | Refuerzo del prompt V3 para grounding de argumentos por EventFrame, sujetos implícitos, expresiones temporales explícitas, predicados en forma superficial y spans contiguos no ambiguos. Merge: 2026-12-15, SHA `e4f18d7b75458d67ee1dcd65d73630d33184b0f2`; CI y CodeQL correctos. Shadow posterior: 1/12 respuestas V3 válidas; véase informe | #315 |
| #317 | P1 | [x] MERGED + CI VERIFIED | Especificar invariantes estructurales de `discourse_links` y `world_facts`; localizar errores seguros por campo en el decoder y cubrirlos con regresiones. Merge: 2026-12-15, SHA `c3e7b7c596270f44a7421ade5c4cc77442133369`; Tests y CodeQL correctos. Shadow posterior: 6/12 contratos válidos y F1 de slots 0,5467, pero 0/12 escenarios semánticamente exactos | #316 |
| #318 | P1 | [~] IN PROGRESS — PR OPENING | Reducir hechos no fundamentados con ejemplos negativos explícitos; precisar la atribución y evidencia de eventos citados. Sin cambios en schema, decoder o autoridad | #317 |

## 6. Gates transversales no negociables

Estos gates aplican a toda PR del programa que toque la capa semántica o el runtime:

1. No se debilitan decoders, validación de evidencia, permisos, visibilidad ni autoridad del backend para subir métricas.
2. No se aceptan mutaciones persistentes críticas falsas en ningún control negativo integrado.
3. Una cita, un reporte, un rumor, una hipótesis, una negación, un plan sin condición o un intento fallido no producen hechos no autorizados.
4. Los hechos independientes explícitos no se pierden por una acción no relacionada que falla.
5. Las referencias ambiguas se aclaran o se abstienen; nunca se convierten heurísticamente en IDs canónicos.
6. La evidencia del turno actual no se reconstruye copiando palabras del historial, narración o contexto de mundo.
7. La adjudicación de mecánicas y sus resultados siguen siendo deterministas/autoridad del motor.
8. Los commits mantienen idempotencia, revisión, lease fencing, CAS, atomicidad y recuperación.
9. Los registros históricos v1/v2 siguen siendo decodificables; no se reescriben silenciosamente.
10. Los registros privados de prompts, completions y campañas no se incorporan a informes agregados ni logs generales.

## 7. Objetivos de aceptación propuestos

PR #296 fija umbrales y denominadores en el contrato `player-turn-v3-acceptance-2026-11-22-v1`, tras auditar el gold y el scorer entregados por PR #293–#295. Los resultados se evalúan por dimensión; no se utiliza una media global para esconder un dominio débil.

Criterios obligatorios:
- 100 % de validez estructural en escenarios críticos de aceptación.
- Cero mutaciones persistentes críticas falsas en corpus negativos y pipeline integrado.
- Evaluación por separado de actos, eventos, roles, atribución, enlaces, hechos, evidencia y selección de acciones.
- Alta exactitud de escenario completo, además de precision/recall por nodo y relación.
- Repeticiones de casos críticos para medir estabilidad de generación.
- V3 no se promueve con recall bajo aunque su precision sea alta.
- Una discrepancia crítica no puede compensarse con un F1 agregado elevado.
- El test shadow inicial no sustituye a los gates nuevos.

El contrato de PR #296 documenta denominadores y justificación: validez estructural crítica 100 %, exactitud de grafo por mayoría ≥80 % (16/20), precision por dimensión ≥90 %, recall ≥80 %, cero falsos positivos críticos de hechos y estabilidad modal ≥95 % con al menos tres repeticiones. No se deben modificar golds o umbrales para hacer pasar una salida existente. Un pass solo permite revisión manual; no autoriza cutover.

## 8. Separación de evidencias

Toda PR y todo informe deben separar:
- **Deterministic CI:** contratos, invariantes, validadores, persistencia, cobertura y pruebas con dobles.
- **Live Ollama:** comportamiento del modelo exacto, digest, versión, parámetros, latencia, tokens, escenarios y errores.
- **Manual SillyTavern:** flujo real conversacional, continuidad multi-turn, regeneración, fallos, reanudación y aislamiento de chats.

Un resultado de una clase no demuestra otra. No afirmar que SillyTavern está aceptado por tener tests unitarios verdes.

## 9. Regla de sincronización del roadmap

Actualizar este documento es trabajo obligatorio, no mantenimiento opcional.

Cada PR de las tracks A, B y C debe:
1. Actualizar su fila en este roadmap: alcance real, estado, PR, dependencias y resultado.
2. Registrar qué criterios se han implementado y cuáles siguen pendientes.
3. Añadir enlaces a los documentos técnicos y reportes producidos.
4. Registrar la evidencia de CI y, cuando corresponda, las evaluaciones Ollama/SillyTavern.
5. Reconciliar las filas de PRs anteriores que ya se hayan fusionado desde la última sincronización, incluyendo SHA de merge y fecha cuando estén disponibles.
6. No marcar una PR como MERGED + VERIFIED antes de que esté efectivamente fusionada y las evidencias estén disponibles.

La revisión del roadmap forma parte de la checklist de aceptación de PR. Una PR de implementación no se considera lista para merge si no sincroniza su fila y no explica cómo satisface los criterios del hito.

## 10. Documentos relacionados

- [Auditoría semántica inicial — 20/11](player-intent-semantic-redesign-audit-2026-11-20.md).
- [Arquitectura objetivo de comprensión — 21/11](player-understanding-target-architecture-2026-11-21.md).
- [Roadmap de evaluación semántica — 21/11](../quality/semantic-understanding-evaluation-roadmap-2026-11-21.md).
- [Scorer y corpus v3 graph-aware — 21/11](../quality/v3-graph-evaluation-and-corpus-2026-11-21.md).
- [Roadmap de prompts y runtime Ollama — 21/11](../quality/llm-runtime-reproducibility-and-prompt-roadmap-2026-11-21.md).
- [Proceso de entrega y sincronización de PRs — 21/11](player-understanding-delivery-workflow-2026-11-21.md).
- [Contrato v3](player-turn-interpretation-v3-contract-2026-11-20.md), [shadow v3](player-turn-interpretation-v3-shadow-2026-11-20.md), [selector/checkpoint](player-action-selection-checkpoint-2026-11-20.md) y [política de hechos](player-world-fact-policy-2026-11-20.md).

**Decisión vigente:** mejorar primero la comprensión semántica real, no añadir nuevas funcionalidades de producto. No activar v3 hasta superar el gate completo de calidad, seguridad y aceptación integrada.


### PR #297 — implementación en curso (2026-11-22)

La integración inicial es un **preview shadow opt-in**, no un cutover: la
feature flag `CAMPAIGN_MANAGER_PLAYER_TURN_V3_ACTION_SHADOW_ENABLED` está
desactivada por defecto. Cuando se activa, el runtime genera una segunda
interpretación holística v3, resuelve menciones solo contra una proyección
visible, deriva un único foco seleccionable y guarda el checkpoint en la fila
durable bajo el lease/CAS existente. El resultado v3 no modifica el plan v2,
las tiradas, las operaciones ni el mundo. Los checkpoints existentes no se
regeneran en reintentos.

La PR extrae prompt/schema/alineación de spans a un módulo reutilizable por
producción y por los tests. Los hechos v3 siguen sin persistirse (PR #298);
la ejecución real de acciones, la selección de sucesoras y el flujo compuesto
siguen pendientes para #299. La flag desactivada conserva la ruta y el lease
normal de v2.



### PR #298 — integración durable de hechos v3 (2026-11-22)

La PR #297 se fusionó el 22/11/2026 en
`5b2e890f607a64b9f4a572cf73175ef1f7f27f1a`; su head
`03563cc5982c0aeb9e1c14abe5a4c6c1f06c7716` quedó con CI verde:
2.535 tests passed, 26 deselected, cobertura combinada 85,03 % y checks
Ruff/Pyright/CodeQL/JavaScript/PowerShell correctos.

La PR #298 añade una segunda autorización explícita:
`CAMPAIGN_MANAGER_PLAYER_TURN_V3_WORLD_FACTS_ENABLED=true` solo es válida
junto con `CAMPAIGN_MANAGER_PLAYER_TURN_V3_ACTION_SHADOW_ENABLED=true`.
Ambas permanecen desactivadas por defecto. La interpretación v3 incorpora
las menciones de hechos a la proyección visible acotada; los endpoints se
resuelven por código backend y solo una coincidencia única/activa puede
autorizar la evaluación de la política. Cada candidato recibe un recibo
PENDING/VALIDATED/REJECTED ligado al JSON canónico y digest exacto. Solo
decisiones ACCEPTED aportan operaciones WorldOperation tipadas.

El checkpoint con recibos y el proposal serializado con las operaciones se
guardan dentro de la misma transacción de transición planning→prepared,
manteniendo lease y CAS. Si no se puede guardar el checkpoint/recibo, la
transacción se revierte y se prepara únicamente el plan v2; no se permite una
operación v3 sin su recibo durable. Un prepared retry reconstruye las
operaciones desde el proposal persistido y no vuelve a invocar el modelo.
La adjudicación mecánica que falla puede abstenerse sin cancelar la evaluación
de hechos, cuando el segundo opt-in está activo.

El alcance sigue siendo deliberadamente parcial: no ejecuta acciones del
grafo, no convierte aclaraciones en callbacks ni procesa hechos durante
turnos suspendidos por tirada manual/aclaración. Tampoco afirma aceptación
live con Ollama o SillyTavern; esas orquestaciones/gates corresponden a #299
y #300.


### PR #299 — orquestación compuesta (fusionada y verificada: 2026-11-23)

PR #299 se fusionó el 2026-11-23 en
`556feeb17ff227448bc159aa5c823f7441bb5c03`. El workflow Tests run 2054
finalizó con 2.635 tests pasados, 26 deselected y 85,01 % de cobertura; Ruff,
Pyright general y acotado, JavaScript, PowerShell y CodeQL terminaron
correctamente.

La entrega incluye `V3CompoundActionOrchestrator`, `V3ActionPlanningAdapter`,
codec de progreso por acción, recuperación staged sin volver a invocar
proveedores y persistencia checkpoint+progreso bajo CAS. Sus tests prueban
secuenciación, dependencias, fallos técnicos frente a resultados de juego,
aclaraciones, idempotencia y validación de referencias/evidencia.

**Verificado no significa runtime compuesto completo.** El merge contiene el
core, pero el adaptador/orquestador todavía no está conectado al ciclo
`DurableTurnExecutionService`. Siguen pendientes la proyección virtual de
operaciones staged, la autoridad del resultado de cada acción, la continuación
integrada de tiradas/aclaraciones y el commit agregado único. No existe un
interruptor de ejecución compuesto activo. V2 permanece como autoridad.

### PR #300 — gate de aceptación y decisión de rollout (CI determinista verificado; gates live pendientes: 2026-11-23)

PR #300 introduce:
- Un gate de release que combina tres evidencias independientes: acceptance
  semántica Ollama bajo el contrato #296, integración durable determinista y
  aceptación manual real con SillyTavern.
- Las tres evidencias deben referirse al mismo SHA completo: el informe Ollama
  compara `run_manifest.git_commit`, y los bundles runtime/SillyTavern usan
  `run_manifest.campaign_manager_commit`. El CLI exige `--candidate-commit` y
  rechaza evidencias manuales de otro commit.
- Estados explícitos `pass`, `fail`, `blocked` y `not_run`; los IDs de
  check desconocidos o estados inventados se rechazan.
- CLI `scripts/ci/v3_rollout_readiness.py` para emitir un dictamen
  reproducible desde el reporte acceptance y las dos plantillas de evidencia.
- Checklist operativo y privacidad en
  [V3 acceptance and SillyTavern checklist](../quality/v3-sillytavern-acceptance-checklist-2026-11-23.md).
- Plantillas iniciales para runtime y SillyTavern con el estado real pendiente.

La CI determinista del head `0257f515259cfb16d1e44a13c8095e75b3f1ae11`
terminó correctamente: run Tests 45204343191, 2.658 tests pasados, 26
deselected y cobertura combinada 85,01 % (mínimo 85 %). Ruff, Pyright general
y acotado, JavaScript, PowerShell, CI summary y CodeQL Python/JavaScript
pasaron.

La acceptance de Ollama y la prueba manual SillyTavern **no se han ejecutado
por esta PR**. Los checks de integración durable compuesta siguen BLOCKED por
el cableado pendiente en `DurableTurnExecutionService`. El gate devuelve HOLD
V2 mientras falte cualquiera de las tres clases de evidencia. Incluso un gate
completo solo permite revisión manual; nunca activa flags ni cambia autoridad
automáticamente.

Se reutilizan los flags existentes de #297/#298: action shadow genera un
preview/checkpoint; world facts añade operaciones con recibos al prepared
commit existente. Ninguno activa ejecución compuesta. No se incorpora un
tercer flag de ejecución que todavía no tendría un runtime integrado detrás.

La sincronización real de #299 y el alcance pendiente del executor se registran
aquí con su SHA de merge y CI; no se reescribe el historial previo para hacer
parecer que esta reconciliación ocurrió antes.

### PR #301 — primera integración durable del executor compuesto (abierta en borrador: 2026-11-23)

La PR #301 abre el primer tramo P0 del runtime. Añade la autorización separada CAMPAIGN_MANAGER_PLAYER_TURN_V3_ACTION_EXECUTION_ENABLED, desactivada por defecto y válida solo junto con CAMPAIGN_MANAGER_PLAYER_TURN_V3_ACTION_SHADOW_ENABLED. Con ambas activas, el servicio durable puede ejecutar grafos automáticos cuyas referencias iniciales estén resueltas.

El flujo conecta el preview, V3ActionPlanningAdapter, V3CompoundActionOrchestrator y DurableTurnExecutionService. El checkpoint inicial, el estado IN_PROGRESS y cada propuesta staged se guardan bajo el lease de planning, la revisión de campaña y el CAS del checkpoint. Cada acción sucesora recibe una proyección aislada que incorpora las operaciones de mundo staged de sus predecesoras; el mundo live no se modifica durante la planificación. Los planes resueltos se agregan en un único TurnResolutionPlan para el prepared commit atómico existente. La narración recibe evidencia backend separada del resultado de cada acción, no solo la última tirada.

La recuperación restaura la propuesta staged del nodo en curso sin volver a invocar los proveedores de acción. Los grafos inicialmente en aclaración y los turnos en modo de tirada manual siguen la ruta v2. Una aclaración inesperada durante el procesamiento V3 falla de forma cerrada y conserva checkpoint/progreso; no se inventa un resultado ni se compromete un plan parcial. La continuación manual-roll/clarification en el mismo nodo se separa en #302, y la matriz completa de integración durable queda para #303.

La PR permanece en borrador. El primer CI identificó errores de lint y estrechamiento de tipos; se corrigieron en commits posteriores, pero el head final aún debe validar lint, tipado y tests completos. Las pruebas live Ollama y SillyTavern siguen NOT RUN y el gate #300 continúa HOLD V2. El nuevo flag no altera la ruta por defecto.

### PR #302 — prueba de integración apilada sobre #301 (abierta en borrador: 2026-11-23)

La PR #302 reemplaza la rama draft #301 como PR principal hacia main, porque las reglas de protección de la rama #301 requieren que todas las modificaciones posteriores lleguen mediante PR. La rama #302 incorpora la implementación de #301, corrige el orden de imports detectado por Ruff y añade una prueba determinista que atraviesa el servicio nativo durable, el executor durable, el prepared commit, la serialización del resultado por acción y la evidencia que recibe el narrador. La prueba usa un grafo de una acción automática sin tirada y mantiene fijos interpretación y resultado del plan.

La cobertura de #302 es una primera prueba de integración del límite de servicio, no la matriz completa de Gate B. No demuestra todavía proyección de operaciones dependientes a través del servicio, rollback de acciones+hechos, lease expiry/replacement, crash después de mecánicas, stale revision, controles negativos sin escritura, continuaciones manuales/aclaraciones ni replay histórico v1/v2. La PR #302 es la candidata real a integrar este primer tramo en main; #301 debe cerrarse como supersedida si #302 pasa validación. Después, las continuaciones quedan en #303 y la matriz completa en #304.


Nota de estado: la PR #302 se retargeteó a main el 2026-11-23 y ahora contiene el diff completo de implementación, junto con el test de integración de servicio. Hasta que CI valide el head de #302, ambas PRs permanecen drafts y la autoridad de producción sigue siendo V2.


### Reconciliación de PRs #301–#305 — 2026-11-24

Las PRs #301–#305 son borradores sucesivos del mismo hito P0, no cinco entregas independientes: #301 inicia el cableado durable; #302 lo consolida y añade una primera prueba de servicio; #303 consolida cobertura del runtime; #304 añade aclaración de objetivo en el mismo nodo; #305 consolida el trabajo y añade continuación de tiradas manuales en el mismo nodo. Las PRs #301, #302 y #304 son ancestros directos de #305; #303 diverge por un commit, pero los cambios funcionales de runtime y tests están incorporados en la candidata. No se deben fusionar las drafts anteriores por separado.

El head inicial de #305 falló tres tests y obtuvo 84,69 % de cobertura. Se corrigieron: la prueba de servicio manual utiliza la referencia explícita del jugador; reanudar un nodo ya `IN_PROGRESS` conserva el contador del mismo intento y su clave de ejecución; y la admisión de una aclaración exige evidencia real de objetivo sin resolver/ambiguo, no solo un checkpoint `AWAITING_INPUT`. El CI debe validar el head final; el umbral de cobertura no se ha reducido.

La decisión de rollout continúa siendo `HOLD V2`. La candidata sigue default-off y no completa Gate B: proyección de operaciones de personaje, lease expiry/replacement, crash/rollback, controles negativos, replay histórico V1/V2 y las aceptaciones Ollama/SillyTavern siguen pendientes.
