"""「行情」菜单目录契约测试。

覆盖：
    1. 幂等补入菜单树包含「行情」目录与「AI 分析」页面
    2. 页面 component_path / permission 与前端、后端路由一致
    3. 新库种子 sql/sys_menu.json 已含同一目录树，新库登录即可见
"""

import json
from pathlib import Path

from app.modules.quant.menu_init import QUANT_MENU_TREE

MENU_SEED = Path(__file__).resolve().parents[1] / "sql" / "sys_menu.json"

# 期望的 AI 分析页面关键字段：组件路径、权限码 | Expected page fields: component path and permission
EXPECTED_COMPONENT = "module_market/ai-analysis/index"
EXPECTED_PERMISSION = "module_market:ai:query"
# AI API 密钥管理页：组件路径与页面权限（复用行情域 ai:query，避免引入无 controller 支撑的新权限码）
EXPECTED_KEY_COMPONENT = "module_market/ai-key/index"


def _market_directory(nodes):
    """在菜单节点列表中查找「行情」目录 | Find the Market directory among menu nodes."""
    for node in nodes:
        if node.get("route_path") == "/market":
            return node
    return None


def _assert_market_tree(directory) -> None:
    """校验「行情」目录及其「AI 分析」页面的关键字段 | Validate the Market directory and its AI Analysis page."""
    assert directory is not None, "未找到 /market 行情目录"
    assert directory["type"] == 1, "行情应为目录节点"
    children = {child["route_path"]: child for child in directory.get("_children", directory.get("children", []))}
    assert "ai-analysis" in children, f"行情目录下应有 ai-analysis 页面，实际：{sorted(children)}"
    page = children["ai-analysis"]
    assert page["component_path"] == EXPECTED_COMPONENT, f"AI 分析组件路径错误：{page['component_path']}"
    assert page["permission"] == EXPECTED_PERMISSION, f"AI 分析权限码错误：{page['permission']}"
    assert page["type"] == 2, "AI 分析应为页面节点"
    assert "ai-key" in children, f"行情目录下应有 ai-key（AI API 密钥管理）页面，实际：{sorted(children)}"
    key_page = children["ai-key"]
    assert key_page["component_path"] == EXPECTED_KEY_COMPONENT, f"AI 密钥管理组件路径错误：{key_page['component_path']}"
    assert key_page["permission"] == EXPECTED_PERMISSION, f"AI 密钥管理页权限码应复用行情域 ai:query：{key_page['permission']}"
    assert key_page["type"] == 2, "AI 密钥管理应为页面节点"
    # web3 子目录：三个新闻页面（web3 / BTC / ETH）
    assert "web3" in children, f"行情目录下应有 web3 子目录，实际：{sorted(children)}"
    web3 = children["web3"]
    assert web3["type"] == 1, "web3 应为目录节点"
    news_pages = {child["route_path"]: child for child in web3.get("_children", web3.get("children", []))}
    assert set(news_pages) == {"news", "btc-news", "eth-news"}, f"web3 下应有三个新闻页，实际：{sorted(news_pages)}"
    for route, component in (
        ("news", "module_market/web3/news/index"),
        ("btc-news", "module_market/web3/btc-news/index"),
        ("eth-news", "module_market/web3/eth-news/index"),
    ):
        page = news_pages[route]
        assert page["component_path"] == component, f"{route} 组件路径错误：{page['component_path']}"
        assert page["permission"] == EXPECTED_PERMISSION, f"{route} 权限码应复用 module_market:ai:query"
        assert page["type"] == 2, f"{route} 应为页面节点"


def test_quant_menu_tree_has_market_directory() -> None:
    """幂等补入的菜单树应包含「行情」目录与「AI 分析」页面。"""
    _assert_market_tree(_market_directory(QUANT_MENU_TREE))


def test_seed_has_market_directory() -> None:
    """新库种子应包含同一套「行情」目录树。"""
    seed = json.loads(MENU_SEED.read_text(encoding="utf-8"))
    _assert_market_tree(_market_directory(seed))


def test_ensure_quant_menus_populates_market_directory(test_client, auth_headers) -> None:
    """对已有数据的库执行幂等同步后，「行情」目录与「AI 分析」页应落库且不重复。"""
    import asyncio

    from sqlalchemy import select, text

    from app.core.database import async_db_session
    from app.modules.quant.menu_init import ensure_quant_menus
    from app.modules.system.menu.model import MenuModel

    def count_market_rows() -> int:
        async def _run() -> int:
            async with async_db_session() as db:
                return (await db.execute(text("SELECT COUNT(*) FROM sys_menu WHERE route_path = '/market'"))).scalar_one()
        return asyncio.run(_run())

    async def _sync() -> None:
        async with async_db_session() as db, db.begin():
            await ensure_quant_menus(db)

    async def _remove() -> None:
        async with async_db_session() as db, db.begin():
            rows = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/market"))).scalars().all()
            for row in rows:
                await db.delete(row)
    asyncio.run(_remove())

    try:
        assert count_market_rows() == 0, "前置条件：行情目录应已被移除"
        asyncio.run(_sync())
        assert count_market_rows() == 1, "幂等同步后行情目录应落库"
        asyncio.run(_sync())
        assert count_market_rows() == 1, "重复同步不应产生重复目录"
    finally:
        asyncio.run(_remove())
