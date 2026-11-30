"""生产级合约策略：ATR 通道突破 + 均线趋势过滤 + 波动率仓位（事件模式）。

设计目标：
- 多空双向，适用于 U 本位合约/期货 CTP（现货环境由引擎禁止开空）；
- 用 ATR 通道确认突破方向，用 EMA 快慢线过滤逆势假突破；
- 仓位按"单笔风险预算 / ATR 波幅"换算，高波动自动减仓，杜绝满仓梭哈；
- 固定止损 / 移动止损 / 回撤熔断三项风控以类属性声明，回测与实盘统一执行；
- 声明 param_space，上线前可走 /quant/backtest/optimize 做参数寻优。

无未来函数：所有指标与通道只读取当前及之前的 K 线；当前 K 线只用于产生信号，
成交发生在下一根开盘，与引擎的撮合时序一致。
"""

from quant_api import Strategy


class AtrTrendBreakoutFuturesStrategy(Strategy):
    """合约 ATR 趋势突破策略（生产可用模板）。

    开仓：
    - 做多：收盘上破过去 N 根最高价，且 EMA(fast) > EMA(slow)；
    - 做空：收盘下破过去 N 根最低价，且 EMA(fast) < EMA(slow)。
    平仓/反手：
    - 价格回到 EMA(slow) 另一侧即先平后反手；无反向信号时仅平仓。
    仓位：单笔风险预算 = 净值 × risk_per_trade，按 ATR × atr_multiplier 折算成
    仓位比例，高波动自动缩小仓位；比例限制在 (0, 0.95]。
    """

    name = "合约ATR趋势突破"
    timeframe = "1h"
    startup_candle_count = 30  # 覆盖最大通道窗口 30，预热期内不产生信号
    stoploss = 0.04  # 固定止损 -4%
    trailing_stop = 0.03  # 移动止损：持仓期高点回撤 3%
    max_drawdown = 0.15  # 净值回撤 15% 熔断
    allow_position_add = False  # 禁止同向加仓，生产环境避免风险叠加

    # 可调参数（optimizer 通过动态子类覆盖）
    breakout_window = 20  # 通道回看根数（不含当前）
    fast_ema = 10  # 快速 EMA 周期
    slow_ema = 30  # 慢速 EMA 周期
    risk_per_trade = 0.01  # 单笔风险预算占净值比例
    atr_multiplier = 2.0  # ATR 波幅倍数，越大仓位越保守
    max_position_ratio = 0.95  # 单仓位上限
    param_space = {  # 供 /quant/backtest/optimize 寻优
        "breakout_window": [10, 20, 30],
        "risk_per_trade": [0.005, 0.01, 0.02],
        "atr_multiplier": [1.5, 2.0, 3.0],
    }

    def _position_ratio(self, price: float, atr: float) -> float:
        """按单笔风险预算与 ATR 波幅计算仓位比例。

        参数:
        - price: 信号价格 | Signal price.
        - atr: 当前 ATR | Current ATR.

        返回:
        - float: 开仓比例，落在 (0, max_position_ratio]；ATR 无效时返回 0。
        """
        risk_budget = price * self.risk_per_trade  # 每单位价格可承受的风险金额
        stop_distance = max(atr * self.atr_multiplier, 1e-9)  # 止损距离（按 ATR 波幅）
        ratio = risk_budget / stop_distance  # 风险预算 / 止损距离 = 可买数量占比
        return max(0.0, min(float(self.max_position_ratio), ratio))

    def on_bar(self, api, candles, index):
        """逐根 K 线：通道突破 + 均线过滤 + 反手，风控交给引擎。"""
        window = max(int(self.breakout_window), 2)  # 至少 2 根 | At least 2 bars
        if index < window or index < int(self.slow_ema):  # 数据不足，等待预热 | Wait for warm-up
            return
        ema_fast = api.ema(int(self.fast_ema))  # 快速均线序列（无未来数据）| Fast EMA series
        ema_slow = api.ema(int(self.slow_ema))  # 慢速均线序列 | Slow EMA series
        atr_values = api.atr(14)  # ATR 序列（无未来数据）| ATR series
        fast, slow, atr = ema_fast[index], ema_slow[index], atr_values[index]  # 当前值 | Current values
        if fast is None or slow is None or atr is None:  # 指标未成熟 | Indicators not ready
            return

        history = candles[index - window : index]  # 过去 N 根（不含当前）| Past N bars excluding current
        highest = max(candle.high for candle in history)  # 通道上轨 | Channel upper band
        lowest = min(candle.low for candle in history)  # 通道下轨 | Channel lower band
        price = api.bar_close  # 信号 K 线收盘价 | Signal bar close
        ratio = self._position_ratio(price, atr)  # 波动率仓位 | Volatility-sized position
        if ratio <= 0:  # 仓位无效，跳过 | Invalid sizing
            return

        long_signal = price > highest and fast > slow  # 上破 + 多头排列 | Breakout up with bullish alignment
        short_signal = price < lowest and fast < slow  # 下破 + 空头排列 | Breakdown with bearish alignment

        if long_signal:  # 做多信号 | Long signal
            if api.short_qty > 0:  # 先平空 | Cover short first
                api.buycover(reason="atr_breakout_cover")
            if api.long_qty <= 0:  # 再开多 | Then open long
                api.buy(ratio=ratio, reason="atr_breakout_long")
                api.log(f"上破 ATR 通道 {highest:.2f}，波动率仓位 {ratio:.2%} 开多")
        elif short_signal:  # 做空信号 | Short signal
            if api.long_qty > 0:  # 先平多 | Sell long first
                api.sell(reason="atr_breakdown_sell")
            if api.short_qty <= 0:  # 再开空 | Then open short
                api.sellshort(ratio=ratio, reason="atr_breakdown_short")
                api.log(f"下破 ATR 通道 {lowest:.2f}，波动率仓位 {ratio:.2%} 开空")
        else:  # 无突破信号时，趋势反转则离场 | No breakout: exit on trend reversal
            if api.long_qty > 0 and price < slow:  # 多头跌破慢线，平多 | Long below slow EMA, exit
                api.sell(reason="atr_trend_exit_long")
                api.log("收盘跌破 EMA 慢线，平多")
            elif api.short_qty > 0 and price > slow:  # 空头站上慢线，平空 | Short above slow EMA, exit
                api.buycover(reason="atr_trend_exit_short")
                api.log("收盘站上 EMA 慢线，平空")
