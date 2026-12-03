"""量化数据写入接口必须使用无外层事务的会话（回归测试）。

背景：download/import 的 service 内部会自行 commit + refresh（upsert_dataset /
import_dataset）。若 controller 注入 db_getter（带 session.begin()），内部 commit
会关闭外层事务，随后的 refresh 抛 InvalidRequestError: Can't operate on closed
transaction inside context manager，前端表现为「数据库操作失败」。
"""

import inspect

from app.core.dependencies import db_getter, db_getter_autocommit
from app.modules.quant.data import controller as data_controller
from app.modules.quant_market import controller as market_controller


def _injected_db_dependency(func) -> object:
    """取控制器 db 参数实际注入的会话依赖函数（Annotated[..., Depends(...)]）。"""
    annotation = inspect.signature(func).parameters["db"].annotation
    deps = [meta for meta in getattr(annotation, "__metadata__", ()) if hasattr(meta, "dependency")]
    assert deps, f"{func.__name__} 的 db 参数应以 Depends 注入"
    return deps[0].dependency


def test_web3_download_uses_autocommit_session() -> None:
    """下载接口内部 commit+refresh，禁止带外层 begin() 的会话。"""
    dep = _injected_db_dependency(data_controller.download_quant_data_controller)
    assert dep is db_getter_autocommit, "download 必须使用 db_getter_autocommit，否则 refresh 会撞已关闭事务"
    assert dep is not db_getter


def test_web3_import_uses_autocommit_session() -> None:
    """导入接口同样走 upsert_dataset 的 commit+refresh，必须无外层事务。"""
    dep = _injected_db_dependency(data_controller.import_quant_data_controller)
    assert dep is db_getter_autocommit, "import 必须使用 db_getter_autocommit"
    assert dep is not db_getter


def test_web3_read_endpoints_keep_transactional_session() -> None:
    """只读查询仍用 db_getter，避免不必要的会话模式变更。"""
    for func in (
        data_controller.list_quant_datasets_controller,
        data_controller.get_quant_dataset_controller,
        data_controller.get_quant_candles_controller,
    ):
        assert _injected_db_dependency(func) is db_getter


def test_market_router_import_uses_autocommit_session() -> None:
    """A股/期货工厂路由的导入接口同样 commit+refresh，必须无外层事务。"""
    # 工厂内定义的闭包需通过路由 get_dependencies 或直接检查源码约定；
    # 这里取实际注册的路由依赖断言。
    router = market_controller.AStockRouter
    import_route = next(r for r in router.routes if getattr(r, "path", "") == "/import")
    # 路由级依赖不含 db（db 在端点签名），退而校验端点源码使用 autocommit 语义
    assert "db_getter_autocommit" in inspect.getsource(import_route.endpoint)
