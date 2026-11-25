"""多档盘口撮合测试（审计 P1）。

背景：L1 单档模型对大单系统性偏乐观——只按买一/卖一量截断，价格仍按单一价。
真实撮合逐档吃单、均价变差。
"""

from __future__ import annotations

import pytest

from app.modules.quant.execution.runner import walk_book_fill


def test_single_level_fill() -> None:
    price, qty = walk_book_fill(1.0, [(100.0, 5.0)])
    assert price == pytest.approx(100.0)
    assert qty == pytest.approx(1.0)


def test_multi_level_weighted_average() -> None:
    # 吃 1 档 100×1 + 2 档 101×2 → 均价 (100+202)/3
    price, qty = walk_book_fill(3.0, [(100.0, 1.0), (101.0, 2.0)])
    assert qty == pytest.approx(3.0)
    assert price == pytest.approx((100.0 * 1 + 101.0 * 2) / 3)


def test_partial_when_liquidity_insufficient() -> None:
    price, qty = walk_book_fill(10.0, [(100.0, 1.0), (101.0, 2.0)])
    assert qty == pytest.approx(3.0), "流动性不足时只成交可得部分"
    assert price == pytest.approx((100.0 + 202.0) / 3)


def test_none_levels_returns_none() -> None:
    assert walk_book_fill(1.0, None) is None


def test_empty_levels_returns_none() -> None:
    assert walk_book_fill(1.0, []) is None


def test_zero_liquidity_returns_none() -> None:
    assert walk_book_fill(1.0, [(100.0, 0.0)]) is None


def test_invalid_levels_are_skipped() -> None:
    price, qty = walk_book_fill(1.0, [(0.0, 5.0), (100.0, 1.0)])
    assert price == pytest.approx(100.0)
    assert qty == pytest.approx(1.0)


def test_zero_quantity_returns_none() -> None:
    assert walk_book_fill(0.0, [(100.0, 1.0)]) is None
