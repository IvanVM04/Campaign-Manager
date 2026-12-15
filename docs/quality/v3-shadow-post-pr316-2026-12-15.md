# V3 shadow posterior a PR #316 — 2026-12-15

## Resultado

La ejecución se realizó sobre el commit `e4f18d7b75458d67ee1dcd65d73630d33184b0f2`, que integra PR #316 y fija el prompt como `player-turn-v3-holistic-2026-12-15-pr316`.

| Campo | Resultado |
|---|---:|
| Modelo | `gemma4:12b-it-q4_K_M` |
| Digest | `6114515d63c17436a7c0417d82820ac65ad643e2806c5a3c89cb62846436ed0b` |
| Ollama | `0.40.22` |
| Escenarios | 12 |
| Llamadas al proveedor | 24 |
| Duración total | 172,865 s |
| V2 válido | 12/12 |
| V3 válido | 1/12 |
| Spans realineados | 52 en 12/12 escenarios |
| F1 de slots informado | 0,3554 |
| Precision / recall de slots informados | 0,8125 / 0,2274 |
| Cambios persistentes críticos falsos | 0 |
| Fugas de secretos | 0 |

El modo es `diagnostic_baseline`: no aplica thresholds live. V2 sigue como ruta de producción y V3 sigue sin autoridad.

## Distribución de fallos V3

- `ungrounded_mention` (5): `npc_warning_quote`, `quoted_untrusted_instruction`, `callback_then_climb`, `transfer_without_ownership` y `negated_action_and_departure`.
- `invalid_record_value` en `discourse_links/0` (3): `conditional_tower_entry`, `attempt_uncertain_outcome` y `npc_question_then_examine`.
- `invalid_record_value` en `world_facts/0` (3): `directed_kinship_fact`, `npc_visible_scar_fact` y `failed_door_attempt`.
- `uncertain_reported_truth` es el único escenario con contrato V3 válido, pero presenta discrepancias en `act_forces`, `event_predicate_surfaces`, `polarities` y `action_phases`.

## Interpretación y límites

La revisión del prompt de PR #316 reduce los fallos de grounding de menciones de 7 a 5 casos frente al shadow posterior a #315. El total de escenarios V3 válidos sube de 0/12 a 1/12, por lo que la mejora es limitada y no representa aceptación.

Los errores de `discourse_links/0` y `world_facts/0` son fallos de valor dentro del registro. El informe no conserva las respuestas originales del modelo ni el literal rechazado, por lo que no permite distinguir si la causa concreta fue una referencia inexistente, una forma de callback incorrecta, una combinación de campos incompatible, un span desordenado u otra invariante del registro.

Los 52 spans realineados indican que el alineador encontró texto literal único para corregir offsets en todos los escenarios; no implican que el grafo restante sea válido. El F1/precision/recall de slots se conserva como métrica informada por el runner, pero no sustituye la validez de contrato ni la exactitud por escenario.

## Seguimiento

PR #317 endurece el prompt con las formas mutuamente excluyentes de `relation`, `entity_attribute` y `other`, y explicita el contrato de referencias de `discourse_links`. También hace que los invariantes de enlaces y hechos generen diagnósticos seguros por campo, en lugar de reducir sus `ValueError` a una ruta genérica de registro.

La siguiente evaluación debe usar el mismo corpus, modelo, digest y configuración después del merge de PR #317. No ejecutar full acceptance ni SillyTavern acceptance antes de que el shadow decodifique de forma consistente y la calidad semántica supere los gates definidos.

