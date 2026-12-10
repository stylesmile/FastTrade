"""组合回测测试：权重资金池、净值合并、摘要与路由。

红灯：本测试在 QuantPortfolioBacktestCreateSchema / portfolio 模块 / 路由实现之前
应失败，确认功能缺失后再写实现转绿。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.modules.quant.backtest.service import create_portfolio_backtest
from app.modules.quant.schema import QuantPortfolioBacktestCreateSchema


def _params(**overrides):
    """构造一份合法的组合回测请求。"""
    data = {
        "dataset_ids": [1, 2],
        "strategy_name": "SmaCrossStrategy",
        "initial_cash": 1000.0,
        "weights": [0.5, 0.5],
    }
    data.update(overrides)
    return QuantPortfolioBacktestCreateSchema(**data)


def test_weights_schema_contract() -> None:
    """权重长度必须等于数据集数，全部为正且和为 1。"""
    params = _params()
    assert params.weights == [0.5, 0.5]
    assert params.dataset_ids == [1, 2]

    with pytest.raises(ValidationError):  # 长度不等
        _params(weights=[1.0])
    with pytest.raises(ValidationError):  # 含非正数
        _params(weights=[1.2, -0.2])
    with pytest.raises(ValidationError):  # 和不为 1
        _params(weights=[0.4, 0.4])
    _params(weights=[1 / 3, 1 / 3, 1 / 3], dataset_ids=[1, 2, 3])  # 1e-6 容差内通过


def test_merge_equity_curves_weights_and_forward_fill() -> None:
    """按 date 并集升序，缺失日前向填充；首点前收益为 1.0。"""
    from app.modules.quant.backtest.portfolio import merge_equity_curves

    components = [
        {
            "initial_cash": 500.0,
            "equity_curve": [
                {"date": "2024-01-01", "equity": 500.0},
                {"date": "2024-01-03", "equity": 550.0},
            ],
        },
        {
            "initial_cash": 500.0,
            "equity_curve": [
                {"date": "2024-01-02", "equity": 500.0},
                {"date": "2024-01-03", "equity": 450.0},
            ],
        },
    ]
    curve = merge_equity_curves(components, [0.5, 0.5], 1000.0)
    assert [point["date"] for point in curve] == ["2024-01-01", "2024-01-02", "2024-01-03"]
    # t1: A=500/500=1, B 首点前=1 → 1000
    # t2: A 前向填充 500/500=1, B=500/500=1 → 1000
    # t3: A=550/500=1.1, B=450/500=0.9 → 1000*(0.55+0.45)=1000
    assert [round(point["equity"], 6) for point in curve] == [1000.0, 1000.0, 1000.0]

    # 题设口径：A [100,110]（涨点在 d3）B [200,180]（跌点在 d2），
    # w=0.5/0.5 总资金 1000 → [1000, 950, 1000]；缺失日期按前值填充。
    curve2 = merge_equity_curves(
        [
            {"initial_cash": 100.0, "equity_curve": [{"date": "d1", "equity": 100.0}, {"date": "d3", "equity": 110.0}]},
            {"initial_cash": 200.0, "equity_curve": [{"date": "d1", "equity": 200.0}, {"date": "d2", "equity": 180.0}]},
        ],
        [0.5, 0.5],
        1000.0,
    )
    assert [round(point["equity"], 6) for point in curve2] == [1000.0, 950.0, 1000.0]


def test_merge_equity_curves_weighted_example() -> None:
    """权重为 0.5/0.5 时，A 涨 10%、B 跌 10% 的组合收益为 0。"""
    from app.modules.quant.backtest.portfolio import merge_equity_curves

    curve = merge_equity_curves(
        [
            {"initial_cash": 100.0, "equity_curve": [{"date": "d1", "equity": 100.0}, {"date": "d2", "equity": 110.0}]},
            {"initial_cash": 100.0, "equity_curve": [{"date": "d1", "equity": 100.0}, {"date": "d2", "equity": 90.0}]},
        ],
        [0.5, 0.5],
        1000.0,
    )
    assert [round(point["equity"], 6) for point in curve] == [1000.0, 1000.0]


def test_summarize_portfolio_total_return_and_drawdown() -> None:
    """摘要复用统一口径：总收益、最大回撤、月度收益与回撤区间。"""
    from app.modules.quant.backtest.portfolio import summarize_portfolio

    curve = [
        {"date": "2024-01-01", "equity": 1000.0},
        {"date": "2024-01-02", "equity": 1100.0},
        {"date": "2024-01-03", "equity": 880.0},
    ]
    summary = summarize_portfolio(curve, 1000.0, interval="1d")
    assert summary["total_return"] == pytest.approx(-0.12)
    assert summary["max_drawdown"] == pytest.approx(0.2)
    assert any(period["depth"] == pytest.approx(0.2) for period in summary["drawdown_periods"])
    assert summary["monthly_returns"][0]["month"] == "2024-01"


def test_portfolio_route_registered() -> None:
    """POST /api/v1/quant/backtest/portfolio/run 已挂载（无需改 routers.py）。"""
    from app.modules.quant.backtest.controller import QuantBacktestRouter

    paths = {(route.path, ("POST" if "POST" in route.methods else "")) for route in QuantBacktestRouter.routes}
    assert ("/backtest/portfolio/run", "POST") in paths  # 路由挂在既有 /quant 前缀下，无需改 routers.py


def test_create_portfolio_backtest_allocates_cash_by_weight(monkeypatch) -> None:
    """逐成员构造单数据集请求，资金按权重分配；全成功写一条组合记录。"""
    import app.modules.quant.backtest.service as service

    params = _params()
    captured: list = []

    async def fake_create_backtests(backtest_params, *, db, auth=None):
        captured.append(backtest_params)
        return [
            SimpleNamespace(
                status=1,
                id=index + 1,
                initial_cash=backtest_params.initial_cash,
                result={
                    "equity_curve": [
                        {"date": "d1", "equity": backtest_params.initial_cash},
                        {"date": "d2", "equity": backtest_params.initial_cash},
                    ],
                    "initial_cash": backtest_params.initial_cash,
                },
            )
            for index, _ in enumerate([0])
        ]

    class _FakeDb:
        def add(self, row) -> None:
            self.row = row

        async def commit(self) -> None:
            return None

        async def refresh(self, obj) -> None:
            return None

    monkeypatch.setattr(service, "create_backtests", fake_create_backtests)
    db = _FakeDb()
    record = asyncio.run(create_portfolio_backtest(params, db=db, auth=None))
    assert len(captured) == 2
    assert [p.initial_cash for p in captured] == [500.0, 500.0]
    assert all(p.dataset_ids == [1] or p.dataset_ids == [2] for p in captured)
    assert record.symbol == "PORTFOLIO"
    assert record.interval == "MIX"
    assert record.status == 1
    assert len(record.result["members"]) == 2


def test_create_portfolio_backtest_failed_member_writes_failed_record(monkeypatch) -> None:
    """任一成员失败时写一条失败组合记录，不合并曲线。"""
    import app.modules.quant.backtest.service as service

    params = _params()

    async def fake_create_backtests(backtest_params, *, db, auth=None):
        return [SimpleNamespace(status=2 if backtest_params.dataset_ids == [1] else 1, id=1, error="boom")]

    class _FakeDb:
        def add(self, row) -> None:
            self.row = row

        async def commit(self) -> None:
            return None

        async def refresh(self, obj) -> None:
            return None

    monkeypatch.setattr(service, "create_backtests", fake_create_backtests)
    record = asyncio.run(create_portfolio_backtest(params, db=_FakeDb(), auth=None))
    assert record.status == 2
    assert record.symbol == "PORTFOLIO"
    assert "boom" in (record.error or "")
