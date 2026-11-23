"""账户管理菜单契约测试。

覆盖：
    1. 幂等补入菜单树包含「账户管理」目录与五个子页面
    2. 子页面 component_path / permission 与前端、后端路由一致
    3. 新库种子 sql/sys_menu.json 已含同一目录树，新库登录即可见
"""

import json
from pathlib import Path

from app.modules.quant.menu_init import QUANT_MENU_TREE

MENU_SEED = Path(__file__).resolve().parents[1] / "sql" / "sys_menu.json"

EXPECTED_PAGES = {
    "web3": ("module_account/web3/index", "module_quant:key:query"),
    "binance": ("module_account/binance/index", "module_quant:key:query"),
    "astock": ("module_account/astock/index", "module_quant_astock:key:query"),
    "stock": ("module_account/stock/index", "module_quant_astock:key:query"),
    "futures": ("module_account/futures/index", "module_quant_futures:key:query"),
}


def _account_directory(nodes):
    """在菜单节点列表中查找「账户管理」目录。"""
    for node in nodes:
        if node.get("route_path") == "/account":
            return node
    return None


def _assert_account_tree(directory) -> None:
    """校验账户管理目录及其五个子页面的关键字段。"""
    assert directory is not None, "未找到 /account 账户管理目录"
    assert directory["type"] == 1, "账户管理应为目录节点"
    children = {child["route_path"]: child for child in directory.get("_children", directory.get("children", []))}
    assert set(children) == set(EXPECTED_PAGES), f"子页面路径不符：{sorted(children)}"
    for key, (component, permission) in EXPECTED_PAGES.items():
        page = children[key]
        assert page["component_path"] == component, f"{key} 组件路径错误"
        assert page["permission"] == permission, f"{key} 权限码错误"
        assert page["type"] == 2, f"{key} 应为页面节点"
        assert page["route_name"] == f"Account{key.title()}", f"{key} 路由名错误"


def test_quant_menu_tree_has_account_directory() -> None:
    """幂等补入的菜单树应包含账户管理目录。"""
    _assert_account_tree(_account_directory(QUANT_MENU_TREE))


def test_seed_has_account_directory() -> None:
    """新库种子应包含同一套账户管理目录树。"""
    seed = json.loads(MENU_SEED.read_text(encoding="utf-8"))
    _assert_account_tree(_account_directory(seed))
