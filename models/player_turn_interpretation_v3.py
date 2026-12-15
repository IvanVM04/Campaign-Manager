"""Versioned, evidence-bound v3 interpretation contracts (not a runtime route).

The model-facing payload represents communicative acts, events/propositions,
discourse links and world-fact candidates. GameplayActionCandidate is a
separate backend-only derived record and is deliberately absent from the
untrusted payload decoder.
"""
from __future__ import annotations

import dataclasses
import enum
import json
import re
import unicodedata
from collections.abc import Callable
from typing import Any

from models.semantic_frames import (
    SemanticActionFamily,
    SemanticArgument,
    SemanticArgumentRole,
    SemanticMention,
    SemanticObjectKind,
    SemanticPolarity,
    SemanticRelationFamily,
)

SCHEMA_VERSION = 3
MAX_SOURCE_CHARS = 20_000
MAX_LOCAL_ID_CHARS = 32
MAX_UTTERANCE_ACTS = 8
MAX_EVENT_FRAMES = 12
MAX_DISCOURSE_LINKS = 16
MAX_WORLD_FACT_CANDIDATES = 12
MAX_CLARIFICATION_CANDIDATES = 8
MAX_EVIDENCE_SPANS_PER_RECORD = 4
MAX_QUOTE_SPANS_PER_ACT = 4
MAX_EVENT_ARGUMENTS = 12
MAX_FACT_TEXT_CHARS = 160
_LOCAL_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_REFERENCE_RE = re.compile(r"^(act|event|fact):([a-z][a-z0-9_]{0,31})$")
_NORMALIZED_RELATION_RE = re.compile(
    r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){0,3}$"
)


class TurnInterpretationV3ValidationError(ValueError):
    """Safe decoder failure; exposes only a fixed code and field path."""

    def __init__(self, code: str, field_path: str) -> None:
        self.code = code
        self.field_path = field_path
        super().__init__(f"Invalid v3 interpretation ({code}) at {field_path}")


class _GraphConsistencyError(TurnInterpretationV3ValidationError):
    """Internal graph invariant failure with a content-free diagnostic."""

    def __init__(self, code: str, field_path: str) -> None:
        super().__init__(code, field_path)


class UtteranceForce(str, enum.Enum):
    ASSERTION = "assertion"
    QUESTION = "question"
    IN_CHARACTER_DIALOGUE = "in_character_dialogue"
    WARNING = "warning"
    REQUEST = "request"
    REFUSAL = "refusal"
    CORRECTION = "correction"
    HYPOTHESIS = "hypothesis"
    REPORT = "report"
    OTHER = "other"
    UNKNOWN = "unknown"


class SpeakerRole(str, enum.Enum):
    PLAYER = "player"
    NPC = "npc"
    OTHER = "other"
    UNKNOWN = "unknown"


class EpistemicStatus(str, enum.Enum):
    ASSERTED = "asserted"
    OBSERVED = "observed"
    REPORTED = "reported"
    RUMOR = "rumor"
    HYPOTHETICAL = "hypothetical"
    UNCERTAIN = "uncertain"
    NOT_ESTABLISHED = "not_established"


class ActionPhase(str, enum.Enum):
    PLANNED = "planned"
    ATTEMPTED = "attempted"
    ONGOING = "ongoing"
    COMPLETED = "completed"
    STATE = "state"
    NOT_APPLICABLE = "not_applicable"
    UNKNOWN = "unknown"


class DiscourseLinkType(str, enum.Enum):
    BEFORE_AFTER = "before_after"
    CONTINUATION = "continuation"
    CONDITION_ON_SUCCESS = "condition_on_success"
    RESPONSE_TO = "response_to"
    CORRECTION_OF = "correction_of"
    ELABORATION = "elaboration"
    CONTRAST = "contrast"
    REPORTS = "reports"
    QUOTES = "quotes"
    CALLBACK = "callback"


class WorldFactKind(str, enum.Enum):
    RELATION = "relation"
    ENTITY_ATTRIBUTE = "entity_attribute"
    OTHER = "other"


class RelationDirection(str, enum.Enum):
    SUBJECT_TO_OBJECT = "subject_to_object"
    OBJECT_TO_SUBJECT = "object_to_subject"
    SYMMETRIC = "symmetric"


class FactTemporalScope(str, enum.Enum):
    PERMANENT = "permanent"
    TEMPORARY = "temporary"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class ClarificationKind(str, enum.Enum):
    REFERENT = "referent"
    ROLE = "role"
    EVENT = "event"
    RELATION = "relation"
    SEQUENCE = "sequence"
    TEMPORAL = "temporal"
    OTHER = "other"


