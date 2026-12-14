# V3 shadow baseline — Gemma 4 12B — 2026-12-14

**Purpose:** diagnostic baseline for V3 shadow payload validation. This is not a V3 acceptance run and does not authorize rollout.

## Reproducibility

| Field | Value |
|---|---|
| Repository revision | `dbc4fce0b155f6e763278a274a6648a249d13635` |
| Model tag | `gemma4:12b-it-q4_K_M` |
| Model digest | `6114515d63c17436a7c0417d82820ac65ad643e2806c5a3c89cb62846436ed0b` |
| Ollama version | `0.40.22` |
| Think | `false` |
| Timeout | `300s` |
| Generation options | Not explicitly set |
| Scenarios | 12 |
| Provider calls | 24 |
| V3 shadow elapsed | 166.152s |

The 12B model is retained as the project's current evaluation baseline. A 26B comparison is a separate future experiment; this report does not recommend changing the configured model.

## V3 shadow result

All 12 scenarios returned:

- `v3_status = invalid`
- `v3_error_code = invalid_payload`
- `v3_error_field = payload`

The shadow report therefore could not score any parsed V3 graph. The original implementation converted several distinct `TypeError`, `ValueError` and missing-key failures into the same generic `invalid_payload` diagnostic. The baseline intentionally did not retain raw model completions, so it cannot identify which underlying validator rejected each completion.

This PR improves the safe diagnostic code and field path only. It does not relax the schema, rewrite model output, or claim to fix the model's semantic interpretation. A new live shadow run is required to establish the actual failure distribution after this change.

## Other runner stages

- The runner's Python dependency sync did not complete because the installed `uv` rejected the `--no-lock` argument.
- Stanza model preparation was reported as failed by the PowerShell stage after an unauthenticated Hugging Face warning on stderr. The exact underlying cause was not established.
- Consequently, the offline Stanza benchmark and Intent-versus-Stanza A/B were skipped.
- V3 graph holdout and full V3 acceptance were skipped/not run.
- Manual SillyTavern acceptance was not run.

These setup findings are separate from the 12 invalid V3 shadow payloads and are not changed by this PR.

## Privacy and interpretation

This committed record contains only model/run metadata, counts and aggregate status. It deliberately excludes player utterances, prompts, raw model completions, entity names, JUnit output and full logs. The original local runner artefacts should remain local and should not be committed wholesale.

## Next evidence required

1. Run the V3 shadow holdout on the updated code with the same 12B digest and pinned runner configuration.
2. Review the new per-scenario safe error codes and field paths.
3. Fix the demonstrated producer/schema mismatch, if any, with focused tests; do not loosen validators to turn failures green.
4. Only after the shadow payloads can be decoded should the separate 20-scenario, 3-repetition V3 acceptance matrix be attempted.
