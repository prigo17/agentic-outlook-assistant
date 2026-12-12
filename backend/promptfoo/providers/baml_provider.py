"""PromptFoo provider backed by BamlLLMGateway. MANUAL USE ONLY.

Makes paid LLM calls. Used only by `npm run eval:real`. Settings come from the
environment (BAML_LLM_PROVIDER, BAML_LLM_MODEL, BAML_LLM_API_KEY, optional
BAML_LLM_BASE_URL). The provider is forced to baml, so the mock is never used here.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _dispatch import call_provider  # noqa: E402

from src.app.services.llm.factory import (  # noqa: E402
    LLM_PROVIDER_ENV,
    PROVIDER_BAML,
    LLMConfigurationError,
    create_llm_gateway,
)

_GATEWAY: Any = None


def _gateway() -> Any:
    global _GATEWAY
    if _GATEWAY is None:
        _GATEWAY = create_llm_gateway({**os.environ, LLM_PROVIDER_ENV: PROVIDER_BAML})
    return _GATEWAY


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any] | None) -> dict[str, Any]:
    del prompt, options
    try:
        return call_provider(_gateway, context)
    except LLMConfigurationError as exc:
        # The message names environment variables only, never their values.
        return {"error": str(exc)}
