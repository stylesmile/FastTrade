"""web3_018 DOGE 1h 激进动量策略（10 倍杠杆）。

基于 _aggressive_base：EMA150 长趋势 + RSI 强动量 + 高敞口 + 放宽熔断。
5 年数据表明高敞口仅在 PAXG(黄金代理) 上稳健正收益；其余品种已按实测下调敞口防爆仓。
5 年回测与月度收益见文档 25。激进配置仅供研究，实盘需极度谨慎。
"""
from _aggressive_base import AggressiveBase


class DogeAggressiveStrategy(AggressiveBase):
    """web3_018-DOGE激进动量。"""

    name = "web3_018-DOGE激进动量"
    startup_candle_count = 160
    exposure = 0.5       # 5 年实测：优先保住本金
    rsi_long = 62
    rsi_short = 38
    target_profit = 0.06
    param_space = {
        "exposure": [0.5, 1.0, 2.0, 4.0],
        "target_profit": [0.04, 0.06, 0.10],
        "rsi_long": [58, 62, 66],
    }
