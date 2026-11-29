"""第二批17只A股策略测试（A-share-004 ~ 020）。

每只策略均事件模式、T+1 禁空（allow_short=False），可被发现且能回测。
"""

from datetime import UTC, datetime, timedelta

from app.modules.quant.backtest.engine import run_backtest
from app.modules.quant.strategy.api import Candle
from app.modules.quant.strategy.loader import load_strategy

# (编号, 显示名, 类名) —— 004~020 共 17 只
STRATEGIES = [
    (4, "A-share-004 EMA金叉", "AShareEmaCrossStrategy"),
    (5, "A-share-005 MACD金叉", "AShareMacdCrossStrategy"),
    (6, "A-share-006 KDJ超卖回升", "AShareKdjOversoldStrategy"),
    (7, "A-share-007 布林下轨反弹", "AShareBollLowerBounceStrategy"),
    (8, "A-share-008 RSI均线双确认", "AShareRsiMaConfirmStrategy"),
    (9, "A-share-009 动量突破", "AShareMomentumBreakoutStrategy"),
    (10, "A-share-010 ATR波动突破", "AShareAtrBreakoutStrategy"),
    (11, "A-share-011 均线多头排列", "AShareMaAlignmentStrategy"),
    (12, "A-share-012 MACD柱反转", "AShareMacdHistReversalStrategy"),
    (13, "A-share-013 价格位置回归", "ASharePricePositionStrategy"),
    (14, "A-share-014 布林收窄突破", "AShareBollSqueezeStrategy"),
    (15, "A-share-015 EMA_RSI过滤", "AShareEmaRsiFilterStrategy"),
    (16, "A-share-016 KDJ均线过滤", "AShareKdjMaFilterStrategy"),
    (17, "A-share-017 Zscore回归", "AShareZscoreReversionStrategy"),
    (18, "A-share-018 双均线ATR止损", "AShareDualMaAtrStrategy"),
    (19, "A-share-019 MACD趋势跟随", "AShareMacdTrendStrategy"),
    (20, "A-share-020 多指标共振", "AShareConfluenceStrategy"),
]


def _candles(count: int) -> list[Candle]:
    """构造带波动的确定性 K 线。"""
    base = datetime(2024, 1, 1, tzinfo=UTC)
    rows = []
    for i in range(count):
        price = 100.0 + 12 * (i % 25) - 6 * (i % 9)
        rows.append(Candle(
            (base + timedelta(days=i)).isoformat(),
            price, price + 2.5, price - 2.5, price + 1.2, 1000 + i,
        ))
    return rows


def test_all_seventeen_discoverable() -> None:
    """17 只策略均可按显示名发现。"""
    for _, display, cls_name in STRATEGIES:
        info = load_strategy(display)
        assert info.mode == "event", f"{display} 应为事件模式"
        assert info.cls.__name__ == cls_name, f"{display} 类名应为 {cls_name}"


def test_all_seventeen_long_only() -> None:
    """A股策略一律禁空。"""
    for _, display, _ in STRATEGIES:
        assert load_strategy(display).cls.allow_short is False, f"{display} 应禁空"


def test_all_seventeen_backtestable() -> None:
    """17 只策略均可回测并产出结果。"""
    candles = _candles(120)
    for _, display, _ in STRATEGIES:
        result = run_backtest(candles, load_strategy(display).cls, symbol="600519.SH", interval="1d", initial_cash=100000)
        assert isinstance(result["total_return"], float), f"{display} 回测异常：{result.get('error')}"
