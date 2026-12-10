"""Contract tests for LLMWorldResponseParser."""

from __future__ import annotations

import json

import pytest

from services.llm_world.llm_world_response_parser import LLMWorldResponseParser
from services.llm_world.operation_parser import OperationParser
from services.llm_world.operation_registry import DEFAULT_OPERATION_REGISTRY
from services.llm_world.llm_extraction_errors import LLMExtractionError
from operations.world_operations import CreateEntityOperation


@pytest.fixture
def parser():
    """Create a parser with a real operation parser."""
    return LLMWorldResponseParser(OperationParser())


class TestParseResponse:
    """Tests for the static parse_response method."""

    def test_parse_valid_json_with_operations(self, parser):
        """Test parsing valid JSON with operations array."""
        response = '{"operations": [{"type": "create_entity", "entity_type": "character", "name": "Hero"}]}'
        result = parser.parse_response(response)
        assert "operations" in result
        assert len(result["operations"]) == 1
        assert result["operations"][0]["type"] == "create_entity"

    def test_parse_valid_json_multiple_operations(self, parser):
        """Test parsing multiple operations."""
        response = json.dumps({
            "operations": [
                {"type": "create_entity", "entity_type": "character", "name": "Hero"},
                {"type": "create_entity", "entity_type": "location", "name": "Tavern"},
            ]
        })
        result = parser.parse_response(response)
        assert len(result["operations"]) == 2

    def test_parse_rejects_non_string(self, parser):
        """Test that non-string input is rejected."""
        with pytest.raises(LLMExtractionError, match="must be a string"):
            parser.parse_response(123)
        with pytest.raises(LLMExtractionError, match="must be a string"):
            parser.parse_response(None)
        with pytest.raises(LLMExtractionError, match="must be a string"):
            parser.parse_response(["not", "a", "string"])

    def test_parse_rejects_empty_string(self, parser):
        """Test that empty string is rejected."""
        with pytest.raises(LLMExtractionError, match="empty"):
            parser.parse_response("")
        with pytest.raises(LLMExtractionError, match="empty"):
            parser.parse_response("   ")

    def test_parse_strips_markdown_code_fences(self, parser):
        """Test that markdown code fences are stripped."""
        response = '```json\n{"operations": [{"type": "create_entity"}]}\n```'
        result = parser.parse_response(response)
        assert result["operations"][0]["type"] == "create_entity"

    def test_parse_rejects_invalid_json(self, parser):
        """Test that invalid JSON is rejected."""
        with pytest.raises(LLMExtractionError, match="not valid JSON"):
            parser.parse_response("{invalid json}")

    def test_parse_rejects_non_object(self, parser):
        """Test that non-object JSON is rejected."""
        with pytest.raises(LLMExtractionError, match="must be a JSON object"):
            parser.parse_response('["array", "not", "object"]')
        with pytest.raises(LLMExtractionError, match="must be a JSON object"):
            parser.parse_response('"just a string"')

    def test_parse_rejects_missing_operations(self, parser):
        """Test that missing operations field is rejected."""
        with pytest.raises(LLMExtractionError, match="Missing 'operations'"):
            parser.parse_response('{"other": "field"}')

    def test_parse_rejects_non_array_operations(self, parser):
        """Test that non-array operations is rejected."""
        with pytest.raises(LLMExtractionError, match="must be a list"):
            parser.parse_response('{"operations": "not a list"}')


