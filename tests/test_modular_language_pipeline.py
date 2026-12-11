import json
from types import SimpleNamespace

import pytest

from models.campaign_state import CampaignState
from models.character_state import CharacterState
from models.entity import Entity
from models.intent_validation_diagnostics import IntentAnalysisValidationError
from models.mechanics import MechanicsDecisionType
from models.player_intent_analysis import PlayerIntentAnalysis
from models.resolved_conversation_reference import ResolvedConversationReference
from models.resolved_world_reference import (
    ResolvedWorldReference,
    WorldReferenceCategory,
)
from models.session_state import SessionState
from models.turn_context import TurnContext
from models.turn_record import TurnRecord
from models.world_context_projection import (
    ContextProjectionDiagnostics,
    WorldContextProjection,
)
from models.world_state import WorldState
from services.providers import FakeLLMProvider
from services.turns import IntentInterpreter, MechanicsAdjudicator
from services.turns.intent_interpreter import IntentInterpreterError
from services.turns.intent_response_schema import (
    INTENT_ANALYSIS_RESPONSE_SCHEMA,
    INTENT_CORRECTION_RESPONSE_SCHEMA,
    MECHANICS_ONLY_RESPONSE_SCHEMA,
)


def _context(*, active_character=True):
    return TurnContext(
        campaign=CampaignState(campaign_id=1, name="Test"),
        current_session=SessionState(session_id=1, number=1, title="Test"),
        active_character=(
            CharacterState(entity_id=20) if active_character else None
        ),
        world=WorldState(),
    )


def _analysis_payload(
    *,
    modality="attempted",
    polarity="positive",
    reported_outcome="not_claimed",
    active_step_index=0,
    category="action",
    source_excerpt="Abro la puerta.",
    action="abrir la puerta",
    predicate="Abro",
):
    return {
        "schema_version": 2,
        "category": category,
        "steps": [{
            "index": 0,
            "source_excerpt": source_excerpt,
            "actor": "player",
            "action": action,
            "modality": modality,
            "polarity": polarity,
            "reported_outcome": reported_outcome,
            "target_mentions": ["la puerta"],
            "attributed_to": None,
            "action_frame": {
                "predicate": predicate,
                "family": "interaction",
                "arguments": [{
                    "role": "theme",
                    "mention": {
                        "text": "la puerta",
                        "kind_hint": "world_entity",
                    },
                }],
            },
        }],
        "active_step_index": active_step_index,
        "requires_clarification": False,
        "clarification_question": None,
        "relation_claims": [],
    }


def test_intent_interpreter_attributes_visible_npc_quotes_from_recent_turns():
    context = _context()
    context.world.entities[77] = Entity(
        id=77,
        name="Aldric",
        entity_type="npc",
        active=True,
    )
    provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": {
            "schema_version": 2,
            "category": "dialogue",
            "steps": [{
                "index": 0,
                "source_excerpt": "Le digo que sí.",
                "actor": "player",
                "action": "responder afirmativamente",
                "modality": "dialogue",
                "polarity": "positive",
                "reported_outcome": "not_claimed",
                "target_mentions": [],
                "attributed_to": None,
                "action_frame": {
                    "predicate": "digo",
                    "family": "communication",
                    "arguments": [],
                },
            }],
            "active_step_index": None,
            "requires_clarification": False,
            "clarification_question": None,
            "relation_claims": [],
        },
    }))
    recent_turns = [
        TurnRecord(
            id=12,
            player_input="Hablo con Aldric.",
            narrative='Aldric pregunta: «¿Vienes conmigo?»',
        )
    ]

    analysis = IntentInterpreter(provider).interpret(
        context,
        "Le digo que sí.",
        recent_turns=recent_turns,
    )

    assert analysis.category.value == "dialogue"
    assert "NPC Aldric (turno 12)" in provider.prompts[0]
    assert "¿Vienes conmigo?" in provider.prompts[0]
    assert "citas de npc visible etiquetadas" in provider.prompts[0].casefold()


def test_intent_interpreter_emits_only_shared_semantic_analysis():
    provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    interpreter = IntentInterpreter(provider)

    analysis = interpreter.interpret(_context(), "Abro la puerta.")

    assert analysis.schema_version == 2
    assert analysis.is_actionable is True
    assert analysis.steps[0].action_frame.arguments[0].role.value == "theme"
    assert provider.call_count == 1
    assert INTENT_ANALYSIS_RESPONSE_SCHEMA["required"] == ["intent_analysis"]
    assert set(INTENT_ANALYSIS_RESPONSE_SCHEMA["properties"]) == {"intent_analysis"}
    assert "mechanics_decision" not in INTENT_ANALYSIS_RESPONSE_SCHEMA["properties"]
    assert "HISTORIAL VISIBLE DEL MISMO CHAT" in provider.prompts[0]
    assert "EVIDENCIA ESCRITA POR EL JUGADOR" in provider.prompts[0]
    assert "únicamente category=\"action\" o" in provider.prompts[0]
    assert "active_step_index" in provider.prompts[0]
    assert "debe ser null" in provider.prompts[0]
    assert "index es exactamente la posición 0-based" in provider.prompts[0]


@pytest.mark.parametrize(
    ("category", "modality"),
    [
        ("question", "question"),
        ("dialogue", "dialogue"),
        ("report", "reported"),
        ("plan", "planned"),
        ("correction", "correction"),
        ("unknown", "unknown"),
    ],
)
def test_intent_interpreter_clears_active_step_for_non_action_categories(
    category,
    modality,
    caplog,
):
    source = "Cambiando de tema, ¿qué ocurre en la biblioteca?"
    intent_payload = _analysis_payload(
        category=category,
        modality=modality,
        active_step_index=0,
        source_excerpt=source,
        action="preguntar qué ocurre en la biblioteca",
        predicate="ocurre",
    )
    intent_payload["steps"][0]["target_mentions"] = []
    intent_payload["steps"][0]["action_frame"]["arguments"] = []
    provider = FakeLLMProvider(
        response=json.dumps({"intent_analysis": intent_payload}),
    )

    analysis = IntentInterpreter(provider).interpret(_context(), source)

    assert analysis.category.value == category
    assert analysis.active_step_index is None
    assert analysis.is_actionable is False
    assert provider.call_count == 1
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    decision = MechanicsAdjudicator(mechanics_provider).adjudicate_analysis(
        _context(),
        analysis,
    )
    assert decision.decision is MechanicsDecisionType.NONE
    assert mechanics_provider.call_count == 0
    normalization_record = next(
        record
        for record in caplog.records
        if record.getMessage() == "llm.intent.non_action_active_step_cleared"
    )
    assert normalization_record.category == category
    assert normalization_record.discarded_active_step_index == 0
    assert normalization_record.normalization == "active_step_index_null"