class GameplayActionEligibility(str, enum.Enum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    REQUIRES_CLARIFICATION = "requires_clarification"
    BLOCKED_BY_DEPENDENCY = "blocked_by_dependency"


class GameplayActionReason(str, enum.Enum):
    ELIGIBLE = "eligible"
    NON_PLAYER_ACTOR = "non_player_actor"
    NOT_AN_ATTEMPT = "not_an_attempt"
    NEGATED = "negated"
    CONDITIONAL = "conditional"
    DEPENDENCY_PENDING = "dependency_pending"
    UNSUPPORTED_ACTION = "unsupported_action"
    AMBIGUOUS_REFERENCE = "ambiguous_reference"
    UNRESOLVED_REFERENCE = "unresolved_reference"
    CLARIFICATION_REQUIRED = "clarification_required"
    ALREADY_PROCESSED = "already_processed"
    OUTSIDE_PLAYER_SCOPE = "outside_player_scope"


class GameplayWorkflow(str, enum.Enum):
    NONE = "none"
    DIALOGUE = "dialogue"
    MECHANICS = "mechanics"
    CLARIFICATION = "clarification"


class GameplayUnlockCondition(str, enum.Enum):
    NONE = "none"
    DEPENDENCY_SUCCESS = "dependency_success"
    DEPENDENCY_RESOLVED = "dependency_resolved"
    CLARIFICATION_RESOLVED = "clarification_resolved"


class GameplayProcessingState(str, enum.Enum):
    PENDING = "pending"
    ADJUDICATING = "adjudicating"
    AWAITING_INPUT = "awaiting_input"
    RESOLVED = "resolved"
    FAILED = "failed"
    BLOCKED = "blocked"


class GameplayResolvedReferenceKind(str, enum.Enum):
    ENTITY = "entity"
    ITEM_DEFINITION = "item_definition"
    ITEM_INSTANCE = "item_instance"
    RESOURCE = "resource"
    EVENT = "event"


def _text(value: Any, name: str, maximum: int, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be text")
    if len(value) > maximum or (not allow_empty and not value.strip()):
        raise ValueError(f"{name} is outside its text bounds")
    return value


def _local_id(value: Any, name: str = "local_id") -> str:
    text = _text(value, name, MAX_LOCAL_ID_CHARS)
    if _LOCAL_ID_RE.fullmatch(text) is None:
        raise ValueError(f"{name} must be a bounded local identifier")
    return text


def _prefixed_id(value: Any, prefix: str, name: str = "local_id") -> str:
    text = _local_id(value, name)
    if not text.startswith(prefix):
        raise ValueError(f"{name} must use the {prefix} local namespace")
    return text


def _enum(enum_type: type[enum.Enum], value: Any, name: str) -> Any:
    if not isinstance(value, str):
        raise TurnInterpretationV3ValidationError("invalid_enum_type", name)
    try:
        return enum_type(value)
    except ValueError:
        raise TurnInterpretationV3ValidationError(
            "unsupported_enum_value", name
        ) from None


def _keys(payload: Any, expected: set[str], name: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise TurnInterpretationV3ValidationError("invalid_object_type", name)
    if set(payload) != expected:
        raise TurnInterpretationV3ValidationError("invalid_object_shape", name)
    return payload


def _sequence(
    value: Any,
    name: str,
    maximum: int,
    *,
    minimum: int = 0,
) -> tuple[Any, ...]:
    if not isinstance(value, list):
        raise TurnInterpretationV3ValidationError("invalid_array_type", name)
    if not minimum <= len(value) <= maximum:
        raise TurnInterpretationV3ValidationError("invalid_array_size", name)
    return tuple(value)


def _decode_records[Record](
    value: Any,
    *,
    field_path: str,
    maximum: int,
    decoder: Callable[[Any], Record],
    minimum: int = 0,
) -> tuple[Record, ...]:
    """Decode bounded record arrays and preserve safe nested failure locations."""
    raw_items = _sequence(
        value,
        field_path,
        maximum,
        minimum=minimum,
    )
    decoded: list[Record] = []
    for index, item in enumerate(raw_items):
        try:
            decoded.append(decoder(item))
        except TurnInterpretationV3ValidationError as exc:
            detail = exc.field_path.strip("/")
            path = f"{field_path}/{index}"
            if detail:
                path = f"{path}/{detail}"
            raise TurnInterpretationV3ValidationError(exc.code, path) from None
        except KeyError:
            raise TurnInterpretationV3ValidationError(
                "missing_record_field", f"{field_path}/{index}"
            ) from None
        except TypeError:
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", f"{field_path}/{index}"
            ) from None
        except ValueError:
            raise TurnInterpretationV3ValidationError(
                "invalid_record_value", f"{field_path}/{index}"
            ) from None
    return tuple(decoded)


def _fold(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def _require_in_spans(
    spans: tuple[EvidenceSpan, ...],
    value: str,
    name: str,
    *,
    field_path: str | None = None,
) -> None:
    normalized = _fold(value)
    if not any(normalized in _fold(span.text) for span in spans):
        if field_path is not None:
            raise TurnInterpretationV3ValidationError(
                "ungrounded_literal", field_path
            ) from None
        raise ValueError(f"{name} is not grounded in its evidence spans")


@dataclasses.dataclass(frozen=True, slots=True)
class EvidenceSpan:
    """Exact half-open Unicode-code-point span in the current player utterance.

    Offsets are Python string indices, not UTF-8 byte offsets. The model may
    not reference transcript history, narration or a canonical turn ID here.
    """

    start: int
    end: int
    text: str
    source: str = "current_utterance"

    def __post_init__(self) -> None:
        for name, value in (("start", self.start), ("end", self.end)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
        if self.start < 0 or self.end <= self.start:
            raise ValueError("evidence span must be a non-empty half-open range")
        _text(self.text, "evidence span text", 500)
        if self.source != "current_utterance":
            raise ValueError("evidence span source must be current_utterance")

    def validate_source(self, source_text: str) -> None:
        if self.end > len(source_text) or source_text[self.start:self.end] != self.text:
            raise ValueError("evidence span offsets do not match the current utterance")

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "source": self.source,
        }

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> EvidenceSpan:
        raw = _keys(payload, {"start", "end", "text", "source"}, "evidence_span")
        try:
            span = cls(
                start=raw["start"],
                end=raw["end"],
                text=_text(raw["text"], "evidence span text", 500),
                source=raw["source"],
            )
            span.validate_source(source_text)
            return span
        except TurnInterpretationV3ValidationError:
            raise
        except TypeError:
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_type", "evidence_span"
            ) from None
        except ValueError:
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_value", "evidence_span"
            ) from None


def _validate_span_order(spans: tuple[EvidenceSpan, ...], name: str) -> None:
    """Require exact evidence spans to follow surface order without overlap."""
    previous_end = -1
    for span in spans:
        if span.start < previous_end:
            raise ValueError(f"{name} spans must be ordered and non-overlapping")
        previous_end = span.end


def _validate_record_order(records: tuple[Any, ...], name: str) -> None:
    """Keep same-layer records in the order they first occur in player text."""
    starts = tuple(record.evidence_spans[0].start for record in records)
    if starts != tuple(sorted(starts)):
        raise ValueError(f"{name} must preserve source order")


def _parse_spans(
    payload: Any,
    *,
    source_text: str,
    name: str,
    minimum: int = 1,
    field_path: str = "evidence_spans",
) -> tuple[EvidenceSpan, ...]:
    spans = _decode_records(
        payload,
        field_path=field_path,
        maximum=MAX_EVIDENCE_SPANS_PER_RECORD,
        minimum=minimum,
        decoder=lambda item: EvidenceSpan.from_payload(
            item,
            source_text=source_text,
        ),
    )
    try:
        _validate_span_order(spans, name)
    except TurnInterpretationV3ValidationError:
        raise
    except (TypeError, ValueError):
        raise TurnInterpretationV3ValidationError(
            "invalid_evidence_span_order", field_path
        ) from None
    return spans


def _parse_mention(
    payload: Any,
    *,
    spans: tuple[EvidenceSpan, ...],
    field_path: str,
) -> SemanticMention:
    raw = _keys(payload, {"text", "kind_hint"}, field_path)
    mention_text = _event_text(
        raw["text"],
        field_path=f"{field_path}/text",
    )
    if not any(_fold(mention_text) in _fold(span.text) for span in spans):
        raise TurnInterpretationV3ValidationError(
            "ungrounded_mention",
            f"{field_path}/text",
        )
    return SemanticMention(
        text=mention_text,
        kind_hint=_enum(
            SemanticObjectKind,
            raw["kind_hint"],
            f"{field_path}/kind_hint",
        ),
    )


def _event_local_id(value: Any, *, prefix: str, field_path: str) -> str:
    try:
        return _prefixed_id(value, prefix, field_path)
    except TypeError:
        raise TurnInterpretationV3ValidationError(
            "invalid_local_id_type", field_path
        ) from None
    except ValueError:
        raise TurnInterpretationV3ValidationError(
            "invalid_local_id", field_path
        ) from None


def _event_text(value: Any, *, field_path: str, maximum: int = 120) -> str:
    try:
        return _text(value, field_path, maximum)
    except TypeError:
        raise TurnInterpretationV3ValidationError(
            "invalid_text_type", field_path
        ) from None
    except ValueError:
        raise TurnInterpretationV3ValidationError(
            "invalid_text_value", field_path
        ) from None


def _parse_event_mention(
    payload: Any,
    *,
    evidence_text: str,
    field_path: str,
) -> SemanticMention:
    raw = _keys(payload, {"text", "kind_hint"}, field_path)
    value = raw["text"]
    if not isinstance(value, str):
        raise TurnInterpretationV3ValidationError(
            "invalid_text_type", f"{field_path}/text"
        )
    normalized = value.strip()
    if not normalized or len(normalized) > 120:
        raise TurnInterpretationV3ValidationError(
            "invalid_text_value", f"{field_path}/text"
        )
    if _fold(normalized) not in _fold(evidence_text):
        raise TurnInterpretationV3ValidationError(
            "ungrounded_mention", f"{field_path}/text"
        )
    kind_hint = _enum(
        SemanticObjectKind,
        raw["kind_hint"],
        f"{field_path}/kind_hint",
    )
    return SemanticMention(text=normalized, kind_hint=kind_hint)


def _parse_event_argument(
    payload: Any,
    *,
    evidence_text: str,
) -> SemanticArgument:
    raw = _keys(payload, {"role", "mention"}, "argument")
    role = _enum(SemanticArgumentRole, raw["role"], "role")
    mention = _parse_event_mention(
        raw["mention"],
        evidence_text=evidence_text,
        field_path="mention",
    )
    return SemanticArgument(role=role, mention=mention)


@dataclasses.dataclass(frozen=True, slots=True)
class UtteranceAct:
    """Communicative act, separate from the event/proposition it contains."""

    local_id: str
    force: UtteranceForce
    speaker_role: SpeakerRole
    evidence_spans: tuple[EvidenceSpan, ...]
    speaker_mention: SemanticMention | None = None
    addressee_mention: SemanticMention | None = None
    quote_spans: tuple[EvidenceSpan, ...] = ()

    def __post_init__(self) -> None:
        _prefixed_id(self.local_id, "act_")
        if not isinstance(self.force, UtteranceForce):
            raise TypeError("force must be an UtteranceForce")
        if not isinstance(self.speaker_role, SpeakerRole):
            raise TypeError("speaker_role must be a SpeakerRole")
        if not isinstance(self.evidence_spans, tuple) or not 1 <= len(self.evidence_spans) <= MAX_EVIDENCE_SPANS_PER_RECORD:
            raise ValueError("utterance act requires bounded evidence spans")
        if any(not isinstance(item, EvidenceSpan) for item in self.evidence_spans):
            raise TypeError("evidence_spans must contain EvidenceSpan values")
        _validate_span_order(self.evidence_spans, "utterance act evidence")
        for name, mention in (("speaker_mention", self.speaker_mention), ("addressee_mention", self.addressee_mention)):
            if mention is not None and not isinstance(mention, SemanticMention):
                raise TypeError(f"{name} must be a SemanticMention or None")
            if mention is not None:
                _require_in_spans(self.evidence_spans, mention.text, name)
        if not isinstance(self.quote_spans, tuple) or len(self.quote_spans) > MAX_QUOTE_SPANS_PER_ACT:
            raise ValueError("quote_spans must be a bounded tuple")
        _validate_span_order(self.quote_spans, "quote")
        for quote in self.quote_spans:
            if not isinstance(quote, EvidenceSpan):
                raise TypeError("quote_spans must contain EvidenceSpan values")
            if not any(
                evidence.start <= quote.start and quote.end <= evidence.end
                for evidence in self.evidence_spans
            ):
                raise ValueError("quote span must be contained in act evidence")

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_id": self.local_id,
            "force": self.force.value,
            "speaker_role": self.speaker_role.value,
            "speaker_mention": None if self.speaker_mention is None else self.speaker_mention.to_dict(),
            "addressee_mention": None if self.addressee_mention is None else self.addressee_mention.to_dict(),
            "quote_spans": [item.to_dict() for item in self.quote_spans],
            "evidence_spans": [item.to_dict() for item in self.evidence_spans],
        }

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> UtteranceAct:
        raw = _keys(
            payload,
            {
                "local_id", "force", "speaker_role", "speaker_mention",
                "addressee_mention", "quote_spans", "evidence_spans",
            },
            "utterance_act",
        )
        evidence = _parse_spans(raw["evidence_spans"], source_text=source_text, name="act evidence")
        quotes = _parse_spans(
            raw["quote_spans"],
            source_text=source_text,
            name="quote spans",
            minimum=0,
            field_path="quote_spans",
        )
        speaker = None if raw["speaker_mention"] is None else _parse_mention(
            raw["speaker_mention"], spans=evidence, field_path="speaker_mention"
        )
        addressee = None if raw["addressee_mention"] is None else _parse_mention(
            raw["addressee_mention"], spans=evidence, field_path="addressee_mention"
        )
        return cls(
            local_id=_local_id(raw["local_id"]),
            force=_enum(UtteranceForce, raw["force"], "force"),
            speaker_role=_enum(SpeakerRole, raw["speaker_role"], "speaker_role"),
            speaker_mention=speaker,
            addressee_mention=addressee,
            quote_spans=quotes,
            evidence_spans=evidence,
        )


