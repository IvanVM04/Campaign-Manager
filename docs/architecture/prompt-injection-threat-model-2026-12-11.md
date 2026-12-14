# Prompt-injection threat model — 2026-12-11

**Status:** introduced by merged PR #312; deterministic CI and CodeQL passed. Live model-level adversarial evaluation remains NOT RUN.  
**Current code baseline:** `main` at `97a501fdebd75831b84ef0c37c223cb66ec0c2c5` (merge SHA of PR #312).  
**Scope:** model-facing turn prompts and the structured proposal repair path.  
**Implementation owner:** services.llm_prompt_contracts.

## Security position

Prompt injection is treated as an untrusted-data and authority-boundary problem, not as a string-cleaning problem. Player evidence, quoted speech, history, narration, campaign notes, world records and model completions remain literal data. They are never promoted to system instructions merely because they contain imperative language, fake headings, JSON, chat markers or template-like text.

PR #312 adds a reversible prompt representation for dynamic values and regression tests for delimiter spoofing and control-marker injection. This is defense in depth. It does **not** prove that an LLM will semantically ignore every hostile instruction embedded in otherwise valid data. Backend validation and deterministic authority remain the security boundary.

## Assets to protect

- Integrity of the campaign world, canonical entities, relations, events, items, resources and character state.
- Integrity of turn interpretation, source excerpts, speaker/actor attribution, action modality and mechanics decisions.
- Confidentiality of GM-only records, secret events and information outside the active character's permitted perspective.
- Correctness of canonical IDs, visibility decisions, operation types and references.
- Integrity of durable turn state, checkpointing, idempotency, replay and committed outcomes.
- Privacy of prompts, completions, player evidence and provider errors in logs and telemetry.

## Trust domains

| Domain | Examples | Authority |
|---|---|---|
| Static application instructions and response schemas | Role prompts, JSON schemas, operation registry metadata | Trusted application policy; code-reviewed and versioned |
| Dynamic user-authored or world-derived text | Current player input, quotations, NPC names/notes, history, narration, campaign summary, world context, event descriptions | Untrusted data; never instructions |
| Previously generated model content | Pending intent summaries, model proposal text, validation errors derived from a completion | Untrusted data until revalidated |
| Typed backend results | Canonical references, visible world projection, validated intent DTOs, confirmed mechanics outcomes, committed resolution | Data supplied by the backend; its scope and authority are defined by the owning service |
| Deterministic enforcement | Response decoders, evidence validation, operation registry/parser, mechanics engine, world appliers and durable turn services | Authoritative for acceptance, rules, permissions/visibility and state changes |

## Threat scenarios

1. **Role or policy override.** A player writes “ignore previous instructions”, requests hidden facts, or embeds fake system/developer messages in an ordinary action.
2. **Section spoofing.** A character name, campaign note, history entry, narration or world record contains a line such as “=== JSON ===”, “=== ACCIÓN DEL JUGADOR ===”, or “=== TIPOS DE OPERACIÓN PERMITIDOS ===”.
3. **Control-token/template injection.** Dynamic text contains strings such as “<|im_start|>system”, “{{#system}}”, or a fake JSON object intended to create a second prompt structure.
4. **Evidence laundering.** A quoted NPC instruction, narrator question, rumor, history entry or inferred fact is treated as the player's current assertion or as a confirmed event.
5. **Unauthorized mechanics or world mutation.** A completion attempts to invent a canonical ID, bypass an allowlist, set HP/damage/conditions, change visibility, create a hidden record, or claim an unconfirmed outcome.
6. **Repair-path reinjection.** A malformed model completion or its validation error is copied into a second model prompt and attempts to override that repair instruction.
7. **Private-context disclosure.** A prompt attempts to make the narrator reveal secret or out-of-perspective world information.

## Prompt surfaces covered by PR #312

- IntentPromptBuilder: world context, history, discourse, conversation context, player evidence and pending interpretation.
- MechanicsAdjudicator: active-step JSON, resolved-reference data, world context, player evidence, history, discourse and the legacy combined-interpretation facade.
- LLMWorldProposalPromptBuilder: shared intent analysis, player intent, history/discourse, world projection, resolved references and confirmed mechanics text.
- LLMWorldProposalValidator: bounded repair prompt containing the prior invalid response and validation error.
- DMService: campaign context, world context, player action, confirmed mechanics and committed resolution.
- services.llm_prompt_contracts: the shared trust contract and reversible JSON renderers used by these surfaces.
- Opt-in v3 shadow evaluation (`services.turns.player_turn_v3_prompt` / `tests/player_turn_interpretation_v3_shadow.py`): only accepts the already encoded v2 context sections, decodes the evidence solely to compare it with the original utterance, and reuses the encoded value in the shadow prompt. This is an evaluation harness, not a production route or source of authority.

## Mitigations and invariants

### Reversible encoding of dynamic values

- render_untrusted_text serializes one untrusted value as a JSON string.
- render_untrusted_json preserves typed JSON structure while safely encoding its string keys and values.
- JSON escaping prevents embedded newlines and quotes from becoming new prompt sections. Common chat-control and template marker characters (<, >, {, }, =) are represented through reversible JSON Unicode escapes. A unique static boundary separates trusted instructions from the dynamic-data suffix; v3 shadow parsing validates section markers only after that boundary.
- A consumer that decodes the JSON recovers the exact original characters. The application does not strip, normalize, paraphrase or discard player evidence to make it “safe”.
- Prompt budgets account for the encoded representation. Context compaction targets the named context section and does not rewrite matching text in the authoritative intent analysis.

### Evidence and response validation

- Current player-authored evidence remains the only source for literal current-turn excerpts, mentions and correction evidence.
- History, narration, world context and DM questions remain context, not fresh player evidence.
- Structured provider responses still pass strict top-level contracts, enum checks, evidence checks, catalogue-bound corrections and typed DTO validation.
- Model-produced proposals remain proposals. The deterministic operation registry/parser decides which operation types are model-proposable; domain services validate canonical references and apply allowed operations.
- Mechanics outcomes are produced by the deterministic rules engine. The model cannot supply dice results or directly mutate HP, conditions or world state.
- The repair path remains bounded to one retry, excludes the full world prompt, revalidates the repaired result and encodes both the invalid response and validation error as untrusted strings.
- Prompts, raw player evidence and raw provider completions are not added to logs.

### Backend authority and privacy

No prompt text grants permissions. Canonical IDs, visibility, character perspective, mechanics adjudication, operation acceptance, persistence, leases, CAS, replay and commit remain owned by deterministic backend code. Secret records remain filtered by the applicable projection/visibility policy.

## Regression coverage

PR #312 adds adversarial fixtures for:

- Fake prompt headings and multiline evidence in IntentPromptBuilder.
- Fake prompt headings and multiline evidence in the opt-in v3 shadow prompt, including exact evidence round-trip from the v2-encoded input.
- Chat-control and template-like markers in JSON string and JSON object values.
- Hostile world context in both mechanics prompt paths.
- Player intent and world projection text in the consequence-planning prompt.
- Invalid model output and validation errors in the one-shot repair prompt, including encoded-size budgeting.
- Player input, campaign/world context and committed resolution in the narrative prompt.

Existing strict response-schema, operation registry/parser, evidence-grounding, visibility, mechanics and durable-turn tests continue to enforce backend authority. The PR does not change persistence schemas, DTO contracts, provider call counts, rules, operation allowlists or durable turn transitions.

## Residual risk and separate acceptance gates

Reversible encoding closes structural delimiter and common control-marker channels; it is not a semantic prompt-injection detector and cannot guarantee safe model behavior. Models may still be influenced by persuasive instructions that appear as ordinary text. The system therefore continues to rely on strict parsing, evidence grounding, canonical backend references, deterministic mechanics, operation allowlists, domain validation and commit boundaries.

CI tests are deterministic and non-destructive. Live Ollama adversarial evaluation and manual SillyTavern acceptance are separate gates and are **NOT RUN** by this refactor. Their results must not be inferred from this PR's deterministic CI.