def test_intent_interpreter_canonicalizes_step_indices_without_reordering(
    caplog,
):
    source = "Abro la puerta y saludo a Mara."
    intent_payload = _analysis_payload(
        source_excerpt="Abro la puerta",
        action="abrir la puerta",
        predicate="Abro",
    )
    intent_payload["steps"][0]["index"] = 1
    intent_payload["steps"].append({
        "index": 0,
        "source_excerpt": "saludo a Mara",
        "actor": "player",
        "action": "saludar a Mara",
        "modality": "planned",
        "polarity": "positive",
        "reported_outcome": "not_claimed",
        "target_mentions": ["Mara"],
        "attributed_to": None,
        "action_frame": {
            "predicate": "saludo",
            "family": "communication",
            "arguments": [{
                "role": "recipient",
                "mention": {
                    "text": "Mara",
                    "kind_hint": "character",
                },
            }],
        },
    })
    provider = FakeLLMProvider(
        response=json.dumps({"intent_analysis": intent_payload}),
    )

    analysis = IntentInterpreter(provider).interpret(_context(), source)

    assert [step.index for step in analysis.steps] == [0, 1]
    assert [step.action for step in analysis.steps] == [
        "abrir la puerta",
        "saludar a Mara",
    ]
    assert analysis.active_step_index == 0
    assert analysis.is_actionable is True
    record = next(
        item
        for item in caplog.records
        if item.getMessage() == "llm.intent.step_indices_canonicalized"
    )
    assert record.step_count == 2
    assert record.reported_indices == [1, 0]
    assert record.normalized_indices == [0, 1]
    assert record.normalization == "steps_array_position"


def test_intent_interpreter_clears_attribution_supported_only_by_history(caplog):
    source = "Cambiando de tema, ¿qué ocurre en la biblioteca?"
    payload = _analysis_payload(
        category="question",
        modality="question",
        active_step_index=None,
        source_excerpt=source,
        action="preguntar qué ocurre en la biblioteca",
        predicate="ocurre",
    )
    payload["steps"][0]["target_mentions"] = []
    payload["steps"][0]["attributed_to"] = "Mara"
    payload["steps"][0]["action_frame"]["arguments"] = []
    provider = FakeLLMProvider(
        response=json.dumps({"intent_analysis": payload}),
    )
    recent_turns = [
        TurnRecord(
            id=501,
            player_input="Hablo con Mara sobre el contrato.",
            narrative="",
        )
    ]

    analysis = IntentInterpreter(provider).interpret(
        _context(),
        source,
        recent_turns=recent_turns,
    )

    assert analysis.category.value == "question"
    assert analysis.active_step_index is None
    assert analysis.steps[0].attributed_to is None
    record = next(
        item
        for item in caplog.records
        if item.getMessage() == "llm.intent.ungrounded_attributions_cleared"
    )
    assert record.step_indices == [0]
    assert record.normalization == "attributed_to_null"


def test_intent_interpreter_preserves_literal_current_step_attribution():
    source = "Aldric me cuenta que el capitán salió al amanecer."
    payload = _analysis_payload(
        category="report",
        modality="reported",
        active_step_index=None,
        source_excerpt=source,
        action="Aldric cuenta que el capitán salió al amanecer",
        predicate="cuenta",
    )
    payload["steps"][0]["actor"] = "npc"
    payload["steps"][0]["target_mentions"] = []
    payload["steps"][0]["attributed_to"] = "Aldric"
    payload["steps"][0]["action_frame"]["arguments"] = []
    provider = FakeLLMProvider(
        response=json.dumps({"intent_analysis": payload}),
    )

    analysis = IntentInterpreter(provider).interpret(_context(), source)

    assert analysis.category.value == "report"
    assert analysis.steps[0].attributed_to == "Aldric"


def test_player_intent_domain_decoder_remains_strict_for_history_only_attribution():
    source = "Cambiando de tema, ¿qué ocurre en la biblioteca?"
    payload = _analysis_payload(
        category="question",
        modality="question",
        active_step_index=None,
        source_excerpt=source,
        action="preguntar qué ocurre en la biblioteca",
        predicate="ocurre",
    )
    payload["steps"][0]["target_mentions"] = []
    payload["steps"][0]["attributed_to"] = "Mara"
    payload["steps"][0]["action_frame"]["arguments"] = []

    with pytest.raises(IntentAnalysisValidationError) as captured:
        PlayerIntentAnalysis.from_payload(
            payload,
            source_text=source,
            evidence_text=source,
        )

    assert captured.value.validation_code == "evidence_not_in_player_text"
    assert captured.value.validation_field == "steps[].attributed_to"


def test_intent_interpreter_does_not_normalize_non_integer_step_index():
    intent_payload = _analysis_payload()
    intent_payload["steps"][0]["index"] = "0"
    provider = FakeLLMProvider(
        response=json.dumps({"intent_analysis": intent_payload}),
    )

    with pytest.raises(IntentInterpreterError) as captured:
        IntentInterpreter(provider).interpret(_context(), "Abro la puerta.")

    assert captured.value.validation_code == "invalid_step_order"


def test_intent_interpreter_does_not_normalize_an_out_of_range_active_step():
    intent_payload = _analysis_payload(
        category="question",
        modality="question",
        active_step_index=7,
        source_excerpt="¿Qué ocurre en la biblioteca?",
        action="preguntar qué ocurre en la biblioteca",
        predicate="ocurre",
    )
    intent_payload["steps"][0]["target_mentions"] = []
    intent_payload["steps"][0]["action_frame"]["arguments"] = []
    provider = FakeLLMProvider(
        response=json.dumps({"intent_analysis": intent_payload}),
    )

    with pytest.raises(IntentInterpreterError) as captured:
        IntentInterpreter(provider).interpret(
            _context(),
            "¿Qué ocurre en la biblioteca?",
        )

    assert captured.value.validation_code == "invalid_active_step"


def test_intent_interpreter_prompt_does_not_include_mechanics_or_character_stat_block():
    provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    interpreter = IntentInterpreter(provider)

    interpreter.interpret(_context(), "Abro la puerta.")

    prompt = provider.prompts[0].casefold()
    assert "cd:" not in prompt
    assert "salvaciones competentes" not in prompt
    assert "ventaja" not in prompt
    assert prompt.count("abro la puerta.") == 1


