"""三模式一致性缺口回归测试。

覆盖：
- P2: 回测 min_notional 豁免平仓单（与模拟盘/实盘一致）
- P3: 回测分层费率 by_symbol 生效
- P7: 一键平仓/风控重置恢复账本时注入 fee_schedule
"""

from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.execution.fee_model import FeeRate, FeeSchedule
from app.modules.quant.strategy.api import Candle, Strategy


def _candles(prices: list[float]) -> list[Candle]:
    """开=收=价格的确定性 K 线（含高低区间）。"""
    from datetime import datetime, timedelta

    base = datetime(2024, 1, 1)
    return [
        Candle((base + timedelta(hours=i)).isoformat(), p, p * 1.01, p * 0.99, p, 1000)
        for i, p in enumerate(prices)
    ]


class EntryExit(Strategy):
    """先开多、再平多的策略，用于验证平仓是否被 min_notional 误伤。"""

    name = "进出"
    startup_candle_count = 0

    def on_bar(self, api, candles, index):
        if index == 1:
            api.buy(ratio=0.5, reason="entry")  # 建仓
        elif index == 2:
            api.sell(reason="exit")  # 平仓


def test_backtest_min_notional_exempts_exit_orders() -> None:
    """平仓单名义额低于 min_notional 时仍应成交，避免仓位永久滞留。

    场景：建仓时资金充足（名义额 > min_notional），平仓时价格大跌导致
    平仓名义额 < min_notional。回测不应因碎单规则丢弃平仓单。
    """
    # 价格从 100 涨到 200（建仓），再暴跌到 1（平仓名义额极小）
    result = run_backtest(
        _candles([100.0, 200.0, 200.0, 1.0]),
        EntryExit,
        mode="event",
        symbol="TEST",
        interval="1h",
        min_notional=50.0,  # 平仓名义额 (1*数量) 远低于 50，建仓名义额 > 50
    )
    sells = [t for t in result["trades"] if t["side"] == "sell"]
    assert sells, "平仓单不应被 min_notional 取消，否则仓位永久滞留"
    assert result["final_equity"] > 0


class FeeScheduleStrategy(Strategy):
    """声明了按品种覆盖的分层费率表的策略。"""

    name = "费率策略"
    startup_candle_count = 0
    fee_schedule = FeeSchedule(
        open=FeeRate(rate=0.001),
        close=FeeRate(rate=0.001),
        by_symbol={"TEST": FeeSchedule(open=FeeRate(rate=0.01), close=FeeRate(rate=0.01))},  # 品种专属 1% 费率
    )

    def on_bar(self, api, candles, index):
        if index == 1:
            api.buy(ratio=0.5, reason="entry")


def test_backtest_applies_by_symbol_fee_schedule() -> None:
    """回测应按交易对命中分层费率 by_symbol，而非始终用默认费率表。"""
    result = run_backtest(
        _candles([100.0, 100.0, 100.0, 100.0]),
        FeeScheduleStrategy,
        mode="event",
        symbol="TEST",
        interval="1h",
        fee_rate=0.001,  # 账户级标量费率（仅作兜底）
    )
    buys = [t for t in result["trades"] if t["side"] == "buy"]
    assert buys, "应有买入成交"
    # 品种专属费率 1%（约 49.95）>> 默认 0.1%（约 4.995）。
    # 阈值取 40，确保命中的是 by_symbol 而非默认费率表。
    assert buys[0]["fee"] > 40.0, (
        f"应按 by_symbol 的 1% 费率收费（约 50），实际 fee={buys[0]['fee']}（疑似仍用默认 0.1%）"
    )


def test_backtest_settles_funding_when_rate_provided() -> None:
    """回测传入 funding_rate 时应结算资金费（P4），与模拟盘/实盘口径一致。"""
    base_no = run_backtest(
        _candles([100.0] * 6), EntryExit, mode="event", symbol="TEST", interval="1h", fee_rate=0.0
    )
    base_yes = run_backtest(
        _candles([100.0] * 6), EntryExit, mode="event", symbol="TEST", interval="1h", fee_rate=0.0,
        funding_rate=0.0001,  # 多头持仓期间付资金费
    )
    # 有资金费时最终净值应更低（持仓过夜成本）
    assert base_yes["final_equity"] < base_no["final_equity"], (
        "回测应结算资金费，否则长持仓策略系统性高估收益"
    )
    assert base_yes.get("total_funding", 0) > 0, "结果应汇总资金费便于审计"


def test_backtest_applies_lot_size_step() -> None:
    """P1：回测传入 lot_step 后建仓数量按步长规整，与实盘同口径。"""
    no_step = run_backtest(
        _candles([100.0] * 4), EntryExit, mode="event", symbol="TEST", interval="1h", fee_rate=0.0
    )
    with_step = run_backtest(
        _candles([100.0] * 4), EntryExit, mode="event", symbol="TEST", interval="1h", fee_rate=0.0,
        lot_step=1.0,  # 数量步长 1
    )
    no_step_buys = [t for t in no_step["trades"] if t["side"] == "buy"]
    with_step_buys = [t for t in with_step["trades"] if t["side"] == "buy"]
    assert no_step_buys and with_step_buys
    # 规整后数量应为整数倍（步长 1）
    assert abs(with_step_buys[0]["qty"] - round(with_step_buys[0]["qty"])) < 1e-6
    assert with_step_buys[0]["qty"] <= no_step_buys[0]["qty"]  # 向下取整不会变大


def test_fee_schedule_helper_loads_strategy_schedule(monkeypatch) -> None:
    """P7：一键平仓/风控重置恢复账本时应能取到策略声明的分层费率表。"""
    from types import SimpleNamespace

    from app.modules.quant.runtime import service as runtime_service

    expected = FeeSchedule(open=FeeRate(rate=0.02))
    monkeypatch.setattr(
        runtime_service,
        "load_strategy",
        lambda _name: SimpleNamespace(cls=SimpleNamespace(fee_schedule=expected)),
    )
    assert runtime_service._fee_schedule_for_strategy("whatever") is expected


def test_normalize_qty_by_step_shared_logic() -> None:
    """P1：LOT_SIZE 规整纯函数，三模式共用同一算法。"""
    from app.modules.quant.strategy.trading_base import normalize_qty_by_step

    assert normalize_qty_by_step(44.37123, step_size=0.1) == 44.3  # 向下取整 | Floor
    assert normalize_qty_by_step(0.0005, step_size=0.001, min_qty=0.001) == 0.0  # 碎单取消 | Dust rejected
    assert normalize_qty_by_step(1000.0, step_size=0.1, max_qty=50.0) == 50.0  # 上限裁剪 | Clamp max
    assert normalize_qty_by_step(44.37123) == 44.37123  # 无步长只保留精度 | No step keeps precision
    assert normalize_qty_by_step(-1.0, step_size=0.1) == 0.0  # 非法数量 | Invalid


def test_fee_schedule_helper_degrades_on_error(monkeypatch) -> None:
    """策略加载失败时 helper 应降级为 None，不影响手工干预。"""
    from app.modules.quant.runtime import service as runtime_service

    def _raise(_name):
        raise RuntimeError("bad strategy")

    monkeypatch.setattr(runtime_service, "load_strategy", _raise)
    assert runtime_service._fee_schedule_for_strategy("missing") is None
