"""web3_027 DOGE 1h 激进趋势网格（迁移自 019/020 的 4h 网格逻辑）。

019/020 在 1 年样本上曾达月化 10%+，但 5 年数据证明那是过拟合。
本策略保留其逻辑（趋势体制 + 回踩入场 + ATR 网格加仓 + 目标止盈 + 放宽熔断），
迁到 1h 并按 5 年实测为 DOGE 设定敞口（见文档 28）。仅供研究，实盘需极度谨慎。
"""
from _grid1h_aggressive_base import Grid1hAggressiveBase


class DogeGrid1hAggressiveStrategy(Grid1hAggressiveBase):
    """web3_027-DOGE网格1h激进。"""

    name = "web3_027-DOGE网格1h激进"
    exposure = 1.0       # 5 年实测：该品种可承受的最高敞口
    max_drawdown = 0.95
    param_space = {
        "exposure": [0.5, 1.0, 2.0, 4.0],
        "target_profit": [0.04, 0.06, 0.10],
        "max_drawdown": [0.5, 0.8, 0.95],
        "slope_lookback": [100, 200, 300],
    }
