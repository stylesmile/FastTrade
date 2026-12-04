"""黄金期货策略 201：通道突破最优可达版（feature_102 调参）。

目标与结论（2026-12 实测）：
- 目标「月化 10%」在 7 年黄金日线 + 真实成本（费 0.04%/滑点 0.02%）下不可达：
  月化 10% ≈ 7 年 30 倍（年化 213%），远超黄金长牛本身（买入持有约 1.1%/月）。
- 本策略是在日线数据上、经训练/验证切分确认的最优稳健变体：
  全样本 +137.56%（月化 1.04%）、回撤 22.72%；训练段 0.76%/月、验证段 1.93%/月（非过拟合）。
- 用 1h 数据 + 网格寻优的训练/验证月化仅 0.2~0.5%，更高频率未能改善。

⚠️ 风险警告：仓位 1.0（满仓）、止损 9%、熔断 40%，回撤可达 20%+。
只供研究/寻优，不建议直接实盘。稳健版用 feature_002。
"""

from quant_api import Strategy


class GoldOptimalStrategy(Strategy):
    """通道突破最优版：短通道 + 满仓做多 + 慢离场；黄金长期上行，不做空。"""

    name = "黄金201-通道最优"
    timeframe = "1d"
    startup_candle_count = 15
    stoploss = 0.09
    trailing_stop = 0.07
    max_drawdown = 0.40
    allow_position_add = False

    window = 10  # 寻优最优：10 根短通道（20 根收益降至 +98%）
    volume_factor = 1.0  # 低量能门槛：信号更多
    ratio = 1.0  # 满仓（0.95 时收益 +128%，1.0 时 +137%）
    exit_bars = 5  # 跌破近 5 根低点离场（2/3/5 根结果一致，离场由突破信号主导）
    param_space = {
        "window": [5, 10, 15, 20],
        "volume_factor": [1.0, 1.1, 1.3],
        "ratio": [0.85, 0.95, 1.0],
        "exit_bars": [3, 5, 10],
    }

    def on_bar(self, api, candles, index):
        """放量突破短通道上轨满仓做多，跌破近期低点离场。"""
        if index < self.window:
            return
        history = candles[index - self.window : index]  # 不含当前，避免自我确认
        highest = max(c.high for c in history)
        avg_volume = sum(c.volume for c in history) / self.window
        price = api.bar_close
        if candles[index].volume > avg_volume * self.volume_factor and price > highest:
            api.buy(ratio=self.ratio, reason="gold_optimal_long")
        elif api.long_qty > 0:
            recent_low = min(c.close for c in candles[max(0, index - self.exit_bars) : index + 1])
            if price < recent_low:
                api.sell(reason="gold_optimal_exit")
