"""真实资金费率源测试（API + TTL 缓存 + 回退）。

红灯：本测试在 fetch_funding_rate / QUANT_FUNDING_RATE_SOURCE 实现之前应失败，
确认功能缺失后再写实现转绿。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.config.setting import settings
from app.modules.quant.execution import exchange as ex
from app.modules.quant.runtime import service as runtime_service


class _StubResponse:
    """httpx 响应替身：可注入 payload 或异常。"""

    def __init__(self, payload: dict | None = None, error: Exception | None = None) -> None:
        self._payload = payload or {}
        self._error = error

    def raise_for_status(self) -> None:
        """状态码校验失败时抛出注入异常。"""
        if self._error:
            raise self._error

    def json(self) -> dict:
        """返回注入的 JSON。"""
        if self._error:
            raise self._error
        return self._payload


class _StubAsyncClient:
    """异步 httpx 客户端替身：统计请求次数并模拟响应。"""

    calls: list[dict] = []
    error: Exception | None = None
    rate: float = 0.0001

    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def get(self, url, params=None):
        """记录请求并返回预置响应。"""
        _StubAsyncClient.calls.append({"url": url, "params": dict(params or {})})
        if _StubAsyncClient.error:
            return _StubResponse(error=_StubAsyncClient.error)
        return _StubResponse({"lastFundingRate": str(_StubAsyncClient.rate)})


def _reset_client(error: Exception | None = None, rate: float = 0.0001) -> None:
    """重置替身状态与费率缓存，保证用例之间隔离。"""
    _StubAsyncClient.calls = []
    _StubAsyncClient.error = error
    _StubAsyncClient.rate = rate
    ex._FUNDING_RATE_CACHE.clear()


def _patch_client(monkeypatch) -> None:
    """把 exchange 模块的异步客户端替换为替身。"""
    monkeypatch.setattr(ex.httpx, "AsyncClient", _StubAsyncClient)


def test_fetch_funding_rate_ttl_hit_only_one_http(monkeypatch) -> None:
    """TTL 内重复查询只发一次 HTTP，且 symbol 规范化为交易所写法。"""
    _reset_client()
    _patch_client(monkeypatch)
    first = asyncio.run(ex.fetch_funding_rate("BTC/USDT"))
    second = asyncio.run(ex.fetch_funding_rate("btcusdt"))
    assert first == pytest.approx(0.0001)
    assert second == first
    assert len(_StubAsyncClient.calls) == 1, "TTL 内应命中缓存，只请求一次"
    assert _StubAsyncClient.calls[0]["params"] == {"symbol": "BTCUSDT"}


def test_fetch_funding_rate_refetched_after_ttl(monkeypatch) -> None:
    """缓存过期后应重新请求。"""
    _reset_client()
    _patch_client(monkeypatch)
    asyncio.run(ex.fetch_funding_rate("BTCUSDT"))
    key = "BTCUSDT"
    fetched_at, value, ok = ex._FUNDING_RATE_CACHE[key]
    ex._FUNDING_RATE_CACHE[key] = (fetched_at - ex._FUNDING_TTL_OK - 1.0, value, ok)
    asyncio.run(ex.fetch_funding_rate("BTCUSDT"))
    assert len(_StubAsyncClient.calls) == 2, "超过 TTL 应重新请求"


def test_fetch_funding_rate_returns_fallback_on_error(monkeypatch) -> None:
    """HTTP/解析失败时返回 fallback，并短时缓存失败结果。"""
    _reset_client(error=httpx.ConnectError("boom"))
    _patch_client(monkeypatch)
    value = asyncio.run(ex.fetch_funding_rate("BTCUSDT", fallback=0.0002))
    assert value == pytest.approx(0.0002), "失败应回退到配置费率"
    assert len(_StubAsyncClient.calls) == 1
    assert ex._FUNDING_RATE_CACHE["BTCUSDT"][2] is False, "失败结果应短时缓存"


def test_resolve_funding_rate_api_vs_config(monkeypatch) -> None:
    """API 数据源下合约返回真实费率，非合约回退配置且不发 HTTP。"""
    monkeypatch.setattr(settings, "QUANT_FUNDING_RATE_SOURCE", "api", raising=False)
    monkeypatch.setattr(settings, "QUANT_FUNDING_RATE", 0.0002)
    _reset_client(rate=0.0005)
    monkeypatch.setattr(ex.httpx, "AsyncClient", _StubAsyncClient)

    # 合约：leverage > 1
    futures = SimpleNamespace(symbol="BTCUSDT", leverage=10.0)
    rate = asyncio.run(runtime_service._resolve_funding_rate(futures))
    assert rate == pytest.approx(0.0005), "API 数据源应返回真实费率"
    assert len(_StubAsyncClient.calls) == 1, "结算时点才发 HTTP"

    # 非合约：leverage=1 且 symbol 不含 futures
    ex._FUNDING_RATE_CACHE.clear()
    _StubAsyncClient.calls = []
    spot = SimpleNamespace(symbol="BTCUSDT", leverage=1.0)
    rate2 = asyncio.run(runtime_service._resolve_funding_rate(spot))
    assert rate2 == pytest.approx(0.0002), "非合约应使用配置费率"
    assert len(_StubAsyncClient.calls) == 0, "非合约不发 HTTP"

    # symbol 含 futures 同样判为合约（leverage 缺失场景）
    ex._FUNDING_RATE_CACHE.clear()
    _StubAsyncClient.calls = []
    by_symbol = SimpleNamespace(symbol="BTCUSDT_futures")
    rate3 = asyncio.run(runtime_service._resolve_funding_rate(by_symbol))
    assert rate3 == pytest.approx(0.0005), "symbol 含 futures 视为合约"
    assert len(_StubAsyncClient.calls) == 1


def test_config_defaults_exist() -> None:
    """新增配置项存在且有合理默认值。"""
    assert getattr(settings, "QUANT_FUNDING_RATE_SOURCE", None) == "config"
    assert getattr(settings, "QUANT_FUNDING_INTERVAL_HOURS", None) == 8.0