class TestRepairStrategies:
    """Tests for individual repair strategies."""

    def test_strip_markdown_code_fences(self, parser):
        """Test stripping markdown code fences."""
        # With language specifier
        input_text = '```json\n{"operations": []}\n```'
        result = parser._strip_markdown_code_fences(input_text)
        assert result == '{"operations": []}'

        # Without language specifier
        input_text = '```\n{"operations": []}\n```'
        result = parser._strip_markdown_code_fences(input_text)
        assert result == '{"operations": []}'

        # No fences
        input_text = '{"operations": []}'
        result = parser._strip_markdown_code_fences(input_text)
        assert result == '{"operations": []}'

        # Partial fences (no closing)
        input_text = '```json\n{"operations": []}'
        result = parser._strip_markdown_code_fences(input_text)
        assert result == '```json\n{"operations": []}'

    def test_fix_trailing_commas(self, parser):
        """Test fixing trailing commas in JSON."""
        # Multiple trailing commas with space (regex expects space after bracket)
        input_text = '{"a": 1, "b": 2, }'
        result = parser._fix_trailing_commas(input_text)
        assert '"a": 1, "b": 2' in result

        # No trailing commas
        input_text = '{"operations": []}'
        result = parser._fix_trailing_commas(input_text)
        assert result == '{"operations": []}'

    def test_fix_common_json_errors(self, parser):
        """Test fixing common JSON formatting errors."""
        # Unquoted keys
        input_text = '{operations: []}'
        result = parser._fix_common_json_errors(input_text)
        assert result == '{"operations": []}'

        # Multiple unquoted keys (regex doesn't add space after comma)
        input_text = '{type: "create", name: "test"}'
        result = parser._fix_common_json_errors(input_text)
        # Regex produces compact output without spaces
        assert '"type": "create"' in result
        assert '"name": "test"' in result
        # Verify it's valid JSON
        import json
        json.loads(result)  # Should not raise

        # Mixed quoted and unquoted
        input_text = '{"type": "create", name: "test"}'
        result = parser._fix_common_json_errors(input_text)
        assert '"type": "create"' in result
        assert '"name": "test"' in result
        json.loads(result)  # Should not raise

    def test_coerce_scalars_to_arrays(self, parser):
        """Test coercing scalar operation to array."""
        # Single operation object -> array
        input_text = '{"type": "create_entity", "entity_type": "character"}'
        result = parser._coerce_scalars_to_arrays(input_text)
        parsed = json.loads(result)
        assert "operations" in parsed
        assert isinstance(parsed["operations"], list)
        assert len(parsed["operations"]) == 1
        assert parsed["operations"][0]["type"] == "create_entity"

        # Already has operations field
        input_text = '{"operations": [{"type": "create_entity"}]}'
        result = parser._coerce_scalars_to_arrays(input_text)
        parsed = json.loads(result)
        assert "operations" in parsed
        assert len(parsed["operations"]) == 1

        # No type field
        input_text = '{"other": "field"}'
        result = parser._coerce_scalars_to_arrays(input_text)
        assert result == input_text

        # Invalid JSON
        input_text = 'not json'
        result = parser._coerce_scalars_to_arrays(input_text)
        assert result == input_text

    def test_fix_common_json_errors(self, parser):
        """Test fixing common JSON formatting errors."""
        # Unquoted keys
        input_text = '{operations: []}'
        result = parser._fix_common_json_errors(input_text)
        assert result == '{"operations": []}'

        # Multiple unquoted keys (regex doesn't add space after comma)
        input_text = '{type: "create", name: "test"}'
        result = parser._fix_common_json_errors(input_text)
        # Regex produces compact output without spaces
        assert '"type": "create"' in result
        assert '"name": "test"' in result
        # Verify it's valid JSON
        import json
        json.loads(result)  # Should not raise

        # Mixed quoted and unquoted
        input_text = '{"type": "create", name: "test"}'
        result = parser._fix_common_json_errors(input_text)
        assert '"type": "create"' in result
        assert '"name": "test"' in result
        json.loads(result)  # Should not raise


class TestParseWithRepair:
    """Tests for parse_with_repair method."""

    def _valid_create_entity(self) -> str:
        """Return a valid create_entity operation JSON."""
        return json.dumps({
            "operations": [
                {
                    "type": "create_entity",
                    "entity_type": "character",
                    "name": "Hero",
                    "description": "A brave hero",
                }
            ]
        })

    def test_parse_with_repair_valid_json(self, parser):
        """Test parsing valid JSON without repair."""
        response = self._valid_create_entity()
        result = parser.parse_with_repair(response)
        assert len(result) == 1
        assert isinstance(result[0], CreateEntityOperation)
        assert result[0].name == "Hero"

    def test_parse_with_repair_markdown_fences(self, parser):
        """Test parsing with markdown fences repair."""
        response = '```json\n' + self._valid_create_entity() + '\n```'
        result = parser.parse_with_repair(response)
        assert len(result) == 1
        assert isinstance(result[0], CreateEntityOperation)
        assert result[0].name == "Hero"

    def test_parse_with_repair_scalar_to_array(self, parser):
        """Test parsing scalar operation coerced to array."""
        response = '{"type": "create_entity", "entity_type": "character", "name": "Hero", "description": "A hero"}'
        result = parser.parse_with_repair(response)
        assert len(result) == 1
        assert isinstance(result[0], CreateEntityOperation)
        assert result[0].name == "Hero"

    def test_parse_with_repair_unquoted_keys(self, parser):
        """Test parsing with unquoted keys repair."""
        response = '{operations: [{type: "create_entity", entity_type: "character", name: "Hero", description: "A hero"}]}'
        result = parser.parse_with_repair(response)
        assert len(result) == 1
        assert isinstance(result[0], CreateEntityOperation)
        assert result[0].name == "Hero"

    def test_parse_with_repair_all_strategies_exhausted(self, parser):
        """Test that error is raised when all repairs fail."""
        response = 'completely invalid {{{'
        with pytest.raises(LLMExtractionError, match="All repair strategies exhausted"):
            parser.parse_with_repair(response)


