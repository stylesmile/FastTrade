"""回测参数优化：grid / random 搜索 + 训练/验证切分。

设计要点：
- 不修改回测引擎；通过动态生成策略子类覆盖类属性来注入参数，
  因此适用于所有通过类属性读取参数的策略（示例：``fast_window = 5``）。
- 策略用类属性 ``param_space`` 声明搜索空间，形如 ``{"fast_window": [3, 5, 10], "ratio": (0.8, 0.95)}``；
  元组表示连续区间的随机采样（仅 random 模式使用），列表表示离散候选。
- 训练/验证切分按时间顺序：前 train_ratio 用于寻优，后段用于验证，
  避免在同一段数据上既调参又评估（降低过拟合）。

中英注释风格沿用仓库约定。
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Any, Literal

from app.modules.quant.strategy.api import Candle, Strategy

from .engine import run_backtest


@dataclass(frozen=True)
class OptimizationResult:
    """单次参数组合的回测结果 | Result of one parameter combination."""

    params: dict[str, Any]
    objective: float
    total_return: float
    validation_return: float | None
    metrics: dict[str, float]


def rank_optimization_results(results: list[OptimizationResult], *, use_validation: bool = True) -> list[OptimizationResult]:
    """参数优化结果排序（G11）。

    有验证集收益且 use_validation=True 时，优先按验证集收益排序（训练集目标作为次级键），
    避免在同一段数据上既调参又评估导致过拟合；无验证集时回退到训练集目标排序。
    """
    def _has_validation(item: OptimizationResult) -> bool:
        """是否有有效验证集结果。"""
        return use_validation and item.validation_return is not None

    # 分两组：有验证集的按验证集收益排，无验证集的按训练集目标排；有验证集的组整体优先
    with_val = [r for r in results if _has_validation(r)]  # 有验证集 | With validation
    without_val = [r for r in results if not _has_validation(r)]  # 无验证集 | Without validation
    with_val.sort(key=lambda r: (float(r.validation_return or 0.0), r.objective), reverse=True)  # 验证集优先 | Validation first
    without_val.sort(key=lambda r: r.objective, reverse=True)  # 训练集目标 | Training objective
    return with_val + without_val  # 有验证集的排前面 | Validated first


def _sample_space(param_space: dict[str, Any], mode: Literal["grid", "random"], trials: int, seed: int) -> list[dict[str, Any]]:
    """根据搜索空间生成候选参数组合。"""
    discrete: dict[str, list[Any]] = {}
    continuous: dict[str, tuple[float, float]] = {}
    for key, values in param_space.items():
        if isinstance(values, tuple) and len(values) == 2:
            continuous[key] = (float(values[0]), float(values[1]))
        else:
            discrete[key] = list(values)

    if mode == "grid":
        if continuous:
            raise ValueError(f"grid 模式不支持连续区间参数: {list(continuous)}")
        keys = list(discrete)
        combos = [dict(zip(keys, values, strict=True)) for values in itertools.product(*(discrete[k] for k in keys))]
        return combos

    # random：离散参数随机抽取，连续参数均匀采样
    rng = random.Random(seed)
    combos: list[dict[str, Any]] = []
    for _ in range(trials):
        combo: dict[str, Any] = {key: rng.choice(values) for key, values in discrete.items()}
        for key, (low, high) in continuous.items():
            combo[key] = rng.uniform(low, high)
        combos.append(combo)
    return combos


def _with_params(strategy_cls: type[Strategy], params: dict[str, Any]) -> type[Strategy]:
    """生成应用了参数的策略子类（不修改原始类）。"""
    return type(f"{strategy_cls.__name__}Optimized", (strategy_cls,), dict(params))


def _split(candles: list[Candle], train_ratio: float) -> tuple[list[Candle], list[Candle]]:
    """按时间顺序切分训练/验证集；验证集为空时返回 None 语义由调用方处理。"""
    if not 0.0 < train_ratio < 1.0:
        raise ValueError("train_ratio 必须在 (0, 1) 之间")
    split = max(1, min(len(candles) - 1, int(len(candles) * train_ratio)))
    return candles[:split], candles[split:]


def optimize_parameters(
    candles: list[Candle],
    strategy_cls: type[Strategy],
    *,
    mode: Literal["grid", "random"] = "grid",
    trials: int = 20,
    seed: int = 42,
    train_ratio: float = 0.7,
    objective: Literal["sharpe", "total_return"] = "sharpe",
    symbol: str = "",
    interval: str = "1d",
    initial_cash: float = 10000.0,
    fee_rate: float = 0.001,
    slippage: float = 0.0,
    # 生产回测口径（G11）：寻优与正式回测必须用同一组执行假设，否则挑出的参数不可复现。
    # Backtest-parity knobs: optimization and production backtests must share execution assumptions.
    leverage: float = 1.0,
    allow_short: bool = True,
    final_fill_basis: str = "skip",
    funding_rate: float = 0.0,
    funding_interval_hours: float = 8.0,
    min_notional: float = 0.0,
    lot_step: float = 0.0,
    lot_min_qty: float = 0.0,
) -> list[OptimizationResult]:
    """执行参数寻优，返回按目标值降序排列的结果列表。

    参数:
        candles: 完整 K 线序列（按时间升序）。
        strategy_cls: 策略类，需声明类属性 ``param_space``。
        mode: ``grid`` 全组合或 ``random`` 随机采样。
        trials: random 模式采样次数。
        seed: 随机种子，保证可复现。
        train_ratio: 训练集占比，剩余为验证集。
        objective: 排序目标，``sharpe`` 或 ``total_return``。
        其余参数透传给 ``run_backtest``。

    返回:
        list[OptimizationResult]: 按目标值降序排列；无有效结果时返回空列表。
    """
    param_space: dict[str, Any] = getattr(strategy_cls, "param_space", None)
    if not param_space:
        raise ValueError("策略类必须声明 param_space 类属性才能做参数优化")

    # 训练集与验证集共用同一组执行假设，保证寻优结果可复现到生产回测
    # Both train and validation runs share identical execution assumptions.
    parity_kwargs: dict[str, Any] = {
        "leverage": leverage,
        "allow_short": allow_short,
        "final_fill_basis": final_fill_basis,
        "funding_rate": funding_rate,
        "funding_interval_hours": funding_interval_hours,
        "min_notional": min_notional,
        "lot_step": lot_step,
        "lot_min_qty": lot_min_qty,
    }

    train, validation = _split(candles, train_ratio)
    combos = _sample_space(param_space, mode, trials, seed)
    results: list[OptimizationResult] = []

    for params in combos:
        optimized_cls = _with_params(strategy_cls, params)
        train_result = run_backtest(
            train,
            optimized_cls,
            symbol=symbol,
            interval=interval,
            initial_cash=initial_cash,
            fee_rate=fee_rate,
            slippage=slippage,
            **parity_kwargs,
        )
        objective_value = float(train_result.get("sharpe", 0.0) if objective == "sharpe" else train_result.get("total_return", 0.0))

        validation_return: float | None = None
        if validation:
            validation_result = run_backtest(
                validation,
                optimized_cls,
                symbol=symbol,
                interval=interval,
                initial_cash=initial_cash,
                fee_rate=fee_rate,
                slippage=slippage,
                **parity_kwargs,
            )
            validation_return = float(validation_result.get("total_return", 0.0))

        results.append(
            OptimizationResult(
                params=params,
                objective=objective_value,
                total_return=float(train_result.get("total_return", 0.0)),
                validation_return=validation_return,
                metrics={k: float(v) for k, v in train_result.items() if isinstance(v, (int, float)) and not isinstance(v, bool)},
            )
        )

    return rank_optimization_results(results)  # G11：验证集参与排序，避免过拟合 | Validation-aware ranking
