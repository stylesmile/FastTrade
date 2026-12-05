"""多尺度趋势判别契约测试：区分短期趋势与长期趋势。

用户要求策略区分「短期趋势」和「长期趋势」：
- 长期趋势：EMA200 斜率（大周期方向，决定 regime 偏向与是否允许做空）；
- 短期趋势：EMA20/EMA50 关系与斜率（入场时机）。
两者一致时高置信度顺势；冲突时降仓或观望。
"""

from app.config.path_conf import QUANT_STRATEGY_DIR
from app.modules.quant.strategy.loader import load_strategy


def test_strategies_declare_multiscale_params() -> None:
    """三个自适应策略应声明长/短周期均线参数。"""
    for name in ("web3_028-XAU状态自适应", "web3_029-ETH状态自适应", "web3_030-BTC状态自适应"):
        cls = load_strategy(name, QUANT_STRATEGY_DIR).cls
        assert hasattr(cls, "ema_long"), f"{name} 缺少长期 EMA 参数"
        assert hasattr(cls, "ema_fast") and hasattr(cls, "ema_slow"), f"{name} 缺少短期 EMA 参数"
        assert getattr(cls, "ema_long") > getattr(cls, "ema_slow") > getattr(cls, "ema_fast")


def test_trend_scale_methods() -> None:
    """基类应提供长期/短期趋势判别方法，返回 -1/0/1。"""
    cls = load_strategy("web3_028-XAU状态自适应", QUANT_STRATEGY_DIR).cls
    assert hasattr(cls, "long_trend") and callable(cls.long_trend)
    assert hasattr(cls, "short_trend") and callable(cls.short_trend)
