# V3 shadow follow-up after PR #315 — 2026-12-15

**Purpose:** record the second live V3 shadow run, now using the nested EventFrame diagnostics merged by PR #315. This is diagnostic evidence only; it is not V3 acceptance and does not authorize rollout.

## Reproducibility

| Field | Value |
|---|---|
| Repository revision | `8d2687449800db8b79c4ea155eb99292c5bfa84c` |
| Model tag | `gemma4:12b-it-q4_K_M` |
| Model digest | `6114515d63c17436a7c0417d82820ac65ad643e2806c5a3c89cb62846436ed0b` |
| Ollama version | `0.40.22` |
| Think | `false` |
| Timeout | `300s` |
| Scenarios | 12 |
| Provider calls | 24 |
| V3 shadow elapsed | 574.499s |
| Prompt version | `player-turn-v3-holistic-2026-11-21-pr294` |
| Evidence alignment | `exact-unique-substring-v1` |

## Contract result

| Check | Result |
|---|---:|
| V2 contract valid | 12/12 |
| V3 contract valid | 0/12 |
| Critical false persistent changes | 0 |
| Secret leaks | 0 |
| Evidence spans realigned | 40 across 10/12 scenarios |

All 12 scenarios remain invalid in V3. Unlike the pre-#315 run, the report now identifies the first failing field for each scenario.

| Diagnostic | Cases | Field |
|---|---:|---|
| `ungrounded_mention` | 7 | `events/0/arguments/0/mention/text` |
| `ungrounded_literal` | 3 | `events/0/temporal_expression` |
| `ungrounded_literal` | 1 | `events/0/predicate_surface` |
| `ambiguous_evidence_text` | 1 | `/discourse_links/1/evidence_spans/0` |

The repeated argument-mention failure occurs in `callback_then_climb`, `conditional_tower_entry`, `attempt_uncertain_outcome`, `directed_kinship_fact`, `transfer_without_ownership`, `failed_door_attempt` and `negated_action_and_departure`.

The temporal-expression failures occur in `npc_warning_quote`, `npc_visible_scar_fact` and `uncertain_reported_truth`. The predicate failure occurs in `npc_question_then_examine`. The ambiguous span occurs in `quoted_untrusted_instruction`.

## Interpretation and limitations

- The seven `ungrounded_mention` errors mean the argument mention is not contained in the concatenated evidence spans belonging to that EventFrame. The safe report does not retain the rejected literal, so it cannot tell whether the model invented an implicit subject, resolved a pronoun from context, or selected an event span that omitted the participant.
- The three temporal failures mean the emitted `temporal_expression` is not present in the event's own evidence spans. The report cannot establish whether the model inferred time from tense/context or copied a phrase absent from its selected span.
- The predicate failure means the emitted surface predicate is not supported by that event's evidence spans. The run does not preserve the emitted string, so it cannot distinguish lemmatization from another mismatch.
- The alignment error means the span text occurs more than once in the current utterance while its supplied offsets do not identify an exact occurrence. The alignment layer correctly fails closed rather than guessing.
- Forty spans were realigned in ten scenarios, but that did not make the remaining event/link payloads valid.

The raw model completions and prompt text are intentionally not stored in the report. These diagnostics localize the failure classes; they do not prove the exact erroneous literal in any individual response.

## Next change

PR #316 strengthens the V3 system prompt without changing the schema or decoder:
- require each argument mention to occur inside that EventFrame's own evidence spans;
- omit implicit grammatical subjects rather than inventing `yo`, `jugador` or canonical/context-resolved names;
- set `temporal_expression` to null unless an explicit literal temporal phrase exists;
- preserve inflected predicate surface forms rather than lemmas;
- use a longer contiguous span when a short evidence phrase repeats.

The prompt revision requires deterministic prompt-contract tests and a new 12-scenario live shadow run after merge. This is a targeted hypothesis, not a claim that the model issue is fixed.

V2 remains the only production interpretation route. V3 remains shadow-only / no authority. Do not run full V3 acceptance or SillyTavern acceptance until the shadow payloads decode and their semantic quality can be measured.