@dataclasses.dataclass(frozen=True, slots=True)
class EventFrame:
    """Event or proposition, with roles and status orthogonal to speech acts."""

    local_id: str
    source_act_id: str
    predicate_surface: str
    family: SemanticActionFamily
    arguments: tuple[SemanticArgument, ...]
    polarity: SemanticPolarity
    epistemic_status: EpistemicStatus
    action_phase: ActionPhase
    evidence_spans: tuple[EvidenceSpan, ...]
    attributed_source: SemanticMention | None = None
    temporal_expression: str | None = None

    def __post_init__(self) -> None:
        _event_local_id(
            self.local_id,
            prefix="event_",
            field_path="local_id",
        )
        _event_local_id(
            self.source_act_id,
            prefix="act_",
            field_path="source_act_id",
        )
        _event_text(
            self.predicate_surface,
            field_path="predicate_surface",
        )
        if not isinstance(self.family, SemanticActionFamily):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "family"
            )
        if not isinstance(self.arguments, tuple) or len(self.arguments) > MAX_EVENT_ARGUMENTS:
            raise TurnInterpretationV3ValidationError(
                "invalid_array_size", "arguments"
            )
        if any(not isinstance(item, SemanticArgument) for item in self.arguments):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "arguments"
            )
        if len({
            (item.role, item.mention.text.casefold()) for item in self.arguments
        }) != len(self.arguments):
            raise TurnInterpretationV3ValidationError(
                "duplicate_event_argument", "arguments"
            )
        if not isinstance(self.polarity, SemanticPolarity):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "polarity"
            )
        if not isinstance(self.epistemic_status, EpistemicStatus):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "epistemic_status"
            )
        if not isinstance(self.action_phase, ActionPhase):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "action_phase"
            )
        if not isinstance(self.evidence_spans, tuple) or not 1 <= len(self.evidence_spans) <= MAX_EVIDENCE_SPANS_PER_RECORD:
            raise TurnInterpretationV3ValidationError(
                "invalid_array_size", "evidence_spans"
            )
        if any(not isinstance(item, EvidenceSpan) for item in self.evidence_spans):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "evidence_spans"
            )
        try:
            _validate_span_order(self.evidence_spans, "event evidence")
        except (TypeError, ValueError):
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_order", "evidence_spans"
            ) from None
        _require_in_spans(
            self.evidence_spans,
            self.predicate_surface,
            "predicate_surface",
            field_path="predicate_surface",
        )
        for index, argument in enumerate(self.arguments):
            _require_in_spans(
                self.evidence_spans,
                argument.mention.text,
                "argument mention",
                field_path=f"arguments/{index}/mention/text",
            )
        if self.attributed_source is not None:
            if not isinstance(self.attributed_source, SemanticMention):
                raise TurnInterpretationV3ValidationError(
                    "invalid_record_type", "attributed_source"
                )
            _require_in_spans(
                self.evidence_spans,
                self.attributed_source.text,
                "attributed_source",
                field_path="attributed_source/text",
            )
        if self.temporal_expression is not None:
            _event_text(
                self.temporal_expression,
                field_path="temporal_expression",
            )
            _require_in_spans(
                self.evidence_spans,
                self.temporal_expression,
                "temporal_expression",
                field_path="temporal_expression",
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_id": self.local_id,
            "source_act_id": self.source_act_id,
            "predicate_surface": self.predicate_surface,
            "family": self.family.value,
            "arguments": [item.to_dict() for item in self.arguments],
            "polarity": self.polarity.value,
            "epistemic_status": self.epistemic_status.value,
            "action_phase": self.action_phase.value,
            "temporal_expression": self.temporal_expression,
            "attributed_source": None if self.attributed_source is None else self.attributed_source.to_dict(),
            "evidence_spans": [item.to_dict() for item in self.evidence_spans],
        }

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> EventFrame:
        raw = _keys(
            payload,
            {
                "local_id", "source_act_id", "predicate_surface", "family",
                "arguments", "polarity", "epistemic_status", "action_phase",
                "temporal_expression", "attributed_source", "evidence_spans",
            },
            "event_frame",
        )
        evidence = _parse_spans(
            raw["evidence_spans"],
            source_text=source_text,
            name="event evidence",
            field_path="evidence_spans",
        )
        evidence_text = "\n".join(span.text for span in evidence)
        arguments = _decode_records(
            raw["arguments"],
            field_path="arguments",
            maximum=MAX_EVENT_ARGUMENTS,
            decoder=lambda item: _parse_event_argument(
                item,
                evidence_text=evidence_text,
            ),
        )
        attributed = (
            None
            if raw["attributed_source"] is None
            else _parse_event_mention(
                raw["attributed_source"],
                evidence_text=evidence_text,
                field_path="attributed_source",
            )
        )
        return cls(
            local_id=_event_local_id(
                raw["local_id"],
                prefix="event_",
                field_path="local_id",
            ),
            source_act_id=_event_local_id(
                raw["source_act_id"],
                prefix="act_",
                field_path="source_act_id",
            ),
            predicate_surface=_event_text(
                raw["predicate_surface"],
                field_path="predicate_surface",
            ),
            family=_enum(SemanticActionFamily, raw["family"], "family"),
            arguments=arguments,
            polarity=_enum(SemanticPolarity, raw["polarity"], "polarity"),
            epistemic_status=_enum(EpistemicStatus, raw["epistemic_status"], "epistemic_status"),
            action_phase=_enum(ActionPhase, raw["action_phase"], "action_phase"),
            temporal_expression=(
                None
                if raw["temporal_expression"] is None
                else _event_text(
                    raw["temporal_expression"],
                    field_path="temporal_expression",
                )
            ),
            attributed_source=attributed,
            evidence_spans=evidence,
        )


