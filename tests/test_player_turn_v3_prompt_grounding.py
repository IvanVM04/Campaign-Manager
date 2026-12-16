"""Regression tests for the V3 prompt's strict evidence-grounding guidance."""

from services.turns.player_turn_v3_prompt import V3_PROMPT_VERSION, V3_SYSTEM_PROMPT


def test_v3_prompt_requires_event_arguments_to_be_grounded_per_event():
    assert "evidence_spans" in V3_SYSTEM_PROMPT
    assert "dentro de uno de los" in V3_SYSTEM_PROMPT
    assert "Omite ese argumento si no hay una mención textual expresa" in V3_SYSTEM_PROMPT
    assert "nunca lo resuelvas con el nombre del contexto" in V3_SYSTEM_PROMPT


def test_v3_prompt_only_allows_explicit_literal_temporal_expressions():
    assert "temporal_expression" in V3_SYSTEM_PROMPT
    assert "debe ser `null`" in V3_SYSTEM_PROMPT
    assert "No infieras hora," in V3_SYSTEM_PROMPT
    assert "fecha, duración, novedad o tiempo" in V3_SYSTEM_PROMPT


def test_v3_prompt_preserves_inflected_predicate_surface():
    assert "forma superficial exacta" in V3_SYSTEM_PROMPT
    assert "nunca «atascarse» ni «atascar»" in V3_SYSTEM_PROMPT


def test_v3_prompt_disambiguates_repeated_evidence_with_contiguous_context():
    assert "amplía el span con el" in V3_SYSTEM_PROMPT
    assert "No reutilices un fragmento ambiguo" in V3_SYSTEM_PROMPT


def test_v3_prompt_version_tracks_the_grounding_revision():
    assert V3_PROMPT_VERSION == "player-turn-v3-holistic-2026-12-16-pr318"



def test_v3_prompt_specifies_valid_discourse_link_shapes():
    assert '"act:act_*"' in V3_SYSTEM_PROMPT
    assert "target_ref debe ser null" in V3_SYSTEM_PROMPT
    assert "anchor_candidate debe ser una" in V3_SYSTEM_PROMPT
    assert "no puede ser igual a" in V3_SYSTEM_PROMPT
    assert "IDs canónicos" in V3_SYSTEM_PROMPT


def test_v3_prompt_specifies_mutually_exclusive_world_fact_shapes():
    assert 'fact_kind="relation"' in V3_SYSTEM_PROMPT
    assert 'fact_kind="entity_attribute"' in V3_SYSTEM_PROMPT
    assert 'fact_kind="other"' in V3_SYSTEM_PROMPT
    assert "value_surface debe ser null" in V3_SYSTEM_PROMPT
    assert "relation_family, direction y" in V3_SYSTEM_PROMPT
    assert "normalized_relation_type deben ser null" in V3_SYSTEM_PROMPT



def test_v3_prompt_abstains_from_world_facts_without_explicit_relation_or_attribute():
    assert "FILTRO DE ABSTENCIÓN PARA world_facts" in V3_SYSTEM_PROMPT
    assert "devuelve world_facts=[]" in V3_SYSTEM_PROMPT
    assert "=> world_facts=[]" in V3_SYSTEM_PROMPT
    assert "No uses fact_kind=\"other\" como cajón de sastre" in V3_SYSTEM_PROMPT


def test_v3_prompt_distinguishes_event_quotes_from_reporting_verbs():
    assert "ATRIBUCIÓN DE EVENTOS CITADOS" in V3_SYSTEM_PROMPT
    assert "No crees un EventFrame adicional para el verbo" in V3_SYSTEM_PROMPT
    assert "attributed_source identifica al emisor literal" in V3_SYSTEM_PROMPT
    assert "«Crea», «No cruces»" in V3_SYSTEM_PROMPT
