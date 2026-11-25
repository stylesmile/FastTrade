"""交易规则缓存 TTL 测试（M15）。

背景：交易所会调整 stepSize/minNotional，永久缓存会让长期运行的进程
一直用旧规则而持续拒单。
"""

from __future__ import annotations

from app.modules.quant.execution import exchange as ex


class _StubResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _StubHttpClient:
    """替身 HTTP 客户端：统计请求次数。"""

    calls = 0

    def __init__(self, *args, **kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None

    def get(self, url, params=None):
        _StubHttpClient.calls += 1
        return _StubResponse(
            {
                "symbols": [
                    {
                        "baseAsset": "BTC",
                        "quoteAsset": "USDT",
                        "filters": [
                            {"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001", "maxQty": "1000"},
                            {"filterType": "MIN_NOTIONAL", "minNotional": "10"},
                        ],
                    }
                ]
            }
        )


def test_symbol_rules_cached_within_ttl(monkeypatch) -> None:
    _StubHttpClient.calls = 0
    monkeypatch.setattr(ex.httpx, "Client", _StubHttpClient)
    client = ex.BinanceOrderClient("k", "s")
    first = client.symbol_info("BTCUSDT")
    second = client.symbol_info("BTCUSDT")
    assert first == second
    assert _StubHttpClient.calls == 1, "TTL 内应命中缓存，只请求一次"


def test_symbol_rules_refetched_after_ttl(monkeypatch) -> None:
    _StubHttpClient.calls = 0
    monkeypatch.setattr(ex.httpx, "Client", _StubHttpClient)
    client = ex.BinanceOrderClient("k", "s")
    client.symbol_info("BTCUSDT")
    # 把缓存时刻推到 TTL 之前，模拟过期
    client._symbol_cache_at["BTCUSDT"] = ex.time.monotonic() - ex._SYMBOL_RULES_CACHE_TTL - 1
    client.symbol_info("BTCUSDT")
    assert _StubHttpClient.calls == 2, "超过 TTL 应重新请求"