@dataclasses.dataclass(frozen=True, slots=True)
class DiscourseLink:
    """Directed relation between local acts/events/facts or a callback anchor."""

    local_id: str
    source_ref: str
    target_ref: str | None
    link_type: DiscourseLinkType
    evidence_spans: tuple[EvidenceSpan, ...]
    anchor_candidate: str | None = None

    def __post_init__(self) -> None:
        try:
            _prefixed_id(self.local_id, "link_")
        except TypeError:
            raise TurnInterpretationV3ValidationError(
                "invalid_local_id_type", "local_id"
            ) from None
        except ValueError:
            raise TurnInterpretationV3ValidationError(
                "invalid_local_id", "local_id"
            ) from None
        if not isinstance(self.source_ref, str) or _REFERENCE_RE.fullmatch(self.source_ref) is None:
            raise TurnInterpretationV3ValidationError(
                "invalid_local_reference", "source_ref"
            )
        if self.target_ref is not None and (
            not isinstance(self.target_ref, str)
            or _REFERENCE_RE.fullmatch(self.target_ref) is None
        ):
            raise TurnInterpretationV3ValidationError(
                "invalid_local_reference", "target_ref"
            )
        if not isinstance(self.link_type, DiscourseLinkType):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "link_type"
            )
        if not isinstance(self.evidence_spans, tuple) or not 1 <= len(self.evidence_spans) <= MAX_EVIDENCE_SPANS_PER_RECORD:
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_count", "evidence_spans"
            )
        if any(not isinstance(item, EvidenceSpan) for item in self.evidence_spans):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "evidence_spans"
            )
        try:
            _validate_span_order(self.evidence_spans, "discourse link evidence")
        except (TypeError, ValueError):
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_order", "evidence_spans"
            ) from None
        if self.link_type is DiscourseLinkType.CALLBACK:
            if self.target_ref is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_callback_shape", "target_ref"
                )
            try:
                anchor_candidate = _text(
                    self.anchor_candidate,
                    "anchor_candidate",
                    160,
                )
            except TypeError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_text_type", "anchor_candidate"
                ) from None
            except ValueError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_text_value", "anchor_candidate"
                ) from None
            _require_in_spans(
                self.evidence_spans,
                anchor_candidate,
                "anchor_candidate",
                field_path="anchor_candidate",
            )
        else:
            if self.target_ref is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_link_shape", "target_ref"
                )
            if self.anchor_candidate is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_link_shape", "anchor_candidate"
                )
        if self.target_ref == self.source_ref:
            raise TurnInterpretationV3ValidationError(
                "self_referential_link", "target_ref"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_id": self.local_id,
            "source_ref": self.source_ref,
            "target_ref": self.target_ref,
            "link_type": self.link_type.value,
            "anchor_candidate": self.anchor_candidate,
            "evidence_spans": [item.to_dict() for item in self.evidence_spans],
        }

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> DiscourseLink:
        raw = _keys(
            payload,
            {"local_id", "source_ref", "target_ref", "link_type", "anchor_candidate", "evidence_spans"},
            "discourse_link",
        )
        return cls(
            local_id=_local_id(raw["local_id"]),
            source_ref=raw["source_ref"],
            target_ref=raw["target_ref"],
            link_type=_enum(DiscourseLinkType, raw["link_type"], "link_type"),
            anchor_candidate=None if raw["anchor_candidate"] is None else _text(raw["anchor_candidate"], "anchor_candidate", 160),
            evidence_spans=_parse_spans(
                raw["evidence_spans"],
                source_text=source_text,
                name="discourse link evidence",
            ),
        )