def test_intent_prompt_and_schema_preserve_literal_surface_evidence():
    provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    interpreter = IntentInterpreter(provider)

    interpreter.interpret(_context(), "Abro la puerta.")

    prompt = provider.prompts[0].casefold()
    assert "no lematices" in prompt
    assert "forma superficial exacta" in prompt
    assert "no sustituyas" in prompt
    assert "fragmento continuo" in prompt
    assert "conserva pronombres y demostrativos" in prompt

    intent_schema = INTENT_ANALYSIS_RESPONSE_SCHEMA["properties"][
        "intent_analysis"
    ]["properties"]
    step = intent_schema["steps"]["items"]["properties"]
    frame = step["action_frame"]["properties"]
    mention_text = frame["arguments"]["items"]["properties"]["mention"][
        "properties"
    ]["text"]["description"].casefold()
    assert "pronouns" in mention_text
    assert "exact literal surface mention" in mention_text

    predicate_description = frame["predicate"]["description"].casefold()
    assert "preserve conjugation" in predicate_description
    assert "do not lemmatize" in predicate_description

    relation = intent_schema["relation_claims"]["items"]["properties"]
    assert "do not lemmatize" in relation["predicate"]["description"].casefold()
    assert "contiguous" in step["source_excerpt"]["description"].casefold()
    assert "literal mentions" in step["target_mentions"]["description"].casefold()
    assert "literal temporal expression" in relation["temporal_expression"]["description"].casefold()
    assert "not literal evidence" in step["action"]["description"].casefold()

    correction_prompt = IntentInterpreter.CORRECTION_SYSTEM_PROMPT.casefold()
    assert "no lematices" in correction_prompt
    assert "fragmento continuo" in correction_prompt


def test_intent_interpreter_keeps_player_evidence_and_reports_byte_budget_failure():
    provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    interpreter = IntentInterpreter(
        provider,
        max_prompt_bytes=5000,
        max_context_bytes=512,
    )
    evidence = "Abro la puerta. " + ("evidencia " * 700)

    with pytest.raises(IntentInterpreterError, match="intent prompt exceeds byte budget"):
        interpreter.interpret(
            _context(),
            evidence,
            evidence_text=evidence,
        )

    assert provider.call_count == 0


def test_mechanics_adjudicator_receives_only_active_step_resolved_references():
    player_text = "Abro la puerta con la llave."
    payload = _analysis_payload(
        source_excerpt=player_text,
        action="abrir la puerta con la llave",
        predicate="Abro",
    )
    payload["steps"][0]["target_mentions"] = ["la puerta", "la llave"]
    payload["steps"][0]["action_frame"]["arguments"].append({
        "role": "instrument",
        "mention": {
            "text": "la llave",
            "kind_hint": "item_instance",
        },
    })
    analysis_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": payload,
    }))
    analysis = IntentInterpreter(analysis_provider).interpret(
        _context(),
        player_text,
    )
    provider = FakeLLMProvider(response=json.dumps({
        "decision": "skill_check",
        "skill": "athletics",
        "ability": "strength",
        "dc": 13,
        "reason": "La puerta se resiste.",
    }))
    resolved_entity = ResolvedConversationReference(
        mention="la puerta",
        entity_id=42,
        entity_name="Puerta de piedra",
        match_kind="explicit_alias",
        antecedent_turn_id=8,
    )
    resolved_item = ResolvedWorldReference(
        mention="la llave",
        category=WorldReferenceCategory.ITEM_INSTANCE,
        referent_id=73,
        name="Llave oxidada",
        match_kind="direct_name",
    )
    unrelated_entity = ResolvedConversationReference(
        mention="el guardia",
        entity_id=99,
        entity_name="Guardia del norte",
        match_kind="direct_name",
    )
    unrelated_item = ResolvedWorldReference(
        mention="el anillo",
        category=WorldReferenceCategory.ITEM_INSTANCE,
        referent_id=74,
        name="Anillo de plata",
        match_kind="direct_name",
    )

    decision = MechanicsAdjudicator(provider).adjudicate_analysis(
        _context(),
        analysis,
        resolved_references=(resolved_entity, unrelated_entity),
        resolved_world_references=(resolved_item, unrelated_item),
    )

    assert decision.decision is MechanicsDecisionType.SKILL_CHECK
    prompt = provider.prompts[0]
    assert "REFERENCIAS CANÓNICAS RESUELTAS POR EL BACKEND" in prompt
    assert '"canonical_id":42' in prompt
    assert '"canonical_id":73' in prompt
    assert '"canonical_name":"Puerta de piedra"' in prompt
    assert '"category":"item_instance"' in prompt
    assert '"canonical_id":99' not in prompt
    assert '"canonical_id":74' not in prompt


def test_mechanics_context_retrieval_uses_only_active_resolved_reference_names():
    from services.context import ContextBuilder

    class RecordingContextBuilder(ContextBuilder):
        def __init__(self):
            super().__init__()
            self.received_query = None
            self.received_supplemental_queries = ()

        def build(
            self,
            world,
            query,
            recent_turns=None,
            *,
            supplemental_queries=(),
            character_entity_id=None,
        ):
            self.received_query = query
            self.received_supplemental_queries = tuple(supplemental_queries)
            return {"context": "Hechos mecánicos de las referencias activas."}

    player_text = "Abro la puerta con la llave."
    payload = _analysis_payload(
        source_excerpt=player_text,
        action="abrir la puerta con la llave",
        predicate="Abro",
    )
    payload["steps"][0]["target_mentions"].append("la llave")
    payload["steps"][0]["action_frame"]["arguments"].append({
        "role": "instrument",
        "mention": {
            "text": "la llave",
            "kind_hint": "item_instance",
        },
    })
    analysis = IntentInterpreter(
        FakeLLMProvider(response=json.dumps({
            "intent_analysis": payload,
        }))
    ).interpret(_context(), player_text)
    context_builder = RecordingContextBuilder()
    provider = FakeLLMProvider(response='{"decision":"none"}')
    adjudicator = MechanicsAdjudicator(provider, context_builder)

    active_entity = ResolvedConversationReference(
        mention="la puerta",
        entity_id=42,
        entity_name="Puerta de piedra",
        match_kind="explicit_alias",
    )
    active_item = ResolvedWorldReference(
        mention="la llave",
        category=WorldReferenceCategory.ITEM_INSTANCE,
        referent_id=73,
        name="Llave oxidada",
        match_kind="direct_name",
    )
    unrelated_entity = ResolvedConversationReference(
        mention="el guardia",
        entity_id=99,
        entity_name="Guardia del norte",
        match_kind="direct_name",
    )
    unrelated_item = ResolvedWorldReference(
        mention="el anillo",
        category=WorldReferenceCategory.ITEM_INSTANCE,
        referent_id=74,
        name="Anillo de plata",
        match_kind="direct_name",
    )

    adjudicator.adjudicate_analysis(
        _context(),
        analysis,
        resolved_references=(active_entity, unrelated_entity),
        resolved_world_references=(active_item, unrelated_item),
    )

    queries = context_builder.received_supplemental_queries
    assert context_builder.received_query == "Abro la puerta con la llave."
    assert "Puerta de piedra" in queries
    assert "la puerta" in queries
    assert "Llave oxidada" in queries
    assert "la llave" in queries
    assert "Guardia del norte" not in queries
    assert "el guardia" not in queries
    assert "Anillo de plata" not in queries
    assert "el anillo" not in queries
    assert len(queries) == len(set(queries))
    assert provider.call_count == 1


