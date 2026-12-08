"""文件-DB 原子性：CSV 写入使用临时文件 + os.replace 原子替换。

避免 open("w") 原地截断导致进程中断留下半截 CSV。
临时文件使用非 .csv 后缀，避免被 list_local_csv_files 扫到。
"""

from app.modules.quant.data import service as data_service
from app.modules.quant_market import service as market_service


def test_web3_write_csv_is_atomic(tmp_path) -> None:
    """web3 _write_csv_rows 用 os.replace，不留 .csv 临时文件。"""
    p = tmp_path / "data.csv"
    p.write_text("old", encoding="utf-8")
    data_service._write_csv_rows(p, [
        {"date": "2024-01-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}
    ])
    assert p.read_text(encoding="utf-8").startswith("date,open,high,low,close,volume")
    assert list(tmp_path.glob("*.csv")) == [p], "不应残留临时 CSV"


def test_market_write_csv_is_atomic(tmp_path) -> None:
    """A股/期货 _write_csv 用 os.replace。"""
    p = tmp_path / "data.csv"
    market_service._write_csv(p, [
        {"date": "2024-01-01", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}
    ])
    assert p.read_text(encoding="utf-8").startswith("date,open,high,low,close,volume")
    assert list(tmp_path.glob("*.csv")) == [p]
