"""PromptFoo provider backed by the deterministic MockLLMGateway.

No network calls, no credentials, no paid LLM usage.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _dispatch import call_provider  # noqa: E402

from src.app.services.llm.mock import MockLLMGateway  # noqa: E402

_GATEWAY = MockLLMGateway()


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any] | None) -> dict[str, Any]:
    del prompt, options  # The operation is selected by the test variables.
    return call_provider(lambda: _GATEWAY, context)
