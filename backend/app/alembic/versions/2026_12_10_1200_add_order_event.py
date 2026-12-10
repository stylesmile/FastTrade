"""新增订单事件表

Revision ID: 3a9c21e7b840
Revises: c7e1a9b3d5f2
Create Date: 2026-12-10 12:00:00.000000

背景 | Background:
    被拒、执行异常、未成交、成交四类订单事件此前只存活在 last_result JSON，
    下一 tick 即被覆盖，无法审计追溯。新增独立事件表统一落库。
    Order events previously lived only in last_result JSON and were overwritten
    every tick; this table gives them a durable, auditable home.

说明 | Notes:
    新表不影响既有数据；索引覆盖高频查询字段（策略、事件类型、幂等单号）。
"""

from collections.abc import Sequence  # 导入类型标注 | Import typing for annotations

import sqlalchemy as sa  # 导入 SQLAlchemy | Import SQLAlchemy
from alembic import op  # 导入 alembic 操作句柄 | Import the alembic op handle

# revision identifiers, used by Alembic.
revision: str = "3a9c21e7b840"  # 本迁移版本 | This revision
down_revision: str | None = "c7e1a9b3d5f2"  # 上游版本（当前 head）| Parent revision (current head)
branch_labels: str | Sequence[str] | None = None  # 无分支标签 | No branch labels
depends_on: str | Sequence[str] | None = None  # 无额外依赖 | No extra dependencies

TABLE = "quant_web3_order_event"  # 目标表 | Target table


def upgrade() -> None:
    """创建订单事件表及其索引（与 ORM metadata 保持一致）。"""
    op.create_table(
        TABLE,
        sa.Column("strategy_id", sa.Integer(), nullable=False, comment="实时策略实例ID"),
        sa.Column("mode", sa.String(length=10), nullable=False, comment="运行模式：paper/live"),
        sa.Column("symbol", sa.String(length=40), nullable=False, comment="交易对"),
        sa.Column("event_type", sa.String(length=20), nullable=False, comment="事件类型：rejected/execution_error/unfilled/fill"),
        sa.Column("side", sa.String(length=20), nullable=True, comment="方向：buy/sell/sellshort/buycover"),
        sa.Column("qty", sa.Float(), nullable=True, comment="数量"),
        sa.Column("price", sa.Float(), nullable=True, comment="价格"),
        sa.Column("reason", sa.String(length=200), nullable=True, comment="原因/描述"),
        sa.Column("client_order_id", sa.String(length=64), nullable=True, comment="本系统幂等订单号"),
        sa.Column("exchange_order_id", sa.String(length=64), nullable=True, comment="交易所订单号"),
        sa.Column("event_time", sa.DateTime(), nullable=True, comment="事件时间"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quant_web3_order_event")),
        comment="量化订单事件表",
    )  # 建表结束 | End of create table
    with op.batch_alter_table(TABLE, schema=None) as batch_op:  # 索引单独建，兼容 SQLite | Create indexes via batch for SQLite compatibility
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_client_order_id"), ["client_order_id"], unique=False)  # 幂等单号 | Client order id
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_created_id"), ["created_id"], unique=False)  # 创建人 | Creator
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_created_time"), ["created_time"], unique=False)  # 创建时间 | Created time
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_deleted_id"), ["deleted_id"], unique=False)  # 删除人 | Deleter
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_event_type"), ["event_type"], unique=False)  # 事件类型 | Event type
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_id"), ["id"], unique=False)  # 主键索引 | Primary key index
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_is_deleted"), ["is_deleted"], unique=False)  # 软删标记 | Soft-delete flag
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_strategy_id"), ["strategy_id"], unique=False)  # 策略实例 | Strategy id
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_updated_id"), ["updated_id"], unique=False)  # 更新人 | Updater
        batch_op.create_index(batch_op.f("ix_quant_web3_order_event_uuid"), ["uuid"], unique=True)  # UUID 唯一索引 | Unique UUID index


def downgrade() -> None:
    """删除订单事件表（含索引）。"""
    with op.batch_alter_table(TABLE, schema=None) as batch_op:  # 先删索引 | Drop indexes first
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_uuid"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_updated_id"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_strategy_id"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_id"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_event_type"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_deleted_id"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_created_time"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_created_id"))
        batch_op.drop_index(batch_op.f("ix_quant_web3_order_event_client_order_id"))
    op.drop_table(TABLE)  # 删表 | Drop table
