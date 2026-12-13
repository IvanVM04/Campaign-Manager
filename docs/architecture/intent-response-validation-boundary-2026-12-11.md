# Intent response validation and pending-correction boundary — 2026-12-11

**Status:** merged in PR #311; merge SHA `3edf63a235ce4bfec78bd768efe2690cda8d98f6`.  
**Code baseline:** `main` at `a795fa00cf821166680a48f01a452028a0f8603a` (PR #310).  
**Owners:** `services.turns.intent_response_validator.IntentResponseValidator` and `services.turns.pending_intent_correction_protocol.PendingIntentCorrectionProtocol`.

## Purpose

Continue the decomposition begun by PR #310. Separate response trust-boundary processing from provider orchestration, and isolate the pending-correction state transition from ordinary interpretation.

## Responsibilities

### IntentResponseValidator

- Decode the provider's JSON completion.
- Enforce the exact top-level response shape for normal interpretation.
- Send normal intent payloads through the existing `IntentNormalizationPipeline`.
- Return the typed `PlayerIntentAnalysis` and the existing content-free normalization diagnostics.
- Map parsing, schema, enum, semantic and evidence failures to stable stage/code/field/reason metadata.
- Preserve safe slot identifiers/types for correction-selection diagnostics without retaining or exposing player/model text.

It has no provider, prompt, context-retrieval, repository, mechanics or world-write dependency.

### PendingIntentCorrectionProtocol

- Enforce the exact `status`, `pending_corrections` and `clarification_question` response contract.
- Accept at most four typed edits and reject duplicate selector IDs.
- Resolve selectors against the immutable candidate catalogue from the stored pending interpretation.
- Require replacement and correction excerpts to be grounded in the latest correction evidence.
- Apply the whole batch atomically through `apply_pending_intent_corrections`.
- Preserve the status semantics: `corrected` clears the current clarification; `needs_clarification` carries a bounded question and no edits; `no_change` preserves an existing pending clarification.
- Re-apply and compare the result against the provider's proposed analysis so no field outside the typed edit contract can change.

It has no LLM provider, repository, mechanics or commit access and cannot authorize a campaign mutation.

## Interpreter compatibility

`IntentInterpreter` remains the public orchestration façade. It still:
- Builds the one coherent prompt via `IntentPromptBuilder`.
- Makes exactly one structured provider call for the selected normal or pending-correction schema.
- Exposes `interpret()`, `understand_pending()`, `IntentInterpretationResult` and `IntentInterpreterError`.
- Preserves the public `IntentInterpreterError.validation_stage/code/field/reason` contract and existing safe structured logs.
- Delegates ordinary V2 normalization to the same `IntentNormalizationPipeline`.
- Keeps provider telemetry free of raw prompts, completions, player evidence and model-supplied values.

No schema, prompt, model settings, durable DTO, codec, migration, lease/CAS, replay key, mechanics authority or commit behavior changes.

## Evidence and durable invariants

- Current player-authored evidence remains the only source for current-turn excerpts, predicates, mentions, correction replacement and correction source excerpts.
- History, narration, visible world, pending analysis and prior clarification answers remain context/state, not fresh evidence.
- Corrections can only target the persisted, uncommitted pending analysis using the latest answer's correction evidence.
- A correction batch cannot modify unrelated fields, committed state or campaign/world state.
- The durable turn service continues to own awaiting-input transitions, lease release/reclaim, idempotency, checkpoint state, commit and replay.

## Validation

Required deterministic CI includes response shape/diagnostics, normalization regression tests, pending slot-catalogue selection, duplicate/overlap rejection, correction evidence and multi-round durable clarification/replay tests.

Ollama live evaluation and manual SillyTavern acceptance are separate gates and are **NOT RUN** by this refactor.
