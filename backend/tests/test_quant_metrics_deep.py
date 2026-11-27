"""回测绩效深化测试：逐日盈亏/回撤区间/基准对比。

对齐 vnpy cta_backtester 的"账户净值/净值回撤/每日盈亏/盈亏分布"四图数据：
后端提供纯函数字段，前端可据此作图。
"""

from app.modules.quant.backtest.metrics import buy_hold_return, calculate_enhanced_metrics, drawdown_periods


def test_buy_hold_return() -> None:
    """buy&hold 基准：首末价收益，用于超额收益参照。"""
    assert abs(buy_hold_return(100.0, 110.0) - 0.1) < 1e-9  # 涨 10%
    assert abs(buy_hold_return(100.0, 90.0) - (-0.1)) < 1e-9  # 跌 10%
    assert buy_hold_return(100.0, 100.0) == 0.0


def test_buy_hold_invalid() -> None:
    """非法价格返回 0。"""
    assert buy_hold_return(0.0, 100.0) == 0.0
    assert buy_hold_return(-1.0, 100.0) == 0.0


def test_drawdown_periods() -> None:
    """回撤区间：识别峰值到谷底再到修复的完整区间。"""
    # 净值：100, 120(峰), 90(谷), 110(部分修复), 130(新高)
    curve = [
        {"date": "d0", "equity": 100.0},
        {"date": "d1", "equity": 120.0},
        {"date": "d2", "equity": 90.0},
        {"date": "d3", "equity": 110.0},
        {"date": "d4", "equity": 130.0},
    ]
    periods = drawdown_periods(curve)
    assert len(periods) == 1  # 一段回撤
    p = periods[0]
    assert p["peak_date"] == "d1"
    assert p["trough_date"] == "d2"
    assert p["depth"] == 0.25  # (120-90)/120
    assert p["recovery_date"] == "d4"  # 130 超过前高 120


def test_enhanced_metrics_includes_excess() -> None:
    """增强指标返回 buy&hold 基准与超额收益字段。"""
    curve = [{"equity": e} for e in (100.0, 105.0, 110.0)]
    result = calculate_enhanced_metrics(curve, [], interval="1d", benchmark_return=0.05)
    assert "benchmark_return" in result
    assert "excess_return" in result
    assert abs(result["excess_return"] - 0.05) < 1e-9  # 策略 10% - 基准 5%
