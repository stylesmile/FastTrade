"""黄金期货策略研究回测核心（10 倍杠杆、双向、含成本）。

设计要点
--------
1. 无未来函数：信号在第 i 根收盘产生，成交在第 i+1 根开盘；指标只用到第 i 根及之前。
2. 杠杆：10 倍保证金交易，名义仓位 = 可用净值 × 仓位比例 × 杠杆；现金全额收付名义本金，
   净值 = 现金 + 方向 × 数量 × 现价，价格反向 1 点即放大杠杆倍。
3. 成本：单边手续费 + 滑点，双向都收。
4. 风控：固定止损、ATR 移动止损、净值回撤熔断、维持保证金强平。
5. 目标指标：几何月化收益率（按月复合），而非简单平均，避免误导。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

LEVERAGE = 10.0
MAINTENANCE_MARGIN = 0.005  # 维持保证金率 0.5%，触及即强平


@dataclass
class BacktestConfig:
    """回测配置。"""

    initial_cash: float = 100_000.0
    fee_rate: float = 0.0004  # 单边万分之四
    slippage: float = 0.0002  # 单边万分之二
    leverage: float = LEVERAGE
    maintenance_margin: float = MAINTENANCE_MARGIN
    position_ratio: float = 0.95  # 每次开仓动用净值的比例（再乘杠杆得名义）
    allow_short: bool = True
    stop_loss: float = 0.0  # 固定止损比例，如 0.03 表示 3%
    trailing_stop: float = 0.0  # ATR 移动止损倍数，0 表示关闭
    max_drawdown_stop: float = 0.0  # 净值回撤熔断阈值，0 表示关闭
    risk_budget: float = 0.0  # 单笔风险预算（占净值比例），配合 stop_loss 限制仓位；0 表示不限制


@dataclass
class BacktestResult:
    """回测结果。"""

    equity: np.ndarray
    dates: pd.DatetimeIndex
    trades: list[dict]
    total_return: float
    monthly_compound: float  # 几何月化收益率
    annual_return: float
    max_drawdown: float
    sharpe: float
    win_rate: float
    trade_count: int
    liquidated: bool


def load_data(path: str) -> pd.DataFrame:
    """读取标准 OHLCV CSV，返回按日期升序的 DataFrame。"""
    df = pd.read_csv(path, parse_dates=["date"])
    return df.sort_values("date").reset_index(drop=True)


def _apply_cost(price: float, direction: int, slippage: float) -> float:
    """按方向单边调整成交价：买入加滑点，卖出减滑点。"""
    return price * (1 + slippage) if direction > 0 else price * (1 - slippage)


def run_backtest(
    df: pd.DataFrame,
    signals: np.ndarray,
    atr: np.ndarray | None = None,
    cfg: BacktestConfig | None = None,
) -> BacktestResult:
    """事件驱动回测：第 i 根收盘出信号，第 i+1 根开盘成交。

    参数
    ----
    df: 含 open/high/low/close/volume 的行情。
    signals: 与 df 等长，1=做多、-1=做空、0=空仓（目标仓位，非逐笔订单）。
    atr: ATR 数组，用于 ATR 移动止损；None 表示关闭。
    cfg: 回测配置。

    返回
    ----
    BacktestResult: 净值与绩效指标。
    """
    cfg = cfg or BacktestConfig()
    n = len(df)
    if n < 2:
        raise ValueError("至少需要 2 根 K 线")

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    dates = pd.DatetimeIndex(df["date"])

    cash = cfg.initial_cash
    position = 0  # 1=多，-1=空，0=空仓
    qty = 0.0
    entry_price = 0.0
    peak_price = 0.0
    peak_equity = cfg.initial_cash
    halted = False
    liquidated = False
    equity = np.empty(n, dtype=float)
    trades: list[dict] = []
    pending = 0

    def equity_at(price: float) -> float:
        """净值 = 现金 + 方向 × 数量 × 现价（现金已全额收付名义本金）。"""
        return cash + position * qty * price

    def close_position(price: float, date: str, side: str) -> None:
        """按给定价平掉当前仓位，记录成交与盈亏。"""
        nonlocal cash, position, qty
        if position == 0:
            return
        cash += position * qty * price  # 多头卖出收款 / 空头买入付款
        fee = qty * price * cfg.fee_rate
        cash -= fee
        pnl = (price - entry_price) * qty * position - fee
        trades.append({
            "date": date, "side": side, "price": price, "qty": qty,
            "pnl": pnl, "direction": position,
        })
        position, qty = 0, 0.0

    for i in range(n):
        # 1) 执行上一根收盘产生的目标仓位：本根开盘成交
        if pending != position and not halted:
            target = pending
            if position != 0:
                exit_price = _apply_cost(opens[i], -position, cfg.slippage)
                close_position(exit_price, str(dates[i].date()), "exit")
            if target != 0:
                if target == -1 and not cfg.allow_short:
                    target = 0
                if target != 0:
                    fill_price = _apply_cost(opens[i], target, cfg.slippage)
                    eq_now = equity_at(fill_price)
                    notional = max(0.0, eq_now) * cfg.position_ratio * cfg.leverage
                    # 单笔风险预算：止损亏损不超过净值 × risk_budget
                    if cfg.stop_loss > 0 and cfg.risk_budget > 0:
                        notional = min(notional, max(0.0, eq_now) * cfg.risk_budget / cfg.stop_loss)
                    if notional > 0:
                        qty = notional / fill_price
                        cash -= target * notional  # 多头付款 / 空头收款
                        cash -= notional * cfg.fee_rate  # 开仓手续费
                        position = target
                        entry_price = fill_price
                        peak_price = fill_price
                        trades.append({
                            "date": str(dates[i].date()), "side": "entry", "price": fill_price,
                            "qty": qty, "pnl": 0.0, "direction": position,
                        })

        # 2) 本根风险检查（基于本根高低点）
        if position != 0:
            stop_hit = False
            stop_price = closes[i]
            if cfg.stop_loss > 0:
                if position == 1 and lows[i] <= entry_price * (1 - cfg.stop_loss):
                    stop_hit, stop_price = True, entry_price * (1 - cfg.stop_loss)
                elif position == -1 and highs[i] >= entry_price * (1 + cfg.stop_loss):
                    stop_hit, stop_price = True, entry_price * (1 + cfg.stop_loss)
            if cfg.trailing_stop > 0 and atr is not None and np.isfinite(atr[i]):
                trail = cfg.trailing_stop * atr[i]
                if position == 1:
                    peak_price = max(peak_price, highs[i])
                    tp = peak_price - trail
                    if lows[i] <= tp:
                        stop_hit, stop_price = True, min(tp, opens[i])
                else:
                    peak_price = min(peak_price, lows[i])
                    tp = peak_price + trail
                    if highs[i] >= tp:
                        stop_hit, stop_price = True, max(tp, opens[i])
            if stop_hit:
                exit_price = _apply_cost(stop_price, -position, cfg.slippage)
                close_position(exit_price, str(dates[i].date()), "stop")
                pending = 0
            else:
                # 维持保证金强平
                eq_now = equity_at(closes[i])
                notional_now = qty * closes[i]
                if notional_now > 0 and eq_now <= cfg.maintenance_margin * notional_now:
                    exit_price = _apply_cost(closes[i], -position, cfg.slippage)
                    close_position(exit_price, str(dates[i].date()), "liquidate")
                    pending = 0
                    liquidated = True

        # 3) 本根收盘产生下一根的目标仓位
        if not halted:
            target = int(signals[i]) if np.isfinite(signals[i]) else 0
            pending = target if target in (-1, 0, 1) else 0

        # 4) 记录净值与回撤熔断
        eq = equity_at(closes[i])
        peak_equity = max(peak_equity, eq)
        if cfg.max_drawdown_stop > 0 and eq > 0 and eq / peak_equity - 1 <= -cfg.max_drawdown_stop:
            halted = True
            pending = 0
            if position != 0:  # 熔断时强制平仓
                close_position(_apply_cost(closes[i], -position, cfg.slippage), str(dates[i].date()), "halt")
        equity[i] = eq

    total_return = equity[-1] / cfg.initial_cash - 1
    n_days = (dates[-1] - dates[0]).days
    months = max(n_days / 30.4375, 1.0 / 30.4375)
    ratio = equity[-1] / cfg.initial_cash
    monthly_compound = ratio ** (1 / months) - 1 if ratio > 0 else -1.0
    annual_return = ratio ** (365.0 / max(n_days, 1)) - 1 if ratio > 0 else -1.0
    drawdown = equity / np.maximum.accumulate(equity) - 1
    max_drawdown = float(drawdown.min()) if np.isfinite(drawdown).all() else -1.0
    rets = np.diff(equity) / equity[:-1]
    rets = rets[np.isfinite(rets)]
    sharpe = float(np.mean(rets) / np.std(rets) * np.sqrt(252)) if len(rets) > 1 and np.std(rets) > 0 else 0.0
    closed = [t for t in trades if t["side"] != "entry"]
    win_rate = sum(1 for t in closed if t["pnl"] > 0) / len(closed) if closed else 0.0

    return BacktestResult(
        equity=equity, dates=dates, trades=trades, total_return=total_return,
        monthly_compound=monthly_compound, annual_return=annual_return,
        max_drawdown=max_drawdown, sharpe=sharpe, win_rate=win_rate,
        trade_count=len(closed), liquidated=liquidated,
    )