def test_mechanics_only_parser_applies_safe_defaults_for_optional_modifiers():
    provider = FakeLLMProvider(response=json.dumps({
        "decision": "ability_check",
        "ability": "strength",
        "dc": 12,
        "reason": "La pared carece de asideros.",
    }))
    analysis_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    analysis = IntentInterpreter(analysis_provider).interpret(
        _context(),
        "Abro la puerta.",
    )

    decision = MechanicsAdjudicator(provider).adjudicate_analysis(
        _context(),
        analysis,
    )

    assert decision.decision is MechanicsDecisionType.ABILITY_CHECK
    assert decision.advantage is False
    assert decision.disadvantage is False
    assert decision.situational_modifier == 0


def test_mechanics_adjudicator_uses_only_active_validated_step_and_mechanics_schema():
    provider = FakeLLMProvider(response=json.dumps({
        "decision": "skill_check",
        "skill": "athletics",
        "ability": "strength",
        "dc": 15,
        "advantage": False,
        "disadvantage": False,
        "modifier": 0,
        "reason": "Forzar una puerta bloqueada.",
    }))
    analysis_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    analysis = IntentInterpreter(analysis_provider).interpret(
        _context(),
        "Abro la puerta.",
    )
    adjudicator = MechanicsAdjudicator(provider)

    decision = adjudicator.adjudicate_analysis(_context(), analysis)

    assert decision.decision is MechanicsDecisionType.SKILL_CHECK
    assert decision.skill.value == "athletics"
    assert provider.call_count == 1
    assert MECHANICS_ONLY_RESPONSE_SCHEMA["required"] == [
        "decision", "question", "dc", "advantage", "disadvantage",
        "modifier", "reason", "skill", "ability",
    ]
    assert "intent_analysis" not in MECHANICS_ONLY_RESPONSE_SCHEMA.get("properties", {})
    prompt = provider.prompts[0]
    assert "PASO ACTIVO VALIDADO" in prompt
    assert "Abro la puerta." in prompt
    assert "HISTORIAL RECIENTE" not in prompt
    assert "relation_claims" not in prompt


@pytest.mark.parametrize(
    "payload",
    [
        _analysis_payload(
            modality="observed",
            active_step_index=None,
        ),
        _analysis_payload(
            polarity="negative",
            active_step_index=None,
        ),
        _analysis_payload(
            modality="conditional",
            active_step_index=None,
            category="plan",
        ),
    ],
)
def test_mechanics_adjudicator_skips_non_actionable_interpretations(payload):
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": payload,
    }))
    analysis = IntentInterpreter(intent_provider).interpret(
        _context(),
        "Abro la puerta.",
    )
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')

    decision = MechanicsAdjudicator(mechanics_provider).adjudicate_analysis(
        _context(),
        analysis,
    )

    assert decision.decision is MechanicsDecisionType.NONE
    assert mechanics_provider.call_count == 0


def test_mechanics_adjudicator_skips_provider_when_interpreter_requests_clarification():
    payload = _analysis_payload()
    payload["active_step_index"] = None
    payload["requires_clarification"] = True
    payload["clarification_question"] = "¿A qué puerta te refieres?"
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": payload,
    }))
    analysis = IntentInterpreter(intent_provider).interpret(
        _context(),
        "Abro la puerta.",
    )
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')

    decision = MechanicsAdjudicator(mechanics_provider).adjudicate_analysis(
        _context(),
        analysis,
    )

    assert decision.decision is MechanicsDecisionType.NONE
    assert mechanics_provider.call_count == 0


def test_mechanics_adjudicator_skips_provider_without_active_character():
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    analysis = IntentInterpreter(intent_provider).interpret(
        _context(active_character=False),
        "Abro la puerta.",
    )
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')

    decision = MechanicsAdjudicator(mechanics_provider).adjudicate_analysis(
        _context(active_character=False),
        analysis,
    )

    assert decision.decision is MechanicsDecisionType.NONE
    assert mechanics_provider.call_count == 0


def _build_resolution_service(
    intent_provider,
    mechanics_provider,
    extractor,
    *,
    enable_context_projection=False,
):
    from services.context import ContextBuilder
    from services.turns import DMService
    from services.turns.turn_resolution_service import TurnResolutionService
    from services.world import WorldApplier, WorldService

    context_builder = ContextBuilder()
    intent_interpreter = IntentInterpreter(intent_provider, context_builder)
    mechanics_adjudicator = MechanicsAdjudicator(
        mechanics_provider,
        context_builder,
    )
    dm_service = DMService(
        FakeLLMProvider(response="La acción queda registrada."),
        context_builder,
    )
    return TurnResolutionService(
        dm_service=dm_service,
        extractor=extractor,
        world_service=WorldService(applier=WorldApplier()),
        mechanics_adjudicator=mechanics_adjudicator,
        intent_interpreter=intent_interpreter,
        context_builder=context_builder if enable_context_projection else None,
    )


def test_turn_pipeline_reuses_one_analysis_and_calls_mechanics_only_for_active_attempt():
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.received_analysis = None
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            self.received_analysis = kwargs["intent_analysis"]
            return []

    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    extractor = RecordingExtractor()
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )

    plan = service.prepare_turn(_context(), "Abro la puerta.")

    assert plan.intent_analysis is extractor.received_analysis
    assert intent_provider.call_count == 1
    assert mechanics_provider.call_count == 1
    assert extractor.call_count == 1


def test_turn_pipeline_passes_same_analysis_and_world_projection_to_mechanics_and_planner(
    monkeypatch,
):
    from services.context import ContextBuilder
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser
    from services.turns import DMService
    from services.turns.turn_resolution_service import TurnResolutionService
    from services.world import WorldApplier, WorldService

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.received_analysis = None
            self.received_projection = None
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            self.received_analysis = kwargs["intent_analysis"]
            self.received_projection = kwargs["context_projection"]
            return []

    class RecordingMechanicsAdjudicator(MechanicsAdjudicator):
        def __init__(self, provider, context_builder):
            super().__init__(provider, context_builder)
            self.received_analysis = None
            self.received_projection = None

        def adjudicate_analysis(self, context, analysis, **kwargs):
            self.received_analysis = analysis
            self.received_projection = kwargs["context_projection"]
            return super().adjudicate_analysis(context, analysis, **kwargs)

    context_builder = ContextBuilder()
    projection = WorldContextProjection(
        world=WorldState(),
        diagnostics=ContextProjectionDiagnostics(
            estimated_tokens=0,
            budget_tokens=4096,
            available_counts=(),
            candidate_counts=(),
            selected_counts=(),
        ),
    )
    monkeypatch.setattr(
        context_builder,
        "build",
        lambda *args, **kwargs: {"context": "Hechos visibles del mundo.", "entities": []},
    )
    monkeypatch.setattr(
        context_builder,
        "build_proposal_context",
        lambda *args, **kwargs: projection,
    )
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    intent_interpreter = IntentInterpreter(intent_provider, context_builder)
    mechanics_adjudicator = RecordingMechanicsAdjudicator(
        mechanics_provider,
        context_builder,
    )
    extractor = RecordingExtractor()
    dm_service = DMService(
        FakeLLMProvider(response="La acción queda registrada."),
        context_builder,
    )
    service = TurnResolutionService(
        dm_service=dm_service,
        extractor=extractor,
        world_service=WorldService(applier=WorldApplier()),
        mechanics_adjudicator=mechanics_adjudicator,
        intent_interpreter=intent_interpreter,
        context_builder=context_builder,
    )
    no_references = SimpleNamespace(
        references=(),
        clarification_question=None,
    )
    monkeypatch.setattr(
        service.conversation_reference_resolver,
        "resolve",
        lambda *args, **kwargs: no_references,
    )
    monkeypatch.setattr(
        service.world_reference_resolver,
        "resolve",
        lambda *args, **kwargs: no_references,
    )

    plan = service.prepare_turn(_context(), "Abro la puerta.")

    assert plan.intent_analysis is not None
    assert mechanics_adjudicator.received_analysis is plan.intent_analysis
    assert extractor.received_analysis is plan.intent_analysis
    assert mechanics_adjudicator.received_projection is projection
    assert extractor.received_projection is projection
    assert intent_provider.call_count == 1
    assert mechanics_provider.call_count == 1
    assert extractor.call_count == 1


