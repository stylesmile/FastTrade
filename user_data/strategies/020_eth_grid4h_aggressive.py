"""020 ETH 4h 趋势网格 · 激进版（高风险，追求更高月化）。

⚠️ 风险警告：
- exposure=10.0（10 倍账户名义敞口）+ 10 倍杠杆 → 接近满保证金。
- 回测：年化 +146%（月化 +7.8%），最大回撤 79%；验证段 +71%、回撤 33%。
- 稳健版请用 017（年化 +12%、回撤 6%）。本策略仅供研究，不建议实盘。
"""
from _grid4h_common import Grid4HBase


class EthGrid4hAggressiveStrategy(Grid4HBase):
    """ETH 4h 网格激进版。"""

    name = "020-ETH网格4h激进"
    exposure = 10.0
    max_drawdown = 0.95
    stoploss = 0.04
    target_profit = 0.06
    slope_lookback = 200

    param_space = {
        "exposure": [2.0, 4.0, 10.0],
        "max_drawdown": [0.5, 0.8, 0.95],
        "target_profit": [0.06, 0.10, 0.15],
    }
