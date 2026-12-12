"""Public API schemas for SigMint.

Shapes mirror README.md exactly. Python attributes are snake_case; JSON
names come from aliases (``emailText``) and are used for both input and output.
Unknown fields are rejected.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

# ---- Limits -----------------------------------------------------------------

EMAIL_MAX_CHARS = 20_000
TAXONOMY_MAX_LABELS = 50
LABEL_PATTERN = r"^[A-Z][A-Z0-9_]{0,63}$"
ENTITIES_MAX = 1_000
ID_MAX_CHARS = 64
ENTITY_NAME_MAX_CHARS = 120
ENTITY_TYPE_MAX_CHARS = 64
MATCH_MAX_CHARS = 120
ACTIONS_MAX = 20
ACTOR_MAX_CHARS = 100
ACTION_MAX_CHARS = 300
REPLY_MAX_CHARS = 4_000
HINTS_MAX = 10
HINT_MAX_CHARS = 200


# ---- Reusable field types ---------------------------------------------------


def _reject_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


def _reject_blank_or_untrimmed_name(value: str) -> str:
    if value != value.strip():
        raise ValueError("must not have leading or trailing whitespace")
    if not value:
        raise ValueError("must not be blank")
    return value


EmailText = Annotated[
    str,
    Field(min_length=1, max_length=EMAIL_MAX_CHARS),
    AfterValidator(_reject_blank),
]
Label = Annotated[str, Field(pattern=LABEL_PATTERN)]
Score = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]


class _Schema(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        serialize_by_alias=True,
    )


# ---- Enums ------------------------------------------------------------------


class Tone(StrEnum):
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    CONCISE = "concise"
    EMPATHETIC = "empathetic"


# ---- Shared domain objects --------------------------------------------------


class CatalogEntity(_Schema):
    id: Annotated[str, Field(min_length=1, max_length=ID_MAX_CHARS)]
    name: Annotated[
        str,
        Field(min_length=1, max_length=ENTITY_NAME_MAX_CHARS),
        AfterValidator(_reject_blank_or_untrimmed_name),
    ]
    entity_type: Annotated[str, Field(alias="type", min_length=1, max_length=ENTITY_TYPE_MAX_CHARS)]


class EntityMatch(_Schema):
    match: Annotated[str, Field(min_length=1, max_length=MATCH_MAX_CHARS)]
    id: Annotated[str, Field(min_length=1, max_length=ID_MAX_CHARS)]
    entity_type: Annotated[str, Field(alias="type", min_length=1, max_length=ENTITY_TYPE_MAX_CHARS)]
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _check_span(self) -> EntityMatch:
        if self.end <= self.start:
            raise ValueError("end must be greater than start (half-open [start, end))")
        return self


class Classification(_Schema):
    labels: Annotated[list[Label], Field(max_length=TAXONOMY_MAX_LABELS)]
    scores: Annotated[dict[Label, Score], Field(max_length=TAXONOMY_MAX_LABELS)]

    @model_validator(mode="after")
    def _check_labels(self) -> Classification:
        if len(set(self.labels)) != len(self.labels):
            raise ValueError("labels must be unique")
        missing = [label for label in self.labels if label not in self.scores]
        if missing:
            raise ValueError("every selected label must have a score")
        return self


class ActionItem(_Schema):
    actor: Annotated[str, Field(min_length=1, max_length=ACTOR_MAX_CHARS), AfterValidator(_reject_blank)]
    action: Annotated[str, Field(min_length=1, max_length=ACTION_MAX_CHARS), AfterValidator(_reject_blank)]
    when: date | None
    confidence: Confidence


class ReplyDraft(_Schema):
    tone: Tone
    text: Annotated[str, Field(min_length=1, max_length=REPLY_MAX_CHARS), AfterValidator(_reject_blank)]


class ReplySuggestResponse(_Schema):
    text: Annotated[str, Field(min_length=1, max_length=REPLY_MAX_CHARS), AfterValidator(_reject_blank)]


# ---- Request validators -----------------------------------------------------


def _check_unique_taxonomy(labels: list[str]) -> list[str]:
    if len(set(labels)) != len(labels):
        raise ValueError("taxonomy labels must be unique")
    return labels


def _check_unique_entity_names(entities: list[CatalogEntity]) -> list[CatalogEntity]:
    seen: set[str] = set()
    for entity in entities:
        key = entity.name.casefold()
        if key in seen:
            raise ValueError("entity names must be unique (case-insensitive)")
        seen.add(key)
    return entities


Taxonomy = Annotated[
    list[Label],
    Field(min_length=1, max_length=TAXONOMY_MAX_LABELS),
    AfterValidator(_check_unique_taxonomy),
]
Entities = Annotated[
    list[CatalogEntity],
    Field(max_length=ENTITIES_MAX),
    AfterValidator(_check_unique_entity_names),
]


# ---- Requests ---------------------------------------------------------------


class AnalyzeRequest(_Schema):
    email_text: Annotated[EmailText, Field(alias="emailText")]
    tone: Tone
    taxonomy: Taxonomy
    entities: Entities


class ClassifyRequest(_Schema):
    email_text: Annotated[EmailText, Field(alias="emailText")]
    taxonomy: Taxonomy


class NerRequest(_Schema):
    email_text: Annotated[EmailText, Field(alias="emailText")]
    entities: Entities


class ActionsRequest(_Schema):
    email_text: Annotated[EmailText, Field(alias="emailText")]


class ReplySuggestRequest(_Schema):
    email_text: Annotated[EmailText, Field(alias="emailText")]
    tone: Tone
    hints: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=HINT_MAX_CHARS), AfterValidator(_reject_blank)]],
        Field(max_length=HINTS_MAX),
    ] = Field(default_factory=list)


# ---- Composite response -----------------------------------------------------


class AnalyzeResponse(_Schema):
    classification: Classification
    entities: list[EntityMatch]
    actions: Annotated[list[ActionItem], Field(max_length=ACTIONS_MAX)]
    reply: ReplyDraft
