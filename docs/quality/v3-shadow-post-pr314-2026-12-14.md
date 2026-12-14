# V3 shadow follow-up after PR #314 — 2026-12-14

**Purpose:** record the first live V3 shadow run against the diagnostics merged by PR #314. This is diagnostic evidence only; it is not V3 acceptance and does not authorize rollout.

## Reproducibility

| Field | Value |
|---|---|
| Repository revision | `b61374f0fee0f69557b8cda34909b07f01df293f` |
| Model tag | `gemma4:12b-it-q4_K_M` |
| Model digest | `6114515d63c17436a7c0417d82820ac65ad643e2806c5a3c89cb62846436ed0b` |
| Ollama version | `0.40.22` |
| Think | `false` |
| Timeout | `300s` |
| Scenarios | 12 |
| Provider calls | 24 |
| V3 shadow elapsed | 174.07s |
| Prompt version | `player-turn-v3-holistic-2026-11-21-pr294` |
| Evidence alignment | `exact-unique-substring-v1` |

The model digest, Ollama version, thinking mode and timeout match the 2026-12-14 pre-PR #314 baseline. The report commit matches the tested repository revision.

## Contract result

| Check | Result |
|---|---:|
| V2 contract valid | 12/12 |
| V3 contract valid | 0/12 |
| V3 `invalid_record_value` at `events/0` | 12/12 |
| Evidence spans realigned | 49 across 12/12 scenarios |
| Critical false persistent changes | 0 |
| Secret leaks | 0 |

Every scenario's first V3 event record is rejected with the same safe diagnostic: `invalid_record_value`, field path `events/0`. The new decoder therefore narrows the failure from the former root-level `invalid_payload` but does not yet identify the failing property inside the EventFrame.

## Semantic scoring

The report's semantic slot ledger contains both V2 and V3 metrics. Aggregating the `v2_*` families separately gives:

| V2 metric | Result |
|---|---:|
| True positives / false positives / false negatives | 64 / 16 / 14 |
| Gold slots / predicted slots | 78 / 80 |
| Precision | 80.00% |
| Recall | 82.05% |
| F1 | 81.01% |

Aggregating the `v3_*` families separately gives:

| V3 metric | Result |
|---|---:|
| True positives / false positives / false negatives | 0 / 0 / 265 |
| Gold slots / predicted slots | 265 / 0 |
| Precision | Not measurable (no predictions) |
| Recall | 0.00% |
| F1 | 0.00% |

The top-level mixed semantic F1 in the raw report combines V2 and V3; it must not be presented as the V3 score.

## Interpretation and next step

The report confirms that all 12 failures occur while decoding the first EventFrame. It does **not** identify whether the cause is an invalid local ID, malformed argument/mention, duplicate role/mention pair, text bounds or evidence grounding. The raw model completions were not retained, by design, so the exact cause cannot be reconstructed from this run.

Code inspection found that several EventFrame checks and nested `SemanticArgument` / `SemanticMention` parsers can still raise plain `ValueError`. The record-array boundary converts those into the same `invalid_record_value` diagnostic. A follow-up change should translate those known validation boundaries into fixed safe codes and field paths, preserving the strict contract and without logging payload text.

V2 remains the production interpretation route. V3 remains shadow-only / no authority. Do not run full V3 acceptance until shadow payloads decode and semantic quality can be measured.
