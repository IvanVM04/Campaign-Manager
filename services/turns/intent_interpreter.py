from __future__ import annotations

import logging
from dataclasses import dataclass
from time import perf_counter

from models.pending_intent_correction import PendingIntentCorrection
from models.player_intent_analysis import PlayerIntentAnalysis
from models.turn_context import TurnContext
from models.turn_record import TurnRecord
from services.context import ContextBuilder
from services.providers import LLMProvider

from .intent_normalization_pipeline import (
    IntentNormalizationDiagnostics,
    IntentNormalizationPipeline,
)
from .intent_response_validator import (
    IntentResponseValidationError,
    IntentResponseValidator,
)
from .pending_intent_correction_protocol import (
    PendingIntentCorrectionProtocol,
    PendingIntentCorrectionProtocolError,
)
from .intent_prompt_builder import IntentPromptBuilder, IntentPromptBuildError
from .intent_response_schema import (
    INTENT_ANALYSIS_RESPONSE_SCHEMA,
    INTENT_CORRECTION_RESPONSE_SCHEMA,
)

logger = logging.getLogger(__name__)

class IntentInterpreterError(RuntimeError):
    """Raised when semantic intent cannot be interpreted or validated safely."""

    def __init__(
        self,
        message: str,
        *,
        validation_stage: str | None = None,
        validation_code: str | None = None,
        validation_field: str | None = None,
        validation_reason: str | None = None,
    ) -> None:
        super().__init__(message)
        self.validation_stage = validation_stage
        self.validation_code = validation_code
        self.validation_field = validation_field
        self.validation_reason = validation_reason


@dataclass(frozen=True, slots=True)
class IntentInterpretationResult:
    """Validated interpretation plus evidence-bound edits to a pending intent."""

    analysis: PlayerIntentAnalysis
    corrections: tuple[PendingIntentCorrection, ...] = ()


