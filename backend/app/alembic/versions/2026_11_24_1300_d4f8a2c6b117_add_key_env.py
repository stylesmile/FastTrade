"""密钥表增加使用环境字段（paper-模拟盘 / live-实盘）

Revision ID: d4f8a2c6b117
Revises: 3e9304a50320
Create Date: 2026-11-24 13:00:00.000000

背景 | Why:
    密钥此前只能靠 extra_config.env 的 JSON 约定区分模拟盘/实盘，用户不可见、易填错。
    增加显式 env 列后，新增/编辑密钥时可直接选择类型；存量行统一回填默认值 paper，
    运行时仍保留 extra_config.env 的退化匹配，保证旧数据行为不变。
    Keys used to be typed via the extra_config.env JSON convention, which was invisible and
    error-prone. The explicit env column makes the type a first-class choice in the UI; existing
    rows get the safe default paper, and runtime still falls back to extra_config.env.
"""

from collections.abc import Sequence  # 导入类型标注 | Import typing for annotations

import sqlalchemy as sa  # 导入 SQLAlchemy | Import SQLAlchemy
from alembic import op  # 导入 alembic 操作句柄 | Import the alembic op handle

# revision identifiers, used by Alembic.
revision: str = "d4f8a2c6b117"  # 本迁移版本 | This revision
down_revision: str | None = "3e9304a50320"  # 上游版本 | Parent revision
branch_labels: str | Sequence[str] | None = None  # 无分支标签 | No branch labels
depends_on: str | Sequence[str] | None = None  # 无额外依赖 | No extra dependencies


def upgrade() -> None:
    """新增 env 列（存量行默认 paper）| Add the env column, defaulting existing rows to paper."""
    with op.batch_alter_table("quant_exchange_key", schema=None) as batch_op:  # 批量改表（sqlite 友好）| Batch alter (sqlite friendly)
        batch_op.add_column(  # 新增使用环境列 | Add the environment column
            sa.Column("env", sa.String(length=16), nullable=False, server_default="paper", comment="使用环境：paper-模拟盘，live-实盘")
        )  # 列添加结束 | End of add_column


def downgrade() -> None:
    """删除 env 列 | Drop the env column."""
    with op.batch_alter_table("quant_exchange_key", schema=None) as batch_op:  # 批量改表 | Batch alter
        batch_op.drop_column("env")  # 删除使用环境列 | Drop the environment column
