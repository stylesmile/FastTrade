"""平仓单最小名义额豁免测试（M11）。

背景：小仓位/被深度截断后的残余仓位若被 minNotional 拒单，
止损就发不出去，仓位会永久残留。
"""

from __future__ import annotations

from app.modules.quant.execution.exchange import BinanceOrderClient


class _StubRules(dict):
    """替身规则：最小名义额 10。"""


def _client(monkeypatch) -> BinanceOrderClient:
    client = BinanceOrderClient("k", "s")
    monkeypatch.setattr(client, "symbol_info", lambda symbol: _StubRules(min_notional=10.0, max_notional=0.0))
    return client


def test_entry_below_min_notional_is_rejected(monkeypatch) -> None:
    client = _client(monkeypatch)
    accepted, reason = client.check_order("BTCUSDT", qty=0.001, price=100.0)
    assert accepted is False
    assert "最小要求" in reason


def test_exit_below_min_notional_is_allowed_when_exempt(monkeypatch) -> None:
    client = _client(monkeypatch)
    accepted, reason = client.check_order("BTCUSDT", qty=0.001, price=100.0, skip_min_notional=True)
    assert accepted is True, reason


def test_zero_qty_still_rejected_even_when_exempt(monkeypatch) -> None:
    """数量为 0 时交易所无法成交，豁免也不能放行。"""
    client = _client(monkeypatch)
    accepted, _reason = client.check_order("BTCUSDT", qty=0.0, price=100.0, skip_min_notional=True)
    assert accepted is False