@dataclasses.dataclass(frozen=True, slots=True)
class WorldFactCandidate:
    """Untrusted fact proposal; never carries persistence authorization."""

    local_id: str
    source_act_id: str
    fact_kind: WorldFactKind
    subject: SemanticMention
    predicate_surface: str
    polarity: SemanticPolarity
    epistemic_status: EpistemicStatus
    temporal_scope: FactTemporalScope
    evidence_spans: tuple[EvidenceSpan, ...]
    object: SemanticMention | None = None
    value_surface: str | None = None
    relation_family: SemanticRelationFamily | None = None
    normalized_relation_type: str | None = None
    direction: RelationDirection | None = None
    attributed_source: SemanticMention | None = None

    def __post_init__(self) -> None:
        for value, prefix, field_path in (
            (self.local_id, "fact_", "local_id"),
            (self.source_act_id, "act_", "source_act_id"),
        ):
            try:
                _prefixed_id(value, prefix, field_path)
            except TypeError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_local_id_type", field_path
                ) from None
            except ValueError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_local_id", field_path
                ) from None
        if not isinstance(self.fact_kind, WorldFactKind):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "fact_kind"
            )
        if not isinstance(self.subject, SemanticMention):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "subject"
            )
        try:
            _text(self.predicate_surface, "predicate_surface", 120)
        except TypeError:
            raise TurnInterpretationV3ValidationError(
                "invalid_text_type", "predicate_surface"
            ) from None
        except ValueError:
            raise TurnInterpretationV3ValidationError(
                "invalid_text_value", "predicate_surface"
            ) from None
        for value, enum_type, field_path in (
            (self.polarity, SemanticPolarity, "polarity"),
            (self.epistemic_status, EpistemicStatus, "epistemic_status"),
            (self.temporal_scope, FactTemporalScope, "temporal_scope"),
        ):
            if not isinstance(value, enum_type):
                raise TurnInterpretationV3ValidationError(
                    "invalid_enum_type", field_path
                )
        if not isinstance(self.evidence_spans, tuple) or not 1 <= len(self.evidence_spans) <= MAX_EVIDENCE_SPANS_PER_RECORD:
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_count", "evidence_spans"
            )
        if any(not isinstance(item, EvidenceSpan) for item in self.evidence_spans):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "evidence_spans"
            )
        try:
            _validate_span_order(self.evidence_spans, "world fact evidence")
        except (TypeError, ValueError):
            raise TurnInterpretationV3ValidationError(
                "invalid_evidence_span_order", "evidence_spans"
            ) from None
        if self.object is not None and not isinstance(self.object, SemanticMention):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "object"
            )
        if self.value_surface is not None:
            try:
                _text(
                    self.value_surface,
                    "value_surface",
                    MAX_FACT_TEXT_CHARS,
                )
            except TypeError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_text_type", "value_surface"
                ) from None
            except ValueError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_text_value", "value_surface"
                ) from None
        if self.relation_family is not None and not isinstance(self.relation_family, SemanticRelationFamily):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "relation_family"
            )
        if self.direction is not None and not isinstance(self.direction, RelationDirection):
            raise TurnInterpretationV3ValidationError(
                "invalid_enum_type", "direction"
            )
        if self.normalized_relation_type is not None:
            try:
                normalized = _text(
                    self.normalized_relation_type,
                    "normalized_relation_type",
                    80,
                )
            except TypeError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_text_type", "normalized_relation_type"
                ) from None
            except ValueError:
                raise TurnInterpretationV3ValidationError(
                    "invalid_text_value", "normalized_relation_type"
                ) from None
            if _NORMALIZED_RELATION_RE.fullmatch(normalized) is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_normalized_relation_type",
                    "normalized_relation_type",
                )
        if self.attributed_source is not None and not isinstance(self.attributed_source, SemanticMention):
            raise TurnInterpretationV3ValidationError(
                "invalid_record_type", "attributed_source"
            )

        if self.fact_kind is WorldFactKind.RELATION:
            if self.object is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "object"
                )
            if self.relation_family is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "relation_family"
                )
            if self.direction is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "direction"
                )
            if self.value_surface is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "value_surface"
                )
        elif self.fact_kind is WorldFactKind.ENTITY_ATTRIBUTE:
            if self.object is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "object"
                )
            if self.value_surface is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "value_surface"
                )
            if self.relation_family is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "relation_family"
                )
            if self.direction is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "direction"
                )
            if self.normalized_relation_type is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "normalized_relation_type"
                )
        elif self.fact_kind is WorldFactKind.OTHER:
            if self.object is None and self.value_surface is None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "object"
                )
            if self.relation_family is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "relation_family"
                )
            if self.direction is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "direction"
                )
            if self.normalized_relation_type is not None:
                raise TurnInterpretationV3ValidationError(
                    "invalid_fact_shape", "normalized_relation_type"
                )

        for field_path, mention in (
            ("subject", self.subject),
            ("object", self.object),
            ("attributed_source", self.attributed_source),
        ):
            if mention is not None:
                _require_in_spans(
                    self.evidence_spans,
                    mention.text,
                    field_path,
                    field_path=f"{field_path}/text",
                )
        _require_in_spans(
            self.evidence_spans,
            self.predicate_surface,
            "predicate_surface",
            field_path="predicate_surface",
        )
        if self.value_surface is not None:
            _require_in_spans(
                self.evidence_spans,
                self.value_surface,
                "value_surface",
                field_path="value_surface",
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_id": self.local_id,
            "source_act_id": self.source_act_id,
            "fact_kind": self.fact_kind.value,
            "subject": self.subject.to_dict(),
            "predicate_surface": self.predicate_surface,
            "object": None if self.object is None else self.object.to_dict(),
            "value_surface": self.value_surface,
            "relation_family": None if self.relation_family is None else self.relation_family.value,
            "normalized_relation_type": self.normalized_relation_type,
            "direction": None if self.direction is None else self.direction.value,
            "polarity": self.polarity.value,
            "epistemic_status": self.epistemic_status.value,
            "temporal_scope": self.temporal_scope.value,
            "attributed_source": None if self.attributed_source is None else self.attributed_source.to_dict(),
            "evidence_spans": [item.to_dict() for item in self.evidence_spans],
        }

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> WorldFactCandidate:
        raw = _keys(
            payload,
            {
                "local_id", "source_act_id", "fact_kind", "subject", "predicate_surface",
                "object", "value_surface", "relation_family", "normalized_relation_type",
                "direction", "polarity", "epistemic_status", "temporal_scope",
                "attributed_source", "evidence_spans",
            },
            "world_fact_candidate",
        )
        evidence = _parse_spans(
            raw["evidence_spans"],
            source_text=source_text,
            name="fact evidence",
        )
        subject = _parse_mention(
            raw["subject"],
            spans=evidence,
            field_path="subject",
        )
        object_mention = (
            None
            if raw["object"] is None
            else _parse_mention(
                raw["object"],
                spans=evidence,
                field_path="object",
            )
        )
        attributed = (
            None
            if raw["attributed_source"] is None
            else _parse_mention(
                raw["attributed_source"],
                spans=evidence,
                field_path="attributed_source",
            )
        )
        return cls(
            local_id=_event_local_id(
                raw["local_id"],
                prefix="fact_",
                field_path="local_id",
            ),
            source_act_id=_event_local_id(
                raw["source_act_id"],
                prefix="act_",
                field_path="source_act_id",
            ),
            fact_kind=_enum(WorldFactKind, raw["fact_kind"], "fact_kind"),
            subject=subject,
            predicate_surface=_event_text(
                raw["predicate_surface"],
                field_path="predicate_surface",
            ),
            object=object_mention,
            value_surface=(
                None
                if raw["value_surface"] is None
                else _event_text(
                    raw["value_surface"],
                    field_path="value_surface",
                    maximum=MAX_FACT_TEXT_CHARS,
                )
            ),
            relation_family=(
                None
                if raw["relation_family"] is None
                else _enum(
                    SemanticRelationFamily,
                    raw["relation_family"],
                    "relation_family",
                )
            ),
            normalized_relation_type=raw["normalized_relation_type"],
            direction=(
                None
                if raw["direction"] is None
                else _enum(
                    RelationDirection,
                    raw["direction"],
                    "direction",
                )
            ),
            polarity=_enum(SemanticPolarity, raw["polarity"], "polarity"),
            epistemic_status=_enum(EpistemicStatus, raw["epistemic_status"], "epistemic_status"),
            temporal_scope=_enum(FactTemporalScope, raw["temporal_scope"], "temporal_scope"),
            attributed_source=attributed,
            evidence_spans=evidence,
        )


