from __future__ import annotations

import json
from dataclasses import replace

import pytest

from models.pending_intent_correction import build_pending_correction_candidates
from services.turns.intent_normalization_pipeline import IntentNormalizationPipeline
from services.turns.intent_response_validator import (
    IntentResponseValidationError,
    IntentResponseValidator,
)
from services.turns.pending_intent_correction_protocol import (
    PendingIntentCorrectionProtocol,
    PendingIntentCorrectionProtocolError,
)
from tests.test_intent_validation_diagnostics import _payload, _source
from tests.test_pending_intent_correction_flow import CORRECTION, _pending_analysis


def _validator() -> IntentResponseValidator:
    return IntentResponseValidator(
        IntentNormalizationPipeline(),
        PendingIntentCorrectionProtocol(),
    )


def _correction_payload(pending):
    candidate = next(
        item
        for item in build_pending_correction_candidates(pending)
        if item.slot.value == "action_argument"
        and item.current_value == "Mara"
    )
    return {
        "slot_id": candidate.slot_id,
        "previous_value": "Mara",
        "replacement": {"text": "Aldric", "kind_hint": "character"},
        "source_excerpt": CORRECTION,
    }


def test_normal_response_is_strictly_normalized_and_returns_diagnostics():
    payload = {"intent_analysis": _payload()}

    result = _validator().validate(
        json.dumps(payload),
        player_input=_source(),
        evidence_text=_source(),
    )

    assert result.analysis.category.value == "action"
    assert result.normalization_diagnostics is not None
    assert result.corrections == ()
    assert result.correction_status is None


@pytest.mark.parametrize(
    ("raw", "stage", "code"),
    [
        ("{not-json", "json_decode", "malformed_json"),
        ('["not", "an object"]', "top_level_contract", "invalid_top_level_contract"),
        (
            json.dumps({"intent_analysis": _payload(), "unexpected": True}),
            "top_level_contract",
            "invalid_top_level_contract",
        ),
    ],
)
def test_invalid_normal_response_has_stable_safe_diagnostics(raw, stage, code):
    with pytest.raises(IntentResponseValidationError) as captured:
        _validator().validate(
            raw,
            player_input=_source(),
            evidence_text=_source(),
        )

    assert captured.value.validation_stage == stage
    assert captured.value.validation_code == code
    assert "not-json" not in str(captured.value)


def test_normal_response_preserves_field_level_evidence_diagnostics():
    payload = _payload()
    payload["steps"][0]["action_frame"]["predicate"] = "PRIVATE_COMPLETION"

    with pytest.raises(IntentResponseValidationError) as captured:
        _validator().validate(
            json.dumps({"intent_analysis": payload}),
            player_input=_source(),
            evidence_text=_source(),
        )

    assert captured.value.validation_stage == "intent_analysis_validation"
    assert captured.value.validation_code == "evidence_not_in_player_text"
    assert captured.value.validation_field == "steps[].action_frame.predicate"
    assert captured.value.validation_reason == "evidence_mismatch"
    assert "PRIVATE_COMPLETION" not in str(captured.value)


def test_corrected_response_uses_the_pending_catalogue_and_typed_edit():
    pending = _pending_analysis()
    protocol = PendingIntentCorrectionProtocol()
    correction = _correction_payload(pending)
    response = {
        "status": "corrected",
        "pending_corrections": [correction],
        "clarification_question": None,
    }

    outcome = protocol.validate_provider_payload(
        response,
        pending_analysis=pending,
        correction_evidence_text=CORRECTION,
    )

    assert outcome.status == "corrected"
    assert len(outcome.corrections) == 1
    assert outcome.analysis.steps[0].target_mentions[-1] == "Aldric"
    protocol.verify_provider_result(
        pending,
        analysis=outcome.analysis,
        corrections=outcome.corrections,
        correction_evidence_text=CORRECTION,
    )


def test_needs_clarification_status_cannot_apply_edits_and_is_bounded():
    pending = _pending_analysis()
    protocol = PendingIntentCorrectionProtocol()
    outcome = protocol.validate_provider_payload(
        {
            "status": "needs_clarification",
            "pending_corrections": [],
            "clarification_question": "¿A quién te refieres?",
        },
        pending_analysis=pending,
        correction_evidence_text=CORRECTION,
    )

    assert outcome.corrections == ()
    assert outcome.analysis.requires_clarification
    assert outcome.analysis.clarification_question == "¿A quién te refieres?"

    with pytest.raises(ValueError, match="cannot include corrections"):
        protocol.validate_provider_payload(
            {
                "status": "needs_clarification",
                "pending_corrections": [_correction_payload(pending)],
                "clarification_question": "¿A quién?",
            },
            pending_analysis=pending,
            correction_evidence_text=CORRECTION,
        )


def test_no_change_preserves_an_existing_pending_clarification():
    pending = replace(
        _pending_analysis(),
        requires_clarification=True,
        clarification_question="¿A quién entregas la llave?",
    )
    outcome = PendingIntentCorrectionProtocol().validate_provider_payload(
        {
            "status": "no_change",
            "pending_corrections": [],
            "clarification_question": None,
        },
        pending_analysis=pending,
        correction_evidence_text=CORRECTION,
    )

    assert outcome.analysis is pending
    assert outcome.analysis.requires_clarification
    assert outcome.analysis.clarification_question == "¿A quién entregas la llave?"


def test_duplicate_catalogue_slot_selection_is_rejected_before_application():
    pending = _pending_analysis()
    correction = _correction_payload(pending)
    response = {
        "status": "corrected",
        "pending_corrections": [correction, correction],
        "clarification_question": None,
    }

    with pytest.raises(ValueError, match="distinct slot IDs"):
        PendingIntentCorrectionProtocol().validate_provider_payload(
            response,
            pending_analysis=pending,
            correction_evidence_text=CORRECTION,
        )


def test_pending_protocol_rejects_untyped_changes_from_provider_reanalysis():
    pending = _pending_analysis()
    protocol = PendingIntentCorrectionProtocol()
    outcome = protocol.validate_provider_payload(
        {
            "status": "corrected",
            "pending_corrections": [_correction_payload(pending)],
            "clarification_question": None,
        },
        pending_analysis=pending,
        correction_evidence_text=CORRECTION,
    )
    tampered = replace(
        outcome.analysis,
        steps=(
            replace(
                outcome.analysis.steps[0],
                action="deliver the key and add an unrelated mutation",
            ),
        ),
    )

    with pytest.raises(
        PendingIntentCorrectionProtocolError,
        match="outside the typed correction contract",
    ):
        protocol.verify_provider_result(
            pending,
            analysis=tampered,
            corrections=outcome.corrections,
            correction_evidence_text=CORRECTION,
        )
