"""资金费结算测试（审计 P6）。"""

from __future__ import annotations

import pytest

from app.modules.quant.execution.funding import periods_per_day, settle_funding


def test_positive_rate_long_pays_short_receives() -> None:
    result = settle_funding(long_qty=1.0, short_qty=0.0, price=10000.0, rate=0.0001)
    # 多头名义 10000 × 0.0001 = 1
    assert result.long_payment == pytest.approx(1.0)
    assert result.short_payment == pytest.approx(0.0)
    assert result.net_payment == pytest.approx(1.0)


def test_negative_rate_long_receives_short_pays() -> None:
    result = settle_funding(long_qty=1.0, short_qty=0.0, price=10000.0, rate=-0.0001)
    assert result.long_payment == pytest.approx(-1.0), "负费率时多头应收到资金费"
    assert result.net_payment == pytest.approx(-1.0)


def test_long_and_short_net_off() -> None:
    """多空对冲时账户净支出接近 0（仅剩费率差）。"""
    result = settle_funding(long_qty=1.0, short_qty=1.0, price=10000.0, rate=0.0001)
    assert result.long_payment == pytest.approx(1.0)
    assert result.short_payment == pytest.approx(-1.0)
    assert result.net_payment == pytest.approx(0.0)


def test_zero_rate_settles_nothing() -> None:
    result = settle_funding(long_qty=1.0, short_qty=1.0, price=10000.0, rate=0.0)
    assert result.net_payment == 0.0


def test_invalid_price_settles_nothing() -> None:
    result = settle_funding(long_qty=1.0, short_qty=0.0, price=0.0, rate=0.0001)
    assert result.net_payment == 0.0


def test_negative_quantities_are_clamped() -> None:
    """持仓为负是异常数据，按 0 处理避免凭空收费。"""
    result = settle_funding(long_qty=-1.0, short_qty=0.0, price=10000.0, rate=0.0001)
    assert result.long_payment == 0.0


def test_periods_per_day() -> None:
    assert periods_per_day(8) == pytest.approx(3.0)
    assert periods_per_day(24) == pytest.approx(1.0)


def test_periods_per_day_rejects_non_positive() -> None:
    with pytest.raises(ValueError):
        periods_per_day(0)