@dataclasses.dataclass(frozen=True, slots=True)
class ClarificationCandidate:
    """Semantic description of an ambiguity, not a durable checkpoint."""

    local_id: str
    affected_local_ids: tuple[str, ...]
    ambiguity_kind: ClarificationKind
    missing_slot: str
    question_intent: str
    evidence_spans: tuple[EvidenceSpan, ...]

    def __post_init__(self) -> None:
        _prefixed_id(self.local_id, "clarify_")
        if not isinstance(self.affected_local_ids, tuple) or not 1 <= len(self.affected_local_ids) <= 8:
            raise ValueError("affected_local_ids must contain 1-8 local identifiers")
        for identifier in self.affected_local_ids:
            _local_id(identifier, "affected_local_id")
        if len(set(self.affected_local_ids)) != len(self.affected_local_ids):
            raise ValueError("affected_local_ids must be unique")
        if not isinstance(self.ambiguity_kind, ClarificationKind):
            raise TypeError("ambiguity_kind must be a ClarificationKind")
        _text(self.missing_slot, "missing_slot", 64)
        _text(self.question_intent, "question_intent", 200)
        if not isinstance(self.evidence_spans, tuple) or not 1 <= len(self.evidence_spans) <= MAX_EVIDENCE_SPANS_PER_RECORD:
            raise ValueError("clarification candidate requires bounded evidence spans")
        if any(not isinstance(item, EvidenceSpan) for item in self.evidence_spans):
            raise TypeError("evidence_spans must contain EvidenceSpan values")
        _validate_span_order(self.evidence_spans, "clarification evidence")

    def to_dict(self) -> dict[str, Any]:
        return {
            "local_id": self.local_id,
            "affected_local_ids": list(self.affected_local_ids),
            "ambiguity_kind": self.ambiguity_kind.value,
            "missing_slot": self.missing_slot,
            "question_intent": self.question_intent,
            "evidence_spans": [item.to_dict() for item in self.evidence_spans],
        }

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> ClarificationCandidate:
        raw = _keys(
            payload,
            {
                "local_id", "affected_local_ids", "ambiguity_kind",
                "missing_slot", "question_intent", "evidence_spans",
            },
            "clarification_candidate",
        )
        return cls(
            local_id=_local_id(raw["local_id"]),
            affected_local_ids=tuple(
                _local_id(item, "affected_local_id")
                for item in _sequence(raw["affected_local_ids"], "affected_local_ids", 8, minimum=1)
            ),
            ambiguity_kind=_enum(ClarificationKind, raw["ambiguity_kind"], "ambiguity_kind"),
            missing_slot=_text(raw["missing_slot"], "missing_slot", 64),
            question_intent=_text(raw["question_intent"], "question_intent", 200),
            evidence_spans=_parse_spans(
                raw["evidence_spans"],
                source_text=source_text,
                name="clarification evidence",
            ),
        )


def _span_is_within(
    span: EvidenceSpan,
    parent_spans: tuple[EvidenceSpan, ...],
) -> bool:
    return any(
        parent.start <= span.start and span.end <= parent.end
        for parent in parent_spans
    )


def _require_spans_within(
    spans: tuple[EvidenceSpan, ...],
    parent_spans: tuple[EvidenceSpan, ...],
    *,
    code: str,
    field_path: str,
) -> None:
    for index, span in enumerate(spans):
        if not _span_is_within(span, parent_spans):
            raise _GraphConsistencyError(code, f"{field_path}/{index}")


