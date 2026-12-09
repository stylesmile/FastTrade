"""寻优口径与生产回测对齐：leverage/allow_short/资金费/交易所过滤/末根口径必须透传。

背景：optimize_parameters 此前只把 6 个参数传给 run_backtest，而生产回测 API 还传了
leverage、allow_short、final_fill_basis、funding_rate/interval 与 min_notional/lot_step/
lot_min_qty。结果是"寻优在 1 倍、无资金费、无过滤规则的口径下挑参数，实盘按另一套口径跑"，
挑选出的参数不可复现。本测试锁定必须透传的字段。
"""

from datetime import UTC, datetime, timedelta

from app.modules.quant.backtest import optimizer as opt_mod
from app.modules.quant.strategy.api import Strategy


def _candles(count: int = 20) -> list:
    base = datetime(2025, 1, 1, tzinfo=UTC)
    return [
        type("C", (), {
            "date": (base + timedelta(days=i)).isoformat(),
            "open": 100.0 + i,
            "high": 101.0 + i,
            "low": 99.0 + i,
            "close": 100.5 + i,
            "volume": 100.0,
        })()
        for i in range(count)
    ]


class DummyStrategy(Strategy):
    param_space = {"x": [1]}
    x = 1

    def on_bar(self, api, candles, index):
        pass


def test_optimizer_passes_production_parity_kwargs(monkeypatch) -> None:
    """每次 run_backtest 调用都必须带生产口径字段；训练集与验证集都要。"""
    seen: list[dict] = []

    def fake_run(candles, cls, **kwargs):
        seen.append(kwargs)
        return {"sharpe": 1.0, "total_return": 0.1}

    monkeypatch.setattr(opt_mod, "run_backtest", fake_run)
    opt_mod.optimize_parameters(
        _candles(), DummyStrategy, mode="grid", symbol="T", interval="1d",
        leverage=5.0, allow_short=False, final_fill_basis="skip",
        funding_rate=0.0001, funding_interval_hours=8.0,
        min_notional=10.0, lot_step=0.5, lot_min_qty=1.0,
    )

    assert seen, "run_backtest 应被调用"
    expected = {
        "leverage": 5.0,
        "allow_short": False,
        "final_fill_basis": "skip",
        "funding_rate": 0.0001,
        "funding_interval_hours": 8.0,
        "min_notional": 10.0,
        "lot_step": 0.5,
        "lot_min_qty": 1.0,
    }
    for call in seen:
        for key, value in expected.items():
            assert call.get(key) == value, f"缺少或未透传 {key}={value}"


def test_optimizer_parity_kwargs_default_to_backtest_defaults(monkeypatch) -> None:
    """未显式传入时保持与 run_backtest 默认值一致（向后兼容）。"""
    seen: list[dict] = []

    def fake_run(candles, cls, **kwargs):
        seen.append(kwargs)
        return {"sharpe": 0.0, "total_return": 0.0}

    monkeypatch.setattr(opt_mod, "run_backtest", fake_run)
    opt_mod.optimize_parameters(_candles(), DummyStrategy, mode="grid", symbol="T", interval="1d")

    assert seen
    # 默认值应与 run_backtest 签名默认一致
    assert seen[0].get("leverage") == 1.0
    assert seen[0].get("allow_short") is True
    assert seen[0].get("funding_rate") == 0.0
