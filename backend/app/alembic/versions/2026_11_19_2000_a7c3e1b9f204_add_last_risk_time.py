"""实时策略增加风控心跳时间字段。

Revision ID: a7c3e1b9f204
Revises: c5d18e2f7a40
Create Date: 2026-11-19 20:00:00.000000

背景 | Background:
    1 分钟风控心跳此前只在进程内字典里节流，多副本部署时各副本互不可见，会各自判定
    一次止损并重复发出平仓单。把心跳时间落库后，``SELECT ... FOR UPDATE`` 内的判断
    对所有副本一致，避免重复平仓。
    The one-minute risk heartbeat was throttled in a process-local dict, so replicas could not
    see each other and each would evaluate (and send) the same stop exit. Persisting the
    heartbeat time makes the check inside ``SELECT ... FOR UPDATE`` consistent across replicas.

影响 | Impact:
    - quant_web3_live_strategy.last_risk_time：历史实例为 NULL，表示"从未跑过心跳"，
      下一次心跳会立即执行并写入时间，行为与升级前一致（升级前进程启动后同样是立即执行）。
    Existing rows get NULL, meaning "no heartbeat yet": the next heartbeat runs immediately and
    then persists, matching the pre-upgrade behaviour where a fresh process also ran at once.
"""

from collections.abc import Sequence  # 导入类型标注 | Import typing helpers

import sqlalchemy as sa  # 导入 SQLAlchemy 类型 | Import SQLAlchemy types
from alembic import op  # 导入迁移操作对象 | Import Alembic operations

# revision identifiers, used by Alembic.
revision: str = "a7c3e1b9f204"
down_revision: str | None = "c5d18e2f7a40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIVE_TABLE = "quant_web3_live_strategy"


def upgrade() -> None:
    """增加风控心跳时间列（可空，历史实例为 NULL）。"""
    op.add_column(
        LIVE_TABLE,
        sa.Column(
            "last_risk_time",
            sa.DateTime(),
            nullable=True,
            comment="最近风控心跳时间",
        ),
    )


def downgrade() -> None:
    """移除风控心跳时间列（降级后心跳退回进程内节流）。"""
    op.drop_column(LIVE_TABLE, "last_risk_time")
