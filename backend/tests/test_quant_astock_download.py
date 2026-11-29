"""A股命令行下载器测试：代码→secid、周期→klt、东方财富响应解析。

背景：A股市场此前只有 CSV 导入，无下载器与 CLI 下载命令。
本测试锁定新增下载器的纯函数契约（不依赖网络）。
"""

from app.modules.quant_market.download import interval_to_klt, parse_kline_response, to_secid


def test_to_secid_shanghai() -> None:
    """沪市代码前缀 1。"""
    assert to_secid("600519.SH") == "1.600519"
    assert to_secid("601318.SS") == "1.601318"


def test_to_secid_shenzhen() -> None:
    """深市代码前缀 0。"""
    assert to_secid("000001.SZ") == "0.000001"
    assert to_secid("300750.SZ") == "0.300750"


def test_to_secid_invalid() -> None:
    """非法代码抛 ValueError。"""
    import pytest

    with pytest.raises(ValueError):
        to_secid("not-a-code")


def test_interval_to_klt() -> None:
    """周期映射到东方财富 klt。"""
    assert interval_to_klt("1d") == 101
    assert interval_to_klt("1w") == 102
    assert interval_to_klt("1M") == 103
    assert interval_to_klt("1h") == 60
    assert interval_to_klt("15m") == 15


def test_parse_kline_response() -> None:
    """东方财富 klines 解析为标准 OHLCV（注意 f53=收盘、f54=最高、f55=最低的顺序）。"""
    payload = {
        "data": {
            "code": "600519",
            "klines": [
                "2024-01-02,1580.66,1550.67,1583.85,1543.76,32156,5440082548.00,2.52",
                "2024-01-03,1546.77,1559.66,1560.88,1541.99,20229,3411000000.00,1.21",
            ],
        }
    }
    rows = parse_kline_response(payload)
    assert len(rows) == 2
    first = rows[0]
    # 东方财富字段序：date,open,close,high,low,volume,...
    assert first["date"] == "2024-01-02"
    assert first["open"] == 1580.66
    assert first["close"] == 1550.67
    assert first["high"] == 1583.85
    assert first["low"] == 1543.76
    assert first["volume"] == 32156.0


def test_parse_kline_response_empty() -> None:
    """空数据返回空列表。"""
    assert parse_kline_response({"data": None}) == []
    assert parse_kline_response({}) == []
