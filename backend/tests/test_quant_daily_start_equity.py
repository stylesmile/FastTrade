"""单日起始净值跨日重置测试（G7 #2）。

背景：daily_start_equity 创建时写死为 initial_cash，跨日从不重置，
"单日亏损上限"变成"自开仓以来累计亏损"，盈利后回撤或隔日都可能被永久禁开。
"""

from app.modules.quant.runtime.service import refresh_daily_start_equity


def test_same_day_keeps_baseline() -> None:
    """同日保持原基准，不因净值波动而改。"""
    account = {"daily_start_date": "2026-11-27", "daily_start_equity": 10000.0}
    result = refresh_daily_start_equity(account, 9500.0, today="2026-11-27")
    assert result["daily_start_equity"] == 10000.0


def test_new_day_resets_baseline() -> None:
    """跨日以当前净值作为新的日初基准。"""
    account = {"daily_start_date": "2026-11-26", "daily_start_equity": 10000.0}
    result = refresh_daily_start_equity(account, 9500.0, today="2026-11-27")
    assert result["daily_start_equity"] == 9500.0
    assert result["daily_start_date"] == "2026-11-27"


def test_missing_date_initializes() -> None:
    """旧快照无日期时初始化。"""
    result = refresh_daily_start_equity({"daily_start_equity": 10000.0}, 8000.0, today="2026-11-27")
    assert result["daily_start_equity"] == 8000.0


def test_does_not_mutate_input() -> None:
    """不修改入参。"""
    account = {"daily_start_date": "2026-11-26", "daily_start_equity": 10000.0}
    refresh_daily_start_equity(account, 9500.0, today="2026-11-27")
    assert account["daily_start_equity"] == 10000.0
