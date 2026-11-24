"""AI 模型「消息格式」契约测试：按格式选择 agno 模型实现。"""

from __future__ import annotations

import pytest

from app.modules.ai.chat.schema import AiModelConfigSchema
from app.utils.ai_factory import AgnoFactory

BASE_CONFIG = {
    "name": "测试模型",
    "base_url": "https://apihub.agnes-ai.com/v1",
    "api_key": "sk-test",
    "model_id": "test-model",
    "temperature": 0.7,
}


def _factory() -> AgnoFactory:
    return AgnoFactory()


def test_schema_defaults_to_openai_chat_format() -> None:
    """未显式指定时默认 OpenAI Chat Completions（兼容历史配置）。"""
    cfg = AiModelConfigSchema(**BASE_CONFIG)
    assert cfg.message_format == "openai_chat"


@pytest.mark.parametrize(
    ("message_format", "expected_class_name"),
    [
        ("openai_chat", "OpenAILike"),
        ("openai_responses", "OpenAIResponses"),
        ("anthropic", "Claude"),
        ("gemini", "Gemini"),
    ],
)
def test_build_model_selects_class_by_message_format(message_format: str, expected_class_name: str) -> None:
    """每种消息格式实例化对应的 agno 模型类。"""
    factory = _factory()
    model = factory.build_model({**BASE_CONFIG, "message_format": message_format})
    assert type(model).__name__ == expected_class_name


def test_build_model_unknown_format_falls_back_to_openai_chat() -> None:
    """未知格式回退到 OpenAI Chat Completions，避免历史脏数据导致服务不可用。"""
    model = _factory().build_model({**BASE_CONFIG, "message_format": "bogus"})
    assert type(model).__name__ == "OpenAILike"


def test_build_model_passes_base_url_for_gemini() -> None:
    """Gemini 原生协议通过 client_params.http_options.base_url 传递自定义端点。"""
    model = _factory().build_model({**BASE_CONFIG, "message_format": "gemini"})
    params = getattr(model, "client_params", None) or {}
    assert params.get("http_options", {}).get("base_url") == BASE_CONFIG["base_url"]


def test_build_model_passes_base_url_for_anthropic() -> None:
    """Anthropic Messages 原生协议通过 client_params.base_url 传递自定义端点。"""
    model = _factory().build_model({**BASE_CONFIG, "message_format": "anthropic"})
    params = getattr(model, "client_params", None) or {}
    assert params.get("base_url") == BASE_CONFIG["base_url"]


@pytest.mark.parametrize(
    ("message_format", "expected_path", "expected_header"),
    [
        ("openai_chat", "/chat/completions", "Authorization"),
        ("openai_responses", "/responses", "Authorization"),
        ("anthropic", "/messages", "x-api-key"),
        ("gemini", "/models/test-model:generateContent", "x-goog-api-key"),
    ],
)
def test_probe_request_by_format(message_format: str, expected_path: str, expected_header: str) -> None:
    """连通性测试按消息格式走对应协议端点与鉴权头。"""
    from app.modules.ai.chat.service import build_probe_request

    url, headers, body = build_probe_request(
        "https://apihub.agnes-ai.com/v1", "sk-test", "test-model", message_format
    )
    assert url.endswith(expected_path), url
    assert expected_header in headers, headers
    assert body, "请求体不应为空"
