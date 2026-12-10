"""Contract tests for IntentFeedbackCollector."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from models.player_intent_analysis import (
    IntentActor,
    IntentConfidence,
    IntentModality,
    IntentPolarity,
    IntentStep,
    PlayerIntentAnalysis,
    PlayerReportedOutcome,
    UtteranceCategory,
)
from models.semantic_frames import (
    SemanticActionFamily,
    SemanticActionFrame,
    SemanticArgument,
    SemanticArgumentRole,
    SemanticMention,
    SemanticObjectKind,
)
from services.turns.intent_feedback import (
    FeedbackRecord,
    IntentFeedbackCollector,
    get_feedback_collector,
)


def _make_action_frame(
    predicate: str = "abrir",
    source_excerpt: str = "Abro la puerta.",
) -> SemanticActionFrame:
    """Create a minimal valid SemanticActionFrame for testing."""
    return SemanticActionFrame(
        predicate=predicate,
        family=SemanticActionFamily.INTERACTION,
        arguments=(
            SemanticArgument(
                role=SemanticArgumentRole.THEME,
                mention=SemanticMention(text="la puerta", kind_hint=SemanticObjectKind.WORLD_ENTITY),
            ),
        ),
    )


def _make_analysis(
    *,
    category: UtteranceCategory = UtteranceCategory.ACTION,
    action: str = "abrir la puerta",
    modality: IntentModality = IntentModality.ATTEMPTED,
    polarity: IntentPolarity = IntentPolarity.POSITIVE,
    source_excerpt: str = "Abro la puerta.",
) -> PlayerIntentAnalysis:
    """Create a minimal valid PlayerIntentAnalysis for testing."""
    frame = _make_action_frame(predicate=action.split()[0] if action else "abrir", source_excerpt=source_excerpt)
    # Only ACTION and MIXED can have active_step_index
    active_step = 0 if category in (UtteranceCategory.ACTION, UtteranceCategory.MIXED) else None
    return PlayerIntentAnalysis(
        category=category,
        steps=(
            IntentStep(
                index=0,
                source_excerpt=source_excerpt,
                actor=IntentActor.PLAYER,
                action=action,
                modality=modality,
                polarity=polarity,
                reported_outcome=PlayerReportedOutcome.NOT_CLAIMED,
                target_mentions=("la puerta",) if "puerta" in source_excerpt else (),
                attributed_to=None,
                action_frame=frame,
            ),
        ),
        active_step_index=active_step,
        requires_clarification=False,
        clarification_question=None,
        schema_version=2,
        relation_claims=(),
        confidence=IntentConfidence(
            overall=0.8,
            category_confidence=0.9,
            step_confidences=(0.8,),
            needs_clarification=False,
            ambiguity_flags=(),
        ),
    )


def _make_corrected_analysis(
    *,
    category: UtteranceCategory = UtteranceCategory.ACTION,
    action: str = "abrir la puerta con fuerza",
    modality: IntentModality = IntentModality.ATTEMPTED,
    polarity: IntentPolarity = IntentPolarity.POSITIVE,
    source_excerpt: str = "Abro la puerta con fuerza.",
) -> PlayerIntentAnalysis:
    """Create a corrected version of the analysis."""
    frame = _make_action_frame(predicate=action.split()[0] if action else "abrir", source_excerpt=source_excerpt)
    # Only ACTION and MIXED can have active_step_index
    active_step = 0 if category in (UtteranceCategory.ACTION, UtteranceCategory.MIXED) else None
    return PlayerIntentAnalysis(
        category=category,
        steps=(
            IntentStep(
                index=0,
                source_excerpt=source_excerpt,
                actor=IntentActor.PLAYER,
                action=action,
                modality=modality,
                polarity=polarity,
                reported_outcome=PlayerReportedOutcome.NOT_CLAIMED,
                target_mentions=("la puerta",) if "puerta" in source_excerpt else (),
                attributed_to=None,
                action_frame=frame,
            ),
        ),
        active_step_index=active_step,
        requires_clarification=False,
        clarification_question=None,
        schema_version=2,
        relation_claims=(),
        confidence=IntentConfidence(
            overall=0.95,
            category_confidence=0.98,
            step_confidences=(0.95,),
            needs_clarification=False,
            ambiguity_flags=(),
        ),
    )


class TestFeedbackRecord:
    """Tests for the FeedbackRecord dataclass."""

    def test_feedback_record_creation(self):
        record = FeedbackRecord(
            timestamp=1234567890.0,
            original_text="Test input",
            predicted_analysis_json='{"category": "action"}',
            corrected_analysis_json='{"category": "action"}',
            source="gm",
            category="action",
        )
        assert record.timestamp == 1234567890.0
        assert record.original_text == "Test input"
        assert record.source == "gm"
        assert record.category == "action"


class TestIntentFeedbackCollector:
    """Tests for IntentFeedbackCollector."""

    @pytest.fixture
    def temp_db(self):
        """Create a temporary database for testing."""
        # Use a temp directory that won't have locking issues
        import tempfile as _tempfile
        temp_dir = _tempfile.gettempdir()
        db_path = str(Path(temp_dir) / f"test_intent_feedback_{id(self)}.db")
        yield db_path
        # Best effort cleanup - ignore errors on Windows
        try:
            Path(db_path).unlink(missing_ok=True)
        except (PermissionError, OSError):
            pass

    @pytest.fixture
    def collector(self, temp_db):
        """Create a collector with a temporary database."""
        return IntentFeedbackCollector(db_path=temp_db)

    def test_init_creates_database(self, temp_db):
        """Test that initialization creates the database and tables."""
        collector = IntentFeedbackCollector(db_path=temp_db)
        assert Path(temp_db).exists()

        # Verify tables exist by querying
        import sqlite3
        with sqlite3.connect(temp_db) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            assert ("intent_feedback",) in tables

    def test_record_correction_basic(self, collector):
        """Test recording a basic correction."""
        original = "Abro la puerta."
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        collector.record_correction(original, predicted, corrected, source="gm")

        # Verify it was stored
        stats = collector.get_correction_stats()
        assert stats.get("action", 0) == 1

    def test_record_correction_stores_json(self, collector):
        """Test that corrections store valid JSON."""
        original = "Ataco al goblin."
        predicted = _make_analysis(category=UtteranceCategory.ACTION, action="attack goblin")
        corrected = _make_corrected_analysis(action="attack goblin with sword")

        collector.record_correction(original, predicted, corrected, source="player")

        # Retrieve and verify JSON is valid
        examples = collector.get_high_value_examples("action", n=1)
        assert len(examples) == 1
        assert examples[0]["input"] == original
        assert "analysis" in examples[0]
        assert examples[0]["analysis"]["category"] == "action"

    def test_record_correction_with_different_sources(self, collector):
        """Test recording corrections from different sources."""
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        collector.record_correction("Input 1", predicted, corrected, source="gm")
        collector.record_correction("Input 2", predicted, corrected, source="player")
        collector.record_correction("Input 3", predicted, corrected, source="auto_eval")

        stats = collector.get_correction_stats()
        assert stats.get("action", 0) == 3

    def test_get_high_value_examples_returns_most_recent(self, collector):
        """Test that examples are returned in descending timestamp order."""
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        collector.record_correction("First", predicted, corrected, source="gm")
        collector.record_correction("Second", predicted, corrected, source="gm")
        collector.record_correction("Third", predicted, corrected, source="gm")

        examples = collector.get_high_value_examples("action", n=3)
        assert len(examples) == 3
        # Most recent first
        assert examples[0]["input"] == "Third"
        assert examples[1]["input"] == "Second"
        assert examples[2]["input"] == "First"

    def test_get_high_value_examples_respects_limit(self, collector):
        """Test that limit parameter is respected."""
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        for i in range(10):
            collector.record_correction(f"Input {i}", predicted, corrected, source="gm")

        examples = collector.get_high_value_examples("action", n=3)
        assert len(examples) == 3

    def test_get_high_value_examples_filters_by_category(self, collector):
        """Test that examples are filtered by category."""
        predicted_action = _make_analysis(category=UtteranceCategory.ACTION)
        predicted_dialogue = _make_analysis(category=UtteranceCategory.DIALOGUE)
        corrected = _make_corrected_analysis()

        collector.record_correction("Action input", predicted_action, corrected, source="gm")
        collector.record_correction("Dialogue input", predicted_dialogue, corrected, source="gm")

        action_examples = collector.get_high_value_examples("action", n=5)
        dialogue_examples = collector.get_high_value_examples("dialogue", n=5)

        assert len(action_examples) == 1
        assert action_examples[0]["input"] == "Action input"
        assert len(dialogue_examples) == 1
        assert dialogue_examples[0]["input"] == "Dialogue input"

    def test_get_high_value_examples_handles_invalid_json(self, collector):
        """Test that invalid JSON in stored records is skipped gracefully."""
        import sqlite3
        # Directly insert invalid JSON
        with sqlite3.connect(collector.db_path) as conn:
            conn.execute(
                """
                INSERT INTO intent_feedback
                (timestamp, original_text, predicted_analysis_json, corrected_analysis_json, source, category)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (1234567890.0, "Bad input", '{"valid": "json"}', "NOT VALID JSON", "gm", "action")
            )
            conn.commit()

        # Also insert a valid one
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()
        collector.record_correction("Good input", predicted, corrected, source="gm")

        examples = collector.get_high_value_examples("action", n=5)
        # Should only return the valid one
        assert len(examples) == 1
        assert examples[0]["input"] == "Good input"

    def test_get_correction_stats(self, collector):
        """Test getting correction statistics by category."""
        predicted_action = _make_analysis(category=UtteranceCategory.ACTION)
        predicted_question = _make_analysis(category=UtteranceCategory.QUESTION)
        corrected = _make_corrected_analysis()

        collector.record_correction("Action 1", predicted_action, corrected, source="gm")
        collector.record_correction("Action 2", predicted_action, corrected, source="gm")
        collector.record_correction("Question 1", predicted_question, corrected, source="gm")

        stats = collector.get_correction_stats()
        assert stats["action"] == 2
        assert stats["question"] == 1
        assert len(stats) == 2

    def test_get_correction_stats_empty(self, collector):
        """Test stats on empty database."""
        stats = collector.get_correction_stats()
        assert stats == {}

    def test_export_for_prompt_optimization(self, collector):
        """Test exporting all feedback for prompt optimization."""
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        collector.record_correction("Export test", predicted, corrected, source="gm")

        exported = collector.export_for_prompt_optimization()
        assert len(exported) == 1
        record = exported[0]
        assert record["original_text"] == "Export test"
        assert record["source"] == "gm"
        assert record["category"] == "action"
        assert "predicted" in record
        assert "corrected" in record
        assert "timestamp" in record
        assert isinstance(record["predicted"], dict)
        assert isinstance(record["corrected"], dict)

    def test_export_for_prompt_optimization_order(self, collector):
        """Test export returns records in descending timestamp order."""
        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        collector.record_correction("First", predicted, corrected, source="gm")
        collector.record_correction("Second", predicted, corrected, source="gm")
        collector.record_correction("Third", predicted, corrected, source="gm")

        exported = collector.export_for_prompt_optimization()
        assert len(exported) == 3
        assert exported[0]["original_text"] == "Third"
        assert exported[1]["original_text"] == "Second"
        assert exported[2]["original_text"] == "First"

    def test_multiple_collectors_same_db(self, temp_db):
        """Test that multiple collector instances share the same database."""
        collector1 = IntentFeedbackCollector(db_path=temp_db)
        collector2 = IntentFeedbackCollector(db_path=temp_db)

        predicted = _make_analysis()
        corrected = _make_corrected_analysis()

        collector1.record_correction("From collector 1", predicted, corrected, source="gm")
        stats1 = collector1.get_correction_stats()
        stats2 = collector2.get_correction_stats()

        assert stats1 == stats2 == {"action": 1}


