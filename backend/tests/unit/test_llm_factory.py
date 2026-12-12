"""Tests for LLM gateway selection from environment configuration."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.app.services.llm.baml_gateway import BamlLLMGateway
from src.app.services.llm.factory import (
    LLMConfigurationError,
    create_llm_gateway,
    load_baml_config,
)
from src.app.services.llm.mock import MockLLMGateway

BACKEND_ROOT = Path(__file__).resolve().parents[2]
SECRET_KEY = "TEST-ONLY-API-KEY-DO-NOT-USE"

LIVE_ENV = {
    "LLM_PROVIDER": "baml",
    "BAML_LLM_PROVIDER": "openai",
    "BAML_LLM_MODEL": "configured-model",
    "BAML_LLM_API_KEY": SECRET_KEY,
}


def test_default_provider_is_mock_when_unset() -> None:
    assert isinstance(create_llm_gateway({}), MockLLMGateway)


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_provider_falls_back_to_mock(value: str) -> None:
    assert isinstance(create_llm_gateway({"LLM_PROVIDER": value}), MockLLMGateway)


def test_explicit_mock_returns_mock_gateway() -> None:
    assert isinstance(create_llm_gateway({"LLM_PROVIDER": "mock"}), MockLLMGateway)


def test_provider_name_is_case_insensitive() -> None:
    assert isinstance(create_llm_gateway({"LLM_PROVIDER": " MOCK "}), MockLLMGateway)


def test_defaults_to_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)

    assert isinstance(create_llm_gateway(), MockLLMGateway)


def test_unknown_provider_is_rejected_without_echoing_value() -> None:
    value = "INVALID-PROVIDER-MARKER-NOT-A-KEY"

    with pytest.raises(LLMConfigurationError) as info:
        create_llm_gateway({"LLM_PROVIDER": value})

    assert value not in str(info.value)
    assert "'mock' or 'baml'" in str(info.value)


def test_missing_live_configuration_names_only_missing_variables() -> None:
    env = {"LLM_PROVIDER": "baml", "BAML_LLM_API_KEY": SECRET_KEY}

    with pytest.raises(LLMConfigurationError) as info:
        create_llm_gateway(env)

    message = str(info.value)
    assert "BAML_LLM_PROVIDER" in message
    assert "BAML_LLM_MODEL" in message
    assert "BAML_LLM_API_KEY" not in message
    assert SECRET_KEY not in message


def test_missing_api_key_fails_clearly() -> None:
    env = {"LLM_PROVIDER": "baml", "BAML_LLM_PROVIDER": "openai", "BAML_LLM_MODEL": "m"}

    with pytest.raises(LLMConfigurationError, match="BAML_LLM_API_KEY"):
        create_llm_gateway(env)


def test_unsupported_live_provider_is_rejected_without_echoing_value() -> None:
    env = {**LIVE_ENV, "BAML_LLM_PROVIDER": "not-a-real-provider"}

    with pytest.raises(LLMConfigurationError) as info:
        create_llm_gateway(env)

    assert "not-a-real-provider" not in str(info.value)
    assert "BAML_LLM_PROVIDER" in str(info.value)


def test_configured_live_gateway_is_built_from_environment() -> None:
    gateway = create_llm_gateway(LIVE_ENV)

    assert isinstance(gateway, BamlLLMGateway)


def test_live_config_reads_optional_base_url() -> None:
    config = load_baml_config({**LIVE_ENV, "BAML_LLM_BASE_URL": "https://llm.example.test/v1"})

    assert config.base_url == "https://llm.example.test/v1"
    assert config.provider == "openai"
    assert config.model == "configured-model"
    assert SECRET_KEY not in repr(config)


def test_live_config_treats_blank_base_url_as_absent() -> None:
    config = load_baml_config({**LIVE_ENV, "BAML_LLM_BASE_URL": "  "})

    assert config.base_url is None


def test_application_and_mock_mode_import_without_any_credentials() -> None:
    """Importing the app and building the mock gateway needs no key or network."""
    script = (
        "import src.app.main\n"
        "from src.app.services.llm.factory import create_llm_gateway\n"
        "create_llm_gateway({})\n"
        "print('ok')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND_ROOT,
        env={"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr[-500:]
    assert result.stdout.strip() == "ok"
