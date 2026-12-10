"""真实交易权限 module_quant:live:real 必须在菜单树中可授予。

背景：后端 runtime/controller.py 定义 REAL_TRADING_PERMISSION = "module_quant:live:real"
并在 start/tick/flatten 真单时强制校验，但 menu_init.py 的 web3-量化实盘页从未挂该
按钮权限节点，sys_menu.json 种子同样缺失。后果：非超管角色无法通过 UI 被授予该权限，
启动 dry_run=False 实例必 403 —— 功能性死锁。

本测试锁定菜单树与新库种子都包含该权限节点。
"""

import json
from pathlib import Path

from app.modules.quant.menu_init import QUANT_MENU_TREE

MENU_SEED = Path(__file__).resolve().parents[1] / "sql" / "sys_menu.json"
REAL_PERM = "module_quant:live:real"


def _find_child(nodes: list, route_path: str) -> dict | None:
    """在节点列表中按 route_path 查找。"""
    for node in nodes:
        if node.get("route_path") == route_path:
            return node
    return None


def _permissions(node: dict) -> set[str]:
    """收集页面及其按钮子节点的全部权限码。"""
    perms = {node.get("permission")} if node.get("permission") else set()
    for child in node.get("_children", node.get("children", [])):
        if child.get("permission"):
            perms.add(child["permission"])
    return perms


def test_menu_init_live_page_has_real_permission() -> None:
    """menu_init 幂等补入的实盘页必须包含 live:real 按钮权限。"""
    web3 = _find_child(QUANT_MENU_TREE, "/web3-quant")
    assert web3 is not None, "未找到 web3-量化目录"
    live_page = _find_child(web3.get("_children", []), "live")
    assert live_page is not None, "未找到实盘页面"
    assert REAL_PERM in _permissions(live_page), "实盘页缺少 live:real 按钮权限节点，非超管无法授予真实交易权限"


def test_seed_menu_live_page_has_real_permission() -> None:
    """新库种子 sys_menu.json 的实盘页必须包含 live:real 按钮权限。"""
    data = json.loads(MENU_SEED.read_text(encoding="utf-8"))
    nodes = data if isinstance(data, list) else data.get("data", data.get("menus", []))
    web3 = _find_child(nodes, "/web3-quant")
    assert web3 is not None, "种子中未找到 web3-量化目录"
    live_page = _find_child(web3.get("children", web3.get("_children", [])), "live")
    assert live_page is not None, "种子中未找到实盘页面"
    assert REAL_PERM in _permissions(live_page), "种子实盘页缺少 live:real 按钮权限节点"