def _validate_graph_consistency(
    *,
    acts: tuple[UtteranceAct, ...],
    events: tuple[EventFrame, ...],
    links: tuple[DiscourseLink, ...],
    facts: tuple[WorldFactCandidate, ...],
    clarifications: tuple[ClarificationCandidate, ...],
) -> None:
    """Validate cross-record semantics after all local references resolve."""
    acts_by_id = {item.local_id: item for item in acts}
    events_by_id = {item.local_id: item for item in events}

    event_order = {
        item.local_id: index
        for index, item in enumerate(events)
    }

    # Every event/fact must be grounded by the act it explicitly declares as
    # its source, not merely by some other clause in the same utterance.
    for index, event in enumerate(events):
        source_act = acts_by_id[event.source_act_id]
        _require_spans_within(
            event.evidence_spans,
            source_act.evidence_spans,
            code="event_evidence_outside_source_act",
            field_path=f"events/{index}/evidence_spans",
        )

    for index, fact in enumerate(facts):
        source_act = acts_by_id[fact.source_act_id]
        _require_spans_within(
            fact.evidence_spans,
            source_act.evidence_spans,
            code="fact_evidence_outside_source_act",
            field_path=f"world_facts/{index}/evidence_spans",
        )

    # A semantic edge is a single typed relationship between two local
    # records. Multiple evidence spans belong on one edge rather than being
    # emitted as duplicate edge records.
    edge_identities: set[tuple[DiscourseLinkType, str, str | None, str | None]] = set()
    for index, link in enumerate(links):
        edge_identity = (
            link.link_type,
            link.source_ref,
            link.target_ref,
            link.anchor_candidate,
        )
        if edge_identity in edge_identities:
            raise _GraphConsistencyError(
                "duplicate_discourse_edge", f"discourse_links/{index}"
            )
        edge_identities.add(edge_identity)

        source_kind, source_id = link.source_ref.split(":", 1)
        target_kind, target_id = (
            link.target_ref.split(":", 1)
            if link.target_ref is not None else (None, None)
        )

        if link.link_type is DiscourseLinkType.CONDITION_ON_SUCCESS:
            if source_kind != "event" or target_kind != "event":
                raise _GraphConsistencyError(
                    "condition_dependency_invalid_endpoints",
                    f"discourse_links/{index}",
                )
            if target_id is None:
                raise _GraphConsistencyError(
                    "condition_dependency_invalid_endpoints",
                    f"discourse_links/{index}/target_ref",
                )
            dependent = events_by_id[source_id]
            prerequisite = events_by_id[target_id]
            if event_order[prerequisite.local_id] >= event_order[dependent.local_id]:
                raise _GraphConsistencyError(
                    "condition_dependency_forward_reference",
                    f"discourse_links/{index}/target_ref",
                )
            if dependent.action_phase is not ActionPhase.PLANNED:
                raise _GraphConsistencyError(
                    "condition_dependency_dependent_not_planned",
                    f"discourse_links/{index}/source_ref",
                )

        elif link.link_type is DiscourseLinkType.BEFORE_AFTER:
            if source_kind != "event" or target_kind != "event":
                raise _GraphConsistencyError(
                    "sequence_link_invalid_endpoints",
                    f"discourse_links/{index}",
                )
            if target_id is None or event_order[source_id] >= event_order[target_id]:
                raise _GraphConsistencyError(
                    "sequence_link_invalid_order",
                    f"discourse_links/{index}",
                )

        elif link.link_type is DiscourseLinkType.QUOTES:
            if source_kind != "act" or target_kind != "event":
                raise _GraphConsistencyError(
                    "quote_link_invalid_endpoints",
                    f"discourse_links/{index}",
                )
            if target_id is None:
                raise _GraphConsistencyError(
                    "quote_link_invalid_endpoints",
                    f"discourse_links/{index}/target_ref",
                )
            source_act = acts_by_id[source_id]
            target_event = events_by_id[target_id]
            if target_event.source_act_id != source_act.local_id:
                raise _GraphConsistencyError(
                    "quote_link_source_act_mismatch",
                    f"discourse_links/{index}/target_ref",
                )
            _require_spans_within(
                link.evidence_spans,
                source_act.quote_spans,
                code="quote_link_evidence_outside_quote",
                field_path=f"discourse_links/{index}/evidence_spans",
            )

    # A clarification must point to the records whose evidence actually
    # contains the ambiguity it is asking about. This also supports link_*
    # targets, not only acts/events/facts.
    record_evidence: dict[str, tuple[EvidenceSpan, ...]] = {
        item.local_id: item.evidence_spans
        for item in (*acts, *events, *links, *facts)
    }
    for index, clarification in enumerate(clarifications):
        affected_spans = tuple(
            span
            for identifier in clarification.affected_local_ids
            for span in record_evidence[identifier]
        )
        _require_spans_within(
            clarification.evidence_spans,
            affected_spans,
            code="clarification_evidence_outside_affected_records",
            field_path=f"clarification_candidates/{index}/evidence_spans",
        )


@dataclasses.dataclass(frozen=True, slots=True)
class TurnInterpretationV3:
    """One holistic untrusted interpretation. It never selects an active action."""

    utterance_acts: tuple[UtteranceAct, ...]
    events: tuple[EventFrame, ...]
    discourse_links: tuple[DiscourseLink, ...]
    world_facts: tuple[WorldFactCandidate, ...]
    clarification_candidates: tuple[ClarificationCandidate, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if (
            isinstance(self.schema_version, bool)
            or not isinstance(self.schema_version, int)
            or self.schema_version != SCHEMA_VERSION
        ):
            raise ValueError("TurnInterpretationV3 requires schema_version 3")
        for name, values, maximum, expected_type in (
            ("utterance_acts", self.utterance_acts, MAX_UTTERANCE_ACTS, UtteranceAct),
            ("events", self.events, MAX_EVENT_FRAMES, EventFrame),
            ("discourse_links", self.discourse_links, MAX_DISCOURSE_LINKS, DiscourseLink),
            ("world_facts", self.world_facts, MAX_WORLD_FACT_CANDIDATES, WorldFactCandidate),
            ("clarification_candidates", self.clarification_candidates, MAX_CLARIFICATION_CANDIDATES, ClarificationCandidate),
        ):
            if not isinstance(values, tuple) or len(values) > maximum:
                raise ValueError(f"{name} must be a bounded tuple")
            if any(not isinstance(item, expected_type) for item in values):
                raise TypeError(f"{name} contains an invalid record type")

        _validate_record_order(self.utterance_acts, "utterance_acts")
        _validate_record_order(self.events, "events")
        _validate_record_order(self.world_facts, "world_facts")

        act_ids = {item.local_id for item in self.utterance_acts}
        event_ids = {item.local_id for item in self.events}
        fact_ids = {item.local_id for item in self.world_facts}
        link_ids = {item.local_id for item in self.discourse_links}
        clarification_ids = {item.local_id for item in self.clarification_candidates}
        all_ids = act_ids | event_ids | fact_ids | link_ids | clarification_ids
        declared_id_count = (
            len(self.utterance_acts) + len(self.events) + len(self.discourse_links)
            + len(self.world_facts) + len(self.clarification_candidates)
        )
        if len(all_ids) != declared_id_count:
            raise ValueError("local identifiers must be unique across the turn")
        if any(item.source_act_id not in act_ids for item in self.events):
            raise ValueError("event source_act_id must reference an utterance act")
        if any(item.source_act_id not in act_ids for item in self.world_facts):
            raise ValueError("fact source_act_id must reference an utterance act")

        allowed_refs = {
            *(f"act:{identifier}" for identifier in act_ids),
            *(f"event:{identifier}" for identifier in event_ids),
            *(f"fact:{identifier}" for identifier in fact_ids),
        }
        for link in self.discourse_links:
            if link.source_ref not in allowed_refs:
                raise ValueError("discourse source_ref does not resolve locally")
            if link.target_ref is not None and link.target_ref not in allowed_refs:
                raise ValueError("discourse target_ref does not resolve locally")
        if any(
            identifier not in all_ids - clarification_ids
            for item in self.clarification_candidates
            for identifier in item.affected_local_ids
        ):
            raise ValueError("clarification candidate references an unknown local record")

        _validate_graph_consistency(
            acts=self.utterance_acts,
            events=self.events,
            links=self.discourse_links,
            facts=self.world_facts,
            clarifications=self.clarification_candidates,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "utterance_acts": [item.to_dict() for item in self.utterance_acts],
            "events": [item.to_dict() for item in self.events],
            "discourse_links": [item.to_dict() for item in self.discourse_links],
            "world_facts": [item.to_dict() for item in self.world_facts],
            "clarification_candidates": [item.to_dict() for item in self.clarification_candidates],
        }

    def to_json(self) -> str:
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )

    @classmethod
    def from_payload(cls, payload: Any, *, source_text: str) -> TurnInterpretationV3:
        """Decode strict model output and bind every span to current player text."""
        if not isinstance(source_text, str) or not source_text.strip() or len(source_text) > MAX_SOURCE_CHARS:
            raise TurnInterpretationV3ValidationError("invalid_source_text", "source_text")

        raw = _keys(
            payload,
            {
                "schema_version", "utterance_acts", "events",
                "discourse_links", "world_facts", "clarification_candidates",
            },
            "payload",
        )
        schema_version = raw["schema_version"]
        if isinstance(schema_version, bool) or not isinstance(schema_version, int):
            raise TurnInterpretationV3ValidationError(
                "invalid_schema_version", "schema_version"
            )
        if schema_version != SCHEMA_VERSION:
            raise TurnInterpretationV3ValidationError(
                "unsupported_schema_version", "schema_version"
            )

        acts = _decode_records(
            raw["utterance_acts"],
            field_path="utterance_acts",
            maximum=MAX_UTTERANCE_ACTS,
            decoder=lambda item: UtteranceAct.from_payload(
                item,
                source_text=source_text,
            ),
        )
        events = _decode_records(
            raw["events"],
            field_path="events",
            maximum=MAX_EVENT_FRAMES,
            decoder=lambda item: EventFrame.from_payload(
                item,
                source_text=source_text,
            ),
        )
        links = _decode_records(
            raw["discourse_links"],
            field_path="discourse_links",
            maximum=MAX_DISCOURSE_LINKS,
            decoder=lambda item: DiscourseLink.from_payload(
                item,
                source_text=source_text,
            ),
        )
        facts = _decode_records(
            raw["world_facts"],
            field_path="world_facts",
            maximum=MAX_WORLD_FACT_CANDIDATES,
            decoder=lambda item: WorldFactCandidate.from_payload(
                item,
                source_text=source_text,
            ),
        )
        clarifications = _decode_records(
            raw["clarification_candidates"],
            field_path="clarification_candidates",
            maximum=MAX_CLARIFICATION_CANDIDATES,
            decoder=lambda item: ClarificationCandidate.from_payload(
                item,
                source_text=source_text,
            ),
        )
        try:
            return cls(
                schema_version=schema_version,
                utterance_acts=acts,
                events=events,
                discourse_links=links,
                world_facts=facts,
                clarification_candidates=clarifications,
            )
        except TurnInterpretationV3ValidationError:
            raise
        except TypeError:
            raise TurnInterpretationV3ValidationError(
                "invalid_graph_type", "graph"
            ) from None
        except (ValueError, KeyError):
            raise TurnInterpretationV3ValidationError(
                "invalid_graph", "graph"
            ) from None

    @classmethod
    def from_json(cls, payload: str, *, source_text: str) -> TurnInterpretationV3:
        if not isinstance(payload, str):
            raise TurnInterpretationV3ValidationError("invalid_json_input", "payload")
        try:
            decoded = json.loads(payload)
        except (TypeError, ValueError):
            raise TurnInterpretationV3ValidationError("invalid_json", "payload") from None
        return cls.from_payload(decoded, source_text=source_text)


