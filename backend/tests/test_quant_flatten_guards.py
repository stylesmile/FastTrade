"""一键平仓价格新鲜度与幂等单号测试（G10）。

背景：flatten 取 last_result.price（可能陈旧）直接下市价单，且平仓单 client_order_id 为空，
超时重试会重复平仓。修复：价格超过阈值视为陈旧拒单；平仓单带稳定幂等号。
"""

from datetime import UTC, datetime

from app.modules.quant.runtime.service import flatten_price_is_fresh, make_flatten_client_id


def test_stale_price_rejected() -> None:
    """超过阈值的陈旧价格不可用于一键平仓。"""
    now = datetime(2024, 1, 1, 0, 10, tzinfo=UTC)
    old = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    assert flatten_price_is_fresh(old, now=now, max_age_seconds=300) is False


def test_fresh_price_accepted() -> None:
    """新鲜价格可用。"""
    now = datetime(2024, 1, 1, 0, 1, tzinfo=UTC)
    recent = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    assert flatten_price_is_fresh(recent, now=now, max_age_seconds=300) is True


def test_missing_price_time_rejected() -> None:
    """无时间信息时保守拒绝（无法判断新鲜度）。"""
    assert flatten_price_is_fresh(None, now=datetime(2024, 1, 1, tzinfo=UTC)) is False


def test_flatten_client_id_stable_and_unique() -> None:
    """幂等号按实例+方向稳定，带 ft- 前缀供对账识别，长度合规。"""
    id1 = make_flatten_client_id(7, "sell")
    id2 = make_flatten_client_id(7, "sell")
    id3 = make_flatten_client_id(7, "buycover")
    assert id1 == id2, "同一实例同一方向应稳定（重试幂等）"
    assert id1 != id3, "不同方向应不同"
    assert id1.startswith("ft-")
    assert len(id1) <= 36
