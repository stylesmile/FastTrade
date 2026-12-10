"""订单事件表测试：TickResult 携带执行错误、事件摊平与原子落库。

红灯：本测试在 QuantOrderEventModel / TickResult.execution_errors /
_order_event_rows 实现之前应失败，确认功能缺失后再写实现转绿。
"""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace

import pytest

from app.modules.quant.execution import runner
from app.modules.quant.model import QuantOrderEventModel
from app.modules.quant.runtime import service as runtime_service


def _result() -> runner.TickResult:
    """构造带四类事件的 TickResult。"""
    return runner.TickResult(
        mode="paper",
        symbol="BTC/USDT",
        interval="1h",
        strategy="SmaCrossStrategy",
        price=100.0,
        equity=1000.0,
        cash=1000.0,
        position={},
        fills=[
            {
                "side": "buy",
                "qty": 2.0,
                "price": 100.0,
                "fee": 0.2,
                "pnl": None,
                "reason": "entry_long",
                "client_order_id": "ft-1",
                "order_id": "EX-1",
                "timestamp": "2024-01-01T01:00:00+00:00",
            }
        ],
        rejected=["订单被拒：余额不足"],
        execution_errors=["订单执行异常：ConnectionError"],
        unfilled=[{"side": "sell", "qty": 1.5, "reason": "depth"}],
        error="订单执行异常：ConnectionError",
    )


def test_tick_result_carries_execution_errors_and_compat_error() -> None:
    """TickResult 携带 execution_errors，同时 error 汇总保持兼容。"""
    result = _result()
    assert result.execution_errors == ["订单执行异常：ConnectionError"]
    assert result.error == "订单执行异常：ConnectionError"
    assert "execution_errors" in result.to_dict()
    assert result.to_dict()["execution_errors"] == result.execution_errors


def test_order_event_model_table_and_fields() -> None:
    """模型表名与字段符合约定。"""
    assert QuantOrderEventModel.__tablename__ == "quant_web3_order_event"
    columns = QuantOrderEventModel.__table__.columns
    for name in (
        "strategy_id",
        "mode",
        "symbol",
        "event_type",
        "side",
        "qty",
        "price",
        "reason",
        "client_order_id",
        "exchange_order_id",
        "event_time",
        "created_id",
    ):
        assert name in columns, f"缺少字段 {name}"
    assert columns["strategy_id"].index
    assert columns["event_type"].index
    assert columns["client_order_id"].index


def test_order_event_migration_structure() -> None:
    """迁移文件结构断言：head 链路正确、upgrade 建表与索引、downgrade 反向。"""
    from pathlib import Path

    path = Path(__file__).parent.parent / "app/alembic/versions/2026_12_10_1200_add_order_event.py"
    source = path.read_text(encoding="utf-8")
    assert 'down_revision: str | None = "c7e1a9b3d5f2"' in source  # 当前 head | Current head
    assert 'revision: str = "3a9c21e7b840"' in source  # 新 revision | New revision
    assert 'op.create_table(' in source and '"quant_web3_order_event"' in source  # 建表 | Create table
    assert 'ix_quant_web3_order_event_strategy_id' in source  # 策略索引 | Strategy index
    assert 'ix_quant_web3_order_event_event_type' in source  # 事件类型索引 | Event-type index
    assert 'ix_quant_web3_order_event_client_order_id' in source  # 幂等单号索引 | Client-order index
    assert 'def downgrade()' in source and 'op.drop_table(TABLE)' in source  # 反向回滚 | Downgrade
    # 零漂移：迁移创建的索引集合必须与 ORM metadata 完全一致（model 的 __table_args__ 为 dict，
    # 覆盖了 ModelMixin 的 status_deleted/created_deleted 组合索引，故不应出现这两个索引）
    expected = {index.name for index in QuantOrderEventModel.__table__.indexes}
    created = set(re.findall(r'create_index\(batch_op\.f\("([^"]+)"\)', source))
    dropped = set(re.findall(r'drop_index\(batch_op\.f\("([^"]+)"\)', source))
    assert created == expected, f"迁移索引与 ORM metadata 漂移：多出 {created - expected}，缺少 {expected - created}"
    assert dropped == created, "downgrade 未对称回滚全部索引"


def test_order_event_rows_cover_all_four_types() -> None:
    """四类事件摊平齐全，成交事件映射订单号，时间解析正确。"""
    result = _result()
    obj = SimpleNamespace(id=7, mode="paper", symbol="BTC/USDT", created_id=42)
    rows = runtime_service._order_event_rows(result, obj)
    types = [row.event_type for row in rows]
    assert types.count("rejected") == 1
    assert types.count("execution_error") == 1
    assert types.count("unfilled") == 1
    assert types.count("fill") == 1
    fill = next(row for row in rows if row.event_type == "fill")
    assert fill.client_order_id == "ft-1"
    assert fill.exchange_order_id == "EX-1"
    assert fill.qty == pytest.approx(2.0)
    assert fill.price == pytest.approx(100.0)
    assert fill.event_time is not None
    assert fill.event_time.isoformat() == "2024-01-01T01:00:00"
    assert all(row.strategy_id == 7 and row.created_id == 42 for row in rows)
    assert all(row.symbol == "BTC/USDT" and row.mode == "paper" for row in rows)


def test_run_strategy_tick_adds_order_event_rows(monkeypatch) -> None:
    """服务层把事件行加入同一会话，与成交流水同一次 commit。"""
    added: list = []
    result = _result()

    class _FakeDb:
        """极简异步会话替身。"""

        def __init__(self) -> None:
            self.commits = 0

        def add(self, row) -> None:
            added.append(row)

        async def commit(self) -> None:
            self.commits += 1

        async def refresh(self, obj) -> None:
            return None

        async def execute(self, *args, **kwargs):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))

    obj = SimpleNamespace(
        id=7,
        mode="paper",
        symbol="BTC/USDT",
        interval="1h",
        strategy_name="SmaCrossStrategy",
        status=1,
        is_deleted=False,
        account={},
        last_result={},
        last_error=None,
        last_tick_time=None,
        last_risk_time=None,
        leverage=1.0,
        created_id=42,
        fee_rate=0.001,
        slippage=0.0,
        dry_run=True,
        api_key=None,
        api_secret=None,
        max_price_deviation=None,
        allow_short=True,
    )

    class _FakeExecutor:
        """提供 snapshot 的执行器替身。"""

        def snapshot(self, *, price: float) -> dict:
            return {"long_qty": 0.0, "short_qty": 0.0}

    async def fake_run_tick(**kwargs):
        return result

    monkeypatch.setattr(runtime_service, "run_tick", fake_run_tick)
    monkeypatch.setattr(runtime_service, "_build_executor", lambda *a, **k: _FakeExecutor())
    monkeypatch.setattr(runtime_service, "list_trade_records", lambda *a, **k: asyncio.sleep(0, result=[]))
    monkeypatch.setattr(runtime_service, "_claim_tick", lambda *a, **k: asyncio.sleep(0, result=(obj, True)))

    db = _FakeDb()
    asyncio.run(runtime_service.run_strategy_tick(7, db=db, candles=[], force=True))

    events = [row for row in added if isinstance(row, QuantOrderEventModel)]
    assert len(events) == 4, f"应落库 4 条事件，实际 {len(events)}"
    assert db.commits >= 1