def test_turn_pipeline_stops_before_planner_when_mechanics_requests_clarification():
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            return []

    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": _analysis_payload(),
    }))
    mechanics_provider = FakeLLMProvider(response=json.dumps({
        "decision": "clarification",
        "question": "¿Con qué herramienta intentas abrirla?",
    }))
    extractor = RecordingExtractor()
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )

    plan = service.prepare_turn(_context(), "Abro la puerta.")

    assert plan.clarification_question == "¿Con qué herramienta intentas abrirla?"
    assert intent_provider.call_count == 1
    assert mechanics_provider.call_count == 1
    assert extractor.call_count == 0


def test_turn_pipeline_skips_mechanics_for_completed_observation_but_keeps_proposal():
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            assert kwargs["intent_analysis"].active_step_index is None
            return []

    observed = _analysis_payload(
        modality="observed",
        active_step_index=None,
        source_excerpt="Observo la puerta.",
        action="observar la puerta",
        predicate="Observo",
    )
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": observed,
    }))
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    extractor = RecordingExtractor()
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )

    plan = service.prepare_turn(_context(), "Observo la puerta.")

    assert plan.intent_analysis.active_step_index is None
    assert intent_provider.call_count == 1
    assert mechanics_provider.call_count == 0
    assert extractor.call_count == 1


def test_ambiguous_reference_is_clarified_before_mechanics_or_proposal(monkeypatch):
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            return []

    active_step = _analysis_payload(
        source_excerpt="Intento abrir la puerta.",
        action="intentar abrir la puerta",
        predicate="Intento",
    )
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": active_step,
    }))
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    extractor = RecordingExtractor()
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
        enable_context_projection=True,
    )
    projection = WorldContextProjection(
        world=WorldState(),
        diagnostics=ContextProjectionDiagnostics(
            estimated_tokens=0,
            budget_tokens=4096,
            available_counts=(),
            candidate_counts=(),
            selected_counts=(),
        ),
    )
    monkeypatch.setattr(
        service.context_builder,
        "build_proposal_context",
        lambda *args, **kwargs: projection,
    )
    monkeypatch.setattr(
        service.conversation_reference_resolver,
        "resolve",
        lambda *args, **kwargs: SimpleNamespace(
            references=(),
            clarification_question="¿A qué puerta te refieres?",
        ),
    )

    plan = service.prepare_turn(
        _context(),
        "Intento abrir la puerta.",
    )

    assert plan.clarification_question == "¿A qué puerta te refieres?"
    assert mechanics_provider.call_count == 0
    assert extractor.call_count == 0


def test_turn_pipeline_skips_mechanics_and_proposal_for_question_only():
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            return []

    question = _analysis_payload(
        modality="question",
        active_step_index=None,
        category="question",
        source_excerpt="¿Qué hay detrás de la puerta?",
        action="preguntar qué hay detrás de la puerta",
        predicate="hay",
    )
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": question,
    }))
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    extractor = RecordingExtractor()
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )

    plan = service.prepare_turn(_context(), "¿Qué hay detrás de la puerta?")

    assert plan.intent_analysis.category.value == "question"
    assert intent_provider.call_count == 1
    assert mechanics_provider.call_count == 0
    assert extractor.call_count == 0


def test_intent_interpreter_pending_correction_is_independent_of_mechanics(
    monkeypatch,
):
    original = "Entrego la llave de hierro a Mara."
    correction = "No, quería decir Aldric."
    conversation = (
        original
        + "\n\nAclaración del DM: ¿A quién entregas la llave?"
        + "\nRespuesta del jugador: "
        + correction
    )
    evidence = original + "\n" + correction
    pending_payload = {
        "schema_version": 2,
        "category": "action",
        "steps": [{
            "index": 0,
            "source_excerpt": original,
            "actor": "player",
            "action": "entregar la llave de hierro a Mara",
            "modality": "attempted",
            "polarity": "positive",
            "reported_outcome": "not_claimed",
            "target_mentions": ["la llave de hierro", "Mara"],
            "attributed_to": None,
            "action_frame": {
                "predicate": "Entrego",
                "family": "transfer",
                "arguments": [
                    {
                        "role": "theme",
                        "mention": {
                            "text": "la llave de hierro",
                            "kind_hint": "item_instance",
                        },
                    },
                    {
                        "role": "recipient",
                        "mention": {
                            "text": "Mara",
                            "kind_hint": "character",
                        },
                    },
                ],
            },
        }],
        "active_step_index": 0,
        "requires_clarification": False,
        "clarification_question": None,
        "relation_claims": [],
    }
    correction_payload = {
        "slot_id": 7,
        "previous_value": "Mara",
        "replacement": {"text": "Aldric", "kind_hint": "character"},
        "source_excerpt": correction,
    }
    response = {
        "status": "corrected",
        "pending_corrections": [correction_payload],
        "clarification_question": None,
    }
    provider = FakeLLMProvider(response=json.dumps(response, ensure_ascii=False))
    interpreter = IntentInterpreter(provider)
    monkeypatch.setattr(
        interpreter.context_builder,
        "build",
        lambda *args, **kwargs: pytest.fail(
            "pending correction must not load fresh world context"
        ),
    )
    from models.player_intent_analysis import PlayerIntentAnalysis

    pending = PlayerIntentAnalysis.from_payload(
        pending_payload,
        source_text=original,
    )
    result = interpreter.understand_pending(
        _context(),
        conversation,
        pending_analysis=pending,
        correction_evidence_text=correction,
        evidence_text=evidence,
    )

    assert result.analysis.steps[0].target_mentions == ("la llave de hierro", "Aldric")
    assert result.analysis.steps[0].action == "entregar la llave de hierro a Aldric"
    assert result.analysis.steps[0].action_frame.predicate == "Entrego"
    assert len(result.corrections) == 1
    assert result.corrections[0].matches_analysis(result.analysis)
    assert provider.call_count == 1
    assert INTENT_CORRECTION_RESPONSE_SCHEMA["required"] == [
        "status",
        "pending_corrections",
        "clarification_question",
    ]
    assert "intent_analysis" not in INTENT_CORRECTION_RESPONSE_SCHEMA["properties"]
    assert "mechanics_decision" not in INTENT_CORRECTION_RESPONSE_SCHEMA["properties"]
    assert "INTERPRETACIÓN PENDIENTE" in provider.prompts[0]
    assert "correction_slots" in provider.prompts[0]
    assert '"slot_id":7' in provider.prompts[0]
    assert '"current_value":"Mara"' in provider.prompts[0]
    assert "ÍNDICE DISCURSIVO" not in provider.prompts[0]
    assert "omitido: la corrección se limita al estado pendiente" in provider.prompts[0]
    assert provider.prompts[0].count(correction) == 2
    assert "mechanics_decision" not in provider.prompts[0]