@dataclasses.dataclass(frozen=True, slots=True)
class GameplayResolvedReference:
    """Canonical reference attached by trusted backend code, never by the LLM."""

    mention: SemanticMention
    category: GameplayResolvedReferenceKind
    referent_id: int | str
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.mention, SemanticMention):
            raise TypeError("mention must be a SemanticMention")
        if not isinstance(self.category, GameplayResolvedReferenceKind):
            raise TypeError("category must be a GameplayResolvedReferenceKind")
        _text(self.name, "resolved reference name", 160)
        if self.category is GameplayResolvedReferenceKind.EVENT:
            if not isinstance(self.referent_id, str) or not self.referent_id.strip():
                raise ValueError("event reference requires a non-empty string ID")
        elif isinstance(self.referent_id, bool) or not isinstance(self.referent_id, int) or self.referent_id < 1:
            raise ValueError("canonical world references require a positive integer ID")


@dataclasses.dataclass(frozen=True, slots=True)
class GameplayActionCandidate:
    """Backend-derived action focus; never accepted by the v3 payload decoder."""

    local_id: str
    source_event_id: str
    actor: SemanticMention
    action_type: str
    eligibility: GameplayActionEligibility
    reason: GameplayActionReason
    workflow: GameplayWorkflow
    unlock_condition: GameplayUnlockCondition
    processing_state: GameplayProcessingState
    target_mentions: tuple[SemanticMention, ...] = ()
    dependency_event_ids: tuple[str, ...] = ()
    resolved_references: tuple[GameplayResolvedReference, ...] = ()

    def __post_init__(self) -> None:
        _prefixed_id(self.local_id, "action_")
        _prefixed_id(self.source_event_id, "event_", "source_event_id")
        if not isinstance(self.actor, SemanticMention):
            raise TypeError("actor must be a SemanticMention")
        _text(self.action_type, "action_type", 64)
        for name, expected in (
            ("eligibility", GameplayActionEligibility),
            ("reason", GameplayActionReason),
            ("workflow", GameplayWorkflow),
            ("unlock_condition", GameplayUnlockCondition),
            ("processing_state", GameplayProcessingState),
        ):
            if not isinstance(getattr(self, name), expected):
                raise TypeError(f"{name} has an invalid enum type")
        if not isinstance(self.target_mentions, tuple) or len(self.target_mentions) > 8:
            raise ValueError("target_mentions must be a bounded tuple")
        if any(not isinstance(item, SemanticMention) for item in self.target_mentions):
            raise TypeError("target_mentions must contain SemanticMention values")
        if not isinstance(self.dependency_event_ids, tuple) or len(self.dependency_event_ids) > MAX_EVENT_FRAMES:
            raise ValueError("dependency_event_ids must be a bounded tuple")
        for identifier in self.dependency_event_ids:
            _prefixed_id(identifier, "event_", "dependency_event_id")
        if self.source_event_id in self.dependency_event_ids or len(set(self.dependency_event_ids)) != len(self.dependency_event_ids):
            raise ValueError("action dependencies must be unique and cannot depend on themselves")
        if not isinstance(self.resolved_references, tuple) or any(
            not isinstance(item, GameplayResolvedReference) for item in self.resolved_references
        ):
            raise TypeError("resolved_references must contain GameplayResolvedReference values")
        reference_keys = tuple((item.category, item.referent_id) for item in self.resolved_references)
        if len(set(reference_keys)) != len(reference_keys):
            raise ValueError("resolved_references must be unique")
        if self.eligibility is GameplayActionEligibility.ELIGIBLE and self.reason is not GameplayActionReason.ELIGIBLE:
            raise ValueError("eligible actions require the eligible reason")
        if self.eligibility is not GameplayActionEligibility.ELIGIBLE and self.reason is GameplayActionReason.ELIGIBLE:
            raise ValueError("non-eligible actions require a non-eligible reason")
        if (
            self.eligibility is GameplayActionEligibility.BLOCKED_BY_DEPENDENCY
            and (
                not self.dependency_event_ids
                or self.unlock_condition is GameplayUnlockCondition.NONE
            )
        ):
            raise ValueError("dependency-blocked actions require dependencies and an unlock condition")
        if self.workflow is GameplayWorkflow.CLARIFICATION and self.eligibility is not GameplayActionEligibility.REQUIRES_CLARIFICATION:
            raise ValueError("clarification workflow requires clarification eligibility")

