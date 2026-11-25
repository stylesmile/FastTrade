"""成交流水补订单标识（审计 M17）

Revision ID: c7e1a9b3d5f2
Revises: b9d4f7a2c1e8
Create Date: 2026-11-25 20:40:00.000000

背景 | Background:
    成交流水此前只有方向/数量/价格/手续费，没有订单标识，导致：
    ① 无法把 DB 流水与币安订单逐一核对；
    ② 下单失败、深度不足、部分成交等事件只活在 last_result JSON 里，下一 tick 即被覆盖。
    Trade records carried no order identifiers, so rows could not be reconciled against
    exchange orders, and failure/shortfall events only lived in the last_result JSON.

说明 | Notes:
    新增两个可空列，对历史数据无破坏（旧行为 NULL）：
    - client_order_id：本系统幂等订单号（ft- 前缀，见 StrategyAPI._make_client_id）
    - exchange_order_id：交易所返回的 orderId
    Two nullable columns; historical rows stay NULL.
"""

from collections.abc import Sequence  # 导入类型标注 | Import typing for annotations

import sqlalchemy as sa  # 导入 SQLAlchemy | Import SQLAlchemy
from alembic import op  # 导入 alembic 操作句柄 | Import the alembic op handle

# revision identifiers, used by Alembic.
revision: str = "c7e1a9b3d5f2"  # 本迁移版本 | This revision
down_revision: str | None = "b9d4f7a2c1e8"  # 上游版本 | Parent revision
branch_labels: str | Sequence[str] | None = None  # 无分支标签 | No branch labels
depends_on: str | Sequence[str] | None = None  # 无额外依赖 | No extra dependencies

TABLE = "quant_web3_trade_record"  # 目标表 | Target table


def upgrade() -> None:
    """为成交流水补充订单标识列。"""
    op.add_column(TABLE, sa.Column("client_order_id", sa.String(length=64), nullable=True, comment="本系统幂等订单号"))  # 幂等单号 | Idempotent client order id
    op.add_column(TABLE, sa.Column("exchange_order_id", sa.String(length=64), nullable=True, comment="交易所订单号"))  # 交易所单号 | Exchange order id
    op.create_index("ix_quant_web3_trade_record_client_order_id", TABLE, ["client_order_id"])  # 便于按单号核对 | Index for reconciliation lookups


def downgrade() -> None:
    """回滚订单标识列。"""
    op.drop_index("ix_quant_web3_trade_record_client_order_id", table_name=TABLE)  # 删除索引 | Drop the index
    op.drop_column(TABLE, "exchange_order_id")  # 删除交易所单号 | Drop the exchange id
    op.drop_column(TABLE, "client_order_id")  # 删除幂等单号 | Drop the client id