def test_turn_pipeline_failed_compound_prerequisite_reaches_planner_without_advancing():
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    source = (
        "Ya he examinado el sello del portón. "
        "Después intento forzar la cerradura. "
        "Si lo consigo, entro en la cripta."
    )
    analysis_payload = {
        "schema_version": 2,
        "category": "action",
        "steps": [
            {
                "index": 0,
                "source_excerpt": "Ya he examinado el sello del portón.",
                "actor": "player",
                "action": "examinar el sello del portón",
                "modality": "completed",
                "polarity": "positive",
                "reported_outcome": "success",
                "target_mentions": ["el sello del portón"],
                "attributed_to": None,
                "action_frame": {
                    "predicate": "examinado",
                    "family": "perception",
                    "arguments": [{
                        "role": "theme",
                        "mention": {
                            "text": "el sello del portón",
                            "kind_hint": "world_entity",
                        },
                    }],
                },
            },
            {
                "index": 1,
                "source_excerpt": "intento forzar la cerradura",
                "actor": "player",
                "action": "forzar la cerradura",
                "modality": "attempted",
                "polarity": "positive",
                "reported_outcome": "not_claimed",
                "target_mentions": ["la cerradura"],
                "attributed_to": None,
                "action_frame": {
                    "predicate": "forzar",
                    "family": "interaction",
                    "arguments": [{
                        "role": "theme",
                        "mention": {
                            "text": "la cerradura",
                            "kind_hint": "world_entity",
                        },
                    }],
                },
            },
            {
                "index": 2,
                "source_excerpt": "Si lo consigo, entro en la cripta.",
                "actor": "player",
                "action": "entrar en la cripta",
                "modality": "conditional",
                "polarity": "positive",
                "reported_outcome": "not_claimed",
                "target_mentions": ["la cripta"],
                "attributed_to": None,
                "action_frame": {
                    "predicate": "entro",
                    "family": "movement",
                    "arguments": [{
                        "role": "destination",
                        "mention": {
                            "text": "la cripta",
                            "kind_hint": "location",
                        },
                    }],
                },
            },
        ],
        "active_step_index": 1,
        "requires_clarification": False,
        "clarification_question": None,
        "relation_claims": [],
    }
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": analysis_payload,
    }, ensure_ascii=False))
    mechanics_provider = FakeLLMProvider(response=json.dumps({
        "decision": "skill_check",
        "dc": 30,
        "advantage": False,
        "disadvantage": False,
        "modifier": 0,
        "reason": "Forzar la cerradura",
        "skill": "athletics",
        "ability": "strength",
    }))
    proposal_provider = FakeLLMProvider(response='{"operations": []}')
    extractor = LLMWorldExtractor(
        provider=proposal_provider,
        operation_parser=OperationParser(),
    )
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )

    plan = service.prepare_turn(
        _context(),
        source,
        manual_rolls=(1,),
    )

    assert plan.intent_analysis is not None
    assert plan.intent_analysis.active_step_index == 1
    assert plan.intent_analysis.steps[2].modality.value == "conditional"
    assert plan.mechanics_result is not None
    assert plan.mechanics_result.check.success is False
    assert plan.mechanics_result.outcome == "failure"
    assert mechanics_provider.call_count == 1
    assert proposal_provider.call_count == 1
    assert plan.intent_analysis.to_json() in proposal_provider.last_prompt
    assert "Resultado: failure" in proposal_provider.last_prompt
    assert "Las acciones compuestas se evalúan en orden" in proposal_provider.last_prompt
    assert "Un fracaso no modifica el objetivo" in proposal_provider.last_prompt
    assert plan.world_operations == ()
    assert plan.ordered_operations == ()


@pytest.mark.parametrize(
    ("source", "category", "modality", "polarity", "action", "predicate", "family"),
    [
        (
            "Mañana hablaré con el capitán.",
            "plan",
            "planned",
            "positive",
            "hablar con el capitán",
            "hablaré",
            "communication",
        ),
        (
            "No ataco al guardia.",
            "action",
            "negated",
            "negative",
            "atacar al guardia",
            "ataco",
            "combat",
        ),
    ],
)
def test_turn_pipeline_does_not_adjudicate_or_propose_plans_and_negations(
    source,
    category,
    modality,
    polarity,
    action,
    predicate,
    family,
):
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    analysis_payload = {
        "schema_version": 2,
        "category": category,
        "steps": [{
            "index": 0,
            "source_excerpt": source,
            "actor": "player",
            "action": action,
            "modality": modality,
            "polarity": polarity,
            "reported_outcome": "not_claimed",
            "target_mentions": [],
            "attributed_to": None,
            "action_frame": {
                "predicate": predicate,
                "family": family,
                "arguments": [],
            },
        }],
        "active_step_index": None,
        "requires_clarification": False,
        "clarification_question": None,
        "relation_claims": [],
    }
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": analysis_payload,
    }, ensure_ascii=False))
    mechanics_provider = FakeLLMProvider(response='{"decision": "none"}')
    proposal_provider = FakeLLMProvider(response='{"operations": []}')
    extractor = LLMWorldExtractor(
        provider=proposal_provider,
        operation_parser=OperationParser(),
    )
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )

    plan = service.prepare_turn(_context(), source)

    assert plan.intent_analysis is not None
    assert plan.intent_analysis.active_step_index is None
    assert plan.world_operations == ()
    assert plan.ordered_operations == ()
    assert intent_provider.call_count == 1
    assert mechanics_provider.call_count == 0
    assert proposal_provider.call_count == 0


