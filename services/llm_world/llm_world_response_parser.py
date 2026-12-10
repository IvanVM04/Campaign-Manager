from __future__ import annotations

import json
import re
from typing import Any, ClassVar

from operations.character_operations import CharacterOperation
from operations.turn_operations import TurnOperation
from operations.world_operations import WorldOperation

from .llm_extraction_errors import LLMExtractionError
from .operation_registry import DEFAULT_OPERATION_REGISTRY


class LLMWorldResponseParser:
    """Decode provider JSON and validate its parsed world-operation types."""

    def __init__(self, operation_parser) -> None:
        if operation_parser is None:
            raise TypeError("operation_parser is required")
        self.operation_parser = operation_parser
        self.operation_registry = (
            getattr(operation_parser, "registry", None)
            or DEFAULT_OPERATION_REGISTRY
        )

    @staticmethod
    def parse_response(raw_response: Any) -> dict[str, Any]:
        if not isinstance(raw_response, str):
            raise LLMExtractionError("LLM response must be a string")

        response = raw_response.strip()
        if not response:
            raise LLMExtractionError("LLM returned an empty response")

        if response.startswith("```"):
            lines = response.splitlines()
            if len(lines) >= 2 and lines[-1].strip() == "```":
                response = "\n".join(lines[1:-1]).strip()

        try:
            payload = json.loads(response)
        except json.JSONDecodeError as exc:
            raise LLMExtractionError("LLM response is not valid JSON") from exc

        if not isinstance(payload, dict):
            raise LLMExtractionError("LLM response must be a JSON object")

        operations = payload.get("operations")
        if operations is None:
            raise LLMExtractionError("Missing 'operations' field")
        if not isinstance(operations, list):
            raise LLMExtractionError("'operations' must be a list")

        return payload


    # --- Repair Strategies ---
    REPAIR_STRATEGIES: ClassVar[list[str]] = [
        "strip_markdown_code_fences",
        "fix_trailing_commas",
        "coerce_scalars_to_arrays",
        "fix_common_json_errors",
    ]

    def _apply_repair(self, response: str, strategy: str) -> str:
        """Apply a single repair strategy."""
        if strategy == "strip_markdown_code_fences":
            return self._strip_markdown_code_fences(response)
        elif strategy == "fix_trailing_commas":
            return self._fix_trailing_commas(response)
        elif strategy == "coerce_scalars_to_arrays":
            return self._coerce_scalars_to_arrays(response)
        elif strategy == "fix_common_json_errors":
            return self._fix_common_json_errors(response)
        return response

    @staticmethod
    def _strip_markdown_code_fences(response: str) -> str:
        """Remove markdown code fences if present."""
        response = response.strip()
        if response.startswith("```"):
            lines = response.splitlines()
            if len(lines) >= 2 and lines[-1].strip() == "```":
                response = "\n".join(lines[1:-1]).strip()
        return response

    @staticmethod
    def _fix_trailing_commas(response: str) -> str:
        """Remove trailing commas in JSON arrays and objects."""
        return re.sub(r",(\s*[}\]] )", r"\1", response)

    @staticmethod
    def _coerce_scalars_to_arrays(response: str) -> str:
        """Convert scalar operation to array: {"type": "x"} -> {"operations": [{"type": "x"}]}."""
        try:
            parsed = json.loads(response)
            if isinstance(parsed, dict) and "operations" not in parsed and "type" in parsed:
                return json.dumps({"operations": [parsed]})
        except json.JSONDecodeError:
            pass
        return response

    @staticmethod
    def _fix_common_json_errors(response: str) -> str:
        """Fix common JSON formatting errors."""
        return re.sub(r"([{,])\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:", r'\1"\2":', response)

    def parse_with_repair(self, raw_response: str) -> list[TurnOperation]:
        """Parse response with automatic repair attempts."""
        last_error = None

        for strategy_name in self.REPAIR_STRATEGIES:
            try:
                repaired = self._apply_repair(raw_response, strategy_name)
                payload = self.parse_response(repaired)
                return self.parse_operations(payload)
            except LLMExtractionError as e:
                last_error = e
                continue
            except (json.JSONDecodeError, ValueError, TypeError, re.error) as e:
                last_error = LLMExtractionError(f"Repair strategy {strategy_name} failed: {e}")
                continue

        # If all repairs failed, try the original response one more time
        try:
            payload = self.parse_response(raw_response)
            return self.parse_operations(payload)
        except LLMExtractionError as e:
            last_error = e

        # All strategies exhausted
        raise LLMExtractionError(
            f"All repair strategies exhausted. Last error: {last_error}"
        ) from last_error

    def parse_operations(self, payload: dict[str, Any]) -> list[TurnOperation]:
        raw_operations = payload.get("operations")
        if not isinstance(raw_operations, list):
            raise LLMExtractionError("Proposal operations must be a list")

        for index, raw_operation in enumerate(raw_operations):
            if not isinstance(raw_operation, dict):
                raise LLMExtractionError(
                    f"Invalid operation at index {index}: expected an object"
                )
            operation_type = raw_operation.get("type")
            metadata = (
                self.operation_registry.get(operation_type)
                if isinstance(operation_type, str)
                else None
            )
            if metadata is None:
                raise LLMExtractionError(
                    f"Operation type {operation_type!r} is not permitted in model proposals"
                )
            if not metadata.model_proposable:
                if issubclass(metadata.operation_class, CharacterOperation):
                    raise LLMExtractionError(
                        "Character-state operations require verified "
                        "rules-engine resolution and cannot be extracted "
                        f"from narrative (operation index {index})"
                    )
                raise LLMExtractionError(
                    f"Operation type {operation_type!r} is not permitted in model proposals"
                )

        # A model may propose an event as uncertain evidence, but it cannot
        # claim GM authorship, confirmed truth, or character-sourced provenance.
        normalized_operations: list[dict[str, Any]] = []
        for raw_operation in raw_operations:
            normalized = dict(raw_operation)
            operation_type = normalized.get("type")
            metadata = (
                self.operation_registry.get(operation_type)
                if isinstance(operation_type, str)
                else None
            )
            if metadata is not None:
                # Constructor fields are trusted by default, not model-visible.
                # Remove every domain field omitted from the explicit allowlist;
                # unknown keys remain so OperationParser can reject malformed output.
                allowed_fields = set(metadata.model_allowed_fields or ())
                trusted_only_fields = {
                    field.name
                    for field in metadata.dataclass_fields
                    if field.name not in allowed_fields
                }
                for field_name in trusted_only_fields:
                    normalized.pop(field_name, None)
            if operation_type == "create_event":
                # Provenance and visibility are application-owned policy.
                normalized.pop("epistemic_status", None)
                normalized.pop("provenance_source", None)
                normalized.pop("visibility_scope", None)
            normalized_operations.append(normalized)

        try:
            operations = self.operation_parser.parse(
                {"operations": normalized_operations}
            )
        except Exception as exc:
            raise LLMExtractionError("Failed to parse operations") from exc

        if not isinstance(operations, list):
            raise LLMExtractionError(
                "Operation parser returned an invalid result"
            )

        for index, operation in enumerate(operations):
            if isinstance(operation, CharacterOperation):
                raise LLMExtractionError(
                    "Character-state operations require verified "
                    "rules-engine resolution and cannot be extracted "
                    f"from narrative (operation index {index})"
                )
            if not isinstance(operation, WorldOperation):
                raise LLMExtractionError(
                    "Operation parser returned "
                    f"invalid operation at index {index}"
                )

        return operations
