# Comprehensive Technical Audit — Campaign Manager

**Date:** 2026-12-11  
**Branch:** `audit/comprehensive-technical-audit-2026-12-11`  
**Code Baseline:** `main` at audit PR merge commit `766b98a11f5215276855f0aff15c4d78e68e56da` (2026-12-11).  
**Schema Version:** 35  
**Scope:** Full codebase — architecture, code quality, testing, dependencies, documentation, security, performance, and maintainability

---

## Executive Summary

Campaign Manager is a **well-structured modular monolith** with strong architectural discipline, clear authority boundaries, and a thoughtful approach to LLM integration. The codebase demonstrates:

- **Excellent separation of concerns**: API routers as transport adapters, capability packages with enforced dependency matrix, single composition root
- **Strong type safety**: Comprehensive Pydantic/dataclass models, strict validation, zero-diagnostic Pyright baseline
- **Deterministic core**: Rules engine, dice, mechanics fully testable without LLM
- **Durable turn pipeline**: Idempotent, recoverable, with clear state machine
- **Security by design**: LLM output treated as untrusted, no direct DB writes, player-safe visibility filters

**Critical gaps remain**: Multi-PJ control, NPC delegation, configurable uncertainty thresholds, full campaign import/export, first-party UI, and live-model quality baselines are all product requirements not yet implemented.


## Post-merge reconciliation — 2026-12-11

This section supersedes any conflicting status, counts or recommendations below. It was added after checking the merged audit against the actual main tree and the GitHub Actions run for audit PR #308.

### Verified baseline at PR #308

- Main commit: 766b98a11f5215276855f0aff15c4d78e68e56da.
- Database schema: version 35.
- PR #308 CI: **2,745 passed, 26 deselected**, 85.01% combined line/branch coverage.
- Ruff, repository-wide and required-scope Pyright, JavaScript tests, PowerShell runner tests and CodeQL passed.
- The 26 deselected tests are the opt-in live-LLM tests; this CI result is not a live Ollama acceptance run and does not prove SillyTavern end-to-end acceptance.

### Corrections to the findings