class IntentInterpreter:
    """Produce one coherent, evidence-bound PlayerIntentAnalysis v2.

    Actions, arguments, relations, discourse and attribution deliberately stay
    in one semantic response. Mechanics and world consequences are downstream
    responsibilities with their own conditional calls and schemas.
    """

    SYSTEM_PROMPT = IntentPromptBuilder.SYSTEM_PROMPT
    CORRECTION_SYSTEM_PROMPT = IntentPromptBuilder.CORRECTION_SYSTEM_PROMPT
    FEW_SHOT_EXAMPLES = IntentPromptBuilder.FEW_SHOT_EXAMPLES

    def __init__(
        self,
        provider: LLMProvider,
        context_builder: ContextBuilder | None = None,
        *,
        max_prompt_bytes: int = 24000,
        max_context_bytes: int = 4096,
        normalization_pipeline: IntentNormalizationPipeline | None = None,
    ) -> None:
        if not isinstance(provider, LLMProvider):
            raise TypeError("provider must be an LLMProvider")
        if context_builder is not None and not isinstance(context_builder, ContextBuilder):
            raise TypeError("context_builder must be a ContextBuilder or None")
        for name, value in (
            ("max_prompt_bytes", max_prompt_bytes),
            ("max_context_bytes", max_context_bytes),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value <= 0:
                raise ValueError(f"{name} must be greater than zero")
        if max_context_bytes > max_prompt_bytes:
            raise ValueError("max_context_bytes cannot exceed max_prompt_bytes")
        self.provider = provider
        self.context_builder = context_builder or ContextBuilder()
        self.max_prompt_bytes = max_prompt_bytes
        self.max_context_bytes = max_context_bytes
        self.prompt_builder = IntentPromptBuilder(
            context_builder=self.context_builder,
            max_prompt_bytes=max_prompt_bytes,
            max_context_bytes=max_context_bytes,
        )
        if normalization_pipeline is not None and not isinstance(
            normalization_pipeline, IntentNormalizationPipeline
        ):
            raise TypeError(
                "normalization_pipeline must be an IntentNormalizationPipeline or None"
            )
        self.normalization_pipeline = normalization_pipeline or IntentNormalizationPipeline()
        self.pending_correction_protocol = PendingIntentCorrectionProtocol()
        self.response_validator = IntentResponseValidator(
            self.normalization_pipeline,
            self.pending_correction_protocol,
        )

    @staticmethod
    def _compact_text(value: str, max_bytes: int) -> str:
        return IntentPromptBuilder._compact_text(value, max_bytes)

    @staticmethod
    def _guess_category_from_evidence(evidence: str) -> str:
        return IntentPromptBuilder._guess_category_from_evidence(evidence)

    @staticmethod
    def _recent_context_queries(
        recent_turns: list[TurnRecord] | None,
    ) -> tuple[str, ...]:
        return IntentPromptBuilder._recent_context_queries(recent_turns)

    @staticmethod
    def _format_recent_turns(recent_turns) -> str:
        return IntentPromptBuilder._format_recent_turns(recent_turns)

    @staticmethod
    def _pending_summary(analysis: PlayerIntentAnalysis) -> dict:
        return IntentPromptBuilder._pending_summary(analysis)

    def _build_prompt(
        self,
        context: TurnContext,
        player_input: str,
        *,
        recent_turns: list[TurnRecord] | None = None,
        evidence_text: str,
        pending_analysis: PlayerIntentAnalysis | None = None,
        correction_evidence_text: str | None = None,
    ) -> tuple[str, dict[str, int]]:
        try:
            return self.prompt_builder.build(
                context,
                player_input,
                recent_turns=recent_turns,
                evidence_text=evidence_text,
                pending_analysis=pending_analysis,
                correction_evidence_text=correction_evidence_text,
            )
        except IntentPromptBuildError as exc:
            raise IntentInterpreterError(str(exc)) from exc

    def _log_normalization_diagnostics(
        self,
        diagnostics: IntentNormalizationDiagnostics,
    ) -> None:
            if diagnostics.canonicalized_step_indices:
                logger.warning(
                    "llm.intent.step_indices_canonicalized",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "step_count": len(diagnostics.canonicalized_step_indices),
                        "reported_indices": list(diagnostics.canonicalized_step_indices),
                        "normalized_indices": list(range(len(diagnostics.canonicalized_step_indices))),
                        "normalization": "steps_array_position",
                    },
                )
            if diagnostics.intent_surface_rules:
                logger.info(
                    "llm.intent.surface_normalization_applied",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "rule_ids": list(diagnostics.intent_surface_rules),
                    },
                )
            surface_sanitization = diagnostics.surface_sanitization
            if (
                surface_sanitization.dropped_ungrounded_target_mentions
                or surface_sanitization.dropped_ungrounded_action_arguments
                or surface_sanitization.dropped_ungrounded_relation_claims
                or surface_sanitization.dropped_ungrounded_action_predicates
                or surface_sanitization.widened_relation_evidence_spans
            ):
                logger.warning(
                    "llm.intent.ungrounded_surface_fields_normalized",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "dropped_target_mentions": (
                            surface_sanitization.dropped_ungrounded_target_mentions
                        ),
                        "dropped_action_arguments": (
                            surface_sanitization.dropped_ungrounded_action_arguments
                        ),
                        "dropped_relation_claims": (
                            surface_sanitization.dropped_ungrounded_relation_claims
                        ),
                        "dropped_action_predicates": (
                            surface_sanitization.dropped_ungrounded_action_predicates
                        ),
                        "widened_relation_evidence_spans": (
                            surface_sanitization.widened_relation_evidence_spans
                        ),
                    },
                )
            if diagnostics.cleared_attribution_indices:
                logger.warning(
                    "llm.intent.ungrounded_attributions_cleared",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "step_indices": list(diagnostics.cleared_attribution_indices),
                        "normalization": "attributed_to_null",
                    },
                )
            if diagnostics.non_action_category is not None:
                logger.warning(
                    "llm.intent.non_action_active_step_cleared",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "category": diagnostics.non_action_category,
                        "discarded_active_step_index": diagnostics.discarded_active_step_index,
                        "normalization": "active_step_index_null",
                    },
                )
            if diagnostics.explicit_npc_speech_normalized:
                logger.warning(
                    "llm.intent.explicit_npc_speech_normalized",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "normalization": "report_to_dialogue",
                        "surface_signal_count": diagnostics.npc_speech_signal_count,
                    },
                )
            if diagnostics.compound_dialogue_action_normalized:
                logger.info(
                    "llm.intent.compound_dialogue_action_normalized",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "normalization": "dialogue_then_active_player_action",
                    },
                )
            if diagnostics.unverified_named_speaker_dialogue_normalized:
                logger.info(
                    "llm.intent.unverified_named_speaker_dialogue_normalized",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "normalization": "literal_named_quoted_speaker",
                    },
                )
            if diagnostics.dropped_action_shadow_relation_claims:
                logger.warning(
                    "llm.intent.action_shadow_relation_claims_dropped",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "dropped_count": diagnostics.dropped_action_shadow_relation_claims,
                        "normalization": "action_is_not_a_world_relation",
                    },
                )
            if diagnostics.semantic_action_rules or diagnostics.semantic_relation_rules:
                logger.info(
                    "llm.intent.semantic_surface_rules_applied",
                    extra={
                        "provider_role": "intent",
                        "provider_model": getattr(self.provider, "model", None),
                        "action_rule_ids": list(diagnostics.semantic_action_rules),
                        "relation_rule_ids": list(diagnostics.semantic_relation_rules),
                        "action_rule_count": len(diagnostics.semantic_action_rules),
                        "relation_rule_count": len(diagnostics.semantic_relation_rules),
                    },
                )

    def interpret(
        self,
        context: TurnContext,
        player_input: str,
        *,
        recent_turns: list[TurnRecord] | None = None,
        evidence_text: str | None = None,
    ) -> PlayerIntentAnalysis:
        result = self._interpret(
            context,
            player_input,
            recent_turns=recent_turns,
            evidence_text=evidence_text,
        )
        if not isinstance(result, PlayerIntentAnalysis):
            raise IntentInterpreterError(
                "normal intent interpretation returned correction metadata"
            )
        return result

    def understand_pending(
        self,
        context: TurnContext,
        player_input: str,
        *,
        pending_analysis: PlayerIntentAnalysis,
        correction_evidence_text: str,
        recent_turns: list[TurnRecord] | None = None,
        evidence_text: str | None = None,
    ) -> IntentInterpretationResult:
        if not isinstance(pending_analysis, PlayerIntentAnalysis):
            raise TypeError("pending_analysis must be a PlayerIntentAnalysis")
        if (
            not isinstance(correction_evidence_text, str)
            or not correction_evidence_text.strip()
            or len(correction_evidence_text) > 5000
        ):
            raise ValueError("correction_evidence_text must contain 1-5000 characters")
        result = self._interpret(
            context,
            player_input,
            recent_turns=recent_turns,
            evidence_text=evidence_text,
            pending_analysis=pending_analysis,
            correction_evidence_text=correction_evidence_text,
        )
        if not isinstance(result, tuple):
            raise IntentInterpreterError(
                "pending correction returned no correction metadata"
            )
        analysis, corrections = result
        try:
            self.pending_correction_protocol.verify_provider_result(
                pending_analysis,
                analysis=analysis,
                corrections=corrections,
                correction_evidence_text=correction_evidence_text,
            )
        except PendingIntentCorrectionProtocolError as exc:
            raise IntentInterpreterError(str(exc)) from exc
        return IntentInterpretationResult(
            analysis=analysis,
            corrections=corrections,
        )

    def _interpret(
        self,
        context: TurnContext,
        player_input: str,
        *,
        recent_turns: list[TurnRecord] | None,
        evidence_text: str | None,
        pending_analysis: PlayerIntentAnalysis | None = None,
        correction_evidence_text: str | None = None,
    ) -> (
        PlayerIntentAnalysis
        | tuple[PlayerIntentAnalysis, tuple[PendingIntentCorrection, ...]]
    ):
        if not isinstance(context, TurnContext):
            raise TypeError("context must be a TurnContext")
        if not isinstance(player_input, str) or not player_input.strip():
            raise ValueError("player_input must be a non-empty string")
        if evidence_text is not None and (
            not isinstance(evidence_text, str) or not evidence_text.strip()
        ):
            raise ValueError("evidence_text must be a non-empty string or None")
        evidence = evidence_text if evidence_text is not None else player_input
        if len(evidence) > 20000:
            raise ValueError("evidence_text must not exceed 20000 characters")
        prompt, section_sizes = self._build_prompt(
            context,
            player_input,
            recent_turns=recent_turns,
            evidence_text=evidence,
            pending_analysis=pending_analysis,
            correction_evidence_text=correction_evidence_text,
        )
        schema = (
            INTENT_CORRECTION_RESPONSE_SCHEMA
            if pending_analysis is not None
            else INTENT_ANALYSIS_RESPONSE_SCHEMA
        )
        started = perf_counter()
        try:
            raw = self.provider.generate_structured(prompt, schema=schema)
        except Exception as exc:
            logger.warning(
                "llm.provider.failed",
                extra={
                    "provider_role": "intent",
                    "provider_model": getattr(self.provider, "model", None),
                    "duration_ms": round((perf_counter() - started) * 1000, 3),
                    "prompt_bytes": len(prompt.encode("utf-8")),
                    "error_type": type(exc).__name__,
                    "prompt_section_bytes": section_sizes,
                },
            )
            raise IntentInterpreterError("intent provider failed") from exc
        logger.info(
            "llm.provider.completed",
            extra={
                "provider_role": "intent",
                "provider_model": getattr(self.provider, "model", None),
                "duration_ms": round((perf_counter() - started) * 1000, 3),
                "prompt_bytes": len(prompt.encode("utf-8")),
                "prompt_section_bytes": section_sizes,
                "response_chars": len(raw) if isinstance(raw, str) else None,
            },
        )
        if not isinstance(raw, str):
            raise IntentInterpreterError("intent provider returned non-text")
        try:
            validated = self.response_validator.validate(
                raw,
                player_input=player_input,
                evidence_text=evidence,
                pending_analysis=pending_analysis,
                correction_evidence_text=correction_evidence_text,
            )
        except IntentResponseValidationError as exc:
            safe_slot_diagnostics: dict[str, object] = {}
            if exc.selected_slot_id is not None and exc.selected_slot_type is not None:
                safe_slot_diagnostics = {
                    "correction_selected_slot_id": exc.selected_slot_id,
                    "correction_selected_slot_type": exc.selected_slot_type,
                }
            if exc.matching_slot_id is not None and exc.matching_slot_type is not None:
                safe_slot_diagnostics.update({
                    "correction_matching_slot_id": exc.matching_slot_id,
                    "correction_matching_slot_type": exc.matching_slot_type,
                })
            logger.warning(
                "llm.intent.invalid_response",
                extra={
                    "provider_role": "intent",
                    "provider_model": getattr(self.provider, "model", None),
                    "error_type": exc.error_type,
                    "validation_stage": exc.validation_stage,
                    "validation_code": exc.validation_code,
                    "validation_field": exc.validation_field,
                    "validation_reason": exc.validation_reason,
                    **safe_slot_diagnostics,
                },
            )
            detail = (
                f"invalid intent response at {exc.validation_stage}: "
                f"{exc.validation_code}"
            )
            if exc.validation_field is not None:
                detail += f" (field={exc.validation_field})"
            raise IntentInterpreterError(
                detail,
                validation_stage=exc.validation_stage,
                validation_code=exc.validation_code,
                validation_field=exc.validation_field,
                validation_reason=exc.validation_reason,
            ) from exc

        analysis = validated.analysis
        if validated.correction_status is not None:
            logger.info(
                "llm.intent.correction_completed",
                extra={
                    "provider_role": "intent",
                    "provider_model": getattr(self.provider, "model", None),
                    "correction_status": validated.correction_status,
                    "correction_count": len(validated.corrections),
                    "requires_clarification": analysis.requires_clarification,
                },
            )
            return analysis, validated.corrections

        if validated.normalization_diagnostics is None:
            raise IntentInterpreterError(
                "validated normal intent response omitted normalization diagnostics"
            )
        self._log_normalization_diagnostics(validated.normalization_diagnostics)
        logger.info(
            "llm.intent.analysis_completed",
            extra={
                "provider_role": "intent",
                "provider_model": getattr(self.provider, "model", None),
                "result_family": analysis.category.value,
                "schema_version": analysis.schema_version,
                "step_count": len(analysis.steps),
                "active_step_index": analysis.active_step_index,
                "requires_clarification": analysis.requires_clarification,
                "correction_count": len(validated.corrections),
            },
        )
        return analysis
