from __future__ import annotations

import pytest

from services.context import ContextBuilder
from services.providers import FakeLLMProvider
from services.turns.intent_interpreter import IntentInterpreter, IntentInterpreterError
from services.turns.intent_prompt_builder import (
    IntentPromptBuildError,
    IntentPromptBuilder,
)


def _interpreter() -> IntentInterpreter:
    return IntentInterpreter(
        FakeLLMProvider(response="{}"),
        ContextBuilder(),
        max_prompt_bytes=5000,
        max_context_bytes=512,
    )


def test_interpreter_preserves_prompt_constants_as_builder_aliases() -> None:
    assert IntentInterpreter.SYSTEM_PROMPT is IntentPromptBuilder.SYSTEM_PROMPT
    assert IntentInterpreter.CORRECTION_SYSTEM_PROMPT is (
        IntentPromptBuilder.CORRECTION_SYSTEM_PROMPT
    )
    assert IntentInterpreter.FEW_SHOT_EXAMPLES is IntentPromptBuilder.FEW_SHOT_EXAMPLES


def test_interpreter_constructs_builder_with_same_context_and_budgets() -> None:
    interpreter = _interpreter()

    assert isinstance(interpreter.prompt_builder, IntentPromptBuilder)
    assert interpreter.prompt_builder.context_builder is interpreter.context_builder
    assert interpreter.prompt_builder.max_prompt_bytes == interpreter.max_prompt_bytes
    assert interpreter.prompt_builder.max_context_bytes == interpreter.max_context_bytes


def test_interpreter_build_prompt_delegates_through_compatibility_facade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interpreter = _interpreter()
    expected = ("prompt bytes stay unchanged", {"player_evidence": 5})
    calls: list[tuple[object, str, dict[str, object]]] = []

    def build(context: object, player_input: str, **kwargs: object):
        calls.append((context, player_input, kwargs))
        return expected

    monkeypatch.setattr(interpreter.prompt_builder, "build", build)

    context = object()
    result = interpreter._build_prompt(
        context,  # type: ignore[arg-type]
        "Abro la puerta.",
        recent_turns=None,
        evidence_text="Abro la puerta.",
    )

    assert result is expected
    assert calls == [
        (
            context,
            "Abro la puerta.",
            {
                "recent_turns": None,
                "evidence_text": "Abro la puerta.",
                "pending_analysis": None,
                "correction_evidence_text": None,
            },
        )
    ]


def test_interpreter_translates_prompt_builder_errors_to_its_public_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interpreter = _interpreter()

    def fail(_context: object, _player_input: str, **_kwargs: object):
        raise IntentPromptBuildError("bounded prompt cannot be built")

    monkeypatch.setattr(interpreter.prompt_builder, "build", fail)

    with pytest.raises(IntentInterpreterError, match="bounded prompt cannot be built"):
        interpreter._build_prompt(
            object(),  # type: ignore[arg-type]
            "Abro la puerta.",
            evidence_text="Abro la puerta.",
        )


def test_prompt_builder_retains_its_independent_budget_validation() -> None:
    with pytest.raises(TypeError, match="context_builder"):
        IntentPromptBuilder(context_builder=object())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="max_context_bytes"):
        IntentPromptBuilder(max_prompt_bytes=100, max_context_bytes=101)

    with pytest.raises(ValueError, match="max_prompt_bytes"):
        IntentPromptBuilder(max_prompt_bytes=0)