class TestGlobalFeedbackCollector:
    """Tests for the global feedback collector accessor."""

    def test_get_feedback_collector_returns_instance(self):
        """Test that get_feedback_collector returns a collector instance."""
        collector = get_feedback_collector()
        assert isinstance(collector, IntentFeedbackCollector)

    def test_get_feedback_collector_returns_same_instance(self):
        """Test that get_feedback_collector returns the same instance."""
        collector1 = get_feedback_collector()
        collector2 = get_feedback_collector()
        assert collector1 is collector2


class TestIntentFeedbackCollectorIntegration:
    """Integration tests for the feedback collector workflow."""

    @pytest.fixture
    def temp_db(self):
        import tempfile as _tempfile
        temp_dir = _tempfile.gettempdir()
        db_path = str(Path(temp_dir) / f"test_intent_feedback_integration_{id(self)}.db")
        yield db_path
        # Best effort cleanup - ignore errors on Windows
        try:
            Path(db_path).unlink(missing_ok=True)
        except (PermissionError, OSError):
            pass

    @pytest.fixture
    def collector(self, temp_db):
        return IntentFeedbackCollector(db_path=temp_db)

    def test_full_correction_workflow(self, collector):
        """Test a complete correction workflow."""
        # Simulate player input that was misinterpreted
        original_text = "No, no ataco al goblin, le hablo."

        # Predicted analysis (wrong - classified as action)
        predicted = _make_analysis(
            category=UtteranceCategory.ACTION,
            action="attack goblin",
            source_excerpt="Ataco al goblin",
        )

        # Corrected analysis (correct - dialogue + correction)
        # CORRECTION category cannot have active_step_index
        frame0 = _make_action_frame(predicate="corregir", source_excerpt="No ataco al goblin")
        frame1 = _make_action_frame(predicate="hablar", source_excerpt="le hablo")
        corrected = PlayerIntentAnalysis(
            category=UtteranceCategory.CORRECTION,
            steps=(
                IntentStep(
                    index=0,
                    source_excerpt="No ataco al goblin",
                    actor=IntentActor.PLAYER,
                    action="correct previous attack",
                    modality=IntentModality.CORRECTION,
                    polarity=IntentPolarity.NEGATIVE,
                    reported_outcome=PlayerReportedOutcome.NOT_CLAIMED,
                    target_mentions=("goblin",),
                    attributed_to=None,
                    action_frame=frame0,
                ),
                IntentStep(
                    index=1,
                    source_excerpt="le hablo",
                    actor=IntentActor.PLAYER,
                    action="speak to goblin",
                    modality=IntentModality.DIALOGUE,
                    polarity=IntentPolarity.POSITIVE,
                    reported_outcome=PlayerReportedOutcome.NOT_CLAIMED,
                    target_mentions=("goblin",),
                    attributed_to=None,
                    action_frame=frame1,
                ),
            ),
            active_step_index=None,  # CORRECTION cannot have active step
            requires_clarification=False,
            clarification_question=None,
            schema_version=2,
            relation_claims=(),
            confidence=IntentConfidence(
                overall=0.9,
                category_confidence=0.95,
                step_confidences=(0.85, 0.9),
                needs_clarification=False,
                ambiguity_flags=(),
            ),
        )

        # Record the correction
        collector.record_correction(original_text, predicted, corrected, source="gm")

        # Verify it's stored correctly
        stats = collector.get_correction_stats()
        assert stats.get("action", 0) == 1  # Category from predicted

        # Get examples for few-shot
        examples = collector.get_high_value_examples("action", n=5)
        assert len(examples) == 1
        assert examples[0]["input"] == original_text
        assert examples[0]["analysis"]["category"] == "correction"  # Corrected category

        # Export for prompt optimization
        exported = collector.export_for_prompt_optimization()
        assert len(exported) == 1
        assert exported[0]["predicted"]["category"] == "action"
        assert exported[0]["corrected"]["category"] == "correction"

    def test_category_from_predicted_not_corrected(self, collector):
        """Test that category in stats/examples comes from predicted analysis."""
        predicted = _make_analysis(category=UtteranceCategory.QUESTION)
        corrected = _make_corrected_analysis(category=UtteranceCategory.ACTION)

        collector.record_correction("Test", predicted, corrected, source="gm")

        stats = collector.get_correction_stats()
        assert "question" in stats
        assert "action" not in stats

        examples = collector.get_high_value_examples("question", n=1)
        assert len(examples) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])