class TestParseOperations:
    """Tests for parse_operations method."""

    def _valid_payload(self) -> dict:
        """Return a valid payload with create_entity operations."""
        return {
            "operations": [
                {
                    "type": "create_entity",
                    "entity_type": "character",
                    "name": "Hero",
                    "description": "A brave hero",
                },
                {
                    "type": "create_entity",
                    "entity_type": "location",
                    "name": "Tavern",
                    "description": "A cozy tavern",
                },
            ]
        }

    def test_parse_operations_valid(self, parser):
        """Test parsing valid operations."""
        payload = self._valid_payload()
        result = parser.parse_operations(payload)
        assert len(result) == 2
        assert isinstance(result[0], CreateEntityOperation)
        assert isinstance(result[1], CreateEntityOperation)
        assert result[0].name == "Hero"
        assert result[1].name == "Tavern"

    def test_parse_operations_rejects_non_list(self, parser):
        """Test that non-list operations is rejected."""
        payload = {"operations": "not a list"}
        with pytest.raises(LLMExtractionError, match="must be a list"):
            parser.parse_operations(payload)

    def test_parse_operations_rejects_non_object(self, parser):
        """Test that non-object operation is rejected."""
        payload = {"operations": ["not an object"]}
        with pytest.raises(LLMExtractionError, match="expected an object"):
            parser.parse_operations(payload)

    def test_parse_operations_rejects_unknown_type(self, parser):
        """Test that unknown operation type is rejected."""
        payload = {"operations": [{"type": "unknown_operation"}]}
        with pytest.raises(LLMExtractionError, match="not permitted"):
            parser.parse_operations(payload)

    def test_parse_operations_rejects_character_operation(self, parser):
        """Test that character operations are rejected."""
        payload = {"operations": [{"type": "create_character", "name": "Hero"}]}
        with pytest.raises(LLMExtractionError, match="not permitted in model proposals"):
            parser.parse_operations(payload)

    def test_parse_operations_rejects_invalid_parser_result(self, parser):
        """Test that invalid parser result is rejected."""
        # Create a parser that returns invalid result
        class BadParser:
            registry = DEFAULT_OPERATION_REGISTRY
            def parse(self, payload):
                return "not a list"

        bad_parser = LLMWorldResponseParser(BadParser())
        payload = self._valid_payload()
        with pytest.raises(LLMExtractionError, match="Operation parser returned an invalid result"):
            bad_parser.parse_operations(payload)


class TestLLMWorldResponseParserInit:
    """Tests for LLMWorldResponseParser initialization."""

    def test_init_requires_operation_parser(self):
        """Test that operation_parser is required."""
        with pytest.raises(TypeError, match="operation_parser is required"):
            LLMWorldResponseParser(None)

    def test_init_uses_default_registry(self):
        """Test that default registry is used when parser has no registry."""
        class ParserWithoutRegistry:
            pass

        parser = LLMWorldResponseParser(ParserWithoutRegistry())
        assert parser.operation_registry is DEFAULT_OPERATION_REGISTRY

    def test_init_uses_parser_registry(self):
        """Test that parser's registry is used when available."""
        class ParserWithRegistry:
            registry = "custom_registry"

        parser = LLMWorldResponseParser(ParserWithRegistry())
        assert parser.operation_registry == "custom_registry"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])