"""新增行情自选股表 market_watchlist

Revision ID: b9d4f7a2c1e8
Revises: d4f8a2c6b117
Create Date: 2026-11-24 15:00:00.000000

背景 | Background:
    「行情 > AI 分析」页面需要用户的自选股列表（添加 / 删除 / 列表）。
    自选股按 user_id 隔离，同用户同市场同代码唯一（重复添加幂等）。
    The Market > AI Analysis page needs a per-user watchlist. Rows are isolated
    by user_id and unique per user/market/symbol so repeated adds are idempotent.

说明 | Notes:
    列定义与 app.modules.market.model.MarketWatchlistModel 严格一致（含注释与
    server_default 策略），避免 dev 自动迁移检出漂移。
    Columns mirror the model exactly (including comments) so dev autogenerate
    detects zero drift.
"""

from collections.abc import Sequence  # 导入类型标注 | Import typing for annotations

import sqlalchemy as sa  # 导入 SQLAlchemy | Import SQLAlchemy
from alembic import op  # 导入 alembic 操作句柄 | Import the alembic op handle

# revision identifiers, used by Alembic.
revision: str = "b9d4f7a2c1e8"  # 本迁移版本 | This revision
down_revision: str | None = "d4f8a2c6b117"  # 上游版本 | Parent revision
branch_labels: str | Sequence[str] | None = None  # 无分支标签 | No branch labels
depends_on: str | Sequence[str] | None = None  # 无额外依赖 | No extra dependencies


def upgrade() -> None:
    """创建 market_watchlist 表及其索引 | Create the market_watchlist table and indexes."""
    op.create_table(  # 建表 | Create the table
        "market_watchlist",  # 表名 | Table name
        sa.Column("user_id", sa.Integer(), nullable=False, comment="所属用户ID"),  # 所属用户 | Owning user
        sa.Column("market", sa.String(length=16), nullable=False, comment="市场：us_stock/crypto/forex/futures/hk_stock/astock"),  # 市场 | Market
        sa.Column("symbol", sa.String(length=64), nullable=False, comment="标的代码，如 BTC/USDT、AAPL、EURUSD"),  # 标的代码 | Symbol
        sa.Column("name", sa.String(length=150), nullable=False, comment="标的显示名，如 Bitcoin"),  # 显示名 | Display name
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),  # 主键 | ID
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),  # UUID | UUID
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),  # 软删标志 | Soft-delete flag
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),  # 创建时间 | Created at
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),  # 更新时间 | Updated at
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),  # 删除时间 | Deleted at
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),  # 创建人 | Creator
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),  # 更新人 | Updater
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),  # 删除人 | Deleter
        sa.PrimaryKeyConstraint("id", name=op.f("pk_market_watchlist")),  # 主键约束 | Primary key
        sa.UniqueConstraint("user_id", "market", "symbol", name="uq_market_watchlist_user_market_symbol"),  # 同用户同市场同代码唯一 | Unique per user/market/symbol
    )  # 建表结束 | End of create_table
    with op.batch_alter_table("market_watchlist", schema=None) as batch_op:  # 批量建索引（sqlite 友好）| Batch-create indexes (sqlite friendly)
        batch_op.create_index(batch_op.f("ix_market_watchlist_created_id"), ["created_id"], unique=False)  # 创建人索引 | Creator index
        batch_op.create_index(batch_op.f("ix_market_watchlist_created_time"), ["created_time"], unique=False)  # 创建时间索引 | Created-at index
        batch_op.create_index(batch_op.f("ix_market_watchlist_deleted_id"), ["deleted_id"], unique=False)  # 删除人索引 | Deleter index
        batch_op.create_index(batch_op.f("ix_market_watchlist_id"), ["id"], unique=False)  # 主键索引 | ID index
        batch_op.create_index(batch_op.f("ix_market_watchlist_is_deleted"), ["is_deleted"], unique=False)  # 软删标志索引 | Soft-delete index
        batch_op.create_index("ix_market_watchlist_user", ["user_id"], unique=False)  # 按用户查询索引 | Per-user query index
        batch_op.create_index(batch_op.f("ix_market_watchlist_updated_id"), ["updated_id"], unique=False)  # 更新人索引 | Updater index
        batch_op.create_index(batch_op.f("ix_market_watchlist_uuid"), ["uuid"], unique=True)  # UUID 唯一索引 | Unique UUID index


def downgrade() -> None:
    """删除 market_watchlist 表 | Drop the market_watchlist table."""
    with op.batch_alter_table("market_watchlist", schema=None) as batch_op:  # 批量删索引 | Batch-drop indexes
        batch_op.drop_index(batch_op.f("ix_market_watchlist_uuid"))  # UUID 索引 | UUID index
        batch_op.drop_index(batch_op.f("ix_market_watchlist_updated_id"))  # 更新人索引 | Updater index
        batch_op.drop_index("ix_market_watchlist_user")  # 用户索引 | User index
        batch_op.drop_index(batch_op.f("ix_market_watchlist_is_deleted"))  # 软删标志索引 | Soft-delete index
        batch_op.drop_index(batch_op.f("ix_market_watchlist_id"))  # 主键索引 | ID index
        batch_op.drop_index(batch_op.f("ix_market_watchlist_deleted_id"))  # 删除人索引 | Deleter index
        batch_op.drop_index(batch_op.f("ix_market_watchlist_created_time"))  # 创建时间索引 | Created-at index
        batch_op.drop_index(batch_op.f("ix_market_watchlist_created_id"))  # 创建人索引 | Creator index
    op.drop_table("market_watchlist")  # 删表 | Drop the table
