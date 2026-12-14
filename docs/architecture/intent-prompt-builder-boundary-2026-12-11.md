# IntentPromptBuilder boundary — 2026-12-11

**Status:** established by merged PR #310; prompt-data trust hardening merged in PR #312.  
**Current code baseline:** `main` at `97a501fdebd75831b84ef0c37c223cb66ec0c2c5` (merge SHA of PR #312).  
**Owner:** `services.turns.intent_prompt_builder.IntentPromptBuilder`.

## Purpose

Extract prompt construction from `IntentInterpreter` without changing the model-facing contract. The previous interpreter owned prompt templates, category hint selection, bounded world/history/discourse rendering, pending-correction context and UTF-8 byte budgeting alongside provider orchestration and response handling. PR #310 gives prompt composition a dedicated collaborator while keeping the existing entry points compatible.

## Responsibilities

`IntentPromptBuilder` owns:

- The existing v2 normal-intent and pending-correction prompt templates.
- Existing category hints / few-shot metadata used by prompt composition.
- Context projection rendering, selected same-chat history and discourse hints.
- Pending-analysis summary rendering for correction prompts.
- Prompt section delimiters, ordering, optional-context compaction and UTF-8 byte limits.

It does **not** call an LLM, decode a provider response, normalize an intent, resolve canonical entity IDs, adjudicate mechanics, read/write repositories, or authorize world changes.

`IntentInterpreter` remains responsible for validating public inputs, invoking the configured provider once with the existing schema, handling provider failures, validating the response envelope, running `IntentNormalizationPipeline`, and applying the pending-correction protocol.

## Compatibility contract

The refactor preserves:

- `IntentInterpreter.SYSTEM_PROMPT`, `CORRECTION_SYSTEM_PROMPT` and `FEW_SHOT_EXAMPLES` as aliases to the builder's existing values.
- `IntentInterpreter._build_prompt(...)` as the compatibility façade used by V3 preview and tests. Its return value remains `(prompt_text, section_byte_sizes)`.
- The helper façades `_recent_context_queries`, `_pending_summary`, `_format_recent_turns`, `_guess_category_from_evidence` and `_compact_text`.
- The same context-builder instance, prompt/context byte budgets, prompt wording, category hint, section ordering and optional-context compaction order.
- One coherent semantic response and one provider call for normal interpretation; correction continuation retains its separate existing schema and call.

No generation settings, JSON schemas, durable records, migration, feature flag or domain behavior changes.

## Evidence and authority invariants

- Current player-authored text remains the only source for literal current-turn excerpts, predicates, mentions and relation evidence.
- Prior player text, narration, discourse hints, visible-world projection and pending state remain explicitly contextual/untrusted prompt data. They cannot be promoted to current-turn evidence.
- Prompt content is input data, not instructions with backend authority. Structured output is still parsed and normalized by the existing strict validation path.
- Model-produced confidence is not calibrated and cannot authorize references, mechanics or persistence.
- No prompt-builder result can write campaign state or bypass canonical visibility, mechanics, operation validation, lease fencing or commit.

This extraction does not sanitize or rewrite player text. Prompt-injection hardening requires its own threat model and adversarial tests; destructive stripping of user characters would violate literal-evidence preservation.

## Validation scope

Deterministic CI covers the compatibility façades and the existing prompt, discourse, correction, V3 preview and byte-budget tests. The full Ollama benchmark and manual SillyTavern acceptance are separate gates and are **not claimed as run by this PR**.

## Prompt-data trust hardening — PR #312

The production v2 prompt now renders world context, same-chat history, discourse, conversation context and player evidence as reversible JSON string values. Pending-state summaries are encoded as JSON structures whose string content escapes chat/template marker characters. UTF-8 byte accounting uses the encoded representation. Context content remains data, not prompt authority, and can be decoded to the exact original evidence; no destructive text sanitizer or evidence rewrite is used. This is defense in depth only: semantic interpretation remains untrusted and strict response/evidence validation plus backend authority remain mandatory. See [the prompt-injection threat model](prompt-injection-threat-model-2026-12-11.md).

## Deferred decomposition

The structured response validator and pending-correction response handling remain in `IntentInterpreter` for now. They should be extracted in a later focused change only after mapping the response schemas, evidence validator, durable correction contract and all compatibility callers. This PR intentionally stops at the prompt-construction boundary.
