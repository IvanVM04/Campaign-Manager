from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from models.pending_intent_correction import (
    PendingIntentCorrection,
    apply_pending_intent_corrections,
)
from models.player_intent_analysis import PlayerIntentAnalysis


@dataclass(frozen=True, slots=True)
class PendingIntentCorrectionOutcome:
    """Canonical result of one provider correction response."""

    status: str
    analysis: PlayerIntentAnalysis
    corrections: tuple[PendingIntentCorrection, ...]


class PendingIntentCorrectionProtocolError(ValueError):
    """Safe failure raised when a pending correction cannot be verified."""


class PendingIntentCorrectionProtocol:
    """Validate and apply edit-only responses against a stored pending intent.

    This protocol owns response statuses, catalogue-bound slot selection,
    literal correction evidence, atomic batch application and the final
    no-untyped-field-change check. It has no provider, repository or commit
    dependency and cannot authorize a world mutation.
    """

    _EXPECTED_FIELDS = frozenset(
        {"status", "pending_corrections", "clarification_question"}
    )
    _STATUSES = frozenset({"corrected", "needs_clarification", "no_change"})

    def validate_provider_payload(
        self,
        payload: dict[str, Any],
        *,
        pending_analysis: PlayerIntentAnalysis,
        correction_evidence_text: str,
    ) -> PendingIntentCorrectionOutcome:
        """Validate one strict provider payload and stage its typed edits."""
        if set(payload) != self._EXPECTED_FIELDS:
            raise ValueError("correction response has missing or unexpected fields")

        status = payload["status"]
        if status not in self._STATUSES:
            raise ValueError("correction response has an unknown status")

        correction_payloads = payload["pending_corrections"]
        if (
            not isinstance(correction_payloads, list)
            or len(correction_payloads) > 4
        ):
            raise ValueError("pending_corrections must contain at most four items")

        correction_items: list[PendingIntentCorrection] = []
        seen_slot_ids: set[int] = set()
        for item in correction_payloads:
            if isinstance(item, dict):
                proposed_slot_id = item.get("slot_id")
                if (
                    isinstance(proposed_slot_id, int)
                    and not isinstance(proposed_slot_id, bool)
                ):
                    if proposed_slot_id in seen_slot_ids:
                        raise ValueError(
                            "pending corrections must select distinct slot IDs"
                        )
                    seen_slot_ids.add(proposed_slot_id)
            correction_items.append(
                PendingIntentCorrection.from_intent_payload(
                    item,
                    evidence_text=correction_evidence_text,
                    pending_analysis=pending_analysis,
                )
            )

        corrections = tuple(correction_items)
        clarification_question = payload["clarification_question"]
        if status == "corrected":
            if not corrections or clarification_question is not None:
                raise ValueError(
                    "corrected status requires edits and no clarification question"
                )
        elif status == "needs_clarification":
            if corrections:
                raise ValueError(
                    "needs_clarification status cannot include corrections"
                )
            if (
                not isinstance(clarification_question, str)
                or not clarification_question.strip()
                or len(clarification_question) > 300
            ):
                raise ValueError(
                    "needs_clarification status requires a bounded question"
                )
        elif corrections or clarification_question is not None:
            raise ValueError(
                "no_change status cannot include edits or a clarification question"
            )

        try:
            analysis = apply_pending_intent_corrections(
                pending_analysis,
                corrections,
                player_evidence_text=correction_evidence_text,
                require_catalogue_match=True,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "pending correction batch failed canonical validation"
            ) from exc

        if status == "needs_clarification":
            analysis = replace(
                analysis,
                requires_clarification=True,
                clarification_question=clarification_question,
            )
        elif status == "corrected":
            # A grounded explicit edit resolves the value being clarified.
            # no_change deliberately preserves any existing clarification.
            analysis = replace(
                analysis,
                requires_clarification=False,
                clarification_question=None,
            )

        return PendingIntentCorrectionOutcome(
            status=status,
            analysis=analysis,
            corrections=corrections,
        )

    def verify_provider_result(
        self,
        pending_analysis: PlayerIntentAnalysis,
        *,
        analysis: PlayerIntentAnalysis,
        corrections: tuple[PendingIntentCorrection, ...],
        correction_evidence_text: str,
    ) -> None:
        """Reject every re-analysis change not derivable from typed edits."""
        try:
            verified_analysis = apply_pending_intent_corrections(
                pending_analysis,
                corrections,
                player_evidence_text=correction_evidence_text,
                require_catalogue_match=True,
            )
        except (TypeError, ValueError) as exc:
            raise PendingIntentCorrectionProtocolError(
                "pending correction batch is not applicable to the stored interpretation"
            ) from exc

        expected_analysis = replace(
            verified_analysis,
            requires_clarification=analysis.requires_clarification,
            clarification_question=analysis.clarification_question,
        )
        if analysis != expected_analysis:
            raise PendingIntentCorrectionProtocolError(
                "correction response changed fields outside the typed correction contract"
            )
