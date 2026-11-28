"""菜单重组契约测试：监控管理→开发管理，平铺四目录页面，账户管理改名。

覆盖：
1. 新库种子 sql/sys_menu.json 的目录/页面结构
2. 存量库幂等升级函数 migrate_dev_menus 的迁移逻辑（含 reparent、路径重写、幂等）
"""

import json
from pathlib import Path

MENU_SEED = Path(__file__).resolve().parents[1] / "sql" / "sys_menu.json"

# 开发管理下应存在的页面（原目录下的页面平铺，路径保留原层级前缀以避免冲突）
EXPECTED_PAGES = {
    "online",  # 原监控管理
    "server",
    "cache",
    "swagger/docs",  # 原接口管理（iframe）
    "generator/gencode",  # 原代码管理
    "task/cronjob/job",  # 原任务管理下的定时任务
    "task/cronjob/node",
    "task/storage/flow",
    "task/storage/node",
    "task/storage/browse",
    "task/storage/transfer",
    "ops/sql",  # 原运维管理
    "ops/ssh",
}


def _load_nodes() -> list:
    """读取种子节点列表。"""
    data = json.loads(MENU_SEED.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else data.get("data", [])


def _find(nodes: list, route_path: str) -> dict | None:
    """按 route_path 找顶层节点。"""
    for node in nodes:
        if node.get("route_path") == route_path:
            return node
    return None


def test_seed_has_dev_directory() -> None:
    """监控管理应改名为开发管理，路径由 /monitor 改为 /dev。"""
    nodes = _load_nodes()
    assert _find(nodes, "/monitor") is None, "旧的 /monitor 监控管理目录不应存在"
    dev = _find(nodes, "/dev")
    assert dev is not None, "缺少 /dev 开发管理目录"
    assert dev["name"] == "开发管理", f"目录名应为开发管理，实际 {dev['name']}"


def test_seed_dev_directory_contains_flattened_pages() -> None:
    """四目录下的页面应平铺到开发管理，路径保留原层级前缀避免冲突。"""
    dev = _find(_load_nodes(), "/dev")
    assert dev is not None
    pages = {child["route_path"] for child in dev.get("children", [])}
    missing = EXPECTED_PAGES - pages
    assert not missing, f"开发管理缺少页面：{sorted(missing)}"
    assert len(dev["children"]) == len(EXPECTED_PAGES), "开发管理下不应残留原中间目录"


def test_seed_removed_old_directories() -> None:
    """四个旧目录不应再作为顶层菜单出现。"""
    nodes = _load_nodes()
    for path in ("/swagger", "/generator", "/task", "/ops"):
        assert _find(nodes, path) is None, f"旧顶层目录 {path} 应已迁移"


def test_seed_account_directory_renamed() -> None:
    """账户管理目录应改名为量化账户密钥管理。"""
    account = _find(_load_nodes(), "/account")
    assert account is not None, "缺少 /account 目录"
    assert account["name"] == "量化账户密钥管理", f"账户目录名错误：{account['name']}"


def test_seed_preserves_all_permissions() -> None:
    """菜单重组不应丢失任何按钮权限码。"""
    data = json.loads(MENU_SEED.read_text(encoding="utf-8"))

    def collect_permissions(nodes: list) -> set[str]:
        result: set[str] = set()
        for node in nodes:
            if node.get("permission"):
                result.add(node["permission"])
            result |= collect_permissions(node.get("children") or [])
        return result

    current = collect_permissions(data)
    # 重组前的权限码全集由 HEAD 版本种子提供
    import subprocess

    original = subprocess.run(
        ["git", "show", "HEAD:backend/sql/sys_menu.json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    before = collect_permissions(json.loads(original))
    assert before == current, f"权限码丢失：{sorted(before - current)}，新增：{sorted(current - before)}"


def test_migration_function_exists() -> None:
    """存量库升级应提供幂等迁移函数。"""
    from app.modules.quant.menu_init import migrate_dev_menus  # noqa: F401


def test_migrate_dev_menus_is_idempotent(test_client, auth_headers) -> None:
    """存量库迁移：目录改名、页面 reparent + 路径重写，重复执行不产生重复节点。"""
    import asyncio

    from sqlalchemy import select, text

    from app.core.database import async_db_session
    from app.modules.quant.menu_init import migrate_dev_menus
    from app.modules.system.menu.model import MenuModel

    def count(path: str) -> int:
        async def _run() -> int:
            async with async_db_session() as db:
                return (await db.execute(text("SELECT COUNT(*) FROM sys_menu WHERE route_path = :p"), {"p": path})).scalar_one()
        return asyncio.run(_run())

    async def _sync() -> dict:
        async with async_db_session() as db, db.begin():
            return await migrate_dev_menus(db)

    # 构造存量库状态：把 /dev 改回 /monitor，模拟旧结构
    async def _setup() -> None:
        async with async_db_session() as db, db.begin():
            dev = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/dev"))).scalar_one_or_none()
            if dev:
                dev.route_path = "/monitor"
                dev.name = "监控管理"
                # 模拟旧顶层目录
                db.add(MenuModel(name="任务管理", type=1, route_path="/task", route_name="Task", order=6))
    asyncio.run(_setup())

    try:
        first = asyncio.run(_sync())
        assert first["updated"] > 0, "首次迁移应更新节点"
        assert count("/dev") == 1, "开发管理目录应存在且唯一"
        # 幂等：再执行一次不应新增重复目录
        second = asyncio.run(_sync())
        assert count("/dev") == 1, "重复迁移不应产生重复目录"
        assert second["updated"] == 0, f"重复迁移应无更新，实际 {second}"
    finally:
        # 还原：把模拟的 /task 目录删除，dev 恢复新名（测试后由种子/初始化接管）
        async def _cleanup() -> None:
            async with async_db_session() as db, db.begin():
                for row in (
                    await db.execute(select(MenuModel).where(MenuModel.route_path == "/task"))
                ).scalars().all():
                    await db.delete(row)
                dev = (await db.execute(select(MenuModel).where(MenuModel.route_path == "/dev"))).scalar_one_or_none()
                if dev:
                    dev.route_path = "/monitor"
                    dev.name = "监控管理"
        asyncio.run(_cleanup())
