"""Configurable request timeout for the OpenAI provider.

The OpenAI SDK defaults to 600 seconds, which long generations can exceed.
A caller-supplied timeout is passed to the client constructor; when it is not
set, the constructor keeps the SDK default.
"""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pydantic import BaseModel

from semantica.semantic_extract import methods, providers
from semantica.semantic_extract.providers import (
    OpenAIProvider,
    _provider_pool,
    create_provider,
)
from semantica.semantic_extract.schemas import EntitiesResponse


class _Point(BaseModel):
    x: int
    y: int


def _build_provider(**kwargs):
    constructor = MagicMock()
    fake_openai = SimpleNamespace(OpenAI=constructor)
    with patch.dict(sys.modules, {"openai": fake_openai}):
        provider = OpenAIProvider(api_key="fake", **kwargs)
    return provider, constructor


def test_timeout_is_omitted_by_default():
    provider, constructor = _build_provider()

    constructor.assert_called_once_with(api_key="fake")
    assert provider.timeout is None


def test_timeout_is_passed_to_the_client_constructor():
    _, constructor = _build_provider(timeout=1800)

    constructor.assert_called_once_with(api_key="fake", timeout=1800)


def test_timeout_is_passed_alongside_base_url():
    _, constructor = _build_provider(
        base_url="https://gateway.example/v1", timeout=1800
    )

    constructor.assert_called_once_with(
        api_key="fake", base_url="https://gateway.example/v1", timeout=1800
    )


def test_timeout_object_is_forwarded_unchanged():
    timeout = object()

    _, constructor = _build_provider(timeout=timeout)

    assert constructor.call_args.kwargs["timeout"] is timeout


def test_create_provider_forwards_timeout():
    with patch.object(OpenAIProvider, "_init_client", return_value=None):
        provider = create_provider(
            "openai", use_pool=False, api_key="fake", timeout=1800
        )

    assert isinstance(provider, OpenAIProvider)
    assert provider.timeout == 1800


def test_provider_pool_keeps_different_timeouts_apart():
    _provider_pool.clear()
    try:
        with patch.object(OpenAIProvider, "_init_client", return_value=None):
            first = create_provider("openai", api_key="fake", timeout=10)
            second = create_provider("openai", api_key="fake", timeout=20)
            again = create_provider("openai", api_key="fake", timeout=10)
    finally:
        _provider_pool.clear()

    assert first is not second
    assert first is again


def test_extractor_kwargs_reach_the_provider_factory(monkeypatch):
    fake_provider = MagicMock()
    fake_provider.is_available.return_value = True
    fake_provider.generate_typed.return_value = EntitiesResponse(entities=[])
    captured = {}

    def fake_create_provider(name, model=None, **kwargs):
        captured.update(kwargs)
        return fake_provider

    monkeypatch.setattr(methods, "create_provider", fake_create_provider)
    methods._result_cache.clear("entities")

    methods.extract_entities_llm(
        "A unique sentence for the timeout forwarding test.",
        provider="openai",
        model="test-model",
        timeout=1800,
    )

    assert captured["timeout"] == 1800


def test_llms_wrapper_accepts_timeout():
    from semantica.llms.openai import OpenAI as OpenAIWrapper

    with patch.object(OpenAIProvider, "_init_client", return_value=None):
        wrapper = OpenAIWrapper(api_key="fake", timeout=1800)

    assert wrapper.provider.timeout == 1800


def test_typed_generation_passes_timeout_to_from_provider(monkeypatch):
    provider, _ = _build_provider(timeout=1800)
    provider.client = MagicMock()
    typed_client = MagicMock()
    typed_client.chat.completions.create.return_value = _Point(x=1, y=2)
    fake_instructor = MagicMock()
    fake_instructor.from_provider.return_value = typed_client
    monkeypatch.setattr(providers, "instructor", fake_instructor)

    assert provider.generate_typed("prompt", _Point) == _Point(x=1, y=2)

    assert fake_instructor.from_provider.call_args.kwargs["timeout"] == 1800
