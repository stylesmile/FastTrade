"""paper 用户外层权限放行测试（G9）。

外层 Security 此前只要求 module_quant:live:*，仅持有 paper:* 的用户在依赖注入
阶段就被拒，handler 内的 paper 兼容逻辑永远走不到。修复：外层同时接受两者。
"""

from app.modules.quant.runtime.controller import _perms


def test_outer_perms_include_both_prefixes() -> None:
    """外层权限同时包含 live 与 paper 前缀（OR 语义任一命中即放行）。"""
    perms = _perms("create")
    assert "module_quant:live:create" in perms
    assert "module_quant:paper:create" in perms


def test_all_actions_covered() -> None:
    """所有端点动作都生成双前缀权限。"""
    for action in ("create", "query", "update", "start", "run", "delete"):
        perms = _perms(action)
        assert len(perms) == 2
        assert all(p.endswith(action) for p in perms)
