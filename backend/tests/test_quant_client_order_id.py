"""幂等单号唯一性回归测试（实盘 #15）。

背景：clientOrderId 上限 36 字符，长 symbol + 含毫秒的 bar_ts 会把尾部序号 -{seq} 截掉，
导致同一根 K 线多次下单复用同一 clientOrderId → 交易所拒绝/覆盖，实盘少成交。
"""

from app.modules.quant.execution.api import StrategyAPI
from app.modules.quant.execution.base import AccountLedger


def _api(symbol: str, bar_ts: str) -> StrategyAPI:
    """构造带长 symbol/时间戳的 API。"""
    api = StrategyAPI(
        AccountLedger(10000.0),
        submit=lambda _o: True,
        bar_ts=bar_ts,
    )
    api.symbol = symbol  # symbol 是构造后注入的属性（与 runner 一致）
    return api


def test_client_id_unique_within_bar_for_long_fields() -> None:
    """长 symbol + 长时间戳下，同 bar 多次下单的 clientOrderId 必须唯一。"""
    api = _api("1000SHIBUSDT", "2026-11-26T12:34:56.789000+00:00")  # 长交易对 + 毫秒时间戳
    ids = []
    for _ in range(5):  # 同 bar 连续 5 笔
        api._seq += 1  # 模拟多笔下单递增序号
        ids.append(api._make_client_id("buy"))
    assert len(set(ids)) == len(ids), f"同 bar 多笔订单号必须唯一，实际：{ids}"
    assert all(len(i) <= 36 for i in ids), "不得超过币安 36 字符上限"


def test_client_id_keeps_prefix_and_suffix() -> None:
    """即便截断，也必须保留 ft- 前缀（对账识别）和尾部序号（幂等）。"""
    api = _api("BTCUSDT", "2026-11-26T12:34:56.789+00:00")
    api._seq = 7
    cid = api._make_client_id("sell")
    assert cid.startswith("ft-"), "必须保留 ft- 前缀供对账识别"
    assert cid.endswith("-7"), "必须保留尾部序号保证同 bar 唯一"
    assert len(cid) <= 36
