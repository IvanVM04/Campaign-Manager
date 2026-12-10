from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from models.player_intent_analysis import PlayerIntentAnalysis


@dataclass(frozen=True, slots=True)
class FeedbackRecord:
    """A single feedback record for intent interpretation."""
    timestamp: float
    original_text: str
    predicted_analysis_json: str
    corrected_analysis_json: str
    source: str  # "gm", "player", "auto_eval"
    category: str


class IntentFeedbackCollector:
    """Collect and manage feedback for intent interpretation improvements.

    Stores corrections in SQLite for periodic prompt optimization and
    few-shot example selection.
    """

    def __init__(self, db_path: str | None = None) -> None:
        if db_path is None:
            base_dir = Path(__file__).resolve().parent.parent.parent
            data_dir = base_dir / "data"
            data_dir.mkdir(exist_ok=True)
            db_path = str(data_dir / "intent_feedback.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        """Initialize the feedback database."""
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS intent_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    original_text TEXT NOT NULL,
                    predicted_analysis_json TEXT NOT NULL,
                    corrected_analysis_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    category TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_feedback_category
                ON intent_feedback(category)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_feedback_timestamp
                ON intent_feedback(timestamp)
            """)

    @contextmanager
    def _get_conn(self):
        """Get a database connection."""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        try:
            conn.row_factory = sqlite3.Row
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def record_correction(
        self,
        original_text: str,
        predicted: PlayerIntentAnalysis,
        corrected: PlayerIntentAnalysis,
        source: str = "gm"
    ) -> None:
        """Record a correction to improve future interpretations."""
        predicted_json = predicted.to_json()
        corrected_json = corrected.to_json()
        category = predicted.category.value if predicted.category else "unknown"

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO intent_feedback
                (timestamp, original_text, predicted_analysis_json, corrected_analysis_json, source, category)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (time.time(), original_text, predicted_json, corrected_json, source, category)
            )

    def get_high_value_examples(self, category: str, n: int = 5) -> list[dict[str, Any]]:
        """Get the most-corrected examples for few-shot injection."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT original_text, corrected_analysis_json
                FROM intent_feedback
                WHERE category = ?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (category, n)
            ).fetchall()

        examples = []
        for row in rows:
            try:
                analysis = json.loads(row["corrected_analysis_json"])
                examples.append({
                    "input": row["original_text"],
                    "analysis": analysis
                })
            except json.JSONDecodeError:
                continue
        return examples

    def get_correction_stats(self) -> dict[str, int]:
        """Get statistics about corrections by category."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT category, COUNT(*) as count
                FROM intent_feedback
                GROUP BY category
                ORDER BY count DESC
                """
            ).fetchall()
        return {row["category"]: row["count"] for row in rows}

    def export_for_prompt_optimization(self) -> list[dict[str, Any]]:
        """Export all feedback for prompt optimization."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT original_text, predicted_analysis_json, corrected_analysis_json, source, category, timestamp
                FROM intent_feedback
                ORDER BY timestamp DESC
                """
            ).fetchall()

        return [
            {
                "original_text": row["original_text"],
                "predicted": json.loads(row["predicted_analysis_json"]),
                "corrected": json.loads(row["corrected_analysis_json"]),
                "source": row["source"],
                "category": row["category"],
                "timestamp": row["timestamp"]
            }
            for row in rows
        ]


# Global instance for easy access
_global_collector: IntentFeedbackCollector | None = None


def get_feedback_collector() -> IntentFeedbackCollector:
    """Get or create the global feedback collector."""
    global _global_collector
    if _global_collector is None:
        _global_collector = IntentFeedbackCollector()
    return _global_collector
