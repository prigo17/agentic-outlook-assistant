"""Multi-label email classification.

The LLM proposes raw scores per taxonomy label. This module is the
deterministic boundary: it enforces the score contract, applies the selection
threshold and orders the result. Model output is never trusted before it has
passed through ``_validate_scores``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from src.app.models import Classification
from src.app.services.llm.gateway import ClassificationDraft, LLMGateway, LLMOutputInvalidError

SELECTION_THRESHOLD = 0.5


def _validate_scores(draft: ClassificationDraft, taxonomy: Sequence[str]) -> dict[str, float]:
    """Return scores keyed by label in taxonomy order, or raise LLMOutputInvalidError."""
    raw = draft.scores
    if not isinstance(raw, Mapping):
        raise LLMOutputInvalidError()

    if set(raw.keys()) != set(taxonomy) or len(raw) != len(taxonomy):
        # Covers missing labels, unknown labels and non-string keys alike.
        raise LLMOutputInvalidError()

    validated: dict[str, float] = {}
    for label in taxonomy:
        value = raw[label]
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise LLMOutputInvalidError()
        score = float(value)
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise LLMOutputInvalidError()
        validated[label] = score
    return validated


async def classify_email(
    gateway: LLMGateway,
    email_text: str,
    taxonomy: Sequence[str],
) -> Classification:
    """Classify an email against ``taxonomy`` using exactly one gateway call.

    Gateway availability errors propagate unchanged. Invalid model output
    raises ``LLMOutputInvalidError``. Email text and raw output are never logged.
    """
    draft = await gateway.classify(email_text, taxonomy)
    scores = _validate_scores(draft, taxonomy)

    # Taxonomy index is the tie-breaker, so the sort is stable and deterministic.
    order = {label: index for index, label in enumerate(taxonomy)}
    selected = sorted(
        (label for label in taxonomy if scores[label] >= SELECTION_THRESHOLD),
        key=lambda label: (-scores[label], order[label]),
    )

    return Classification(labels=selected, scores=scores)
