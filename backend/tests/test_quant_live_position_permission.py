"""验证实盘持仓额外权限节点可被角色授予（审计 M20 修残）。

菜单此前只给 live-position 页 position:query，但端点额外要 position:live，
且菜单树无该权限节点 → 非超管无法被授予 → 实盘持仓页 403，表现为"配了 key 不生效"。
"""

from app.modules.quant.menu_init import WEB3_MENU


def test_live_position_permission_node_grantable() -> None:
    """实盘持仓页下挂 position:live 按钮权限节点。"""
    children = WEB3_MENU.get("_children", [])  # web3 子页面 | Child pages
    live_page = next((p for p in children if p.get("route_path") == "live-position"), None)
    assert live_page is not None, "应有 live-position 页面节点"

    buttons = live_page.get("_children", [])  # 按钮权限 | Button permissions
    perms = {b.get("permission") for b in buttons}  # 权限集合 | Permission set
    assert "module_quant:position:live" in perms, f"实盘持仓权限节点缺失：{perms}"


def test_paper_position_does_not_require_live() -> None:
    """模拟盘持仓页不应被要求 position:live。"""
    children = WEB3_MENU.get("_children", [])
    paper_page = next((p for p in children if p.get("route_path") == "paper-position"), None)
    assert paper_page is not None
    perms = {b.get("permission") for b in paper_page.get("_children", [])}
    assert "module_quant:position:live" not in perms
