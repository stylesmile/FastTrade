"""CSV 导入路径安全与现货/合约串台测试。

背景：import_dataset 把 source/symbol/interval 直接拼进写入路径，无白名单校验，
构造 source='../../../evil' 可写到允许目录外；且 target_path 不含 market，
同一 symbol+interval 的现货与合约数据合并进同一文件（串台）。
"""

from app.modules.quant.data.service import _import_target_path
from app.modules.quant.schema import QuantDataImportSchema


def _params(**kwargs) -> QuantDataImportSchema:
    base = {"file_path": "user_data/data/binance/BTCUSDT_1h.csv", "symbol": "BTC/USDT", "interval": "1h"}
    base.update(kwargs)
    return QuantDataImportSchema(**base)


def test_import_target_path_stays_inside_data_dir() -> None:
    """含路径分隔符的 source 不应逃出数据目录。"""
    params = _params(source="../../../etc/passwd")
    path = _import_target_path(params)
    # 路径必须是数据目录下的普通文件，不能包含 .. 转义
    assert ".." not in path.parts
    assert path.name.endswith(".csv")


def test_import_target_separates_spot_and_futures() -> None:
    """现货与合约的同 symbol/interval 应写入不同文件，避免串台。"""
    spot = _import_target_path(_params(market="spot"))
    futures = _import_target_path(_params(market="futures"))
    assert spot != futures  # 不同市场不同路径


def test_import_target_normalizes_symbol() -> None:
    """symbol 中的 / 与 _ 应被清理，避免生成子目录或异常文件名。"""
    path = _import_target_path(_params(symbol="BTC/USDT"))
    assert "/" not in path.name
    assert path.name.endswith(".csv")
