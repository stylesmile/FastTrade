"""账户级风控限额配置生效的回归测试（L6）。

背景：evaluate_account_risk 的四个限额此前只从实例表 getattr 读取，而模型无这些列，
导致恒为 0（防护永不启用）。修复后限额从账户快照 JSON 读取，创建/更新时可配置。
"""

from types import SimpleNamespace

from app.modules.quant.execution.account_risk import AccountRiskLimits, evaluate_account_risk


def _limits_from_account(account: dict | None) -> AccountRiskLimits:
    """模拟 service 从快照读取限额的逻辑（与实现保持一致）。"""
    from app.modules.quant.runtime.service import account_risk_limits

    return account_risk_limits(SimpleNamespace(account=account))


def test_limits_read_from_account_snapshot() -> None:
    """快照中配置了限额时应被读取，防护生效。"""
    limits = _limits_from_account(
        {
            "max_daily_loss": 500.0,
            "max_position_notional": 10000.0,
            "max_order_notional": 2000.0,
            "daily_start_equity": 10000.0,
        }
    )
    assert limits.max_daily_loss == 500.0
    assert limits.max_position_notional == 10000.0
    assert limits.max_order_notional == 2000.0
    assert limits.daily_start_equity == 10000.0
    # 配置后应能真正 BLOCK
    evaluation = evaluate_account_risk(
        current_equity=9400.0,  # 当日亏损 600 > 500
        position_notional=0.0,
        limits=limits,
    )
    assert evaluation.decision == "BLOCK"


def test_limits_default_to_disabled_when_missing() -> None:
    """旧快照无字段时全部为 0（不启用），保持向前兼容。"""
    limits = _limits_from_account({"equity": 10000.0})
    assert limits.max_daily_loss == 0.0
    assert limits.max_position_notional == 0.0
