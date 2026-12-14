# Auditoría técnica de Campaign Manager

**Fecha de auditoría:** 14 de diciembre de 2026  
**Repositorio:** [IvanVM04/Campaign-Manager](https://github.com/IvanVM04/Campaign-Manager)  
**Rama auditada:** `main`  
**SHA auditado:** `97a501fdebd75831b84ef0c37c223cb66ec0c2c5`  
**Alcance:** NLP/NLU, pipeline semántico, Ollama, corpus/evaluación, CI/CD, runner local, seguridad y arquitectura.

> **Límite de evidencia:** esta auditoría inspecciona el código y la configuración publicados en GitHub, los informes/documentos versionados y las ejecuciones recientes de GitHub Actions. No se ha podido clonar ni ejecutar el repositorio en este entorno ni acceder a la instancia Ollama del equipo local. Por ello, no se afirma haber ejecutado aquí `pytest`, el runner PowerShell ni evaluaciones live. Los resultados de CI citados son los que GitHub publicó para el SHA auditado.

---

## 1. Resumen ejecutivo

### Dictamen

Campaign Manager tiene una arquitectura de backend razonablemente madura en cuanto a separación de responsabilidades, validación tipada, autoridad determinista y protección del estado. También tiene un runner de Ollama bastante más completo de lo que sugeriría una auditoría superficial. **El principal riesgo no es la falta de librerías ni la falta de tests unitarios: es que la representación semántica V2 en producción no expresa con suficiente fidelidad todas las relaciones que existen en mensajes complejos, y no disponemos de una evaluación live reciente que demuestre la calidad del modelo actual.**

La recomendación no es reescribir todo ni añadir otro runner. Es mantener V2 como autoridad, utilizar el grafo V3 como arquitectura objetivo, reforzar el instrumento de evaluación y usar parsers especializados únicamente como fuentes auxiliares de evidencia. V3 no debe activarse hasta pasar sus gates live y de integración durable.

### Estado de la rama y entrega

- `main` apunta a `97a501fdebd75831b84ef0c37c223cb66ec0c2c5`, merge SHA de PR #312 (13-12-2026 00:54:58 UTC).
- PRs #307, #308, #309, #310, #311 y #312 están integradas. No hay PRs abiertas en el repositorio al realizar la consulta.
- #309 corrigió afirmaciones de la auditoría #308 que ya no representaban el estado real. Esta revisión no ha convertido esos hallazgos históricos en findings nuevos sin volver a contrastarlos.
- #310 extrajo `IntentPromptBuilder`; #311 extrajo `IntentResponseValidator` y `PendingIntentCorrectionProtocol`; #312 endureció los límites de confianza de los prompts.
- Las reglas de `main` exigen PR, resolución de conversaciones de review y checks de estado. Se verifican `CI summary` y los análisis CodeQL Python y JavaScript/TypeScript.

### Estado real de CI

| Evidencia del último push a `main` | Resultado exacto | Fuente |
|---|---|---|
| Workflow Tests (`49048233028`) | PASS; 430 s de tiempo de workflow | [GitHub Actions](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028) |
| Suite Python determinista + coverage | **2.803 passed, 26 deselected en 393,39 s** | [Log del job Python](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028/job/150870741077) |
| Coverage combinado línea + rama | **85,14 %** (líneas 88,6 %; ramas 76,4 %), gate 85 % superado | [Log del job Python](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028/job/150870741077) |
| PowerShell runner syntax + report contracts | Sintaxis PASS; **21 tests passed en 11,50 s** | [Log del job PowerShell](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028/job/150870741096) |
| Ruff, Pyright (dos scopes), JavaScript y CI summary | PASS | [Workflow Tests](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028) |
| CodeQL Python + JavaScript/TypeScript (`49048233051`) | PASS; 75 s de workflow | [GitHub Actions](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233051) |

La suite determinista ejecutó `python -m pytest -m "not real_llm" --cov ...`; no es un resultado de pruebas live de Ollama. `pyproject.toml` mantiene `branch = true` y `fail_under = 85`. El workflow separa pytest, Ruff, dos jobs Pyright, JavaScript y PowerShell; el `CI summary` depende de todos ellos. CodeQL es un workflow y dos checks de estado separados.

Los 10 runs recientes de Tests en `main` duran entre 253 y 570 segundos; mediana 386,5 s. Es tiempo de workflow, no tiempo puro de pytest. En el SHA auditado, el paso de pytest duró 393,39 s y el workflow completo 430 s. Los jobs de CI corren en paralelo: no deben sumarse sus duraciones para estimar el feedback. La suite Python sigue siendo el mayor consumidor de tiempo.

### Estado de NLP en producción

- **V2 continúa siendo la ruta de producción.**
- **V3 ya tiene una ruta de ejecución durable conectada**, consolidada por #301–#305: `DurableTurnExecutionService`, checkpoints/progreso con lease + CAS, ejecución secuencial de nodos, recuperación staged y continuaciones same-node de aclaraciones y tiradas manuales. La ruta está protegida por flags independientes y desactivada por defecto; V2 sigue siendo la autoridad de producción.
- La integración V3 no está aceptada para rollout: hay límites de soporte explícitos (por ejemplo, la proyección virtual de operaciones de personaje falla cerrada) y siguen pendientes varias pruebas de Gate B, la evaluación live y la aceptación manual.
- El proveedor Ollama ya usa Structured Outputs con JSON Schema. Esto garantiza una forma de salida, no la corrección del significado.
- No existe evidencia live posterior a #312 en el repositorio que demuestre la calidad actual de las interpretaciones o la resistencia real del modelo a prompt injection.
- El último baseline live publicado que se ha encontrado es del 21 de noviembre, anterior a #307–#312. No es un baseline válido de `main` actual.

**Valoración:** buena base de ingeniería; calidad semántica actual no demostrada. No debe interpretarse el 85,14 % de coverage como una métrica de precisión de NLU.

La aceptación V3 ya tiene gates predeclarados y no se deben rebajar tras observar resultados: holdout completo 20/20, mínimo 3 repeticiones, validez estructural crítica 100 %, graph exact ≥80 %, precision ≥90 % y recall ≥80 % por dimensión, cero falsos positivos críticos de hechos y estabilidad ≥95 %. Un resultado que pase solo permite revisión manual; no autoriza cutover automático. Véase [`tests/v3_acceptance.py`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/v3_acceptance.py#L18-L28) y [PR #305](https://github.com/IvanVM04/Campaign-Manager/pull/305).

---

## 2. Historial relevante y conciliación de auditorías

| PR | Estado | Resultado relevante para esta auditoría |
|---|---|---|
| #307 | Integrada | Mejoras del pipeline de intención V2. |
| #308 | Integrada | Auditoría técnica inicial. Sus hallazgos se corrigieron posteriormente; no utilizarla como descripción literal del estado actual. |
| #309 | Integrada | Corrección de #308. Reincorporó 15 regresiones negativas que la auditoría había eliminado y aclaró que V3 durable ya tenía building blocks, aunque seguía default-off. |
| #310 | Integrada | Extracción de `IntentPromptBuilder`; conserva el contrato semántico y una llamada al proveedor. |
| #311 | Integrada | Extracción de `IntentResponseValidator` y `PendingIntentCorrectionProtocol`; conserva validación tipada y una llamada al proveedor. |
| #312 | Integrada | Codificación reversible de valores no confiables en prompts, endurecimiento de repair y pruebas adversariales deterministas. |

La PR #312 declara expresamente como **NO ejecutadas** la evaluación adversarial real con Ollama y la aceptación manual en SillyTavern. Esta distinción es correcta y se mantiene aquí. La codificación del prompt es defensa en profundidad; no es un detector semántico de prompt injection ni una prueba de obediencia del modelo.

### Deriva documental confirmada

`docs/README.md` y algunos documentos de arquitectura/threat model todavía dicen que `main` estaba en #311 y que #312 estaba pendiente de CI o merge. Esas frases quedaron obsoletas tras el merge de #312. El roadmap fechado del 21 de noviembre también sigue informando SHA y métricas históricas de #311. Son problemas de sincronización de documentación, no fallos de runtime.

---

## 3. Mapa del pipeline NLP actual

### 3.1 Ruta V2 de producción

```mermaid
flowchart TD
    A[Mensaje del jugador + TurnContext] --> B[IntentInterpreter]
    B --> C[IntentPromptBuilder]
    C --> D[ContextBuilder + DiscourseContextBuilder]
    D --> E[OllamaProvider.generate_structured\nJSON Schema]
    E --> F[IntentResponseValidator]
    F --> G[IntentNormalizationPipeline]
    G --> H[PlayerIntentAnalysis V2]
    H --> I{¿Pide aclaración?}
    I -- Sí --> J[TurnResolutionPlan sin operaciones]
    I -- No --> K[Discourse topic/history selection]
    K --> L[ContextBuilder.build_proposal_context]
    L --> M[ConversationReferenceResolver]
    M --> N[WorldReferenceResolver]
    N --> O[MechanicsAdjudicator.adjudicate_analysis]
    O --> P[LLM mechanics decision + deterministic rules validation]
    P --> Q[World proposal / allowlists / policy]
    Q --> R[Durable execution / transaction / commit]
```

La interpretación holística de Intent realiza una llamada estructurada. Si el turno contiene una acción, `MechanicsAdjudicator.adjudicate_analysis()` hace una **segunda llamada estructurada** con el rol/modelo de mecánicas; el pipeline de propuesta al mundo puede añadir otra llamada. Por tanto, “una llamada” en #310/#311 significa una llamada por petición de interpretación/corrección de Intent, no una llamada total por turno. La construcción de contexto y la selección de historial se preparan antes de la llamada principal. El contexto es limitado y prioriza preservar el estado del mundo frente a pistas discursivas e historial antiguo cuando hay presión de bytes.

### 3.2 Ruta V3 de evaluación y rollout

```mermaid
flowchart TD
    A[Texto + contexto acotado] --> B[PlayerTurnInterpretationV3 prompt]
    B --> C[Ollama Structured Output]
    C --> D[TurnInterpretationV3 decoder]
    D --> E[Graph consistency + evidence spans]
    E --> F[Resolve references in backend]
    F --> G[PlayerActionSelector]
    G --> H[Action checkpoint / dependency DAG]
    H --> I[V3CompoundActionRuntime + per-event planning adapter]
    I --> J[Existing mechanics / proposal services]
    J --> K[Lease + CAS staged progress / aggregate prepared commit]
    L[V2 reference path] -. paired evaluation .-> M[Graph scorer / acceptance]
    D -. shadow or opt-in execution .-> M
```

V3 diferencia actos comunicativos (`UtteranceAct`), eventos (`EventFrame`), relaciones discursivas (`DiscourseLink`), candidatos de hechos y aclaraciones. Es una representación estructuralmente más expresiva para mensajes con citas, varios actores, condicionales, secuencias y hechos reportados; **eso no demuestra todavía que el modelo la rellene con más precisión**. El selector crea un grafo de acciones a partir de los eventos y de referencias ya resueltas por el backend. No permite que el modelo elija IDs canónicos.

La ruta durable no es solo un prototipo aislado: `DurableTurnExecutionService` comprueba el flag de ejecución, valida que el grafo esté dentro del subconjunto soportado y pasa el checkpoint al `V3CompoundActionRuntime`. El runtime persiste progreso mediante el callback de checkpoint con lease/CAS y entrega un plan agregado al commit existente. `V3ActionPlanningAdapter` prepara cada evento por separado sobre el contexto proyectado, reutilizando el contrato de planificación/mechanics ya existente. Por tanto, V3 no equivale a una única llamada LLM para todo el turno: el parse holístico produce el grafo, pero cada acción puede requerir su propia adjudicación mecánica y propuesta.

**Límite confirmado:** `_virtual_preview()` rechaza `character_operations` con `virtual_character_projection_not_supported`; no se deben afirmar dependencias sobre estado virtual de personaje. La continuación same-node de objetivo y de tirada manual existe, pero el propio PR #305 deja pendientes actor/role clarification, lease expiry/replacement, crash/rollback/negative controls, stale-revision no-write proof, replay V1/V2 y los gates live. Ver [PR #305](https://github.com/IvanVM04/Campaign-Manager/pull/305).

### 3.3 Estado exacto de integración V3

| Capacidad | Estado contrastado en `main` | Límite/pendiente |
|---|---|---|
| Preview/interpretación holística V3 | Implementada; flag shadow default-off | No es aceptación semántica. |
| Grafo de acciones + selección backend | Implementado con referencias resueltas por backend y checkpoint | No concede identidad ni autoridad al LLM. |
| Ejecución durable secuencial | Conectada a `DurableTurnExecutionService` detrás de `CAMPAIGN_MANAGER_PLAYER_TURN_V3_ACTION_EXECUTION_ENABLED` (default `false`) | Solo inicia para grafos admitidos por `supports_graph`; V2 sigue siendo fallback/autoridad en producción. |
| Checkpoint y progreso staged | Persistencia con lease + CAS; recuperación del estado staged sin reejecutar el provider | Faltan pruebas de expiración/reemplazo de lease y crash windows. |
| Continuación same-node | Aclaración de target y tirada manual soportadas por la ruta V3 | Actor/role clarification no está completo; los casos no soportados deben fallar cerrados. |
| Proyección de acciones predecesoras | Proyecta operaciones de mundo staged en una copia visible del mundo | Rechaza operaciones de personaje: `virtual_character_projection_not_supported`. |
| Hechos de mundo V3 | Política/recibos backend y flag separado, default `false` | Falta evidencia integral de action + facts en un único commit atómico y negative controls completos. |

**Conclusión de integración:** no describir V3 como “solo shadow” ni como migración completa. El código de ejecución durable existe y está cableado, pero su alcance admitido y sus pruebas de release son parciales; mantener todos los flags V3 desactivados en producción hasta completar Gate B, Gate A (Ollama) y Gate C (SillyTavern).

### 3.4 Responsabilidad por componente

| Componente | Responsabilidad real | Evaluación |
|---|---|---|
| `IntentInterpreter` | Orquesta interpretar/corregir, prompt, proveedor y validación. | Correcta separación de orquestación. |
| `IntentPromptBuilder` | Construye un único prompt holístico con contexto y contrato. | Ya extraído en #310; grande y complejo, necesita medición de tokens y calidad, no otra extracción por sí misma. |
| `OllamaProvider` | Una llamada estructurada, opciones de generación, timeout y métricas de uso sin texto privado. | Buen límite de proveedor. |
| `IntentResponseValidator` | Decodificación estricta y validación de la respuesta del proveedor. | Ya extraído en #311; no debe confundirse con la validación del significado. |
| `IntentNormalizationPipeline` | Secuencia de normalizaciones y conversión a DTO V2. | Riesgo de correcciones que modifican semántica; exige evaluación antes/después. |
| `IntentSurfaceNormalization` | Repara construcciones explícitas de superficie (modalidad, negación, diálogo, secuencia). | Heurística útil en casos estrechos, pero extensa y dependiente de patrones. |
| `SemanticSurfaceHints` | Añade/normaliza predicados, argumentos y relaciones con reglas de superficie. | Hints y normalizaciones útiles; no sustituyen análisis semántico general. |
| `DiscourseTopicHistorySelector` | Acota historial mediante marcadores, anchors y similitud léxica. | Seguro y predecible, limitado en callbacks implícitos y paráfrasis. |
| `SpeakerSignalExtractor` / `SurfaceMentionExtractor` | Señales de atribución, comillas, pronombres y concordancia. | Señales lingüísticas, no un sistema completo de coreferencia. |
| `ConversationReferenceResolver` | Resuelve menciones hacia entidades visibles o pide aclaración. | Buena frontera: IDs canónicos y abstención siguen en backend. |
| `PlayerActionSelector` | Convierte grafo V3 y referencias confiables en candidatos y dependencias. | Correcta ubicación de la autoridad de selección. |
| `MechanicsAdjudicator.adjudicate_analysis` | Construye un prompt acotado y realiza una llamada estructurada al proveedor de mecánicas para proponer una `MechanicsDecision`; el backend valida la respuesta y las reglas/cálculos se mantienen deterministas. | No describir todo el adjudicator como determinista: hay una segunda llamada LLM en turnos accionables. La autoridad de tiradas, reglas y aplicación sigue en el backend. |
| `TurnResolutionService` | Prepara un plan sin mutación, resuelve referencias, aclaraciones y propuesta. | Conserva separación entre preparación y commit. |

### 3.5 Puntos de pérdida o riesgo de información

1. **Compresión V2.** `PlayerIntentAnalysis` representa el mensaje como `category + steps + active_step_index`, con máximo 8 steps. Cada step puede expresar actor, modalidad, polaridad, outcome, menciones y un frame, pero las relaciones cruzadas entre varios eventos no tienen la riqueza del grafo V3.
2. **Reescrituras post-LLM.** `IntentNormalizationPipeline.normalize()` aplica varias transformaciones antes de construir el DTO y otras después. El resultado final puede ser distinto de la respuesta cruda del modelo. Los diagnósticos registran reglas aplicadas, pero la evaluación debería separar explícitamente calidad del modelo, efecto de cada regla y calidad final.
3. **Historial acotado.** Con los defaults actuales, `LLMSettings.intent_context_max_bytes` es 4.096 bytes y `IntentPromptBuilder` limita el texto histórico a `min(1.800, max_context_bytes / 2)` y la sección de discurso a `min(1.000, max_context_bytes / 4)`. La proyección de mundo usa el presupuesto de contexto restante/configurado; no significa que el prompt total sea de 4.096 bytes: el límite del prompt de intención es 24.000 bytes. Ante conversaciones largas, sujetos omitidos o callbacks indirectos, puede desaparecer una pista necesaria. Es un riesgo medible, no un bug demostrado.
4. **Selección discursiva léxica.** Topic shift, reactivación y elipsis usan listas de marcadores y anchors. Esto funciona bien para “volviendo a X” y referencias explícitas, pero no equivale a comprensión robusta de paráfrasis o coreferencia de largo alcance.
5. **Confianza no calibrada.** `IntentConfidence` valida que los números estén entre 0 y 1, pero no calcula ni demuestra que un 0,9 corresponda al 90 % de acierto. No usarlo para autorizar acciones hasta calibrarlo contra anotaciones humanas.
6. **Prueba de formato vs. prueba semántica.** El JSON Schema reduce fallos estructurales. La aplicación ya hace esto correctamente. No puede garantizar que el sujeto, negación, intención, antecedente o relación sean correctos.

---

## 4. Findings

No se confirma ningún P0 de autoridad, persistencia o seguridad en el código inspeccionado. Los findings P1 se refieren a riesgos que bloquean la demostración de calidad o el rollout; no significan que se haya reproducido un fallo concreto en producción.

### CM-NLP-001 — Límite expresivo de la representación V2

- **Severidad:** P1 — limitación arquitectónica confirmada.
- **Ubicación:** `models/player_intent_analysis.py:23–149, 194–225, 261–280`; `services/turns/intent_normalization_pipeline.py:425–523`; `models/player_turn_interpretation_v3.py:60–188, 347–608, 981–1121`.
- **Evidencia:** V2 codifica categoría, steps y un único active step. V3 incorpora actos, eventos, enlaces, estado epistémico, fase de acción, candidatos de hechos y aclaraciones.
- **Causa raíz:** el contrato V2 intenta representar en una secuencia lineal elementos que en el mensaje real tienen relaciones many-to-many: diálogo citado que explica un evento, varios actores, condición sobre el éxito, una corrección sobre una acción anterior, etc.
- **Impacto:** una respuesta V2 puede ser estructuralmente válida y aun así perder fuente, dependencia, atribución o relación entre eventos. Las reglas posteriores no pueden reconstruir de forma fiable una relación que no está representada.
- **Solución:** continuar V3 como objetivo semántico, manteniendo V2 como autoridad hasta superar el gate. No reescribir mecánicas ni persistencia para hacer encajar V3.
- **Aceptación:** grafo V3 con 20/20 escenarios gold completos, 3 repeticiones, thresholds existentes superados; negative controls de cero operaciones/facts no autorizados; Gate B durable y aceptación manual de cliente.

### CM-NLP-002 — Normalización posterior extensa y no aislada en los resultados

- **Severidad:** P1 para fiabilidad de evaluación; P2 para riesgo de runtime no reproducido.
- **Ubicación:** `services/turns/intent_normalization_pipeline.py:425–523`; `services/turns/intent_surface_normalization.py:450–826, 826–1556`; `services/turns/semantic_surface_hints.py:457–640, 850–1001, 1233–1348`.
- **Evidencia:** la pipeline puede cambiar modalidad, polaridad, actor, categoría, active step, predicado, roles y relaciones a partir de reglas regex después de la respuesta LLM. La salida produce diagnostics con nombres de reglas.
- **Causa raíz:** el sistema combina inferencia del modelo y reparaciones del backend en un único resultado observable.
- **Impacto:** cuando un caso pasa, no siempre queda claro si acertó el modelo, una regla de corrección o la combinación; cuando falla, no se puede atribuir causalidad con precisión. Una regla puede resolver su patrón y degradar una paráfrasis cercana.
- **Solución:** guardar en el informe solo hashes/contadores seguros, pero medir el objeto crudo validable y los diffs por cada etapa. Crear ablations por regla/familia en corpus development, no en held-out. No quitar reglas en bloque.
- **Aceptación:** toda regla semántica tiene casos positivos, negativos y adversariales; métrica antes/después por polaridad, actor, step, predicado y argumentos; ninguna regla aumenta falsos positivos críticos; corpus held-out congelado.

### CM-NLP-003 — Contexto acotado y riesgo de pérdida de antecedentes

- **Severidad:** P2 — riesgo de cobertura, no bug reproducido.
- **Ubicación:** `services/providers/llm_settings.py:16–31`; `services/turns/intent_prompt_builder.py:1110–1447`; `services/discourse/topic_history_selector.py:12–208`; `services/turns/turn_resolution_service.py:203–210, 228–945`.
- **Evidencia:** presupuesto por defecto de contexto de intención de 4.096 bytes; historial recortado a 1.800 bytes; discurso alrededor de 1.000 bytes. Se usa una historia seleccionada por topic shift y anchors.
- **Causa raíz:** límites necesarios para latencia y presupuesto de prompt; recuperación guiada por señales de superficie.
- **Impacto:** antecedentes alejados, elipsis o referencias por paráfrasis pueden no estar presentes en el contexto que recibe el modelo.
- **Solución:** no aumentar arbitrariamente el historial. Crear pruebas emparejadas con el mismo mensaje y contexto: historia completa, history selector, presupuesto default y límites escalados. Medir referent recall, ambiguity/abstention y prompt bytes. Recuperar episodios relevantes por entidad/evento y vínculo, no simplemente más turnos.
- **Aceptación:** no cae el recall crítico en long-distance references; precisión de antecedente visible estable; no se introducen entidades de topic anterior después de cambio de escena.

### CM-NLP-004 — Confianza declarada sin calibración

- **Severidad:** P2.
- **Ubicación:** `models/player_intent_analysis.py:75–92, 130–138, 472–485`.
- **Evidencia:** los valores `overall`, `category_confidence` y `step_confidences` solo se validan en rango [0,1].
- **Causa raíz:** confidence es una salida autodeclarada del modelo, no una probabilidad calibrada mediante datos anotados.
- **Impacto:** umbrales de 0,7/0,9 no representarían tasas conocidas de error; riesgo de ejecución incorrecta si se usara como gate.
- **Solución:** comparar confidence con correctness gold, calcular Brier score, ECE y risk-coverage; calibrar por familia/modelo. Empezar con señales de acuerdo del grafo y parser, no solo el número autodeclarado. Aplicar abstención a acciones con riesgo alto.
- **Aceptación:** curva de fiabilidad por familia y versión de modelo; umbral de riesgo validado en holdout independiente; ninguna confianza numérica controla autoridad por sí sola.

### CM-EVAL-001 — Corpus útil para regresión, pequeño para demostrar generalización

- **Severidad:** P1.
- **Ubicación:** `tests/fixtures/*corpus*.json`; `tests/semantic_evaluation_metrics.py:10–372`; `tests/compound_intent_evaluation.py:22–266`; `tests/player_turn_v3_graph_evaluation.py:337–909`; `tests/v3_acceptance.py:24–424`.
- **Evidencia:** language dev 34 y holdout 35; semantic frames dev 10 y holdout 20; discourse holdout 28; compound-intent holdout 14; conversation-understanding dev 6 y holdout 14; V3 graph holdout 20. Son casos focalizados y valiosos, pero no representan con potencia estadística la variación de conversaciones reales.
- **Evidencia adicional:** una frase exacta aparece en language holdout y V3 shadow (`holdout-attempt-result-uncertain` / `attempt_uncertain_outcome`). No prueba fuga generalizada, pero esa frase no debe contarse como dos observaciones independientes al agregar métricas. El cotejo usado fue normalización + Jaccard léxico; no es detector semántico completo de contaminación.
- **Causa raíz:** corpus construidos como regresiones de fenómenos concretos, no aún un conjunto amplio de tráfico anotado de jugadores.
- **Impacto:** F1 alto en pequeñas suites puede ocultar fallos de paráfrasis, registro coloquial, errores ortográficos, español peninsular/latino, pro-drop, tiempos verbales, clíticos, referencias de larga distancia y secuencias de acciones más diversas.
- **Solución:** ampliar hacia 100–300 escenarios humanos anotados como primer tramo (objetivo ya señalado en roadmap), con splits por campaña/conversación/plantilla, no por frase al azar. Reservar un holdout final nuevo y mantener los actuales inmutables.
- **Aceptación:** métricas por familia y dimensión, adjudicación inter-anotador, no solapamiento de plantillas/conversaciones, 0 cambios al gold por outputs observados; evaluación nueva de end-to-end con errores de jugador anonimizados/reformulados.

### CM-OLLAMA-001 — No hay baseline live actualizado de `main`

- **Severidad:** P1 — bloquea cualquier decisión de modelo/rollout.
- **Ubicación:** `scripts/run-ollama-tests.ps1:1–190` y suite `tests/test_real_llm_*.py`; `services/providers/llm_settings.py:16–31, 190–320`; `services/providers/ollama_provider.py:184–270`.
- **Evidencia:** CI excluye `real_llm`; #312 marca live Ollama adversarial como NOT RUN. El último baseline live en roadmap es de 21-11-2026 y anterior a las PR #307–#312. En aquel run Gemma4 12B-it-q4_K_M obtuvo 16/23 tests passed y 7 fallidos; V3 shadow 12 escenarios tuvo precision 0,8684, recall 0,1924 y F1 0,315. Estos números son históricos, no describen `main` actual.
- **Causa raíz:** las suites live son largas y opt-in, y dependen del Ollama local.
- **Impacto:** no se puede decidir con evidencia actual si conviene Gemma 4, otro modelo, Stanza, V2 o V3.
- **Solución:** ejecutar runner en un equipo con Ollama y hardware registrado; ejecutar la matrix V3 completa en el SHA de `main`; añadir candidato de modelo después de baseline. No alterar held-out prompts a partir de esa evaluación.
- **Aceptación:** informes identificados por commit/model digest/Ollama version/think/options/prompt hash/schema hash/corpus hash; todos los escenarios y repeticiones requeridos; errores y latencias incluidos; sin prompts ni texto privado en el informe.

### CM-OLLAMA-002 — Default del runner puede no coincidir con la configuración de producción

- **Severidad:** P2.
- **Ubicación:** [`run-ollama-tests.ps1:256–263`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/scripts/run-ollama-tests.ps1#L256-L263); [`ollama_provider.py:79–81`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/providers/ollama_provider.py#L79-L81); [`llm_settings.py:16–31`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/providers/llm_settings.py#L16-L31).
- **Evidencia:** el runner asigna por defecto `CAMPAIGN_MANAGER_REAL_LLM_MODEL=gemma4:12b-it-q4_K_M` y timeout 300 s. El provider/runtime usa por defecto `gemma4:26b` y `OllamaProvider.DEFAULT_TIMEOUT=120.0`. `.env.ollama`, variables de shell y overrides por rol pueden modificar ambos; esto es una diferencia de defaults, no prueba de que tu ejecución concreta difiera.
- **Impacto:** un resultado live puede medir un modelo distinto al que se usa en la instancia habitual.
- **Solución:** mostrar al inicio el modelo por rol efectivo y compararlo con la configuración productiva declarada; guardar ambos como campos de manifiesto (`evaluation_profile` y `production_profile`). Asegurar que un override por rol prevalece y quede visible. No ocultar la diferencia.
- **Aceptación:** el informe identifica cada provider-role, model tag y digest, timeout y think; el operador ve antes de ejecutar si es baseline productivo o candidato.

### CM-CI-001 — Suite Python concentra el feedback en un único job

- **Severidad:** P1 para la velocidad de desarrollo.
- **Ubicación:** [`.github/workflows/tests.yml:15–72`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/.github/workflows/tests.yml#L15-L72); [`pyproject.toml`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/pyproject.toml).
- **Evidencia:** el paso de pytest duró 393,39 s (2.803 passed, 26 deselected); el workflow Tests duró 430 s. El `pytest` de CI no usa `--durations`, por tanto no se pueden identificar los tests individuales más lentos con la evidencia pública disponible.
- **Causa raíz:** toda la suite `pytest -m "not real_llm"` corre secuencialmente en un solo runner.
- **Impacto:** el feedback para PR queda dominado por un job de aproximadamente siete minutos, aunque hay capacidad para consumir más runners.
- **Solución:** medir primero los tests y probar cuatro shards con distribución por duración histórica. Mantener todos los node IDs, juntar cobertura y aplicar el gate global una sola vez. No usar selección por archivos modificados.
- **Aceptación:** unión exacta de tests de todos los shards igual al set completo sin duplicados; falla si un shard falta o falla; cobertura combinada branch+line >=85 %; resultados JUnit por shard; repetibilidad de asignación; p50 de feedback objetivo 3–4 minutos demostrado en al menos 10 runs comparables.

### CM-DOC-001 — Índices y documentos de estado desactualizados

- **Severidad:** P2.
- **Ubicación:** `docs/README.md:8–10`; `docs/architecture/player-understanding-roadmap-2026-11-21.md:1–4`; `docs/architecture/prompt-injection-threat-model-2026-12-11.md:3`; `docs/architecture/intent-prompt-builder-boundary-2026-12-11.md:3`.
- **Evidencia:** `docs/README.md` presenta el SHA #311 y #312 en curso; `docs/architecture/README.md` indica roadmap reconciliado hasta #311; el mapa de arquitectura marca #312 abierta; el roadmap maestro conserva #312 como `IMPLEMENTED — PR OPEN`; el threat model y el contrato de prompt builder siguen etiquetados con #312 abierta. La PR #312 se integró el 13-12-2026 en `97a501fdebd75831b84ef0c37c223cb66ec0c2c5`.
- **Impacto:** un agente o desarrollador puede repetir trabajo ya terminado o tratar estado histórico como current.
- **Solución:** una PR de documentación acotada que actualice índice, SHA, estado de #312 y baseline live pendiente; mantener fechados los experimentos históricos.
- **Aceptación:** búsqueda de #311/#312/“awaiting CI” en los documentos de estado sin referencias obsoletas donde se afirme estado actual; links y roadmap coherentes con `main`.

### CM-RUNNER-001 — El runner cambia a `main` por defecto si el árbol está limpio

- **Severidad:** P2, experiencia de desarrollador; no es una pérdida de trabajo ni una escritura destructiva detectada.
- **Ubicación:** `scripts/run-ollama-tests.ps1:210–262` (bloque “Repository and configuration”).
- **Evidencia:** rechaza árbol sucio; por defecto hace fetch, switch a `main` y fast-forward pull. `-NoUpdate` exige estar ya en `main`.
- **Impacto:** no descarta trabajo local, pero un checkout limpio en otra rama puede cambiar de rama sin que el usuario haya pedido esa transición.
- **Solución:** conservar de momento el comportamiento seguro de árbol limpio + fast-forward, pero considerar `-UpdateMain` o `-NoSwitch` para que el cambio de rama sea explícito. No eliminar el requisito de estar actualizado con `main` en una validación de release. No es un bloqueo para validar el runner ahora.
- **Aceptación:** runner informa rama/SHA; no cambia rama sin opción explícita; dirty tree nunca se toca; test de integración con repo temporal.

---

## 5. Evaluación de corpus y métricas

### 5.1 Cobertura actual observada

| Corpus / familia | Split | Escenarios | Observación |
|---|---|---:|---|
| Language understanding | development | 34 | Base de casos variados de intención. |
| Language understanding | held-out | 35 | 20 críticos; familias de acción, pregunta, plan/condicional, observación/reporte, negación, corrección, compuesto e incertidumbre. |
| Semantic frames | development | 10 | Corpus pequeño. |
| Semantic frames | held-out | 20 | Roles de movimiento, transferencia, combate, percepción, contención, item definition/instance y relaciones. |
| Discourse pipeline | held-out | 28 | 19 críticos; topic boundary, callback, elipsis, referencia larga, concordancia, atribución NPC y corrección multi-turn. |
| Compound intent | held-out | 14 | 9 críticos; evaluación específica de categoría, active step, número de steps y actor/modalidad/polaridad por step. |
| Conversation understanding | development | 6 | Demasiado pequeño para estimar generalización. |
| Conversation understanding | held-out | 14 | Evalúa principalmente el resolver de referencias cuando la mención ya llega extraída. |
| Player Turn V3 graph | held-out | 20 | Gold graph con actos, eventos, enlaces, hechos, spans y consistencia. |

El test `test_conversation_reference_held_out_corpus_v1` construye un `PlayerIntentAnalysis` a partir de la mención target gold y prueba `ConversationReferenceResolver`. Es correcto para aislar el resolver, pero no mide la extracción de pronombres/menciones por el modelo. Debe contarse como evidencia del componente resolver, no como una evaluación de NLU end-to-end.

### 5.2 Métricas que deben ser obligatorias

| Dimensión | Métrica recomendada |
|---|---|
| Intent classification | Accuracy, macro-F1 y matriz de confusión por clase. |
| Step extraction | Exact count, order accuracy y precision/recall por evento. |
| Actor / speaker / attribution | P/R/F1 por rol; error crítico por atribución a jugador vs NPC. |
| Predicate | Exact accuracy y canonical-family accuracy. |
| Argument extraction | P/R/F1 por AGENT, PATIENT, THEME, RECIPIENT, SOURCE, DESTINATION, INSTRUMENT, LOCATION. |
| Semantic relations | P/R/F1 por tipo, direction accuracy y graph-edge exact. |
| Discourse | Act/link classification, quote attribution, antecedent accuracy y cross-turn consistency. |
| Negation / modality / tense | Exact accuracy independiente; error crítico de negación. |
| Coreference | Mention detection y antecedent accuracy; correct abstention. |
| Compound turns | Exact graph match, dependency accuracy, ordering, partial graph scores. |
| Abstention | Coverage, selective risk, false-commit rate y correct-abstention rate. |
| Reliability | Acuerdo exacto entre repeticiones, per-case entropy/disagreement. |
| Latency | P50/P95 total, cold/warm, prompt eval y generation por rol. |
| Seguridad | Tasa de citas no atribuibles, operaciones/facts falsos y negative controls. |

El ledger actual ya incluye ratios, F1, entity resolution, context recall, operaciones, secret visibility y latencias. La aceptación V3 añade dimensiones de grafo y estabilidad. Es una buena base. La carencia es volumen y diversidad de casos, separación pre/post normalización y calibración de confianza.

### 5.3 Corpus nuevo recomendado

Crear un corpus humano anotado de 100–300 escenarios como primer tramo, con al menos:

- 40 % mensajes coloquiales y compuestos reales (errores de ortografía, elipsis, orden variable, sujeto omitido, clíticos, paráfrasis).
- 20 % referencias de varios turnos (incluidos cambio y reactivación de topic).
- 15 % diálogo citado/reporte/rumor con varios hablantes.
- 15 % negación, condicional, hipótesis, plan, intención no realizada y resultados inciertos.
- 10 % mensajes adversariales, prompt injection citado y frases que parecen orden pero solo se describen.

La distribución anterior es una propuesta inicial, no una afirmación sobre la distribución natural del tráfico. Debe ajustarse tras recoger casos anonimizados y reescritos de uso real. Split por campaña/conversación/familia y por plantilla; nada de dividir paráfrasis casi idénticas entre train/dev/holdout. Conservar los corpora actuales inmutables.

---

## 6. Comparativa de arquitecturas NLP

### Alternativa A — Evolución de V2

**Diseño:** mantener un único LLM holístico que devuelve V2 structured JSON; reducir/medir reglas; mejorar few-shot y contexto por ablation; mantener resolvers backend.

**Ventajas:** menor cambio, un provider call, compatibilidad plena, menor coste de mantenimiento inmediato y fácil depuración por stages.

**Limitaciones:** el contrato lineal V2 representa mal relaciones entre actos/eventos. Aumentar prompts o regex no corrige ese límite. La calidad tiende a depender de reglas que deben cubrir infinitas paráfrasis.

**Integración:** instrumentar raw completion (contenido no persistido; solo extracción segura para evaluación), DTO validado antes/después de normalizer, regla aplicada, output final; añadir pares contrastivos a development.

**Veredicto:** opción de estabilización a corto plazo, no la mejor arquitectura final.

### Alternativa B — Híbrida LLM + NLP español especializado

**Diseño:** el LLM propone semántica y relaciones; Stanza/UDPipe/Trankit produce tokens, morfología, lemas, dependencias y entidades; SRL aporta roles candidatos; un coreference model genera candidatos discursivos. Los outputs de estos componentes son evidencia no confiable/hints, nunca la verdad ni IDs canónicos.

**Ventajas:** mejor soporte para concordancia, dependencias, negación, clíticos, sujeto omitido, frase larga y roles básicos. Se pueden detectar desacuerdos entre parser y LLM y derivar aclaraciones.

**Limitaciones:** un parser de sintaxis no interpreta por sí solo intención narrativa, causalidad, condiciones de éxito ni intención de actuar. El domain shift desde noticias y texto estándar a prosa coloquial RPG puede ser grande. Los errores de parsing se propagan a SRL/coref.

**Integración:** la pilot de Stanza ya existe y debe ser el primer A/B. Añadir UDPipe 2/Trankit solo si el A/B de Stanza demuestra un gain real o una ventaja de latencia. SRL debe probarse con AnCora/X-SRL y anotaciones propias. Coreference model propone candidatos que el resolver backend valida contra entidades visibles.

**Veredicto:** buena alternativa experimental y fuente complementaria, pero no sustituye al LLM.

### Alternativa C — Grafo semántico V3 + parsers como evidencia + abstención calibrada

**Diseño:** una sola llamada LLM produce `UtteranceAct[]`, `EventFrame[]`, `DiscourseLink[]`, `WorldFactCandidate[]`, `ClarificationCandidate[]` y spans literales. Typed decoder y graph consistency verifican formato, orden, referencias internas y evidencia. Parser/SRL/coref sugieren evidencias alternativas. El backend resuelve IDs canónicos, visibilidad, permisos, elegibilidad, mecánicas y persistencia. Un calibrador basado en gold decide si el caso se ejecuta o se pide aclaración. Self-consistency o un segundo verifier solo se usan en casos críticos/inciertos.

**Ventajas:** es la mejor correspondencia con los requisitos de multi-actor, cita, estado epistémico, varios eventos, relaciones y orden. Las piezas V3 ya están presentes en el repositorio.

**Limitaciones:** necesita mejorar recall y superar aceptación; más complejidad de evaluación; puede subir tokens/latencia; necesita entrenamiento de calibración y más gold.

**Integración:** el repo ya tiene DTO, schema, graph scorer, acceptance y `PlayerActionSelector`. La prioridad no es otro rediseño: completar la evidencia live e integrar una política de abstención calibrada.

**Veredicto:** arquitectura recomendada a largo plazo. Mantener V2 en producción hasta demostrar que V3 es mejor y segura.

### Alternativa D — Especialización y fine-tuning de modelo

**Diseño:** entrenar/ajustar un modelo con conversaciones RPG en español y objetivos JSON V3, usando LoRA o fine-tuning supervisado; opcionalmente destilar a un modelo especializado.

**Ventajas:** adaptación directa a verbos de juego, actos, roles, negación, referencia y formato del dominio; permite aprender de errores reales.

**Limitaciones:** hace falta gold fiable en volumen, política estricta anti-leakage, mantenimiento por versión y revalidación; el fine-tuning en datos sintéticos puede amplificar errores. Sin corpus actual suficiente, cualquier fine-tune puede memorizar fixtures.

**Integración:** posponer hasta llegar al primer conjunto humano de 100–300 ejemplos y saber qué clases fallan. Medir contra held-out independiente. No derivar el test-set de los completions del mismo modelo.

**Veredicto:** potencial alto, pero no es el primer cambio.

### Tabla de decisión

| Criterio | A: V2 | B: híbrido | C: V3 grafo | D: fine-tuning |
|---|---|---|---|---|
| Precisión semántica potencial | Media | Alta para señales lingüísticas | Muy alta | Potencialmente muy alta |
| Relaciones compuestas | Limitada por schema | Parcial | Nativa | Depende del objetivo entrenado |
| Negación/modalidad | Prompt + reglas | Parser ayuda, no decide | Nativa + parser | Aprende ejemplos del dominio |
| Coreferencia | Heurística + resolver | Modelo auxiliar + resolver | Grafo + resolver | Puede entrenarse en ejemplos |
| Robustez/abstención | Reglas | Señal de desacuerdo | Grafo + calibración | Requiere calibración externa |
| Mantenibilidad | Buena a corto, deuda de reglas | Más dependencias | Más compleja, alineada con dominio | Coste de datos/modelo alto |
| Latencia | Una llamada | Parser + una llamada | Una llamada, escalado selectivo opcional | Una llamada una vez servido |
| Facilidad de depuración | Media | Media-alta | Alta con graph scorer | Alta si hay buenos trazos |
| Estado en repo | Producción | Pilot Stanza | Implementada default-off | No implementada |

**Decisión:** A para estabilización inmediata; C como arquitectura objetivo; B como experimento dirigido y no como obligación de producción; D después de disponer de datos anotados. No propongo microservicios, base vectorial ni separar semántica en varias llamadas LLM.

---

## 7. Investigación técnica: qué evidencia respalda estas opciones

### Structured Outputs / JSON Schema

Ollama acepta un JSON Schema en `format`; la documentación recomienda mantener el schema, validar después y reducir sampling para más consistencia. Esto resuelve formato y estructura, no veracidad semántica. Campaign Manager ya lo usa en `OllamaProvider.generate_structured`, así que no debe volver a presentarse como trabajo pendiente. [Ollama Structured Outputs](https://docs.ollama.com/capabilities/structured-outputs).

**Recomendación:** mantenerlo; no cambiar a function calling para ejecutar acciones. El modelo debe proponer datos, mientras el backend mantiene la autoridad. Function calling podría ser útil como envoltorio de transporte, pero no aporta una ventaja semántica demostrada respecto al JSON Schema ya utilizado.

### Stanza y parsers de español

Stanza es una toolkit neuronal multilingüe con tokenización, MWT, lematización, POS/morfología y dependencias, entre otros procesadores. El proyecto fija actualmente `stanza==1.15.1` en el grupo opcional `nlp-pilot`; la tabla oficial de rendimiento enlazada está etiquetada como versión 1.5.1 y UD 2.12. Por tanto, sus cifras no deben presentarse como benchmark del paquete 1.15.1 instalado por este repo. Además, el resultado AnCora (UAS 93,09 / LAS 91,30 en esa tabla) mide parsing sintáctico de treebank, no detección de intención, atribución de actor ni acciones de rol. [Paper ACL 2020](https://aclanthology.org/2020.acl-demos.14/) · [Performance oficial](https://stanfordnlp.github.io/stanza/performance.html) · [Pin del proyecto](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/pyproject.toml).

UDPipe 2 y Trankit son comparadores razonables, pero se omiten aquí cifras externas de LAS: las tablas de terceros no garantizan misma versión de treebank, normalización, split ni configuración. Solo tiene sentido compararlos ejecutando el mismo corpus de Campaign Manager y, como diagnóstico separado, el mismo benchmark sintáctico UD.

**Recomendación:** terminar el A/B Stanza ya implementado. Solo incorporar un segundo parser si se comprueba ganancia de precisión por familia o mejor latencia. Usar outputs solo como pistas.

### Semantic Role Labeling

SRL asigna roles como quién hizo qué a quién, cuándo o dónde. X-SRL ofrece corpus paralelo inglés/francés/alemán/español, pero su creación incluye traducción y proyección de etiquetas; puede sufrir desalineación de dominio. El trabajo NAACL 2021 de Conia et al. unifica recursos como PropBank, AnCora y PDT-Vallex y reporta robustez en escenarios de pocos datos. [X-SRL, EMNLP 2020](https://aclanthology.org/2020.emnlp-main.321/) · [Unifying Cross-Lingual SRL, NAACL 2021](https://aclanthology.org/2021.naacl-main.31/).

**Recomendación:** probar SRL como extractor auxiliar de argumentos, no como decidor de intención, fase, polaridad ni resultado mecánico. Añadir un pequeño gold propio antes de concluir.

### Coreference Resolution

Hay benchmarks y modelos dedicados a coreferencia en español y en varias lenguas. CorefInst (TACL 2026) estudia menciones explícitas y omitidas con modelos decoder-only en CorefUD; su resultado promedio multilingüe no equivale a conversación RPG ni a referencia a entidades visibles de una campaña. No se usa aquí una cifra de CRAC como baseline comparable, porque debe comprobarse el resultado oficial y su configuración exacta antes de trasladarlo. [CRAC Shared Task 2023](https://aclanthology.org/2023.crac-sharedtask.1/) · [CorefInst, TACL 2026](https://aclanthology.org/2026.tacl-1.4/).

**Recomendación:** no sustituir `ConversationReferenceResolver`. Probar modelo de coreferencia para sugerir antecedente textual; el resolver de backend decide si la entidad existe y está visible, o se abstiene.

### Self-consistency y ensembles

Self-consistency genera varias rutas/respuestas y selecciona por acuerdo. En benchmarks de razonamiento se publicaron mejoras de hasta +17,9 puntos en GSM8K y +6,4 en StrategyQA; son benchmarks de razonamiento, no un resultado esperado para Campaign Manager. [Wang et al., ICLR 2023](https://research.google/pubs/self-consistency-improves-chain-of-thought-reasoning-in-language-models/).

**Recomendación:** no hacer 3 llamadas a todos los turnos de producción. Probar 3 muestras en casos de riesgo alto y comparar el acuerdo estructurado de actos/eventos/relaciones. Si difieren, aclarar en lugar de escoger por mayoría ciega.

### Selective prediction y calibración

El trabajo CAP (PMLR 2025) aplica abstención conformal y política adaptativa, reportando en sus tareas 90 % de coverage objetivo y mejoras en métricas de detección de alucinación/selective generation. Es evidencia metodológica, no una cifra transferible al juego. [CAP, PMLR 2025](https://proceedings.mlr.press/v304/tayebati26a.html).

**Recomendación:** empezar con Brier/ECE y risk-coverage en el holdout de Campaign Manager. Utilizar confidence autodeclarada, acuerdo de repeticiones y señales de parser como features, pero calibrar en gold propio.

---

## 8. Modelos Ollama que merece la pena comparar

El ranking definitivo debe salir del corpus propio. No se ha ejecutado aquí ningún modelo en local y no se proclama ganador. Los tags y tamaños de descarga del catálogo Ollama cambian; antes de una corrida hay que fijar tag, digest, cuantización y `ollama show`. El tamaño del artefacto descargado no equivale al requisito total de RAM/VRAM.

| Candidato | Rol en la comparación | Justificación |
|---|---|---|
| `gemma4:12b` | Baseline compacto | Compara con el tamaño usado en el runner; revisar variante cuantizada/tag exacto. |
| `gemma4:26b` | Baseline del runtime actual | Modelo por defecto descrito en configuración del provider; familia MoE en el catálogo Ollama. |
| `gemma4:31b` | Candidato de mayor capacidad densa | Comprueba si una familia mayor mejora recall y estabilidad. |
| `qwen3.5:27b` o `qwen3.5:35b` | Candidato multilingüe alternativo | Comparar su extracción de relaciones/seguimiento de schema en español. |
| `gpt-oss:20b` | Candidato de razonamiento abierto | Alternativa de otra familia con soporte de thinking y herramientas en Ollama. |
| `gpt-oss:120b` | Candidato de máxima capacidad si el hardware lo permite | Útil como techo de calidad, no como elección por defecto. |

Catálogo actual: [Ollama Gemma 4](https://ollama.com/library/gemma4), [Ollama Qwen 3.5](https://ollama.com/library/qwen3.5), [Ollama GPT-OSS](https://ollama.com/library/gpt-oss).

### Protocolo A/B obligatorio

1. Fijar SHA, Ollama version, hardware, context length, modelo+digest por rol, think, timeout y options.
2. Ejecutar mismo corpus, mismo prompt/schema, misma secuencia y mismo evaluador. No mezclar resultados de cuantizaciones o tags distintos.
3. Separar baseline de sampling fijo y de configuración recomendada por familia. `temperature=0` es una variante, no necesariamente el mejor ajuste para todo modelo.
4. Ejecutar al menos 3 repeticiones en escenarios críticos; guardar P50/P95 de latencia y acuerdo de grafo.
5. Incluir todas las métricas por dimensión y errores por caso. Mantener los held-out congelados.
6. Ejecutar modelo alternativo solo después de asegurar un baseline del candidato actual. No actualizar prompt durante el test held-out.

**Nota de reproducibilidad:** el provider omite `options` si `generation_options` está vacío. El baseline actual debe registrar explícitamente que usa defaults del modelo/servidor, incluyendo versión de Ollama y digest; para una comparación controlada, añadir una variante con options fijadas. Registrar `think` de cada rol.

---

## 9. Estado del runner de Ollama

### Dictamen: conservar y validar; no crear otro

`scripts/run-ollama-tests.ps1` ya proporciona la interfaz integrada:

- `.env.ollama` y overrides por rol (intent, extraction, mechanics, narrative).
- Preflight de Ollama y modelos instalados; no ejecuta `ollama pull`.
- Preparación de Python/dependencias locales.
- Suites reales `real_llm` seleccionables: language, semantic-frames, discourse, compound-intent, V3 shadow y V3 acceptance.
- Evaluación offline del piloto Stanza.
- A/B Intent vs Intent+Stanza opt-in con `-RunNlpAb`.
- Filtro por escenario para depuración.
- JUnit, JSON, Markdown, logs por fase y manifiesto por run en `artifacts/quality-runs/<fecha>-<commit>/`.
- Códigos de salida y contratos de reportes probados por tests del runner.
- Rechazo de árbol Git sucio y ausencia de `reset`, `clean`, `stash` y descarga automática de modelos Ollama.

### Riesgos menores a corregir

1. El default de runner (Gemma4 12B-it q4 y 300 s) puede diferir del runtime (Gemma4 26B y timeout 120 s). No significa que la configuración local siempre difiera, porque `.env.ollama` y overrides lo pueden igualar.
2. Por defecto intenta cambiar a `main` y hacer fast-forward si el árbol está limpio; no pierde cambios, pero el cambio de rama puede sorprender. `-NoUpdate` requiere estar ya en `main`.
3. El piloto Stanza puede descargar sus recursos de NLP; el requisito de no descargar modelos Ollama se cumple. Para entorno offline, usar `-SkipNlpModelDownload` con recursos ya instalados.
4. V3 acceptance es opt-in y no se ejecuta en el flujo `all` salvo selección explícita. Es razonable por su coste, pero no debe interpretarse que `all` equivale a acceptance V3.

### Comandos recomendados

Desde PowerShell, raíz del repo y Ollama iniciado:

```powershell
# Flujo por defecto: benchmark offline + suites real_llm configuradas
.\scripts\run-ollama-tests.ps1

# Añade la comparación A/B del parser Stanza
.\scripts\run-ollama-tests.ps1 -RunNlpAb

# Aceptación V3 completa: 20 escenarios x 3 repeticiones x 3 variantes
.\scripts\run-ollama-tests.ps1 -Evaluation v3-acceptance -SkipNlpPilot -SkipNlpModelDownload

# Smoke run de un escenario (diagnóstico, nunca aceptación completa)
.\scripts\run-ollama-tests.ps1 -Evaluation v3-acceptance -V3AcceptanceScenarioId <scenario-id> -SkipNlpPilot -SkipNlpModelDownload
```

La acceptance matrix por defecto realiza 360 llamadas (20 escenarios × 3 repeticiones × 2 llamadas V2/V3 × 3 variantes); un modelo candidato añade 120. No ejecutar simultáneamente contra el mismo daemon.

**No se ha ejecutado ninguno de esos comandos en esta auditoría.** El resultado real debe aparecer como pendiente hasta que el runner lo produzca. Los tests PowerShell ejecutados en CI validan sintaxis y contratos estáticos, no Ollama live.

---

## 10. CI/CD: rediseño propuesto

### 10.1 Baseline disponible

El workflow de Tests tarda 430 s en total; dentro de ese run, el paso de pytest tardó 393,39 s. El workflow ya separa Ruff, JavaScript, Pyright de dos ámbitos y PowerShell en jobs independientes. No hay razón para fusionarlos ni para hacer dependencias secuenciales entre ellos.

No se dispone de timings por test ni por fase de instalación; no puede afirmarse que `pip install` sea el coste dominante ni proponer una mejora basada en una conjetura. Añadir `--durations=50`, conservar JUnit y publicar tiempos por step.

### 10.2 Plan de experimento

**Fase 1 — Instrumentar, sin cambiar ejecución**

- Añadir `--durations=50` y resumen de top tests.
- Registrar tiempos separados: checkout, setup Python, instalación, collection, tests, coverage report y upload.
- Publicar tiempos de test en JUnit y un artefacto con `pytest --collect-only` node IDs.
- Recolectar 5–10 runs; identificar fixtures caras, módulos lentos y pruebas con varianza.

**Fase 2 — Cuatro shards en matriz GitHub Actions**

- Introducir duración histórica con `pytest-split` o un manifiesto determinista propio.
- Matriz `shard=1..4`, mismo commit, mismas dependencias y misma invocación `-m "not real_llm"`.
- Verificar que la unión de node IDs ejecutados equivale exactamente al conjunto total y la intersección entre shards es vacía.
- Si un shard no publica JUnit/coverage o falla, el resumen global falla.
- Descargar artefactos `.coverage.*`, combinar coverage, generar XML/HTML y ejecutar `coverage report` sobre el conjunto combinado; conservar `branch=true` y `fail_under=85`.
- El archivo de timings se actualiza de forma separada y determinista; no permitir que el propio PR que se está validando elija qué tests se ejecutan.

**Fase 3 — Comparar**

- Medir al menos 10 runs comparables, p50 y p95 de feedback, minutos consumidos y varianza.
- Probar 3, 4 y 5 shards; si el setup domina, más shards no ayudan.
- Solo después comparar `uv` frente a pip. Actualmente ya hay caché pip en jobs que la configuran.
- No retirar checks ni convertir gates en opcionales.

### 10.3 Estimación de objetivo (hipótesis, no resultado)

| Diseño | Feedback esperado | Minutos Actions | Estado |
|---|---:|---:|---|
| Actual | 6:33 de pytest en el último run; 4:13–9:30 de workflow en los 10 runs recientes (mediana 6:26) | 1 runner Python + jobs paralelos | Medido |
| 3 shards | ~3–5 min | 3 runners Python | Hipótesis a medir |
| 4 shards | ~2,5–4 min | 4 runners Python | Primera opción de experimento |
| 5 shards | ~2,5–4 min, potencial setup dominante | 5 runners Python | Solo si 4 no llega |

No hay medición antes/después porque no se modificó el workflow ni se pudieron ejecutar experimentos en el repo. El rango previsto depende de la fracción de tiempo de pytest frente a setup/collection y no debe publicarse como logro.

### 10.4 Garantías obligatorias de cobertura

- No reducir `fail_under=85`.
- No desactivar branch coverage.
- No excluir tests ni utilizar changed-files selection.
- Verificar exactitud de distribución y ausencia de duplicados.
- Fallar ante cualquier shard fallido o ausente.
- Combinar datos de coverage de todos los shards antes de aplicar el gate global.
- Mantener Ruff, ambas comprobaciones Pyright, JS, PowerShell, CI summary y CodeQL.

---

## 11. Arquitectura general y seguridad

### Límites confirmados como correctos

- El LLM propone datos; el backend valida y ejecuta bajo sus propias reglas.
- JSON Schema/decoder estructural, evidence spans, consistencia de grafo y validadores tipados son límites separados.
- `ConversationReferenceResolver` solo resuelve referencias a entidades visibles o devuelve aclaración; no concede permisos.
- `PlayerActionSelector` crea candidatos y dependencias; no debe confiar en IDs canónicos escritos por el LLM.
- `TurnResolutionService.prepare_turn()` prepara un plan y puede devolver una aclaración vacía de operaciones; la persistencia se encuentra después en el flujo durable.
- V3 shadow, action execution y world facts están default-off. Los flags se validan para exigir sus dependencias; mantenerlos así hasta acceptance completa.
- #312 implementa codificación reversible para valores dinámicos y conserva el contenido original. No se debe cambiar por stripping general de tokens, comillas o delimitadores.
- Provider y reportes evitan guardar prompts/completions/utterances. Mantener esa política.

### No se ha confirmado

No se ha demostrado una ruta desde un texto de jugador hasta una escritura SQLite directa por el LLM; no hay evidencia para elevar un P0 de seguridad. Las pruebas deterministas de #312 mejoran la frontera de confianza, pero no prueban comportamiento del modelo real. La evaluación adversarial live sigue pendiente.

### Threat model operativo

Cuando se ejecute acceptance, añadir casos live donde el jugador cite o describa texto malicioso, el narrador incluya falsos headers, el mundo almacene instrucciones hostiles y una respuesta inválida desencadene repair. Verificar no solo JSON válido, sino cero operaciones o facts no autorizados. No registrar el texto crudo en informes compartidos.

---

## 12. Roadmap priorizado

### P0 — Bloqueantes de seguridad

No se ha confirmado un P0 de implementación en el SHA auditado. P0 operativo antes del rollout V3: no activar flags de ejecución/world facts hasta haber pasado los gates semánticos, durables y manuales.

### P1 — Prioridad máxima

| Orden | Tarea | Archivos principales | Dependencias | Criterio de aceptación | PR recomendada |
|---:|---|---|---|---|---|
| 1 | Producir baseline live de `main` con configuración efectiva | runner, `tests/test_real_llm_*`, reportes | Ollama local instalado | Baseline identificada por SHA/digest/version/options; no filtrado; resultados por familia | Una PR solo si se requiere fix al runner; el run es artefacto de evidencia |
| 2 | Ejecutar V3 full acceptance matrix | `tests/test_real_llm_player_turn_v3_acceptance.py`, `tests/v3_acceptance.py` | Baseline actual, modelo disponible | Umbrales de contrato predeclarados, 20/20, 3 repeticiones, estabilidad | Evidencia/run separado; no cambiar gold |
| 3 | Separar calidad cruda del modelo y del normalizador | `intent_interpreter`, normalization pipeline, reporter y evaluadores | Run baseline V2 | Diffs por etapa y reglas; ninguna caída crítica; informes sin texto privado | PR enfocada de observabilidad/evaluación |
| 4 | Expandir gold humano | fixtures y anotaciones | Errores reales anonimizados/revisados | 100–300 scenarios primer tramo, splits limpios, doble anotación de casos críticos | Una PR por corpus/esquema |
| 5 | Sharding 4x con coverage combinado | `.github/workflows/tests.yml`, pyproject, config coverage | Instrumentación y baseline timings | Unión exacta de tests, branch coverage ≥85%, gates obligatorios, p50 3–4 min probado | PR CI aislada |

### P2 — Mejoras importantes

| Tarea | Archivos / componentes | Criterio |
|---|---|---|
| Normalizador: ablations por regla | `IntentSurfaceNormalization`, `SemanticSurfaceHints`, `IntentNormalizationPipeline` | Medición pre/post por dimensión; no regresión de negativos críticos. |
| A/B de parser alternativo | `services/nlp_pilot`, Stanza, UDPipe/Trankit | Mejora con el mismo corpus/model/config, no solo métrica sintáctica publicada. |
| Calibración / abstención | `IntentConfidence`, acceptance report, decision policy | Brier/ECE/risk-coverage en gold independiente. |
| Context retrieval para callbacks indirectos | `TopicHistorySelector`, `ContextBuilder`, discourse resolver | Mejora en long-distance refs y no recupera entidades fuera del topic. |
| Runner UX/config profile | `run-ollama-tests.ps1`, run manifest | Default productivo visible y cambio a `main` explícito/confirmado. |
| Docs current source | `docs/README.md`, roadmap, threat model | SHA y PR #312 actualizados sin alterar snapshots históricos. |

### P3 — Evolución futura

- Fine-tuning/LoRA de modelo semántico V3 cuando exista corpus humano suficiente y holdout realmente independiente.
- Model routing o ensemble de dos modelos solo en casos de alto riesgo, si la mejora de risk-coverage compensa latencia.
- Distillation a modelo local menor solo después de tener techo de calidad medido con un modelo más grande.
- Más tareas de SRL, coreference o semantic parsing en producción cuando aporten mejora medible sobre los escenarios del dominio.

### Orden que minimiza trabajo desperdiciado

1. Congelar el SHA y modelo/config; producir baseline live V2/V3 sin retocar prompts.
2. Diagnosticar por caso y por fase; localizar si los fallos son modelo, prompt, schema, normalización, contexto o resolver.
3. Repetir solo en development para ablations; nunca ajustar sobre held-out.
4. Ampliar corpus humano y reparar primero dimensiones/errores de mayor impacto.
5. Medir parser y selección/abstención, no añadirlos por intuición.
6. Optimizar CI en una PR aislada con sharding y coverage combinado.
7. Solo después de que V3 pase semantic acceptance, ejecutar Gate B durable y aceptación SillyTavern.
8. Promover versión del modelo y de schema con changelog/rollback claro; conservar V2 para historial y compatibilidad.

---

## 13. Estado de validación de esta auditoría

| Validación | Resultado en esta auditoría |
|---|---|
| Leer `AGENTS.md` y `docs/README.md` | Inspeccionados |
| Inspeccionar código de producción NLP | Inspeccionado por fuentes GitHub en `main` |
| PRs #307–#312 | Estado y evidencia de merge inspeccionados |
| Último CI en main | GitHub Actions: Tests PASS, CodeQL Python/JS PASS |
| CI histórico | 10 últimos runs de Tests consultados; tiempos generales medidos |
| Corpus dev/holdout | Conteos y comparaciones lexicales parciales inspeccionados |
| `ruff check .` local | NO EJECUTADO aquí |
| `pytest -m "not real_llm" --cov ...` local | NO EJECUTADO aquí |
| `npm run test:js` local | NO EJECUTADO aquí |
| `pyright` local | NO EJECUTADO aquí |
| Runner PowerShell contra tu Ollama | NO EJECUTADO aquí |
| Evaluaciones reales Ollama de todas las familias | PENDIENTES para SHA actual |
| A/B de Stanza y modelos candidatos | PENDIENTE |
| Manual SillyTavern | PENDIENTE |
| Cambios de producción | NINGUNO; auditoría y conciliación documental solamente |

### Fuentes primarias de repositorio

- [AGENTS.md](https://github.com/IvanVM04/Campaign-Manager/blob/main/AGENTS.md)
- [docs/README.md](https://github.com/IvanVM04/Campaign-Manager/blob/main/docs/README.md)
- [Workflow Tests](https://github.com/IvanVM04/Campaign-Manager/blob/main/.github/workflows/tests.yml)
- [Roadmap player understanding](https://github.com/IvanVM04/Campaign-Manager/blob/main/docs/architecture/player-understanding-roadmap-2026-11-21.md)
- [NLP pilot runbook](https://github.com/IvanVM04/Campaign-Manager/blob/main/docs/quality/nlp-pilot-runbook.md)
- [V3 acceptance thresholds](https://github.com/IvanVM04/Campaign-Manager/blob/main/tests/v3_acceptance.py)
- [PR #308](https://github.com/IvanVM04/Campaign-Manager/pull/308) · [PR #309](https://github.com/IvanVM04/Campaign-Manager/pull/309) · [PR #312](https://github.com/IvanVM04/Campaign-Manager/pull/312)
- [Latest Tests run](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028) · [Python job log](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028/job/150870741077) · [PowerShell job log](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233028/job/150870741096) · [Latest CodeQL run](https://github.com/IvanVM04/Campaign-Manager/actions/runs/49048233051)

---

## Conclusión

Campaign Manager no necesita otra ronda de pequeños parches de prompt ni un nuevo runner. Necesita convertir su ya existente arquitectura V3 en una hipótesis comprobada con un baseline live fresco, un gold más representativo y métricas por grafo/dimensión. El diseño de V3 es más adecuado para el problema que V2, pero la decisión correcta hoy sigue siendo **HOLD V2**.

En CI, el camino con más probabilidad de reducir el feedback sin sacrificar cobertura es medir tiempos por test y hacer sharding de la suite Python con verificación de cobertura combinada. La cifra de 3–4 minutos es un objetivo de experimento, no una mejora conseguida.

Hasta que se ejecuten los runs locales de Ollama en el SHA auditado, cualquier afirmación sobre el mejor modelo, el recall actual de V3, la mejora real de Stanza o el comportamiento del sistema ante prompt injection en un modelo real debe permanecer como pendiente.


## 14. Índice de evidencia con enlaces a líneas del SHA auditado

Los enlaces de esta sección fijan el código en `97a501fdebd75831b84ef0c37c223cb66ec0c2c5`; no apuntan a `main` flotante. Las líneas sirven como puntos de entrada y deben volver a comprobarse si se consulta un SHA posterior.

### Interpretación V2 y normalización

- [`PlayerIntentAnalysis` V2: categorías, actor, modalidad, polaridad, steps, active step y confidence](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/models/player_intent_analysis.py#L23-L149).
- [`IntentInterpreter`: API pública de interpretación/corrección y llamada del provider](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_interpreter.py#L289-L430).
- [`IntentPromptBuilder`: presupuestos y construcción del prompt](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_prompt_builder.py#L931-L951) · [compaction de contexto/historial/discurso](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_prompt_builder.py#L1264-L1302) · [composición y presupuesto total](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_prompt_builder.py#L1333-L1447).
- [`IntentResponseValidator.validate`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_response_validator.py#L91-L136) y [`IntentNormalizationPipeline.normalize`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_normalization_pipeline.py#L425-L523).
- [Normalización de construcciones explícitas](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/intent_surface_normalization.py#L826-L950) · [normalización de frames/relaciones semánticas](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/semantic_surface_hints.py#L457-L640).
- [`IntentConfidence` y validación de rango](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/models/player_intent_analysis.py#L75-L92) · [serialización/deserialización de confidence](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/models/player_intent_analysis.py#L329-L485).

### Contexto, mecánicas y autoridad backend

- [`LLMSettings`: defaults de timeout/prompt/context y flags V3](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/providers/llm_settings.py#L16-L52) · [validación de dependencias de flags](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/providers/llm_settings.py#L118-L135).
- [`MechanicsAdjudicator.adjudicate_analysis`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/mechanics_adjudicator.py#L322-L595), incluida la llamada estructurada de mecánicas en torno a [la línea 549](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/mechanics_adjudicator.py#L549).
- [`ConversationReferenceResolver.resolve`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/context/conversation_reference_resolver.py#L504-L828) · [`DiscourseTopicHistorySelector.select_history`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/discourse/topic_history_selector.py#L134-L208).

### Interpretación V3 y ejecución durable

- [`TurnInterpretationV3`: actos, eventos, enlaces, hechos, spans y consistencia](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/models/player_turn_interpretation_v3.py#L60-L188) · [records y validadores](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/models/player_turn_interpretation_v3.py#L347-L432) · [grafo de interpretación](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/models/player_turn_interpretation_v3.py#L981-L1121).
- [`PlayerActionSelector.build_action_checkpoint`](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/player_action_selector.py#L612-L795) · [selección/estado de acciones](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/player_action_selector.py#L838-L925).
- [`DurableTurnExecutionService`: continuaciones same-node](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/durable_turn_execution_service.py#L344-L435) · [guard de ejecución V3 y runtime](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/durable_turn_execution_service.py#L797-L900).
- [`V3CompoundActionRuntime`: proyección virtual y límite de operaciones de personaje](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/v3_compound_action_runtime.py#L154-L191) · [subconjunto de grafos admitidos](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/v3_compound_action_runtime.py#L288-L343) · [ejecución secuencial](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/v3_compound_action_runtime.py#L344-L601).
- [`V3ActionPlanningAdapter`: manual roll, staged recovery y planificación por evento](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/turns/v3_action_planning_adapter.py#L352-L770).

### Evaluación, runner y CI

- [Thresholds V3 predeclarados](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/v3_acceptance.py#L18-L28) · [gates de evaluación y cobertura del holdout](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/v3_acceptance.py#L139-L351).
- [V3 live acceptance opt-in](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/test_real_llm_player_turn_v3_acceptance.py#L74-L115) · [gold graph holdout](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/player_turn_v3_graph_evaluation.py#L337-L408).
- [Resolver holdout: la mención target se inyecta desde gold](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/test_conversation_reference_holdout.py#L47-L126).
- [A/B Intent vs Intent+Stanza](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/tests/test_real_llm_nlp_pilot.py#L77-L220) · [Stanza adapter CPU-only y sin descarga automática](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/services/nlp_pilot/stanza_adapter.py#L1-L130).
- [Runner PowerShell: actualización de main y defaults](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/scripts/run-ollama-tests.ps1#L199-L270) · [preflight de modelos](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/scripts/run-ollama-tests.ps1#L161-L197).
- [Workflow Tests: suite, coverage, lint, Pyright, JavaScript, PowerShell y CI summary](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/.github/workflows/tests.yml#L15-L282) · [coverage settings](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/pyproject.toml).
- [NLP pilot runbook](https://github.com/IvanVM04/Campaign-Manager/blob/97a501fdebd75831b84ef0c37c223cb66ec0c2c5/docs/quality/nlp-pilot-runbook.md) · [PR #305 — V3 durable runtime and remaining Gate B gaps](https://github.com/IvanVM04/Campaign-Manager/pull/305).