def test_turn_resolution_disables_legacy_combined_understanding_by_default():
    from services.context import ContextBuilder
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser
    from services.turns import DMService
    from services.turns.turn_resolution_service import TurnResolutionService
    from services.world import WorldApplier, WorldService

    context_builder = ContextBuilder()
    service = TurnResolutionService(
        dm_service=DMService(
            FakeLLMProvider(response="Narración."),
            context_builder,
        ),
        extractor=LLMWorldExtractor(
            provider=FakeLLMProvider(response='{"operations": []}'),
            operation_parser=OperationParser(),
        ),
        world_service=WorldService(applier=WorldApplier()),
        mechanics_adjudicator=MechanicsAdjudicator(
            FakeLLMProvider(response='{"decision": "none"}'),
            context_builder,
        ),
    )

    assert service.allow_legacy_combined_understanding is False


def test_production_runtime_disables_legacy_combined_understanding():
    from bootstrap.campaign_runtime import CampaignRuntimeFactory

    runtime = CampaignRuntimeFactory().get_runtime(1)
    resolver = runtime.durable_native_turn_service.resolver

    assert isinstance(resolver.intent_interpreter, IntentInterpreter)
    assert isinstance(resolver.mechanics_adjudicator, MechanicsAdjudicator)
    assert resolver.allow_legacy_combined_understanding is False
    assert resolver.intent_interpreter.provider is not resolver.mechanics_adjudicator.provider
    assert resolver.intent_interpreter.provider.role == "intent"
    assert resolver.mechanics_adjudicator.provider.role == "mechanics"
    assert runtime.durable_native_turn_service.resolver.extractor.provider.role == "extraction"


def test_turn_pipeline_fails_closed_when_legacy_combined_understanding_is_disabled():
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser
    from services.turns.turn_resolution_service import TurnResolutionServiceError

    intent_provider = FakeLLMProvider(response='{"intent_analysis": {}}')
    mechanics_provider = FakeLLMProvider(response='{"decision": "none"}')
    extractor = LLMWorldExtractor(
        provider=FakeLLMProvider(response='{"operations": []}'),
        operation_parser=OperationParser(),
    )
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
    )
    service.intent_interpreter = None
    service.allow_legacy_combined_understanding = False

    with pytest.raises(
        TurnResolutionServiceError,
        match="legacy combined understanding is disabled",
    ):
        service.prepare_turn(_context(), "Abro la puerta.")

    assert mechanics_provider.call_count == 0
    assert intent_provider.call_count == 0

def test_intent_interpreter_reports_safe_validation_stage_without_response_content():
    provider = FakeLLMProvider(response='{"unexpected":"PRIVATE_COMPLETION"}')
    interpreter = IntentInterpreter(provider)

    with pytest.raises(
        IntentInterpreterError,
        match="invalid intent response at top_level_contract: invalid_top_level_contract",
    ) as error:
        interpreter.interpret(_context(), "Abro la puerta.")

    assert "PRIVATE_COMPLETION" not in str(error.value)



def _pending_recipient_analysis_for_status_tests():
    from models.player_intent_analysis import PlayerIntentAnalysis

    source = "Entrego el mapa a Mara."
    return PlayerIntentAnalysis.from_payload(
        {
            "schema_version": 2,
            "category": "action",
            "steps": [{
                "index": 0,
                "source_excerpt": source,
                "actor": "player",
                "action": "entregar el mapa a Mara",
                "modality": "attempted",
                "polarity": "positive",
                "reported_outcome": "not_claimed",
                "target_mentions": ["el mapa", "Mara"],
                "attributed_to": None,
                "action_frame": {
                    "predicate": "Entrego",
                    "family": "transfer",
                    "arguments": [
                        {
                            "role": "theme",
                            "mention": {
                                "text": "el mapa",
                                "kind_hint": "item_instance",
                            },
                        },
                        {
                            "role": "recipient",
                            "mention": {
                                "text": "Mara",
                                "kind_hint": "character",
                            },
                        },
                    ],
                },
            }],
            "active_step_index": 0,
            "requires_clarification": False,
            "clarification_question": None,
            "relation_claims": [],
        },
        source_text=source,
    )


@pytest.mark.parametrize(
    ("status", "answer", "clarification_expected"),
    [
        ("no_change", "Sí, confirmo que era Mara.", False),
        (
            "needs_clarification",
            "Me refería a la otra persona.",
            True,
        ),
    ],
)
def test_pending_correction_status_preserves_pending_analysis_and_never_rewrites_fields(
    status,
    answer,
    clarification_expected,
):
    original = "Entrego el mapa a Mara."
    question = "¿A quién quieres entregar el mapa?"
    pending = _pending_recipient_analysis_for_status_tests()
    conversation = original + "\n\nDM: " + question + "\n" + answer
    evidence = original + "\n\n" + answer
    clarification_question = (
        "¿Puedes decirme el nombre de la persona?"
        if clarification_expected
        else None
    )
    provider = FakeLLMProvider(response=json.dumps({
        "status": status,
        "pending_corrections": [],
        "clarification_question": clarification_question,
    }, ensure_ascii=False))

    result = IntentInterpreter(provider).understand_pending(
        _context(),
        conversation,
        pending_analysis=pending,
        correction_evidence_text=answer,
        evidence_text=evidence,
    )

    assert result.corrections == ()
    assert result.analysis.steps == pending.steps
    assert result.analysis.category is pending.category
    assert result.analysis.active_step_index == pending.active_step_index
    assert result.analysis.requires_clarification is clarification_expected
    assert result.analysis.clarification_question == clarification_question
    assert provider.call_count == 1



def _invalid_pending_correction_response(
    *,
    status,
    corrections=None,
    clarification_question=None,
):
    return {
        "status": status,
        "pending_corrections": [] if corrections is None else corrections,
        "clarification_question": clarification_question,
    }


