"""Deterministic, catalog-constrained named-entity recognition.

Only entities present in the supplied catalog can be returned. Matching is
exact apart from case and whitespace between name tokens: there is no fuzzy
or edit-distance matching, and no LLM is involved.

Rules, in order of precedence when candidate spans overlap:
1. Full catalog names beat leading-token aliases.
2. Longer spans beat shorter ones.
3. Earlier text wins, then catalog order.

A leading-token alias is created only for multi-word names, when that token is
the first token of exactly one catalog name (so it never conflicts with another
name), and when it is not a common function word. Returned spans are half-open
``[start, end)`` offsets into the original email, and ``match`` preserves the
email's original casing.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from src.app.models import MATCH_MAX_CHARS, CatalogEntity, EntityMatch

_FULL = 0
_ALIAS = 1

# These words occur too frequently on their own to be useful entity aliases.
# Full catalog names that begin with one of them still match normally.
_ALIAS_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
)


@dataclass(frozen=True, slots=True)
class _Candidate:
    kind: Literal[0, 1]
    start: int
    end: int
    catalog_index: int
    entity: CatalogEntity


def _tokens(name: str) -> list[str]:
    return name.split()


def _pattern_for(text: str) -> re.Pattern[str]:
    """Compile a case-insensitive, word-bounded pattern for ``text``.

    Internal whitespace in the name matches any run of whitespace, so a name
    that wraps across lines still matches. Nothing else is relaxed.
    """
    body = r"\s+".join(re.escape(token) for token in _tokens(text))
    return re.compile(rf"(?<!\w){body}(?!\w)", re.IGNORECASE)


def find_entities(email_text: str, entities: Sequence[CatalogEntity]) -> list[EntityMatch]:
    """Return catalog entities found in ``email_text``, in text order, non-overlapping."""
    if not email_text or not entities:
        return []

    # Each catalog name contributes its first token once. Counting across all
    # names (single- and multi-word) means an alias can never clash with another name.
    first_token_counts: Counter[str] = Counter(
        _tokens(entity.name)[0].casefold() for entity in entities if _tokens(entity.name)
    )

    candidates: list[_Candidate] = []
    for catalog_index, entity in enumerate(entities):
        tokens = _tokens(entity.name)
        if not tokens:
            continue

        patterns: list[tuple[Literal[0, 1], re.Pattern[str]]] = [(_FULL, _pattern_for(entity.name))]
        leading_token = tokens[0].casefold()
        if (
            len(tokens) > 1
            and leading_token not in _ALIAS_STOP_WORDS
            and first_token_counts[leading_token] == 1
        ):
            patterns.append((_ALIAS, _pattern_for(tokens[0])))

        for kind, pattern in patterns:
            for found in pattern.finditer(email_text):
                # Whitespace between tokens can stretch a match arbitrarily; spans that
                # EntityMatch would reject are dropped here, before they can be built.
                if found.end() - found.start() > MATCH_MAX_CHARS:
                    continue
                candidates.append(
                    _Candidate(
                        kind=kind,
                        start=found.start(),
                        end=found.end(),
                        catalog_index=catalog_index,
                        entity=entity,
                    )
                )

    # Best candidates first: full names, then longer spans, then earlier text, then catalog order.
    candidates.sort(key=lambda c: (c.kind, -(c.end - c.start), c.start, c.catalog_index))

    # Greedy selection over character positions; a taken position blocks any overlap.
    taken = bytearray(len(email_text))
    accepted: list[EntityMatch] = []
    for candidate in candidates:
        if any(taken[candidate.start : candidate.end]):
            continue
        taken[candidate.start : candidate.end] = b"\x01" * (candidate.end - candidate.start)
        accepted.append(
            EntityMatch(
                match=email_text[candidate.start : candidate.end],
                id=candidate.entity.id,
                type=candidate.entity.entity_type,
                start=candidate.start,
                end=candidate.end,
            )
        )

    accepted.sort(key=lambda match: match.start)
    return accepted