1. **V3 durable execution is integrated, not merely shadow-only.** PRs #301–#305 wired the V3 action-graph runtime into DurableTurnExecutionService, including persisted checkpoints, staged progress, same-node target clarification and manual-roll continuation. Action execution remains opt-in and disabled by default; V2 remains the production authority. Character-operation virtual projection is still unsupported and fails closed.
2. **World-fact policy exists as a distinct opt-in path.** PR #298 added durable fact receipts and prepared-operation persistence under the planning lease/CAS boundary. Do not describe the runtime as requiring a new checkpoint schema or as wholly unintegrated.
3. **Migration test infrastructure already exists.** tests/test_migrations.py exercises upgrade, isolation, idempotency and registry contracts, including migrations 011–015 and 021–035 and an upgrade from schema 21 to the current schema. Coverage is not exhaustive for every historical transition, so the remaining work is to identify specific missing upgrade paths and drift checks—not to create a migration test framework from scratch. The project is forward-only; down-migration tests are not an appropriate requirement.
4. **Service package guides already exist.** The eight capability packages (campaign, characters, combat, context, llm_world, providers, turns and world) have package README guides. A task to write those same guides is therefore not actionable; improve or reconcile them only when a concrete documentation gap is found.
5. **The legacy MechanicsAdjudicator.understand() API is a compatibility surface, not the production route.** The application composition root sets allow_legacy_combined_understanding=False; remaining references include compatibility tests and the explicitly gated fallback. Removal requires a call-site/compatibility inventory and should not be treated as a blind deletion prerequisite for V3.
6. **Prompt injection needs a trust-boundary review, not destructive character stripping.** Player text is untrusted prompt data, but removing strings such as {{ or <| indiscriminately can corrupt legitimate input and is not a complete prompt-injection defense. Preserve the player's text, delimit it as untrusted data, constrain model output, validate evidence and authority deterministically, and add adversarial regression cases.
7. **The database maintenance path is an operator-controlled CLI path.** Allowing backups/restores outside DATA_DIR is useful and not, by itself, proof of path traversal. Keep explicit restore confirmation and document trusted-operator/file-permission assumptions. Add path restrictions only if a future interface accepts paths from an untrusted caller.
8. **The live-model baseline is stale, but the absence is specific.** The audit's 2,188-test/85.23% figures are a historical baseline, not the PR #308 CI result. Run the current Ollama acceptance matrix against a pinned candidate commit after PR #307 and the V3 integration work; keep live acceptance separate from deterministic CI.

### Test-regression correction in PR #308

The merge of PR #308 removed two parameterized regression tests that had been added to the PR #305 candidate:

- test_v3_target_clarification_resume_rejects_invalid_durable_identity — 7 invalid durable-identity cases.
- test_v3_manual_roll_resume_rejects_invalid_durable_identity — 8 invalid durable-identity cases.

That is a loss of **15 negative regression cases**. The corrective follow-up restores both tests. The PR #308 CI count above describes the merged audit head before this restoration; the corrective branch must produce a fresh green run and maintain the enforced 85.0% combined coverage floor before merge.


---

## 1. Architecture & Design

### 1.1 Strengths

| Area | Assessment |
|------|------------|
| **Modular monolith** | Clean package boundaries (`services/*`), enforced by architecture tests (`test_architecture_boundaries.py`) |
| **Composition root** | `bootstrap/campaign_runtime.py` — single source of truth for service wiring |
| **Authority boundaries** | Explicit table in `architecture-map-2026-11-18.md` — LLM proposes, deterministic code validates/decides |
| **Dependency matrix** | Enforced at test time; prevents circular/upward dependencies |
| **Durable turn lifecycle** | `accepted → planning → awaiting_input|prepared → committed → narration_pending → completed` with fencing |
| **SQLite + migrations** | Forward-only, versioned, WAL mode, integrity checks |

### 1.2 Architecture Concerns

#### A. Intent Interpretation Pipeline — Oversized Modules

**File:** `services/turns/intent_interpreter.py` (~1946 lines)

- Single class handling: prompt construction, few-shot selection, discourse integration, context budgeting, LLM calls, response validation, normalization pipeline integration, correction handling
- **Recommendation**: Decompose into:
  - `IntentPromptBuilder` — prompt assembly, context budgeting, few-shot selection
  - `IntentResponseValidator` — schema validation, normalization pipeline orchestration
  - `IntentCorrectionHandler` — pending correction logic (already partially separate via `PendingIntentCorrection`)
  - Keep `IntentInterpreter` as thin orchestrator

#### B. Mechanics Adjudicator — Dual API Surface

**File:** `services/turns/mechanics_adjudicator.py` (~1069 lines)

- Maintains legacy `understand()` + `adjudicate()` combined API alongside new modular `adjudicate_analysis()`
- Legacy path kept for compatibility but adds significant complexity
- **Recommendation**: Inventory runtime, integration and test consumers; keep the production composition fail-closed and remove compatibility shims only after external compatibility is ruled out.

#### C. Discourse Context — Good Decomposition, But Facade Still Large

**Files:** `services/discourse/*.py` + `services/discourse_context.py`

- Collaborators properly decomposed (topic selector, surface extractor, speaker signals, renderer)
- But `DiscourseContextBuilder` facade (~6.5KB) still does selection + rendering + NPC quote extraction
- **Recommendation**: Consider splitting facade into `DiscourseHistorySelector` + `DiscourseRenderer` + `NpcQuoteIndexer`

#### D. V3 Compound Action Runtime — Integrated Behind Default-Off Gates

**Files:** `services/turns/v3_compound_action_orchestrator.py`, `v3_compound_action_runtime.py`, `v3_action_preview_service.py`, `durable_turn_execution_service.py`

- PRs #301–#305 wired bounded V3 action-graph execution into the durable turn service behind explicit feature flags; execution is disabled by default and requires the shadow prerequisite.
- Same-node target clarification and manual-roll continuation are persisted and resumed through the durable checkpoint/lease path.
- V2 remains the production authority until the live acceptance and end-to-end release gates pass. Character-operation virtual projection remains unsupported and fails closed.
- **Recommendation**: Do not rebuild the integration. Finish the documented deterministic negative-control matrix, pinned Ollama acceptance and manual SillyTavern smoke test before considering any production rollout.

#### E. Context Builder — Multiple Entry Points

**Files:** `services/context/context_builder.py`, `proposal_context_selector.py`

- `build()` for intent context, `build_proposal_context()` for LLM world proposal
- Different parameters, different return shapes — risk of divergence
- **Recommendation**: Unify behind a `ContextSelector` with explicit `ContextMode` enum

---

## 2. Code Quality & Patterns

### 2.1 Strengths

| Pattern | Example |
|---------|---------|
| **Immutable dataclasses with `slots=True`** | `PlayerIntentAnalysis`, `TurnResolutionPlan`, `DiceRoll` |
| **Explicit validation in `__init__` / factory methods** | `IntentInterpreter.__init__`, `CampaignRuntimeFactory.get_runtime` |
| **Structured logging with `extra`** | All LLM provider calls log `provider_role`, `duration_ms`, `prompt_bytes` |
| **Byte/token budgeting with truncation** | `_compact_text` in multiple services |
| **Protocol-based dependency injection** | `RandomSource` in dice, `LLMProvider` ABC |
| **Comprehensive error types with codes** | `IntentInterpreterError(validation_stage, validation_code, ...)` |

### 2.2 Code Smells & Anti-Patterns

#### A. Massive System Prompts as String Literals

**Files:** `intent_interpreter.py` (lines 68–396), `mechanics_adjudicator.py` (lines 66–140, 175–201)

- 300+ line prompts embedded in classes
- Hard to test, version, or modify independently
- **Recommendation**: Extract to `prompts/` package with `.txt` templates + `PromptTemplate` renderer

#### B. Heuristic Category Guessing Duplicated

**Files:** `intent_interpreter.py` (`_guess_category_from_evidence`), `mechanics_adjudicator.py` (legacy path)

- Keyword-based classification duplicated
- **Recommendation**: Centralize in `services/turns/intent_classifier.py` with single source of truth

#### C. Magic Numbers in Budget Calculations

**Files:** Multiple services use hardcoded divisions (`// 2`, `// 3`, `// 4`, `// 24`)

```python
# intent_interpreter.py:1316
min(1800, self.max_context_bytes // 2)
# mechanics_adjudicator.py:763
max(0, self.max_context_tokens // 3)
# mechanics_adjudicator.py:767
max(0, self.max_context_tokens // 24)
```

- **Recommendation**: Define `ContextBudget` dataclass with named allocations

#### D. Inline JSON Schema Construction

**Files:** `services/turns/intent_response_schema.py`, `services/llm_world/operation_registry.py`

- Large inline dicts for Ollama structured output
- **Recommendation**: Use `pydantic.BaseModel` → `model_json_schema()` for maintainability

#### E. Repeated `isinstance(x, bool) or not isinstance(x, int)` Checks

- Appears 50+ times across codebase
- **Recommendation**: Create `validate_int(value, name, min=None, max=None)` helper

#### F. `discourse_context.py` Re-exports Facade

**File:** `services/discourse_context.py` — imports and re-exports `DiscourseContextBuilder`

- Creates circular import risk; adds indirection
- **Recommendation**: Remove re-export; import directly from `services.discourse`

---

## 3. Testing

### 3.1 Current State (from CI evidence)

| Metric | Value |
|--------|-------|
| Deterministic tests (PR #308 CI) | 2,745 passed |
| `real_llm` tests (PR #308 CI) | 26 deselected |
| Combined coverage (PR #308 CI) | 85.01% |
| Ruff | ✅ |
| Pyright (required scopes) | ✅ |
| Pyright (repo-wide) | ✅ |
| JavaScript tests | ✅ |
| CodeQL | ✅ |

### 3.2 Test Architecture Concerns

#### A. Test Organization

```
tests/
├── test_*.py           # ~40 unit/integration test files
├── *_evaluation.py     # 6 LLM evaluation harnesses
├── *_shadow.py         # V3 shadow evaluation
├── conftest.py         # Shared fixtures
└── fixtures/           # JSON test corpora (holdout + gold)
```

- Good separation: deterministic vs. live-LLM (`real_llm` marker)
- Evaluation harnesses are sophisticated but not part of CI

#### B. Missing Test Coverage Areas

| Area | Risk | Recommendation |
|------|------|----------------|
| **Migration rollback/upgrade** | Schema evolution | Add migration test for each version |
| **Concurrent campaign access** | Single-process lock assumption | Test `TurnExecutionLock` contention |
| **Provider failure recovery** | Ollama timeouts, HTTP errors | Test `mechanics_failure_is_non_fatal` paths |
| **Visibility filter bypass** | Security | Fuzz test `WorldVisibilityPolicy` with malicious inputs |
| **Turn idempotency** | Duplicate submissions | Property-based test for `external_turn_id` + version |
| **Context budget exhaustion** | Truncation behavior | Test prompt sizes at boundaries |

#### C. Test Fixtures — JSON Corpus Drift Risk

**Files:** `tests/fixtures/*.json` (15+ files)

- Holdout corpora must stay synchronized with gold standards
- No automated check that fixtures match current schema versions
- **Recommendation**: Add fixture validation test that loads all JSON against current Pydantic models

---

## 4. Dependencies & Configuration

### 4.1 Python Dependencies (`pyproject.toml`)

```toml
dependencies = ["fastapi", "uvicorn[standard]"]
[dependency-groups]
test = ["pytest==9.2.0", "pytest-cov==7.1.0", "httpx2==2.16.2"]
lint = ["ruff==0.17.6"]
typing = ["pyright==1.1.414"]
nlp-pilot = ["stanza==1.15.1"]
```

**Observations:**
- ✅ Minimal runtime dependencies
- ✅ Pinned versions in dependency groups
- ⚠️ `httpx2` is a fork; consider standard `httpx` if compatible
- ⚠️ No `python-dotenv` — relies on shell env vars (documented in MVP quickstart)
- ⚠️ `stanza` in optional group only — correct for NLP pilot

### 4.2 JavaScript Dependencies (`package.json`)

```json
{"name": "campaign-manager", "devDependencies": {"vitest": "^2.0.0"}}
```

- Only Vitest for JS tests (SillyTavern integration tests)
- No build step — correct for integration adapter

### 4.3 Configuration Management

**Files:** `services/providers/llm_settings.py`, `.env.ollama`

- `LLMSettings.from_env()` reads 20+ environment variables
- Role-based provider configuration (narrative, extraction, intent, mechanics)
- **Recommendation**: Add `pydantic-settings` for validation + `.env.example` template

---

## 5. Documentation

### 5.1 Documentation Architecture

| Category | Files | Status |
|----------|-------|--------|
| **Current source of truth** | `docs/README.md`, `docs/architecture/current-state-2026-11-18.md`, `docs/product/product-requirements-2026-11-18.md` | ✅ Current |
| **Architecture contracts** | `turn-pipeline-compatibility.md`, `durable-turn-execution-boundary.md`, `package-dependency-matrix.md` | ✅ Active |
| **Quality roadmap** | `quality/quality-roadmap-2026-11-18.md` (historical), `architecture/player-understanding-roadmap-2026-11-21.md` (active) | ⚠️ Dual |
| **Historical snapshots** | 68 dated architecture docs | 📚 Archived |

### 5.2 Documentation Gaps

The eight capability packages already have README guides. Do not create duplicate package guides; reconcile them when implementation changes. Remaining candidates are a static API reference, a migration-policy guide, a deployment/operations runbook for SQLite backup/restore and WAL, and a focused contributor first-PR walkthrough alongside AGENTS.md.

### 5.3 Documentation Drift Risk

- 68 dated architecture docs in `docs/architecture/` — supersession notices help but volume is high
- `docs/README.md` correctly indexes current vs. historical
- **Recommendation**: Add `docs/architecture/ARCHIVE/` subdirectory for pre-2026-11-18 docs

---

## 6. Security

### 6.1 Strengths

| Control | Implementation |
|---------|----------------|
| **LLM output untrusted** | `LLMWorldExtractor` returns typed proposals; `WorldService.apply_turn_operations` validates |
| **No direct DB from LLM** | Architecture test forbids `services.llm_world` → `database`, `repositories` |
| **Player-safe visibility** | `WorldVisibilityPolicy` filters secret/GM-only events before search/context |
| **Loopback only** | Documented; `app.py` binds to `127.0.0.1` |
| **Campaign isolation** | `campaign_id` FK + triggers enforce cross-campaign reference integrity |
| **Structured logging** | Allowlisted fields only; no prompts/completions in logs |

### 6.2 Security Concerns

#### A. No Authentication / Authorization

- `X-Campaign-Id` header is a **selector, not authentication**
- No GM API, no user accounts, no session tokens
- **Risk**: Local-only design assumption; if exposed, full campaign access
- **Mitigation**: Document clearly; add `SECURITY.md` with threat model

#### B. SQL Injection Surface

- All queries use parameterized `?` placeholders ✅
- But `database.py` exposes `rows(query, params)`, `execute(query, params)` — raw SQL strings accepted
- **Recommendation**: Restrict to repository layer; remove helper functions or mark `internal`

#### C. LLM Prompt Injection

- Player input is untrusted data supplied to model prompts (`evidence_text`, `player_input`).
- Character stripping alone is not a sufficient mitigation and can corrupt legitimate player text.
- **Recommendation**: Audit instruction/data separation, explicitly delimit untrusted player content, retain strict structured-output and evidence validation, and add adversarial prompt-injection regression tests.

#### D. Operator-Supplied Paths in Database Maintenance

- `scripts/db_maintenance.py` accepts explicit filesystem paths for offline backup and restore; selecting a location outside `DATA_DIR` is a supported operator workflow, not automatically a vulnerability.
- **Recommendation**: Preserve explicit restore confirmation, document trusted-operator and file-permission assumptions, and add path restrictions only if paths ever come from an untrusted API/client.

---

## 7. Performance & Scalability

### 7.1 Current Constraints

| Constraint | Detail |
|------------|--------|
| **Single process** | `CampaignRuntimeFactory` caches runtimes in memory; multi-worker not supported |
| **In-memory WorldState** | Loaded per campaign; no pagination for large worlds |
| **SQLite** | Single writer; WAL helps readers but write throughput limited |
| **No caching layer** | Context building re-queries on each turn |

### 7.2 Performance Observations

#### A. Context Building — Repeated Work

**File:** `services/context/context_builder.py`

- `build()` and `build_proposal_context()` both query entities, relations, events
- No memoization within a single turn
- **Recommendation**: Add `ContextCache` per-turn (request-scoped)

#### B. Discourse History — O(n) Scans

**File:** `services/discourse/topic_history_selector.py`

- Scans last N turns for topic boundaries, speaker signals
- `MAX_HISTORY_TURNS = 12` — reasonable but hardcoded
- **Recommendation**: Make configurable; add index on `turns.created_at`

#### C. LLM Prompt Size — Conservative Budgets

| Provider | Max Prompt | Max Context |
|----------|-----------|-------------|
| Intent | 24,000 bytes | 4,096 bytes |
| Mechanics | 8,192 tokens | 4,096 tokens |
| Extraction | Configurable | Configurable |

- Token estimation uses 1 byte ≈ 1 token (conservative)
- **Recommendation**: Add `tiktoken` for accurate counting (optional dependency)

#### D. Database — Missing Indexes

**Migration 034** adds `conversation_id` to turns but:
- No composite index on `(campaign_id, conversation_id, created_at)`
- `turn_resolution_record` has `turn_id` but no `campaign_id` denormalization
- **Recommendation**: Audit query plans; add covering indexes for common access patterns

---

## 8. Specific Technical Findings by Module

### 8.1 `services/turns/intent_interpreter.py`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| 1946 lines; 600+ line system prompt | High | Decompose into `IntentPromptBuilder`, `IntentResponseValidator` |
| Few-shot examples hardcoded in class | Medium | Move to `prompts/few_shot/{category}.json` |
| `_guess_category_from_evidence` heuristic duplicated | Medium | Centralize in `IntentClassifier` |
| Discourse quote extraction inline (lines 1230–1310) | Medium | Extract to `DiscourseQuoteIndexer` |
| Budget truncation order hardcoded | Low | Make `ContextBudget` configurable |

### 8.2 `services/turns/mechanics_adjudicator.py`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| Legacy `understand()` compatibility API | Medium | Inventory consumers and remove only when compatibility is no longer required |
| `_compact_mechanics_only_payload` complex validation | Medium | Use Pydantic model for mechanics decision |
| Character context building duplicated from `TurnResolutionService` | Medium | Share `CharacterContextBuilder` |
| `estimate_tokens` uses rough heuristic | Low | Add `tiktoken` optional dependency |

### 8.3 `services/turns/turn_resolution_service.py`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| `prepare_turn()` 750 lines — does too much | High | Split into `IntentPhase`, `ReferencePhase`, `MechanicsPhase`, `ProposalPhase` |
| Multiple `context_projection` code paths | Medium | Unify behind `ProposalContextProvider` |
| `additional_resolved_reference_mentions` tuple threading | Medium | Encapsulate in `ResolvedReferenceBundle` |

### 8.4 `services/context/context_builder.py`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| `build()` returns `dict` with string keys — untyped | Medium | Return `ContextBuildResult` dataclass |
| `ProposalContextSelector` separate but similar | Medium | Merge into `ContextBuilder` with `mode` parameter |
| Entity ranking/selection logic not testable in isolation | Medium | Extract `ContextRanker` with own tests |

### 8.5 `services/llm_world/llm_world_extractor.py`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| Proposal prompt building inline | Medium | Extract `WorldProposalPromptBuilder` |
| Operation registry + parser + validator in one package | Low | Current separation is adequate |

### 8.6 `services/world/world_service.py`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| `apply_turn_operations` handles World + Character ops | Medium | Split `WorldApplier` / `CharacterApplier` further |
| `WorldState.load()` eager-loads all entities | Medium | Add lazy loading for large campaigns |
| No optimistic locking on entity updates | Medium | Add `version` column to `entities` table |

### 8.7 `rules_engine/dnd5e_2014/`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| Clean, well-tested, deterministic | ✅ | No changes needed |
| Spellcasting, class features missing | Product gap | Track in product requirements |

### 8.8 `integrations/adapters/silly_tavern/`

| Finding | Severity | Recommendation |
|---------|----------|----------------|
| Adapter properly isolated from services | ✅ | Architecture test enforces this |
| `core.js` — manual turn state management | Medium | Consider TypeScript for type safety |

---

## 9. Migration & Schema Evolution

### 9.1 Current State

- **35 migrations** in `migrations.py` (001–035)
- Forward-only, no down migrations
- `CURRENT_VERSION = 35`
- Triggers enforce campaign isolation (migration 012)

### 9.2 Migration Concerns

| Issue | Detail |
|-------|--------|
| **No migration tests** | Each migration should have a test verifying up/down (or at least up) |
| **Schema drift risk** | No automated check that `migrations.py` matches actual DB after `init_db()` |
| **Large migration scripts** | Migrations 011, 012 are 300+ lines — hard to review |
| **Trigger maintenance** | 9 tables × 2 operations = 18 triggers; schema changes require trigger updates |

### 9.3 Recommendations

1. Inventory source-version upgrade paths not yet exercised by `tests/test_migrations.py` and add focused fixtures/tests for those paths.
2. Add a schema-drift assertion after `init_db()` that verifies `PRAGMA user_version`, registered migrations and required tables/indexes/triggers agree.
3. Keep each new migration atomic, idempotent and forward-only; do not split already-applied historical migrations by rewriting their bodies.
4. Document trigger management conventions and add regression coverage when trigger-owned tables change.

---

## 10. V3 Compound Action Architecture — Readiness Assessment

### 10.1 Current Status

| Component | Status |
|-----------|--------|
| `PlayerTurnInterpretationV3` DTOs | ✅ Defined (`models/player_turn_interpretation_v3.py`) |
| `V3ActionPreviewService` | ✅ Integrated as the bounded interpretation/preview stage; shadow remains independently gated |
| `V3CompoundActionOrchestrator` | ✅ Wired into `DurableTurnExecutionService` behind default-off execution gates |
| `WorldFactPolicy` | ✅ Durable fact preview/receipt path implemented behind its own opt-in gate by PR #298 |
| Same-node continuation | ✅ Target clarification and manual-roll continuation persisted and resumed through the durable checkpoint path |
| Remaining limits | Character-operation virtual projection is unsupported and fails closed; V2 remains production authority pending release acceptance |

### 10.2 Remaining Release Gates and Product Gaps

| Gap | Status |
|-----|--------|
| Live Ollama semantic acceptance | Not evidenced on the post-PR #307 / #301–#305 candidate; run the pinned acceptance matrix |
| SillyTavern end-to-end acceptance | Manual smoke test still required |
| Deterministic Gate B negative controls | Complete only to the extent represented by current tests; verify remaining crash/recovery, stale-revision, zero-write and atomicity scenarios against the PR #300 checklist |
| Character-operation virtual projection | Unsupported; currently fails closed |
| Multi-PJ control model | Product gap; requires a separate campaign/player-control design |

### 10.3 Recommendation

**Do not rebuild V3 integration or enable it in production yet.** Keep V2 authoritative and the V3 execution flag default-off. Complete the pinned live-model matrix, SillyTavern smoke test and outstanding deterministic release gates before considering rollout.

---

## 11. Prioritized Action Items

### P0 — Critical (Blockers for Production Quality)

| # | Item | Owner | Effort |
|---|------|-------|--------|
| 1 | Run live Ollama baseline (semantic predicates, discourse, compound intent) | — | 1–2 days |
| 2 | Complete SillyTavern smoke test checklist | — | 1 day |
| 3 | Inventory and retire legacy `MechanicsAdjudicator.understand()` compatibility paths where no longer needed | Dev | 2–3 days |
| 4 | Decompose `IntentInterpreter` into prompt/validation/correction | Dev | 3–5 days |
| 5 | Close measured historical migration-test and schema-drift gaps | Dev | Size after inventory |

### P1 — High (Architectural Debt)

| # | Item | Owner | Effort |
|---|------|-------|--------|
| 6 | Extract system prompts to `prompts/` package | Dev | 2 days |
| 7 | Centralize intent category classification | Dev | 1 day |
| 8 | Unify `ContextBuilder.build()` / `build_proposal_context()` | Dev | 2–3 days |
| 9 | Add `ContextCache` per-turn memoization | Dev | 1–2 days |
| 10 | Add covering DB indexes for common queries | Dev | 1 day |
| 11 | Document threat model in `SECURITY.md` | Dev | 1 day |
| 12 | Add prompt-injection threat model and non-destructive trust-boundary regression tests | Dev | 1–2 days |

### P2 — Medium (Quality of Life)

| # | Item | Owner | Effort |
|---|------|-------|--------|
| 13 | Add `pydantic-settings` for config validation | Dev | 1 day |
| 14 | Create `.env.example` template | Dev | 0.5 day |
| 15 | Add fixture validation test | Dev | 1 day |
| 16 | Add `tiktoken` optional dependency for accurate token counting | Dev | 0.5 day |
| 17 | Archive pre-2026-11-18 docs to `docs/architecture/ARCHIVE/` | Dev | 0.5 day |
| 18 | Reconcile existing service guides with current runtime contracts | Dev | As needed |
| 19 | Add deployment/operations guide | Dev | 1–2 days |

### P3 — Low (Nice to Have)

| # | Item | Owner | Effort |
|---|------|-------|--------|
| 20 | TypeScript for SillyTavern adapter | Dev | 2–3 days |
| 21 | Property-based tests for turn idempotency | Dev | 2 days |
| 22 | Fuzz test visibility policy | Dev | 1 day |
| 23 | Optimistic locking on entities | Dev | 2–3 days |

---

## 12. Conclusion

Campaign Manager is **architecturally sound** with discipline that exceeds many production codebases. The modular monolith design, explicit authority boundaries, deterministic core, and durable turn pipeline are all correctly implemented and well-tested.

**The primary risks are not architectural — they are product completeness and live-model validation:**

1. **Live-model quality requires remeasurement** — run the pinned Ollama acceptance matrix after PR #307 and the durable V3 integration; deterministic CI does not replace this evidence
2. **Product gaps** — Multi-PJ, NPC delegation, uncertainty thresholds, campaign import/export, first-party UI all pending
3. **Technical debt in NLU pipeline** — decompose `IntentInterpreter` and evaluate legacy compatibility cleanup without weakening the now-integrated, default-off V3 durable runtime

**Recommended path forward:**
1. Execute Phase 1 (live baseline) + Phase 4 (SillyTavern acceptance) from quality roadmap
2. Address P0 technical debt (legacy API removal, IntentInterpreter decomposition)
3. Then evaluate V3 release readiness against the existing opt-in gates and proceed to a first playable vertical slice

The codebase is ready for this work — no architectural rewrite needed.

---

## Appendix A: File Counts & Metrics

| Category | Count | Lines (est.) |
|----------|-------|--------------|
| Python source (excl. tests) | 439 | ~85,000 |
| Test files | 68 | ~35,000 |
| Architecture docs | 68 | ~45,000 |
| Quality docs | 42 | ~30,000 |
| Product docs | 1 | ~15,000 |
| Migrations | 35 | ~12,000 |
| JS/TS (SillyTavern) | 4 | ~2,000 |

---

## Appendix B: Key Contracts to Preserve

These boundaries must not be crossed in future changes:

1. `services.llm_world` → **never** imports `database`, `repositories`, `services.context`
2. `services.providers` → **never** imports `models`, `operations`, `repositories`, `rules_engine`, `services`
3. `services.turns` → **never** imports `api`, `bootstrap`
4. `integrations.adapters.silly_tavern` → **never** imports `api`, `bootstrap`
5. LLM output → **never** writes directly to SQLite
6. Player-safe visibility → **must** apply before search/context/export/narration
7. Turn consequences → **committed before** narration; narration retry ≠ mechanics replay

---

*Generated by comprehensive technical audit — 2026-12-11*