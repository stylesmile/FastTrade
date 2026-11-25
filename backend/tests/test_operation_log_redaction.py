"""操作日志脱敏回归测试（S2）。

背景：`_SENSITIVE_KEYS` 此前为精确匹配且缺少 `api_secret`，
导致实盘实例的 API Secret 明文写入操作日志表。本测试锁定脱敏契约。
"""

from __future__ import annotations

from app.core.router_class import _REDACTED, _redact_sensitive


def test_api_secret_is_redacted() -> None:
    payload = {"api_key": "k", "api_secret": "super-secret-value", "symbol": "BTC/USDT"}
    result = _redact_sensitive(payload)
    assert result["api_secret"] == _REDACTED
    assert result["api_key"] == _REDACTED
    assert result["symbol"] == "BTC/USDT"


def test_secret_variants_are_redacted() -> None:
    payload = {
        "secretKey": "a",
        "secret_key": "b",
        "clientSecret": "c",
        "private_key": "d",
        "passphrase": "e",
        "apisecret": "f",
        "APISecret": "g",
    }
    result = _redact_sensitive(payload)
    assert all(value == _REDACTED for value in result.values()), result


def test_token_and_password_fragments_are_redacted() -> None:
    payload = {"accessToken": "a", "refresh_token": "b", "oldPassword": "c", "user_passwd": "d"}
    result = _redact_sensitive(payload)
    assert all(value == _REDACTED for value in result.values()), result


def test_nested_structures_are_redacted() -> None:
    payload = {"data": {"items": [{"api_secret": "x", "name": "ok"}]}}
    result = _redact_sensitive(payload)
    assert result["data"]["items"][0]["api_secret"] == _REDACTED
    assert result["data"]["items"][0]["name"] == "ok"


def test_non_sensitive_keys_untouched() -> None:
    payload = {"symbol": "BTC/USDT", "interval": "1h", "leverage": 5, "dry_run": True}
    assert _redact_sensitive(payload) == payload


def test_non_dict_values_returned_as_is() -> None:
    assert _redact_sensitive("plain") == "plain"
    assert _redact_sensitive(123) == 123
    assert _redact_sensitive(None) is None
