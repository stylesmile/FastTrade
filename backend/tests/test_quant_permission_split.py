"""paper/live 权限拆分的纯逻辑测试（审计 U1）。

验证：
- live 实例操作必须有 module_quant:live:<action>
- paper 实例操作接受 paper:<action>，也兼容旧 live:<action>（向后兼容）
- 只有 paper 权限的用户不能操作 live 实例（核心安全目标）
"""

from app.modules.quant.runtime.controller import permitted_for_mode


def test_live_requires_live_permission() -> None:
    """live 实例仅认 live 权限，paper 权限不能操作 live。"""
    assert permitted_for_mode("live", "start", {"module_quant:live:start"}) is True
    assert permitted_for_mode("live", "start", {"module_quant:paper:start"}) is False
    assert permitted_for_mode("live", "query", set()) is False


def test_paper_accepts_paper_permission() -> None:
    """paper 实例认 paper 权限。"""
    assert permitted_for_mode("paper", "create", {"module_quant:paper:create"}) is True
    assert permitted_for_mode("paper", "query", {"module_quant:paper:query"}) is True


def test_paper_backward_compatible_with_legacy_live_permission() -> None:
    """持有旧 live 权限的用户仍能操作 paper（向后兼容既有授权）。"""
    assert permitted_for_mode("paper", "start", {"module_quant:live:start"}) is True


def test_paper_permission_cannot_touch_live() -> None:
    """核心安全目标：只有 paper 权限的用户绝不能操作 live 实例。"""
    user_perms = {"module_quant:paper:create", "module_quant:paper:query", "module_quant:paper:start"}
    assert permitted_for_mode("live", "create", user_perms) is False
    assert permitted_for_mode("live", "start", user_perms) is False
    assert permitted_for_mode("live", "delete", user_perms) is False


def test_wildcard_allows_all() -> None:
    """通配符权限放行所有模式。"""
    assert permitted_for_mode("live", "delete", {"*:*:*"}) is True
    assert permitted_for_mode("paper", "delete", {"*"}) is True
