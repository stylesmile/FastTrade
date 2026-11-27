"""WebSocket 盘口订阅引用计数测试（G3）。

背景：bookTicker/depth5 是按 symbol 共享的，但 subscribe/unsubscribe 把它们
绑在 (symbol,interval) key 上。大周期实例同时订阅信号周期与 1m，任一周期退订
就会 UNSUBSCRIBE 盘口，导致其它周期的实例失去盘口（stale/拒开仓）。
修复：仅在某 symbol 的所有周期都退订后才取消盘口订阅。
"""

import pytest

from app.modules.quant.execution.stream import MarketStream


def _capture(ms: MarketStream) -> list[dict]:
    """替换 _send/_seed/_start，捕获所有 WS 控制帧，避免真实网络。"""
    messages: list[dict] = []

    async def fake_send(msg: dict) -> None:
        messages.append(msg)

    async def fake_seed(_key: tuple) -> None:
        return None

    async def fake_start() -> None:
        """跳过后台收包任务。"""
        return None

    ms._send = fake_send  # type: ignore[method-assign]
    ms._seed = fake_seed  # type: ignore[method-assign]
    ms.start = fake_start  # type: ignore[method-assign]
    ms._connected.set()  # 假装已连接 | Pretend connected
    return messages


@pytest.mark.asyncio
async def test_book_unsubscribed_only_after_all_intervals_gone() -> None:
    """多周期订阅时，退订一个周期不应取消盘口订阅。"""
    ms = MarketStream()
    messages = _capture(ms)
    await ms.subscribe("BTCUSDT", "1h")
    await ms.subscribe("BTCUSDT", "1m")
    await ms.unsubscribe("BTCUSDT", "1h")
    unsub_msgs = [m for m in messages if m.get("method") == "UNSUBSCRIBE"]
    assert unsub_msgs, "应有退订消息"
    for msg in unsub_msgs:
        params = msg.get("params", [])
        assert not any("bookTicker" in p or "depth5" in p for p in params), (
            "还有 1m 周期在用盘口，不应退订 bookTicker/depth5"
        )


@pytest.mark.asyncio
async def test_book_unsubscribed_after_last_interval_gone() -> None:
    """最后一个周期退订时才取消盘口订阅。"""
    ms = MarketStream()
    messages = _capture(ms)
    await ms.subscribe("ETHUSDT", "1h")
    await ms.unsubscribe("ETHUSDT", "1h")
    unsub_msgs = [m for m in messages if m.get("method") == "UNSUBSCRIBE"]
    assert unsub_msgs
    last = unsub_msgs[-1]
    assert any("bookTicker" in p for p in last.get("params", []))
    assert any("depth5" in p for p in last.get("params", []))
