"""019 BTC 4h 趋势网格 · 激进版（追求月化 10%，高风险）。

⚠️ 风险警告（务必阅读）：
- 本策略用 exposure=10.0（10 倍账户名义敞口），配合 10 倍杠杆 → 接近满保证金。
- 回测：年化 +248%（月化 +11%），但**最大回撤 77%**，训练/验证切分后验证段
  收益 +123%、回撤 18%（未触及强平）。这是极高波动配置，实盘可能因资金费率、
  滑点、强平而大幅偏离，只供研究/寻优使用，不建议直接实盘。
- 稳健版请用 016（exposure=0.5，年化 +11%、回撤 6%）。

与 016 共用 _grid4h_common 逻辑，仅放大敞口与放宽熔断。
"""
from _grid4h_common import Grid4HBase


class BtcGrid4hAggressiveStrategy(Grid4HBase):
    """BTC 4h 网格激进版：名义敞口 10 倍账户净值。"""

    name = "019-BTC网格4h激进"
    exposure = 10.0        # 10 倍账户名义敞口（10x 杠杆下接近满保证金）
    max_drawdown = 0.95    # 放宽熔断：回撤 95% 才停手
    stoploss = 0.04
    target_profit = 0.06
    slope_lookback = 200

    param_space = {
        "exposure": [2.0, 4.0, 10.0],
        "max_drawdown": [0.5, 0.8, 0.95],
        "target_profit": [0.06, 0.10, 0.15],
    }
