from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from models.intent_validation_diagnostics import IntentAnalysisValidationError
from models.pending_intent_correction import (
    PendingCorrectionSelectionError,
    PendingIntentCorrection,
)
from models.player_intent_analysis import PlayerIntentAnalysis

from .intent_normalization_pipeline import (
    IntentNormalizationDiagnostics,
    IntentNormalizationPipeline,
)
from .pending_intent_correction_protocol import (
    PendingIntentCorrectionProtocol,
)


@dataclass(frozen=True, slots=True)
class IntentResponseValidationResult:
    """One typed, validated response at the LLM trust boundary."""

    analysis: PlayerIntentAnalysis
    corrections: tuple[PendingIntentCorrection, ...] = ()
    normalization_diagnostics: IntentNormalizationDiagnostics | None = None
    correction_status: str | None = None


class IntentResponseValidationError(ValueError):
    """Safe structured failure for a rejected intent-provider response."""

    def __init__(
        self,
        *,
        validation_stage: str,
        validation_code: str,
        validation_field: str | None = None,
        validation_reason: str | None = None,
        error_type: str,
        selected_slot_id: int | None = None,
        selected_slot_type: str | None = None,
        matching_slot_id: int | None = None,
        matching_slot_type: str | None = None,
    ) -> None:
        self.validation_stage = validation_stage
        self.validation_code = validation_code
        self.validation_field = validation_field
        self.validation_reason = validation_reason
        self.error_type = error_type
        self.selected_slot_id = selected_slot_id
        self.selected_slot_type = selected_slot_type
        self.matching_slot_id = matching_slot_id
        self.matching_slot_type = matching_slot_type
        # Do not expose rejected model values or raw provider completions.
        super().__init__(
            f"invalid intent response at {validation_stage}: {validation_code}"
        )


class IntentResponseValidator:
    """Decode and validate the single structured response from the intent LLM.

    Normal intent payloads pass through the existing deterministic
    IntentNormalizationPipeline. Pending corrections are delegated to the
    edit-only PendingIntentCorrectionProtocol. This component has no provider,
    prompt, persistence, mechanics or world-write dependency.
    """

    def __init__(
        self,
        normalization_pipeline: IntentNormalizationPipeline,
        pending_correction_protocol: PendingIntentCorrectionProtocol,
    ) -> None:
        if not isinstance(normalization_pipeline, IntentNormalizationPipeline):
            raise TypeError(
                "normalization_pipeline must be an IntentNormalizationPipeline"
            )
        if not isinstance(
            pending_correction_protocol,
            PendingIntentCorrectionProtocol,
        ):
            raise TypeError(
                "pending_correction_protocol must be a PendingIntentCorrectionProtocol"
            )
        self.normalization_pipeline = normalization_pipeline
        self.pending_correction_protocol = pending_correction_protocol

    def validate(
        self,
        raw: str,
        *,
        player_input: str,
        evidence_text: str,
        pending_analysis: PlayerIntentAnalysis | None = None,
        correction_evidence_text: str | None = None,
    ) -> IntentResponseValidationResult:
        """Decode one completion and return only a validated typed result."""
        validation_stage = "json_decode"
        try:
            payload = json.loads(raw)
            validation_stage = "top_level_contract"
            if not isinstance(payload, dict):
                raise TypeError("intent response must be an object")

            if pending_analysis is not None:
                validation_stage = "pending_corrections_validation"
                outcome = self.pending_correction_protocol.validate_provider_payload(
                    payload,
                    pending_analysis=pending_analysis,
                    correction_evidence_text=correction_evidence_text or "",
                )
                return IntentResponseValidationResult(
                    analysis=outcome.analysis,
                    corrections=outcome.corrections,
                    correction_status=outcome.status,
                )

            if set(payload) != {"intent_analysis"}:
                raise ValueError("intent response has missing or unexpected fields")

            validation_stage = "intent_analysis_validation"
            normalization_result = self.normalization_pipeline.normalize(
                payload["intent_analysis"],
                player_input=player_input,
                evidence_text=evidence_text,
            )
            return IntentResponseValidationResult(
                analysis=normalization_result.analysis,
                normalization_diagnostics=normalization_result.diagnostics,
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise self._diagnose_failure(validation_stage, exc) from exc

    @staticmethod
    def _diagnose_failure(
        validation_stage: str,
        error: BaseException,
    ) -> IntentResponseValidationError:
        """Map internal failures to bounded codes and safe field diagnostics."""
        validation_field = None
        validation_reason = None
        if isinstance(error, IntentAnalysisValidationError):
            validation_code = error.validation_code
            validation_field = error.validation_field
            validation_reason = error.validation_reason
        elif isinstance(error, json.JSONDecodeError):
            validation_code = "malformed_json"
        elif isinstance(error, KeyError):
            validation_code = "missing_field"
        elif isinstance(error, TypeError):
            validation_code = "invalid_type"
        elif validation_stage == "top_level_contract":
            validation_code = "invalid_top_level_contract"
        elif validation_stage == "pending_corrections_validation":
            validation_code = "invalid_pending_corrections"
            validation_reason = {
                "intent correction slot_id is outside the catalogue range":
                    "correction_slot_id_out_of_range",
                "intent correction slot_id is not available in pending state":
                    "correction_slot_id_unavailable",
                "intent correction previous_value matches another pending slot":
                    "correction_previous_value_matches_other_slot",
                "intent correction previous_value does not match selected pending slot":
                    "correction_previous_value_mismatch",
                "pending corrections must select distinct slot IDs":
                    "duplicate_correction_slot_id",
            }.get(str(error))
        else:
            validation_code = "schema_or_evidence_validation_failed"

        selected_slot_id = None
        selected_slot_type = None
        matching_slot_id = None
        matching_slot_type = None
        if isinstance(error, PendingCorrectionSelectionError):
            validation_reason = error.reason_code
            selected_slot_id = error.selected_slot_id
            selected_slot_type = error.selected_slot.value
            if error.matching_slot_id is not None and error.matching_slot is not None:
                matching_slot_id = error.matching_slot_id
                matching_slot_type = error.matching_slot.value

        return IntentResponseValidationError(
            validation_stage=validation_stage,
            validation_code=validation_code,
            validation_field=validation_field,
            validation_reason=validation_reason,
            error_type=type(error).__name__,
            selected_slot_id=selected_slot_id,
            selected_slot_type=selected_slot_type,
            matching_slot_id=matching_slot_id,
            matching_slot_type=matching_slot_type,
        )