@pytest.mark.parametrize(
    ("response", "answer"),
    [
        (
            _invalid_pending_correction_response(
                status="corrected",
            ),
            "No, quería decir Aldric.",
        ),
        (
            _invalid_pending_correction_response(
                status="needs_clarification",
            ),
            "No, quería decir Aldric.",
        ),
        (
            _invalid_pending_correction_response(
                status="needs_clarification",
                clarification_question="   ",
            ),
            "No, quería decir Aldric.",
        ),
        (
            _invalid_pending_correction_response(
                status="needs_clarification",
                clarification_question="x" * 301,
            ),
            "No, quería decir Aldric.",
        ),
        (
            _invalid_pending_correction_response(
                status="no_change",
                clarification_question="¿A quién te refieres?",
            ),
            "Sí, confirmo que era Mara.",
        ),
        (
            _invalid_pending_correction_response(
                status="unsupported",
            ),
            "Sí, confirmo que era Mara.",
        ),
        (
            {
                "status": "no_change",
                "pending_corrections": [],
            },
            "Sí, confirmo que era Mara.",
        ),
        (
            _invalid_pending_correction_response(
                status="no_change",
                corrections=[{
                    "slot_id": 7,
                    "previous_value": "Mara",
                    "replacement": {
                        "text": "Aldric",
                        "kind_hint": "character",
                    },
                    "source_excerpt": "No, quería decir Aldric.",
                }],
            ),
            "No, quería decir Aldric.",
        ),
    ],
)
def test_pending_correction_rejects_inconsistent_status_contracts(
    response,
    answer,
):
    original = "Entrego el mapa a Mara."
    pending = _pending_recipient_analysis_for_status_tests()
    evidence = original + "\n\n" + answer
    provider = FakeLLMProvider(
        response=json.dumps(response, ensure_ascii=False),
    )

    with pytest.raises(IntentInterpreterError) as error:
        IntentInterpreter(provider).understand_pending(
            _context(),
            original + "\n\nDM: ¿A quién quieres entregar el mapa?\n" + answer,
            pending_analysis=pending,
            correction_evidence_text=answer,
            evidence_text=evidence,
        )

    assert error.value.validation_stage == "pending_corrections_validation"
    assert error.value.validation_code == "invalid_pending_corrections"
    assert provider.call_count == 1


def test_pending_correction_rejects_duplicate_slot_ids_in_one_response():
    original = "Entrego el mapa a Mara."
    answer = "No, quería decir Aldric, no Bram."
    pending = _pending_recipient_analysis_for_status_tests()
    provider = FakeLLMProvider(response=json.dumps({
        "status": "corrected",
        "pending_corrections": [
            {
                "slot_id": 7,
                "previous_value": "Mara",
                "replacement": {
                    "text": "Aldric",
                    "kind_hint": "character",
                },
                "source_excerpt": "quería decir Aldric",
            },
            {
                "slot_id": 7,
                "previous_value": "Aldric",
                "replacement": {
                    "text": "Bram",
                    "kind_hint": "character",
                },
                "source_excerpt": "no Bram",
            },
        ],
        "clarification_question": None,
    }, ensure_ascii=False))

    with pytest.raises(IntentInterpreterError) as captured:
        IntentInterpreter(provider).understand_pending(
            _context(),
            original + "\n\nDM: ¿A quién quieres entregar el mapa?\n" + answer,
            pending_analysis=pending,
            correction_evidence_text=answer,
            evidence_text=original + "\n\n" + answer,
        )

    assert captured.value.validation_code == "invalid_pending_corrections"
    assert captured.value.validation_reason == "duplicate_correction_slot_id"
    # The response validator adds a safe public wrapper while retaining
    # the fixed protocol rejection as the underlying cause.
    assert str(captured.value.__cause__) == (
        "invalid intent response at pending_corrections_validation: "
        "invalid_pending_corrections"
    )
    assert str(captured.value.__cause__.__cause__) == (
        "pending corrections must select distinct slot IDs"
    )
    assert provider.call_count == 1


def test_pending_correction_rejects_any_change_outside_typed_patch_slots(
    monkeypatch,
):
    from dataclasses import replace

    original = "Entrego el mapa a Mara."
    answer = "Sí, confirmo que era Mara."
    pending = _pending_recipient_analysis_for_status_tests()
    altered_step = replace(
        pending.steps[0],
        action="cambiado sin corrección tipada",
    )
    altered_analysis = replace(
        pending,
        steps=(altered_step,),
    )
    provider = FakeLLMProvider(response="{}")
    interpreter = IntentInterpreter(provider)

    monkeypatch.setattr(
        interpreter,
        "_interpret",
        lambda *args, **kwargs: (altered_analysis, ()),
    )

    with pytest.raises(
        IntentInterpreterError,
        match="fields outside the typed correction contract",
    ):
        interpreter.understand_pending(
            _context(),
            original + "\n\nDM: ¿A quién quieres entregar el mapa?\n" + answer,
            pending_analysis=pending,
            correction_evidence_text=answer,
            evidence_text=original + "\n\n" + answer,
        )

    assert provider.call_count == 0


def test_turn_pipeline_resolves_question_references_without_enabling_world_proposals(
    monkeypatch,
):
    from services.llm_world import LLMWorldExtractor
    from services.llm_world.operation_parser import OperationParser

    class RecordingExtractor(LLMWorldExtractor):
        def __init__(self):
            super().__init__(
                provider=FakeLLMProvider(response='{"operations": []}'),
                operation_parser=OperationParser(),
            )
            self.call_count = 0

        def propose(self, player_intent, context, **kwargs):
            self.call_count += 1
            return []

    source = "¿Qué le ocurrió a ella?"
    question = _analysis_payload(
        category="question",
        modality="question",
        active_step_index=None,
        source_excerpt=source,
        action="preguntar qué le ocurrió a ella",
        predicate="ocurrió",
    )
    question["steps"][0]["target_mentions"] = ["ella"]
    question["steps"][0]["action_frame"]["arguments"] = [{
        "role": "patient",
        "mention": {
            "text": "ella",
            "kind_hint": "character",
        },
    }]
    intent_provider = FakeLLMProvider(response=json.dumps({
        "intent_analysis": question,
    }, ensure_ascii=False))
    mechanics_provider = FakeLLMProvider(response='{"decision":"none"}')
    extractor = RecordingExtractor()
    service = _build_resolution_service(
        intent_provider,
        mechanics_provider,
        extractor,
        enable_context_projection=True,
    )
    projection = WorldContextProjection(
        world=WorldState(),
        diagnostics=ContextProjectionDiagnostics(
            estimated_tokens=0,
            budget_tokens=4096,
            available_counts=(),
            candidate_counts=(),
            selected_counts=(),
        ),
    )
    monkeypatch.setattr(
        service.context_builder,
        "build_proposal_context",
        lambda *args, **kwargs: projection,
    )
    resolved_mentions = []

    def resolve_conversation(world, analysis, **kwargs):
        resolved_mentions.append((world, analysis))
        return SimpleNamespace(
            references=(),
            clarification_question="¿A cuál personaje te refieres con «ella»?",
            candidates=(),
            abstention_reason="discourse_candidates_ambiguous",
        )

    monkeypatch.setattr(
        service.conversation_reference_resolver,
        "resolve",
        resolve_conversation,
    )
    monkeypatch.setattr(
        service.world_reference_resolver,
        "resolve",
        lambda *args, **kwargs: pytest.fail(
            "world-item resolution must remain disabled for a non-proposal question"
        ),
    )

    plan = service.prepare_turn(_context(), source)

    assert plan.clarification_question == (
        "¿A cuál personaje te refieres con «ella»?"
    )
    assert len(resolved_mentions) == 1
    assert resolved_mentions[0][1] is plan.intent_analysis
    assert plan.intent_analysis.allows_world_proposal is False
    assert mechanics_provider.call_count == 0
    assert extractor.call_count == 0
    assert plan.world_operations == ()
    assert plan.ordered_operations == ()
