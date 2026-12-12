"""Select and build the LLM gateway from environment configuration.

``LLM_PROVIDER`` chooses the implementation and defaults to ``mock``, so the
application starts and runs without any credentials. Live settings are read
only when ``LLM_PROVIDER=baml``.

Errors name environment variables, never their values, so a mistyped secret
cannot leak through an exception message.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from src.app.services.llm.baml_gateway import SUPPORTED_PROVIDERS, BamlLLMGateway, BamlRuntimeConfig
from src.app.services.llm.gateway import LLMGateway
from src.app.services.llm.mock import MockLLMGateway

LLM_PROVIDER_ENV = "LLM_PROVIDER"
LIVE_PROVIDER_ENV = "BAML_LLM_PROVIDER"
LIVE_MODEL_ENV = "BAML_LLM_MODEL"
LIVE_API_KEY_ENV = "BAML_LLM_API_KEY"
LIVE_BASE_URL_ENV = "BAML_LLM_BASE_URL"

PROVIDER_MOCK = "mock"
PROVIDER_BAML = "baml"


class LLMConfigurationError(Exception):
    """Raised when the LLM provider settings are unknown or incomplete."""


def load_baml_config(environ: Mapping[str, str]) -> BamlRuntimeConfig:
    """Build live runtime settings from the environment.

    Raises ``LLMConfigurationError`` naming only the missing or invalid variables.
    """
    missing = [name for name in (LIVE_PROVIDER_ENV, LIVE_MODEL_ENV, LIVE_API_KEY_ENV) if not _value(environ, name)]
    if missing:
        raise LLMConfigurationError(f"Missing live LLM configuration: {', '.join(missing)}")

    provider = _value(environ, LIVE_PROVIDER_ENV).lower()
    if provider not in SUPPORTED_PROVIDERS:
        allowed = ", ".join(sorted(SUPPORTED_PROVIDERS))
        raise LLMConfigurationError(f"{LIVE_PROVIDER_ENV} must be one of: {allowed}")

    try:
        return BamlRuntimeConfig(
            provider=provider,
            model=_value(environ, LIVE_MODEL_ENV),
            api_key=_value(environ, LIVE_API_KEY_ENV),
            base_url=_value(environ, LIVE_BASE_URL_ENV) or None,
        )
    except ValueError:
        raise LLMConfigurationError("Live LLM configuration is invalid") from None


def create_llm_gateway(environ: Mapping[str, str] | None = None) -> LLMGateway:
    """Return the gateway selected by ``LLM_PROVIDER`` (default ``mock``)."""
    env = os.environ if environ is None else environ
    selected = (_value(env, LLM_PROVIDER_ENV) or PROVIDER_MOCK).lower()

    if selected == PROVIDER_MOCK:
        return MockLLMGateway()
    if selected == PROVIDER_BAML:
        return BamlLLMGateway(load_baml_config(env))
    raise LLMConfigurationError(f"{LLM_PROVIDER_ENV} must be '{PROVIDER_MOCK}' or '{PROVIDER_BAML}'")


def _value(environ: Mapping[str, str], name: str) -> str:
    return (environ.get(name) or "").strip()
