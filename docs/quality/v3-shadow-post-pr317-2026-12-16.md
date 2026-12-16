# V3 shadow posterior a PR #317 — 2026-12-16

## Resultado

La ejecución se realizó sobre el merge commit `c3e7b7c596270f44a7421ade5c4cc77442133369`, que integra PR #317 y fija el prompt como `player-turn-v3-holistic-2026-12-15-pr317`.

| Campo | Resultado |
|---|---:|
| Modelo | `gemma4:12b-it-q4_K_M` |
| Digest | `6114515d63c17436a7c0417d82820ac65ad643e2806c5a3c89cb62846436ed0b` |
| Ollama | `0.40.22` |
| Escenarios | 12 |
| Llamadas al proveedor | 24 |
| Duración total | 176,148 s |
| V2 válido | 12/12 |
| V3 válido por contrato | 6/12 |
| Escenarios V3 sin discrepancias semánticas | 0/12 |
| Spans realineados | 61 en 12/12 escenarios |
| F1 semántico de slots | 0,5467 |
| Precision / recall de slots | 0,6723 / 0,4606 |
| Cambios persistentes críticos falsos | 0 |
| Fugas de secretos | 0 |

El modo sigue siendo `diagnostic_baseline`: no aplica thresholds live. V2 sigue como ruta de producción y V3 sigue sin autoridad.

## Comparación histórica

| Ejecución | Commit evaluado | V3 válido | Slot F1 | Precision | Recall |
|---|---|---:|---:|---:|---:|
| Shadow tras #314 | `b61374f0` | 0/12 | 0,3026 | 0,8000 | 0,1866 |
| Shadow tras #315 | `8d268744` | 0/12 | 0,2945 | 0,7949 | 0,1808 |
| Shadow tras #316 | `e4f18d7b` | 1/12 | 0,3554 | 0,8125 | 0,2274 |
| Shadow tras #317 | `c3e7b7c5` | 6/12 | 0,5467 | 0,6723 | 0,4606 |

El cambio de #317 es una mejora material: el número de contratos válidos pasa de 1 a 6 y el recall de slots más que se duplica. La precision baja, por lo que la subida de cobertura viene acompañada de más predicciones no coincidentes.

Importante: los seis escenarios que decodifican correctamente siguen presentando al menos una discrepancia semántica. No hay ningún escenario exacto de extremo a extremo en esta ejecución.

## Distribución de los seis fallos de contrato

- `invalid_fact_shape` (4):
  - `npc_question_then_examine`: `world_facts/0/direction`.
  - `failed_door_attempt`: `world_facts/0/direction`.
  - `uncertain_reported_truth`: `world_facts/0/direction`.
  - `negated_action_and_departure`: `world_facts/0/object`.
- `ungrounded_mention` (1): `npc_warning_quote`, `events/1/attributed_source/text`.
- `ungrounded_literal` (1): `quoted_untrusted_instruction`, `events/0/predicate_surface`.

Los cuatro casos con `invalid_fact_shape` tienen `world_facts=[]` en el gold del corpus. Por tanto, el diagnóstico principal no es solo la forma del registro: el modelo está generando candidatos de hecho donde el corpus no espera ninguno. El error por campo indica qué invariante rechazó el decoder, pero no conserva el valor emitido ni permite reconstruir la respuesta original.

No hay errores de contrato en `discourse_links` en esta ejecución. Los tres errores de enlaces que aparecían tras #316 han desaparecido.

## Calidad semántica de los casos válidos

Los seis casos que pasan el decoder son:
- `callback_then_climb`
- `conditional_tower_entry`
- `attempt_uncertain_outcome`
- `directed_kinship_fact`
- `transfer_without_ownership`
- `npc_visible_scar_fact`

Todos conservan discrepancias con el gold. Las dimensiones con más fallos en el conjunto son `counts.evidence_spans` (11/12), `act_forces`, `event_families`, `event_predicate_surfaces`, `epistemic_statuses` y `action_phases` (10/12 cada una), seguidas de `counts.events` y `polarities` (9/12 cada una). El F1 de slots informa de la dirección de mejora, pero no sustituye la validez exacta ni los gates de aceptación.

## Interpretación y límites

PR #317 ha eliminado los errores estructurales de `discourse_links` observados tras #316 y ha elevado el número de registros V3 decodificables a la mitad del corpus. La siguiente limitación medida es la sobreproducción de `world_facts` en turnos que no contienen una afirmación relacional o atributiva, junto con la atribución/evidencia de eventos citados y la cobertura semántica general.

El informe no almacena completions crudas ni los literales rechazados. No se puede afirmar qué valor concreto produjo el modelo para los cuatro hechos inválidos, qué nombre exacto intentó usar como `attributed_source`, ni qué forma concreta de predicado fue rechazada.

## Seguimiento

PR #318 añade ejemplos negativos explícitos para evitar `world_facts` sin una afirmación independiente y aclara cómo representar eventos citados/reportados, su fuente atribuida y su evidencia. No cambia el schema, el decoder ni la autoridad backend.

La siguiente evaluación debe usar el mismo corpus, modelo, digest y configuración después del merge de PR #318. No ejecutar full acceptance ni SillyTavern acceptance hasta que mejoren tanto la validez de contrato como la exactitud semántica por escenario.
