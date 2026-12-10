"""实时策略实例服务：模拟盘/实盘的创建、启停、tick 驱动与持久化。

目的 | Purpose:
    本模块实现实时（live）策略实例的完整服务层：实例的创建、更新、查询、删除，
    单实例 tick 的驱动与结果落库，以及进程内调度器 :class:`RuntimeManager` 对
    所有运行中实例的统一轮询。
    This module implements the full service layer for live strategy instances:
    creation, update, query and deletion of instances; driving a single tick and
    persisting its results; and in-process scheduling of all running instances
    via :class:`RuntimeManager`.

    模拟盘与实盘共用同一套策略与执行层，仅执行器不同：
    Paper and live modes share the same strategy and execution layers; only the
    executor differs:
    - paper：PaperExecutor 本地虚拟撮合；| paper: PaperExecutor local virtual matching.
    - live：LiveExecutor 视 dry_run 决定是否真实下单。| live: LiveExecutor places real orders depending on dry_run.

    所有实例由进程内 :class:`RuntimeManager` 统一轮询驱动；实例状态（账本、
    最近结果、错误）持久化到数据库，服务重启后可恢复运行状态。
    All instances are driven by the in-process :class:`RuntimeManager` poller;
    instance state (ledger, latest result, errors) is persisted to the database
    so running state can be restored after a service restart.

主要流程 | Main flow:
    创建实例 -> 启动任务 -> 调度器按周期调用 ``run_strategy_tick`` -> 结果落库。
    Create instance -> start task -> scheduler calls ``run_strategy_tick`` by
    interval -> persist results.
"""

# ruff: noqa: E402  # 下方模型导入必须晚于 ImportUtil.find_models 的注册语句 | The model imports below must follow ImportUtil.find_models

import asyncio  # 导入 asyncio 异步并发库 | Import asyncio for task scheduling and sleep
import contextlib  # 导入上下文工具（忽略退订异常）| Import contextlib to suppress unsubscribe errors
import hashlib  # 导入哈希库（共享账户密钥指纹）| Import hashing for account key fingerprints
import math  # 导入数学库（对齐 bar 边界）| Import math for bar-boundary alignment
import time  # 导入时间库（取当前时间戳）| Import time for the current timestamp
from datetime import UTC, datetime  # 从 datetime 导入 UTC 与 datetime | Import UTC and datetime for timestamp handling
from typing import Any  # 导入 Any 用于测试替身等弱类型入参 | Import Any for loosely typed inputs such as test doubles

from sqlalchemy import select  # 从 sqlalchemy 导入 select | Import select to build ORM query statements
from sqlalchemy.ext.asyncio import AsyncSession  # 从 sqlalchemy.ext.asyncio 导入 AsyncSession | Import AsyncSession as the async DB session type

from app.config.setting import settings  # 导入全局配置对象 | Import global settings for the tick interval configuration
from app.core.base_model import MappedBase  # 导入 ORM 声明基类 | Import MappedBase to register all ORM models
from app.core.base_schema import AuthSchema  # 导入认证 Schema | Import AuthSchema for extracting the auditing user
from app.core.exceptions import CustomException  # 导入自定义业务异常 | Import CustomException for domain-level errors
from app.core.logger import logger  # 导入全局日志器 | Import logger for runtime logging
from app.utils.crypto_util import CryptoUtil  # 导入加解密工具 | Import CryptoUtil for encrypting/decrypting API secrets
from app.utils.import_util import ImportUtil  # 导入模块发现工具 | Import ImportUtil to discover and register models

# 注册全部 ORM 模型，确保 UserMixin.creator 等跨模块 relationship 可解析
# （CLI 单独运行时不会经过应用工厂的自动发现，需在此显式触发）
# 中文：显式触发模型发现，保证跨模块关系映射可用。
# English: Explicitly trigger model discovery so cross-module relationships resolve.
ImportUtil.find_models(MappedBase)  # 触发所有 ORM 模型注册 | Trigger registration of all ORM models

from ..execution.account_risk import AccountRiskLimits, evaluate_account_risk  # 导入账户级全局风控（审计 M8）| Import account-level risk
from ..execution.base import AccountLedger, OrderRequest, RunMode, fill_to_dict  # 导入账本、订单请求、运行模式与成交序列化 | Import ledger, order request, run mode and fill serializer
from ..execution.consistency import check_paper_consistency, paper_consistency_alert  # 导入模拟盘一致性自检与告警判定（审计 B7）| Import paper consistency check and alert guard
from ..execution.exchange import (  # 导入交易对规则、资金费率与密钥权限查询 | Import venue rules, funding rate and key-permission probe
    fetch_api_restrictions,
    fetch_funding_rate,
    symbol_rules,
    validate_trading_permissions,
)
from ..execution.ownership import OwnershipSnapshot, evaluate_ownership, is_entry_allowed  # 导入持仓归属守卫（审计 S5）| Import the ownership guard
from ..execution.risk import RiskSettings  # 导入风控配置（从策略类读取）| Import risk settings read from the strategy class
from ..execution.runner import LiveExecutor, PaperExecutor, TickResult, run_tick  # 导入执行器与 tick 驱动 | Import executors and the tick driver
from ..execution.stream import market_stream  # 导入行情推送单例（替代轮询）| Import the market-stream singleton that replaces polling
from ..model import QuantLiveStrategyModel, QuantOrderEventModel, QuantTradeRecordModel  # 导入实时策略、成交流水与订单事件模型 | Import live strategy, trade and order-event models
from ..schema import (  # 从 schema 导入相关请求/响应模型 | Import related request/response schemas
    QuantLiveStrategyCreateSchema,  # 创建策略请求模型 | Create-strategy request schema
    QuantLiveStrategyOutSchema,  # 策略响应模型 | Strategy output schema
    QuantLiveStrategyUpdateSchema,  # 更新策略请求模型 | Update-strategy request schema
)
from ..strategy.loader import load_strategy  # 导入策略加载器（读取风控属性）| Import the strategy loader to read risk attributes
from ..strategy.trading_base import interval_to_seconds  # 导入周期换算（bar 对齐）| Import the interval helper for bar alignment
from .errors import is_retryable_error as _is_retryable_error  # 导入错误分类（可重试 vs 致命）| Import the retryable/fatal classifier

# 周期 → tick 间隔秒数（至少为基础间隔）
# 中文：将 K 线周期映射到建议的 tick 间隔（秒），实际取值不会小于基础间隔。
# English: Map candle intervals to suggested tick intervals (seconds); the real
# value is never below the base interval.
_INTERVAL_SECONDS = {  # 周期到秒数的映射常量 | Constant mapping of interval to seconds
    "1m": 60,  # 1 分钟 -> 60 秒 | 1 minute -> 60 seconds
    "3m": 180,  # 3 分钟 -> 180 秒 | 3 minutes -> 180 seconds
    "5m": 300,  # 5 分钟 -> 300 秒 | 5 minutes -> 300 seconds
    "15m": 900,  # 15 分钟 -> 900 秒 | 15 minutes -> 900 seconds
    "30m": 1800,  # 30 分钟 -> 1800 秒 | 30 minutes -> 1800 seconds
    "1h": 3600,  # 1 小时 -> 3600 秒 | 1 hour -> 3600 seconds
    "4h": 14400,  # 4 小时 -> 14400 秒 | 4 hours -> 14400 seconds
    "1d": 86400,  # 1 天 -> 86400 秒 | 1 day -> 86400 seconds
}


# 每个实时实例一把进程内互斥锁：调度器与"手动运行一次"可能并发驱动同一实例，
# 串行化后才能保证 last_signal_bar 的幂等判断有效，避免同一信号重复下单。
# One in-process lock per live instance: the scheduler and the UI's "run once" can drive
# the same instance concurrently; serialising them keeps the last_signal_bar idempotency
# check effective so a single signal cannot be ordered twice.
_TICK_LOCKS: dict[int, asyncio.Lock] = {}  # 实例 ID -> 互斥锁 | Instance id -> lock

# 风控心跳的独立占位：不能复用 last_tick_time，否则 1 分钟心跳会把信号周期的占位一直刷新，
# 要么自身被"半根大周期"窗口全部挡掉，要么把真正的信号 tick 判成"本根已处理"而跳过。
# 占位落在数据库列 last_risk_time（而非进程内字典），多副本才能共享同一次心跳，
# 避免每个副本各自判一次止损、重复发出平仓单。
# A dedicated claim for risk heartbeats: reusing last_tick_time lets the 1m heartbeat keep resetting
# the signal-period claim, so either the heartbeat itself is throttled away or the real signal tick
# is mistaken for "already processed" and skipped. The claim lives in the last_risk_time column
# (not a process-local dict) so replicas share one heartbeat and never duplicate a stop exit.
_RISK_TICK_WINDOW = 30.0  # 风控心跳最小间隔（秒）| Minimum seconds between risk heartbeats
# 手动 tick 的短窗占位（秒）：多副本同时点"运行一次"时避免同一信号重复下单（审计 M16）。
# Short claim window for manual ticks, preventing duplicate orders across replicas (audit M16).
_MANUAL_TICK_WINDOW = 10.0
_SPOT_SHORT_WARNED: set[int] = set()  # 已告警"实盘现货禁空"的实例 ID | Instances already warned about spot shorting

# 每实例上次对账的单调时刻（审计 M14）：每个 tick 都会新建 executor，
# 若把节流状态放在 executor 实例上，`_last_sync` 每轮重置为 0，节流形同失效，
# 每个 tick 都会发起 4 次签名 REST（账户/成交/挂单/exchangeInfo），极易触发 429。
# Per-instance last reconciliation instant (audit M14): a fresh executor is built every tick, so
# keeping the throttle state on the instance resets it to 0 each round and every tick fires four
# signed REST calls, which quickly trips rate limits.
_LAST_SYNC: dict[int, float] = {}


def _tick_lock(strategy_id: int) -> asyncio.Lock:  # 取（或创建）实例锁 | Get (or create) the instance lock
    """取得指定实例的互斥锁，不存在时按需创建 | Return the lock for an instance, creating it on demand.

    参数 | Parameters:
        strategy_id (int): 实时策略实例 ID | Live strategy instance id.

    返回 | Returns:
        asyncio.Lock: 该实例对应的锁对象 | The lock bound to that instance.

    说明 | Note:
        锁随实例数量增长且不会回收；实例数量通常是个位数到几十，可忽略。
        The map grows with the instance count and is never pruned; instance counts are
        typically small (single digits to dozens), so this is negligible.
    """
    lock = _TICK_LOCKS.get(strategy_id)  # 先查已有锁 | Look up an existing lock
    if lock is None:  # 不存在则创建 | Create one when missing
        lock = asyncio.Lock()  # 新建互斥锁 | Build a new lock
        _TICK_LOCKS[strategy_id] = lock  # 登记到映射表 | Register it in the map
    return lock  # 返回锁对象 | Return the lock


def _interval_seconds(interval: str) -> int:  # 周期 → tick 间隔（秒）| Interval -> tick delay in seconds
    """根据 K 线周期返回建议 tick 间隔（秒）。

    目的 | Purpose:
        返回给定周期的建议 tick 间隔，取值至少为配置的基础间隔。
        Return the suggested tick interval (seconds) for a candle period,
        never smaller than the configured base interval.

    参数 | Parameters:
        interval: K 线周期字符串（如 ``1m``、``1h``）| Candle interval string.

    返回 | Returns:
        int: 建议的 tick 间隔秒数 | Suggested tick interval in seconds.

    流程 | Flow:
        读取基础间隔，再与映射表中该周期的值取较大者。
        Read the base interval, then take the max with the mapped value.
    """
    base = int(settings.QUANT_TICK_INTERVAL or 60)  # 基础间隔：配置值或默认 60 秒 | Base interval: configured value or default 60s
    return max(base, _INTERVAL_SECONDS.get(interval, base))  # 返回基础间隔与映射值的较大者 | Return the larger of base and mapped value


def _touch_tick_time(obj: Any, *, risk_only: bool) -> None:  # 更新占位时间（心跳除外）| Update the claim clock except for heartbeats
    """刷新实例的 ``last_tick_time``，风控心跳不写 | Refresh ``last_tick_time`` except for risk heartbeats.

    目的 | Purpose:
        ``_claim_tick(touch=False)`` 只保证"抢占阶段"不写占位；若持久化阶段仍无条件写
        ``last_tick_time``，1m 心跳每分钟刷新一次，1h/4h 实例的半根窗（30/120 分钟）
        永远认为"刚跑过"，信号 tick 会被 100% 吞掉，策略彻底停摆。
        把写入收敛到本函数，心跳与信号 tick 才真正共用同一套语义。
        ``_claim_tick(touch=False)`` only keeps the *claim* step from writing the column. If the
        persistence step still writes ``last_tick_time`` unconditionally, the per-minute heartbeat
        refreshes it constantly and the half-bar window of a 1h/4h instance (30/120 minutes) always
        looks "just ran" — every signal tick is swallowed and the strategy stops entirely.
        Funnelling the write through this function gives heartbeats and signal ticks one semantic.

    参数 | Parameters:
        obj: 实例行（或测试替身），需有 ``last_tick_time`` 属性 | The instance row (or a stub) exposing ``last_tick_time``.
        risk_only (bool): 本次是否为盘中风控心跳 | Whether this run is an intra-bar heartbeat.

    返回 | Returns:
        None: 原地修改对象 | Mutates the object in place.
    """
    if risk_only:  # 心跳只更新 last_result.tick_time，不动占位列 | Heartbeats only refresh last_result.tick_time
        return None  # 直接返回 | Return immediately
    obj.last_tick_time = _naive_utc()  # 信号 tick 刷新占位 | Signal ticks refresh the claim
    return None  # 显式无返回值 | Explicit no return


async def _claim_tick(  # 抢占本根 K 线的执行权 | Claim the right to run this bar
    strategy_id: int,  # 实例 ID | Instance id
    db: AsyncSession,  # 数据库会话 | DB session
    *,
    interval_seconds: int | None = None,  # K 线周期秒数；None 时按实例周期解析 | Bar period; resolved from the instance when None
    force: bool = False,  # 是否忽略占位强制运行（手动触发用）| Ignore the claim for manual runs
    touch: bool = True,  # 是否写 last_tick_time 占位；风控心跳传 False | Whether to write the last_tick_time claim; risk heartbeats pass False
) -> tuple[QuantLiveStrategyModel | None, bool]:  # 返回 (实例, 是否抢到) | Return (instance, claimed)
    """用数据库行锁抢占"本根 K 线"的执行权 | Use a database row lock to claim this bar.

    目的 | Purpose:
        进程内互斥锁只能约束同一个进程。多副本部署时，两个进程会同时读到相同的
        ``last_result``，``last_signal_bar`` 的幂等判断同时失效，同一根 K 线的信号
        会被下单两次——实盘就是双倍建仓。
        这里用 ``SELECT ... FOR UPDATE`` 把该实例行锁住，在锁内判断"距上次 tick 是否
        不足半根 K 线"，决定本次是否执行；随后立即提交释放锁并写入 ``last_tick_time``
        作为"占位"。锁只在读-判-写这段极短时间内持有，绝不跨越下单网络 IO。
        The in-process lock only guards one process. With multiple replicas, two processes read
        the same ``last_result``, the ``last_signal_bar`` idempotency check fails for both and
        the same bar's signal is ordered twice — a doubled position in live trading.
        ``SELECT ... FOR UPDATE`` locks the instance row, decides inside the lock whether less
        than half a bar has passed, then commits immediately to release the lock while writing
        ``last_tick_time`` as the claim. The lock never spans the order-placement network IO.

    参数 | Parameters:
        strategy_id (int): 实例 ID | Instance id.
        db (AsyncSession): 数据库会话 | DB session.
        interval_seconds (int): K 线周期秒数 | Bar period in seconds.
        force (bool): 手动运行时绕过占位 | Bypass the claim for manual runs.
        touch (bool): True 写 ``last_tick_time``（信号 tick 的常规占位）；False 只做短窗节流，
            不写该字段（风控心跳用）。风控心跳若也写 ``last_tick_time``，1 分钟一次的频率会
            把信号周期的"半根 K 线窗"一直刷新，导致信号 tick 被误判为本根已处理。
            | True writes ``last_tick_time`` (the normal signal-tick claim); False only throttles
            on a short window and leaves the column untouched (risk heartbeats). Letting a
            heartbeat write it would keep resetting the signal period's half-bar window and make
            the real signal tick look like a duplicate.

    返回 | Returns:
        tuple[QuantLiveStrategyModel | None, bool]: 实例与是否抢到执行权；
        实例不存在/已删除时返回 (None, False) | The instance and whether the claim succeeded;
        (None, False) when it is missing or deleted.

    流程 | Flow:
        SELECT FOR UPDATE → 校验存在性 → 判断时间窗 → 写 last_tick_time → 提交释放锁。
        SELECT FOR UPDATE → validate → check the time window → write last_tick_time → commit.
    """
    try:  # 取方言名以决定是否支持行锁 | Read the dialect name to decide on row locks
        dialect = db.get_bind().dialect.name  # 数据方言（postgresql/mysql/sqlite）| Dialect name
    except Exception:  # noqa: BLE001 - 取不到方言时按不支持处理 | Treat an unknown dialect as unsupported
        dialect = ""  # 空串表示不支持 | Empty means unsupported
    if dialect in {"postgresql", "mysql", "mariadb"}:  # 只有支持行锁的库才加 FOR UPDATE | Only engines with row locks get FOR UPDATE
        stmt = select(QuantLiveStrategyModel).where(QuantLiveStrategyModel.id == strategy_id).with_for_update()  # 加行锁读取 | Read with a row lock
    else:  # SQLite 等库忽略 FOR UPDATE，退化为普通读取 | SQLite and friends ignore FOR UPDATE
        stmt = select(QuantLiveStrategyModel).where(QuantLiveStrategyModel.id == strategy_id)  # 普通读取 | Plain read
    obj = (await db.execute(stmt)).scalar_one_or_none()  # 取实例 | Fetch the instance
    if obj is None or obj.is_deleted:  # 不存在或已删除 | Missing or soft-deleted
        await db.rollback()  # 立即释放锁 | Release the lock right away
        return None, False  # 报告未抢到 | Report no claim
    now = _naive_utc()  # 当前 UTC（无时区）| Naive UTC now
    last = obj.last_tick_time  # 上次 tick 时间 | Last tick time
    period = int(interval_seconds) if interval_seconds else interval_to_seconds(obj.interval)  # 周期秒数 | Bar period in seconds
    window = max(1.0, float(period) * 0.5)  # 半根 K 线的判定窗 | Half a bar
    if force:  # 手动运行：写独立的短窗占位，防止多副本同时点击重复下单（审计 M16）
        # 不能完全不写占位：force 完全放行时，两个副本同时点"运行一次"会各自读同样的
        # last_signal_bar，从而对同一信号下两次真实市价单。这里用 last_risk_time 之外的
        # 短窗（10s）做互斥，同时不污染 last_tick_time（避免吞掉正常信号 tick）。
        # A manual run must still take a short-lived claim: with no claim at all, two replicas
        # clicking "run once" both read the same last_signal_bar and place the same real order
        # twice. A 10s window serialises them without touching last_tick_time.
        last_risk = obj.last_risk_time  # 复用共享列做手动占位 | Reuse the shared column for the manual claim
        if last_risk is not None and (now - last_risk).total_seconds() < _MANUAL_TICK_WINDOW:  # 距上次手动/心跳过近 | Too close to the previous run
            await db.commit()  # 提交（释放行锁）| Commit to release the lock
            return obj, False  # 本轮跳过 | Skip this round
        obj.last_risk_time = now  # 写入占位，其他副本可见 | Persist the claim for other replicas
        await db.commit()  # 提交并释放锁 | Commit and release the lock
        return obj, True  # 放行 | Run immediately
    if not touch:  # 风控心跳：只做短窗节流，绝不写 last_tick_time | Risk heartbeat: short throttle only, never touch last_tick_time
        # 心跳时间必须落库：进程内字典在多副本之间互不可见，各副本会各自判一次止损并重复平仓。
        # The heartbeat must persist: a process-local dict is invisible to other replicas, so each
        # replica would evaluate the same stop and send a duplicate exit.
        last_risk = obj.last_risk_time  # 上次心跳（数据库列，跨副本共享）| Last heartbeat from the shared DB column
        if last_risk is not None and (now - last_risk).total_seconds() < _RISK_TICK_WINDOW:  # 距上次心跳过近 | Too close to the previous heartbeat
            await db.commit()  # 提交（释放行锁）| Commit to release the lock
            return obj, False  # 本轮跳过 | Skip this round
        obj.last_risk_time = now  # 写入心跳时间，其他副本可见 | Persist so other replicas see it
        await db.commit()  # 提交并释放锁（只改心跳列）| Commit and release, touching only the heartbeat column
        return obj, True  # 允许本次风控检查 | Allow this risk check
    if last is not None and (now - last).total_seconds() < window:  # 另一个实例已经跑过本根 | Another instance already ran this bar
        await db.commit()  # 提交（释放行锁）| Commit to release the lock
        return obj, False  # 报告未抢到 | Report no claim
    obj.last_tick_time = now  # 写入占位时间 | Write the claim timestamp
    await db.commit()  # 提交占位并释放锁 | Commit the claim and release the lock
    return obj, True  # 报告抢到 | Report a successful claim


def _sleep_seconds_to_next_bar(bar_seconds: int, buffer_seconds: float = 3.0) -> float:  # 计算到下一根 bar 收盘的等待秒数 | Seconds until the next bar closes
    """计算对齐到 K 线边界的休眠时长 | Compute the sleep duration aligned to a candle boundary.

    目的 | Purpose:
        原实现是 ``sleep(周期)``，相位会随每次 tick 的耗时持续漂移，导致 tick 落在
        bar 中间（策略看到半根 K 线），甚至跳过一整根。对齐到 bar 边界后，每次 tick
        都紧跟在 bar 收盘之后，配合"丢弃未收盘 K 线"即可稳定复刻回测时序。
        The old implementation slept a fixed interval, so the phase drifted with each tick's
        duration, landing mid-bar (strategies saw half-formed candles) or skipping whole bars.
        Aligning to the boundary makes every tick fire just after a bar closes, which together
        with dropping the forming candle reproduces the backtest timing exactly.

    参数 | Parameters:
        bar_seconds (int): K 线周期秒数 | Candle period in seconds.
        buffer_seconds (float): 收盘后额外等待，留给交易所发布新 bar | Extra wait for the exchange to publish the new bar.

    返回 | Returns:
        float: 需要休眠的秒数（至少 1 秒）| Seconds to sleep, at least 1.
    """
    period = max(1, int(bar_seconds))  # 周期至少 1 秒 | Period of at least one second
    now = time.time()  # 当前时间戳 | Current timestamp
    next_boundary = (math.floor(now / period) + 1) * period + buffer_seconds  # 下一个 bar 边界加缓冲 | Next boundary plus buffer
    return max(1.0, next_boundary - now)  # 保证至少等待 1 秒 | Ensure at least one second


def _user_id(auth: AuthSchema | None) -> int | None:
    """提取当前用户 ID，仅用于审计字段。

    目的 | Purpose:
        从认证信息中安全提取用户 ID，仅用于 created_id/updated_id 等审计字段。
        Safely extract the user ID from auth info, used only for audit fields.

    参数 | Parameters:
        auth: 认证信息，可为 None | Auth schema, may be None.

    返回 | Returns:
        int | None: 用户 ID 或 None | The user ID or None.
    """
    return getattr(getattr(auth, "user", None), "id", None)  # 逐层安全取 auth.user.id | Safely read auth.user.id via nested getattr


def _naive_utc() -> datetime:
    """返回不带时区信息的 UTC 时间，适配 TIMESTAMP WITHOUT TIME ZONE 列。

    目的 | Purpose:
        生成“无时区”的 UTC 当前时间，用于写入不带时区的数据库时间列。
        Produce a timezone-naive UTC "now" for writing to naive TIMESTAMP columns.

    参数 | Parameters:
        无 | None.

    返回 | Returns:
        datetime: 去掉 tzinfo 的 UTC 当前时间 | Current UTC time with tzinfo removed.
    """
    return datetime.now(UTC).replace(tzinfo=None)  # 取 UTC 现在时间并移除时区信息 | Get UTC now and strip tzinfo


def to_out(obj: QuantLiveStrategyModel) -> QuantLiveStrategyOutSchema:
    """模型转响应（密钥永不外泄）。

    目的 | Purpose:
        将 ORM 模型转换为响应 Schema，并补充 has_api_key 标志，密钥本体绝不出库。
        Convert an ORM model to a response schema, adding has_api_key without
        ever exposing the secret itself.

    参数 | Parameters:
        obj: 实时策略 ORM 模型 | Live strategy ORM model.

    返回 | Returns:
        QuantLiveStrategyOutSchema: 对外的响应对象 | Outbound response object.

    流程 | Flow:
        校验构造响应 -> 根据 api_key 是否存在设置标志 -> 返回。
        Validate into schema -> set flag from api_key presence -> return.
    """
    data = QuantLiveStrategyOutSchema.model_validate(obj)  # 由 ORM 模型校验生成响应对象 | Validate ORM model into response object
    data.has_api_key = bool(obj.api_key)  # 仅标记是否配置了密钥，不泄露内容 | Only flag secret presence, never reveal it
    return data  # 返回脱敏后的响应对象 | Return the sanitized response object


def resolve_instance_credentials(
    *,
    key_id: int | None,
    api_key: str | None,
    api_secret: str | None,
    lookup,
    mode: str,
) -> dict[str, str | None]:
    """决定实例使用的密钥密文（双表打通，无数据库迁移）。

    传 key_id 时从密钥表按 (id, mode→env) 取一行，把其密文原样复制给实例
    （密钥表与实例表均用 CryptoUtil 加密，_build_executor 解密路径不变）；
    未传 key_id 时沿用表单明文，由调用方加密。

    参数:
        key_id: 密钥表 ID；None 表示使用表单明文 | Key table id or None.
        api_key/api_secret: 表单明文 | Plaintext form credentials.
        lookup: (key_id, mode) -> 密钥行对象 的查询函数 | Lookup callable.
        mode: paper/live，用于 env 匹配 | Instance mode.

    返回:
        dict: api_key/api_secret 的密文（供直接写入实例字段）。

    异常:
        CustomException: key_id 与明文同时给出、密钥不完整或不存在时抛出。
    """
    has_plain = bool(api_key or api_secret)  # 表单是否给了明文 | Plaintext supplied
    if key_id is not None:  # 从密钥表选 | Pick from key table
        if has_plain:  # 互斥 | Mutually exclusive
            raise CustomException(msg="key_id 与表单明文 api_key/api_secret 二选一，不能同时提供")
        key = lookup(key_id, mode)  # 查询（含 env 强校验，由 lookup 实现）| Lookup with env guard
        if not getattr(key, "api_key", None) or not getattr(key, "api_secret", None):  # 不完整 | Incomplete
            raise CustomException(msg=f"密钥 #{key_id} 未配置完整 API Key/Secret")
        return {"api_key": key.api_key, "api_secret": key.api_secret}  # 复用密文 | Reuse ciphertext
    return {"api_key": api_key, "api_secret": api_secret}  # 明文交给调用方加密 | Plaintext for caller


async def _lookup_instance_key(db: AsyncSession, key_id: int, mode: str):
    """按 (key_id, mode→env) 从密钥表取一行，含 env 强校验。

    复用 quant_account 的模型定义（同库同表），避免跨模块循环依赖。
    """
    from app.modules.quant_account.model import QuantExchangeKeyModel  # 延迟导入避免循环 | Lazy import

    env = "live" if mode == "live" else "paper"  # 模式映射环境 | Mode to env
    obj = (
        await db.execute(
            select(QuantExchangeKeyModel).where(
                QuantExchangeKeyModel.id == key_id,
                QuantExchangeKeyModel.market == "web3",
                QuantExchangeKeyModel.status == 1,
            )
        )
    ).scalar_one_or_none()
    if obj is None or not obj.api_key or not obj.api_secret:  # 不存在或密钥不全 | Missing or incomplete
        raise CustomException(msg=f"密钥 #{key_id} 不存在或未配置完整 API Key/Secret")
    key_env = (obj.extra_config or {}).get("env") or obj.env  # 兼容旧约定 | Legacy env hint
    if key_env != env:  # env 不一致严禁跨环境使用 | Refuse env mismatch
        raise CustomException(msg=f"密钥 #{key_id} 的 env={key_env} 与实例模式 {mode} 不一致")
    return obj


async def create_live_strategy(
    params: QuantLiveStrategyCreateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> QuantLiveStrategyModel:
    """创建实时策略实例。

    参数 | Parameters:
        params: 创建参数（名称、模式、策略、交易对、初始资金、费率、密钥等）
            | Creation parameters (name, mode, strategy, symbol, cash, fees, secrets).
        db: 数据库会话（自动提交模式）| Async DB session (autocommit mode).
        auth: 当前用户，仅用于审计字段 | Current user, for audit fields only.

    返回 | Returns:
        QuantLiveStrategyModel: 新建的实例 ORM 对象 | The newly created ORM instance.

    流程 | Flow:
        先校验策略存在 -> 规范化交易对 -> 建账本 -> 组装模型（密钥加密）-> 入库提交。
        Validate strategy -> normalize symbol -> build ledger -> assemble model
        (encrypt secrets) -> commit to database.
    """
    from ..strategy.loader import load_strategy  # 导入策略加载器用于提前校验 | Import strategy loader for pre-validation

    load_strategy(params.strategy_name)  # 提前校验策略存在，避免建出无法运行的实例 | Pre-validate to avoid an unrunnable instance
    # 名称唯一性校验（审计 F18）：同名实例会让"启动/删除"极易误操作。
    # 按 (当前用户, 模式, 名称) 判重；重名时直接拒绝而不是静默创建。
    # Name uniqueness (audit F18): duplicate names make start/delete error-prone. Duplicates are
    # rejected per (current user, mode, name) instead of silently created.
    user_id = getattr(getattr(auth, "user", None), "id", None)  # 当前用户 ID | Current user id
    if user_id is not None:  # 有用户上下文才判重 | Only check when a user context exists
        duplicated = await db.execute(
            select(QuantLiveStrategyModel.id).where(
                QuantLiveStrategyModel.created_id == user_id,
                QuantLiveStrategyModel.mode == params.mode,
                QuantLiveStrategyModel.name == params.name,
                QuantLiveStrategyModel.is_deleted.is_(False),
            )
        )
        if duplicated.scalar_one_or_none() is not None:  # 已存在同名 | Name already taken
            raise CustomException(msg=f"已存在同名{params.mode}实例「{params.name}」，请换一个名称")  # 拒绝 | Reject

    symbol = params.symbol.replace("/", "").replace("_", "").upper()  # 规范化交易对：去分隔符并转大写 | Normalize symbol: strip separators, uppercase
    # 密钥来源：key_id（密钥表密文）或表单明文二选一（双表打通，无迁移）
    # 注意：此处在 async 函数内，不能用 asyncio.run；先 await 查询再传入同步 helper
    from_key_table = getattr(params, "key_id", None) is not None  # 是否来自密钥表 | From key table
    source_key = await _lookup_instance_key(db, params.key_id, params.mode) if from_key_table else None  # 查询密钥表 | Lookup
    creds = resolve_instance_credentials(
        key_id=params.key_id,  # 密钥表 ID | Key table id
        api_key=params.api_key, api_secret=params.api_secret,  # 表单明文 | Form plaintext
        lookup=lambda kid, mode: source_key,  # 已查好的密钥行 | Pre-fetched key row
        mode=params.mode,
    )
    # key_id 分支的 creds 是密文；明文探测需解密 | Decrypt for permission probe
    probe_key = CryptoUtil.decrypt(creds["api_key"]) if from_key_table and creds["api_key"] else creds["api_key"]
    probe_secret = CryptoUtil.decrypt(creds["api_secret"]) if from_key_table and creds["api_secret"] else creds["api_secret"]
    # 创建即真实下单的实例必须校验密钥（审计 M22）：live 且 dry_run=False 时，
    # 若密钥含提现权限或未开启现货交易，后续每根 bar 都会失败，不如在创建时直接拒绝。
    # An instance created for real trading must validate its key (audit M22): a key with
    # withdrawal enabled or without spot trading would fail every bar, so reject it up front.
    if params.mode == "live" and not params.dry_run and probe_key and probe_secret:  # 真实下单且有密钥 | Real trading with a key
        try:  # 探测失败不阻断创建（网络问题不应阻塞用户）| Probe failure must not block creation
            restrictions = await asyncio.to_thread(fetch_api_restrictions, probe_key, probe_secret)  # 查询权限 | Fetch restrictions
            ok, reason = validate_trading_permissions(restrictions)  # 校验权限组合 | Validate permissions
            if not ok:  # 不安全 | Unsafe
                raise CustomException(msg=reason)  # 拒绝创建 | Reject creation
        except CustomException:  # 校验不通过原样上抛 | Re-raise validation failures
            raise  # 上抛 | Re-raise
        except Exception:  # noqa: BLE001 - 探测异常不阻断创建 | Probe errors must not block creation
            pass  # 放行 | Allow
    # 杠杆：1 表示现货全额，>1 表示合约保证金交易；账本按此倍数决定保证金占用与强平判定
    # Leverage: 1 is fully funded spot, >1 is margin trading; the ledger uses it for margin and liquidation.
    ledger = AccountLedger(
        params.initial_cash,
        fee_rate=params.fee_rate,
        slippage=params.slippage,
        leverage=params.leverage,
        maintenance_margin_rate=float(getattr(params, "maintenance_margin_rate", 0.005) or 0.005),  # 维持保证金率（审计 P5）| Maintenance margin rate
    )  # 按初始资金/费率/滑点/杠杆建账户账本 | Build ledger from cash, fee, slippage and leverage
    # 账户级风控限额写入初始快照（L6）：从快照读取，无需 DB 迁移
    _account_snapshot = ledger.snapshot()  # 初始账本快照 | Initial ledger snapshot
    # 实例字段落库值：key_id 分支复用密钥表密文；明文分支在此加密 | Persist cipher: reuse key-table cipher or encrypt plaintext
    api_key_cipher = creds["api_key"] if from_key_table else (CryptoUtil.encrypt(creds["api_key"]) if creds["api_key"] else None)
    api_secret_cipher = creds["api_secret"] if from_key_table else (CryptoUtil.encrypt(creds["api_secret"]) if creds["api_secret"] else None)
    _account_snapshot["key_source"] = f"key_id:{params.key_id}" if from_key_table else "plaintext"  # 记录密钥来源便于审计 | Audit key source
    _account_snapshot.update(  # 写入风控限额 | Persist risk limits
        max_daily_loss=float(getattr(params, "max_daily_loss", 0.0) or 0.0),  # 日亏损上限 | Daily loss cap
        max_position_notional=float(getattr(params, "max_position_notional", 0.0) or 0.0),  # 持仓上限 | Position cap
        max_order_notional=float(getattr(params, "max_order_notional", 0.0) or 0.0),  # 单笔上限 | Order cap
        daily_start_equity=float(params.initial_cash),  # 当日起始净值基准 | Daily start equity baseline
        daily_start_date=datetime.now(UTC).strftime("%Y-%m-%d"),  # 基准日期（跨日重置 G7）| Baseline date
    )
    # 组装 ORM 对象：填充基础字段、账户快照、加密密钥与审计字段
    # Assemble the ORM object: base fields, account snapshot, encrypted secrets and audit fields.
    obj = QuantLiveStrategyModel(
        name=params.name,  # 实例名称 | Instance name
        mode=params.mode,  # 运行模式（paper/live）| Run mode (paper/live)
        strategy_name=params.strategy_name,  # 策略名称 | Strategy name
        symbol=symbol,  # 规范化后的交易对 | Normalized symbol
        interval=params.interval,  # K 线周期 | Candle interval
        initial_cash=params.initial_cash,  # 初始资金 | Initial cash
        fee_rate=params.fee_rate,  # 手续费率 | Fee rate
        slippage=params.slippage,  # 滑点 | Slippage
        leverage=params.leverage,  # 杠杆倍数（1=现货）| Leverage (1 = spot)
        dry_run=params.dry_run,  # 是否模拟下单（实盘模式）| Whether to dry-run orders (live mode)
        allow_short=params.allow_short,  # 是否允许做空 | Whether shorting is allowed
        status=0,  # 初始状态：0 表示停止 | Initial status: 0 means stopped
        account=_account_snapshot,  # 账户初始快照（含风控限额 L6）| Initial account snapshot with risk limits
        api_key=api_key_cipher,  # 加密 API Key（或密钥表密文），空则 None | Encrypted key or key-table ciphertext
        api_secret=api_secret_cipher,  # 加密 API Secret（或密钥表密文）| Encrypted secret or key-table ciphertext
        description=params.description,  # 描述信息 | Description
        created_id=_user_id(auth),  # 创建人（审计）| Creator id (audit)
    )
    db.add(obj)  # 将新实例加入会话 | Add the new instance to the session
    await db.commit()  # 提交事务落库 | Commit the transaction
    await db.refresh(obj)  # 刷新对象以取回数据库生成字段 | Refresh to load DB-generated fields
    return obj  # 返回新建实例 | Return the created instance


async def update_live_strategy(
    strategy_id: int,
    params: QuantLiveStrategyUpdateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> QuantLiveStrategyModel:
    """更新实时策略实例的安全字段。

    目的 | Purpose:
        仅更新允许变更的字段，并对 API 密钥特殊处理（加密覆盖/清空）。
        Update only whitelisted fields, with special handling for API secrets.

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        params: 更新参数（仅含显式传入的字段）| Update parameters (only explicitly set fields).
        db: 数据库会话 | Async DB session.
        auth: 当前用户，仅用于审计 | Current user, for audit only.

    返回 | Returns:
        QuantLiveStrategyModel: 更新后的实例 | The updated instance.

    流程 | Flow:
        取实例 -> 提取差异字段 -> 单独处理密钥 -> 写回其余字段 -> 提交。
        Fetch -> extract changed fields -> handle secrets -> apply rest -> commit.
    """
    obj = await get_live_strategy(strategy_id, db)  # 查询实例（不存在则抛异常）| Fetch instance or raise
    updates = params.model_dump(exclude_unset=True, exclude_none=True, exclude={"confirm_real_trading"})  # 仅取显式设置且非 None 的字段（排除确认标记）| Keep explicit non-None fields, excluding the confirm flag
    # 危险字段变更要求实例处于停止状态（审计 M21）：
    # 运行中把 dry_run 改成 False，下一根 bar 就会真实下单；运行中换密钥同理。
    # 强制先停止，让操作者明确知道"这是一次交易行为变更"。
    # Dangerous field changes require a stopped instance (audit M21): flipping dry_run to False
    # while running makes the next bar trade for real. Requiring a stop makes the change explicit.
    dangerous = {key for key in ("dry_run", "api_key", "api_secret") if key in updates}  # 危险字段 | Dangerous fields
    if dangerous and obj.status == 1:  # 运行中修改危险字段 | Changing dangerous fields while running
        raise CustomException(
            msg=f"实例正在运行，修改 {', '.join(sorted(dangerous))} 前请先停止实例"
        )  # 拒绝 | Reject
    # 切换到真实交易（dry_run False）需要二次确认语义（审计 M21）：调用方必须显式传 confirm_real_trading。
    if updates.get("dry_run") is False and obj.mode == "live" and bool(obj.dry_run):  # 从模拟切到真实 | Switching from dry-run to real
        if not getattr(params, "confirm_real_trading", False):  # 未确认 | Not confirmed
            raise CustomException(msg="切换为真实交易需要显式确认（confirm_real_trading=true）")  # 拒绝 | Reject
    # 单独处理密钥字段：明文非空则加密覆盖，空字符串表示清空
    # Handle secret fields separately: encrypt non-empty plaintext, empty string clears it.
    for key in ("api_key", "api_secret"):  # 遍历两个密钥字段 | Iterate over the two secret fields
        if key in updates:  # 仅当本次请求包含该密钥字段 | Only when this request includes that secret
            obj_key = getattr(obj, key)  # 读取原值（占位，便于调试/审计）| Read original value (placeholder for debug/audit)
            # 仅在明文非空或明确要更新时覆盖；空字符串表示清空
            # Overwrite only when plaintext is non-empty or explicitly updating; empty string clears.
            value = updates.pop(key)  # 取出并移除密钥值，避免后续通用写回 | Pop the secret so generic loop won't overwrite it
            setattr(obj, key, CryptoUtil.encrypt(value) if value else None)  # 加密后写回，空则置 None | Write back encrypted or None
            _ = obj_key  # 保留原值引用，避免未使用告警 | Keep reference to original to avoid unused warning
    # 账户级风控限额写入快照（L6）：这些字段不是 ORM 列，必须从 updates 中取出并
    # 合并进 account JSON，否则 setattr 只会产生不持久化的临时属性。
    _limit_keys = ("max_daily_loss", "max_position_notional", "max_order_notional")  # 限额字段 | Limit fields
    if any(key in updates for key in _limit_keys):  # 有限额变更 | Limit update present
        account = dict(obj.account or {})  # 读快照 | Read snapshot
        for key in _limit_keys:  # 逐字段合并 | Merge each field
            if key in updates:  # 本次更新包含 | Included in this update
                account[key] = max(0.0, float(updates.pop(key) or 0.0))  # 写入并移除 | Write and remove from generic loop
        obj.account = account  # 写回快照 | Write back snapshot
    for key, value in updates.items():  # 遍历剩余普通字段 | Iterate over remaining ordinary fields
        setattr(obj, key, value)  # 逐字段写回实例 | Set each field on the instance
    user_id = _user_id(auth)  # 提取当前用户 ID 用于审计 | Extract current user id for audit
    if user_id is not None:  # 仅在取到用户 ID 时记录更新人 | Record updater only when a user id exists
        obj.updated_id = user_id  # 写入更新人审计字段 | Set the updated_by audit field
    await db.commit()  # 提交更新 | Commit the update
    await db.refresh(obj)  # 刷新实例 | Refresh the instance
    return obj  # 返回更新后的实例 | Return the updated instance


async def list_live_strategies(
    db: AsyncSession,
    *,
    mode: str | None = None,
    limit: int = 100,
) -> list[QuantLiveStrategyModel]:
    """查询实时策略实例列表。

    目的 | Purpose:
        分页查询未删除的实例，可按模式过滤，按 ID 倒序返回。
        Query non-deleted instances, optionally filtered by mode, newest first.

    参数 | Parameters:
        db: 数据库会话 | Async DB session.
        mode: 可选模式过滤（paper/live）| Optional mode filter.
        limit: 返回数量上限，默认 100 | Max number of rows, default 100.

    返回 | Returns:
        list[QuantLiveStrategyModel]: 实例列表 | List of instances.
    """
    stmt = select(QuantLiveStrategyModel).where(QuantLiveStrategyModel.is_deleted.is_(False))  # 构造查询：仅未删除实例 | Build query: non-deleted only
    if mode:  # 若指定模式则追加过滤条件 | Append a filter when mode is given
        stmt = stmt.where(QuantLiveStrategyModel.mode == mode)  # 按模式过滤 | Filter by mode
    stmt = stmt.order_by(QuantLiveStrategyModel.id.desc()).limit(limit)  # 按 ID 倒序并限制数量 | Order by id desc and limit
    return list((await db.execute(stmt)).scalars().all())  # 执行查询并转为列表返回 | Execute and return as a list


async def get_live_strategy(strategy_id: int, db: AsyncSession) -> QuantLiveStrategyModel:
    """按 ID 查询实时策略实例。

    目的 | Purpose:
        按主键获取实例，若不存在或已删除则抛出业务异常。
        Fetch an instance by primary key; raise if missing or soft-deleted.

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        db: 数据库会话 | Async DB session.

    返回 | Returns:
        QuantLiveStrategyModel: 存在的实例 | The existing instance.
    """
    obj = await db.get(QuantLiveStrategyModel, strategy_id)  # 按主键查询实例 | Fetch instance by primary key
    if obj is None or obj.is_deleted:  # 不存在或已逻辑删除视为无效 | Missing or soft-deleted is invalid
        raise CustomException(msg="实时策略实例不存在")  # 抛出业务异常 | Raise domain exception
    return obj  # 返回有效实例 | Return the valid instance


async def delete_live_strategy(strategy_id: int, *, db: AsyncSession) -> None:
    """删除实例（先停止运行）。

    目的 | Purpose:
        先停止调度任务，再对实例做逻辑删除。
        Stop the scheduler task first, then soft-delete the instance.

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        db: 数据库会话 | Async DB session.

    返回 | Returns:
        None: 无返回值 | No return value.
    """
    await runtime_manager.stop(strategy_id)  # 先停止该实例的轮询任务 | Stop the instance's polling task first
    obj = await get_live_strategy(strategy_id, db)  # 查询实例（不存在则抛异常）| Fetch instance or raise
    obj.is_deleted = True  # 标记逻辑删除 | Mark as soft-deleted
    await db.commit()  # 提交删除 | Commit the deletion


def funding_settlement_due(
    account: dict,
    *,
    rate: float,
    interval_hours: float = 8.0,
    now: datetime | None = None,
) -> bool:
    """判断资金费结算是否到期（G6）。

    费率为 0（默认）时不结算；从未结算过则首次即触发；否则距上次结算
    超过 interval_hours 才到期。费率由配置提供（币安每 8 小时结算一次为常见默认）。
    """
    if not rate:  # 未配置费率，保持默认关闭 | No rate configured, stay disabled
        return False
    now = now or datetime.now(UTC)  # 当前时刻 | Current instant
    last_text = (account or {}).get("last_funding_time")  # 上次结算时间 | Last settlement time
    if not last_text:  # 从未结算 | Never settled
        return True
    try:  # 解析容错 | Tolerate bad timestamps
        last = datetime.fromisoformat(str(last_text))  # 解析 | Parse
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)  # 朴素时间按 UTC | Assume UTC
    except (TypeError, ValueError):
        return True  # 非法时间视为到期 | Invalid timestamp means due
    return (now - last).total_seconds() >= max(1.0, float(interval_hours)) * 3600  # 是否到间隔 | Interval elapsed


async def _resolve_funding_rate(obj: Any) -> float:
    """解析本次结算使用的资金费率：API 数据源仅对合约实例取真实费率。

    配置来源或现货实例直接返回 ``QUANT_FUNDING_RATE``，不产生任何 HTTP；
    API 来源且判定为合约（leverage>1 或 symbol 含 futures）时在结算时点请求币安，
    失败自动回退配置值，不影响结算判定本身。

    参数:
        obj: 实时策略实例，读取 symbol / leverage | Live strategy instance.

    返回:
        float: 本次结算使用的资金费率 | Funding rate for this settlement.
    """
    configured = float(getattr(settings, "QUANT_FUNDING_RATE", 0.0) or 0.0)  # 配置费率兜底 | Configured fallback
    source = str(getattr(settings, "QUANT_FUNDING_RATE_SOURCE", "config") or "config").lower()  # 数据源 | Source
    if source != "api":  # 非 API 来源直接用配置值 | Non-API source uses configured rate
        return configured
    symbol = str(getattr(obj, "symbol", "") or "")  # 交易对 | Symbol
    try:  # 实例可能缺失 leverage 字段 | Instance may lack leverage
        leverage = float(getattr(obj, "leverage", 1.0) or 1.0)
    except (TypeError, ValueError):  # 非法值按现货处理 | Invalid leverage treated as spot
        leverage = 1.0
    is_futures = leverage > 1.0 or "futures" in symbol.lower()  # 合约判定 | Futures detection
    if not is_futures:  # 现货不发 HTTP | Spot never issues HTTP
        return configured
    # 结算时点才发 HTTP，失败回退配置值 | HTTP only at settlement; fall back on failure
    return await fetch_funding_rate(symbol, fallback=configured)


def mark_funding_settled(account: dict, now: datetime | None = None) -> dict:
    """在账户快照标记本次资金费结算时间（G6），返回新字典不改入参。"""
    result = dict(account or {})  # 复制 | Copy
    result["last_funding_time"] = (now or datetime.now(UTC)).isoformat()  # 记录时间 | Record time
    return result  # 返回 | Return


def default_pretrade_rules() -> list:
    """L1：按全局配置构造事前风控规则集（0/未配置时不启用，兼容历史）。

    返回:
        list[RiskRule]: 启用的规则列表 | Enabled pre-trade rules.
    """
    from ..execution.rules import ActiveOrderLimitRule, MaxOrderSizeRule

    rules: list = []  # 规则集 | Rule set
    max_notional = float(getattr(settings, "QUANT_PRETRADE_MAX_ORDER_NOTIONAL", 0.0) or 0.0)
    if max_notional > 0:  # 启用单笔规模规则 | Enable order-size rule
        rules.append(MaxOrderSizeRule(max_notional=max_notional))
    max_active = int(getattr(settings, "QUANT_PRETRADE_MAX_ACTIVE_ORDERS", 0) or 0)
    if max_active > 0:  # 启用活动委托上限 | Enable active-order rule
        rules.append(ActiveOrderLimitRule(max_active=max_active))
    return rules


def evaluate_pretrade(ctx, rules: list) -> tuple[bool, str]:
    """L1：对一笔委托运行事前风控规则集。

    返回:
        tuple[bool, str]: (是否放行, 拒绝原因) | (allowed, reject reason).
    """
    from ..execution.rules import evaluate_rules

    decision = evaluate_rules(rules, ctx)  # 聚合判定 | Aggregate
    return bool(decision.allowed), decision.reason or ""  # 放行与否 | Allow flag


def resolve_max_price_deviation(instance_value: float | None) -> float:
    """解析价格偏离阈值：实例值优先，未配置则回退全局配置（无 DB 迁移）。

    参数:
        instance_value: 实例级阈值（未来加字段时用），None/0 表示未配置 | Instance override.

    返回:
        float: 生效的阈值（>=0，0=关闭）| Effective threshold.
    """
    if instance_value is not None and float(instance_value) > 0:  # 实例显式配置 | Explicit instance value
        return float(instance_value)
    return max(0.0, float(getattr(settings, "QUANT_MAX_PRICE_DEVIATION", 0.0) or 0.0))  # 回退全局配置 | Global fallback


def decide_consistency_block(
    *,
    alert: str | None,
    block_enabled: bool,
    already_blocked: bool = False,
) -> bool:
    """P2：决定是否因一致性问题阻断开仓（灰度开关控制）。

    告警且开关开启，或上一 tick 已持久化阻断标志时返回 True；平仓/止损不受影响
    （由 entries_blocked 通道统一保证，见 execution/api.py）。

    参数:
        alert: 本次一致性自检的告警文案，None 表示无告警 | Alert message.
        block_enabled: 是否启用 fail-closed（配置开关）| Feature flag.
        already_blocked: 快照中已持久化的阻断标志 | Persisted flag from last tick.

    返回:
        bool: 是否阻断开仓 | Whether to block entries.
    """
    return bool(block_enabled and (alert is not None or already_blocked))


def refresh_daily_start_equity(account: dict, current_equity: float, today: str | None = None) -> dict:
    """跨日重置当日起始净值基准（G7 #2）。

    单日亏损上限应基于"当日开始时的净值"。若快照里的基准日期不是今天，
    说明已跨日，需用当前净值作为新的日初基准；同日则保持不变。
    返回更新后的 account 字典副本（不修改入参）。
    """
    from datetime import UTC, datetime  # 延迟导入 | Lazy import

    result = dict(account or {})  # 复制 | Copy
    day = today or datetime.now(UTC).strftime("%Y-%m-%d")  # 当天日期 | Today
    if result.get("daily_start_date") != day:  # 跨日或首次 | New day or first time
        result["daily_start_date"] = day  # 记录日期 | Record date
        result["daily_start_equity"] = float(current_equity)  # 以当前净值为日初基准 | Reset baseline
    return result  # 返回结果 | Return


def account_risk_limits(obj: Any) -> AccountRiskLimits:
    """从实例账户快照读取账户级风控限额（L6）。

    此前限额通过 ``getattr(obj, "max_daily_loss", 0)`` 读取，但模型没有这些列，
    导致四个限额恒为 0、防护永不启用。修复后从 account 快照 JSON 读取，
    创建/更新时可配置；旧快照缺字段时回退 0（不启用），保持兼容。
    """
    account = dict(getattr(obj, "account", None) or {})  # 账户快照 | Account snapshot

    def _num(key: str) -> float:
        """读取非负限额，缺失/非法回退 0。"""
        try:
            return max(0.0, float(account.get(key) or 0.0))
        except (TypeError, ValueError):
            return 0.0

    return AccountRiskLimits(
        max_daily_loss=_num("max_daily_loss"),
        max_position_notional=_num("max_position_notional"),
        max_order_notional=_num("max_order_notional"),
        daily_start_equity=_num("daily_start_equity"),
    )


def _fee_schedule_for_strategy(strategy_name: str) -> Any | None:
    """取策略声明的分层费率表，供手工干预路径恢复账本时使用（P7）。

    一键平仓/风控重置不走正常 tick，需单独注入 fee_schedule，否则平仓手续费退化为
    标量费率，与回测和正常 tick 的口径不一致。策略加载失败时降级为 None。
    """
    try:
        info = load_strategy(strategy_name)  # 加载策略类 | Load strategy class
        return getattr(info.cls, "fee_schedule", None)  # 分层费率表 | Layered fee schedule
    except Exception as exc:  # noqa: BLE001 - 手工干预不应因费率表读取失败而中断
        logger.warning(f"读取策略分层费率失败({strategy_name})：{type(exc).__name__}: {exc}")  # 记录告警 | Log warning
        return None  # 降级为标量费率 | Fall back to scalar rate


def flatten_price_is_fresh(price_time: datetime | str | None, *, now: datetime | None = None, max_age_seconds: float = 300.0) -> bool:
    """一键平仓的价格是否足够新鲜（G10）。

    last_result.price 可能已过时数小时，用陈旧价下市价单会严重偏离成交价。
    无时间信息时保守拒绝（无法判断新鲜度）。
    """
    if not price_time:  # 无时间信息 | No timestamp
        return False  # 保守拒绝 | Conservative reject
    try:
        if isinstance(price_time, str):  # 字符串时间 | String timestamp
            parsed = datetime.fromisoformat(price_time.replace("Z", "+00:00"))  # 解析 | Parse
        else:  # datetime 对象 | Datetime object
            parsed = price_time
        if parsed.tzinfo is None:  # 朴素时间按 UTC | Assume UTC
            parsed = parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):  # 解析失败 | Parse error
        return False  # 保守拒绝 | Conservative reject
    now = now or datetime.now(UTC)  # 当前时刻 | Current time
    return (now - parsed).total_seconds() <= max(0.0, float(max_age_seconds))  # 是否新鲜 | Fresh enough


def make_flatten_client_id(strategy_id: int, side: str) -> str:
    """生成稳定的一键平仓幂等单号（G10）。

    同一实例同一方向恒定（重试幂等），不同方向不同；带 ft- 前缀供对账识别。
    """
    raw = f"ft-flat-{strategy_id}-{side}"  # 稳定组成 | Stable composition
    return raw[:36]  # 币安上限 | Binance limit


async def flatten_positions(strategy_id: int, *, db: AsyncSession, auth: Any = None) -> dict[str, Any]:
    """一键平仓入口（G10）：与 tick 共用实例锁，避免并发时后写覆盖先写。"""
    async with _tick_lock(strategy_id):  # 与 tick 互斥 | Mutual exclusion with tick
        return await _flatten_positions_inner(strategy_id, db=db, auth=auth)


async def _flatten_positions_inner(strategy_id: int, *, db: AsyncSession, auth: Any = None) -> dict[str, Any]:
    """一键平掉实例的全部持仓（审计 F4）。

    目的 | Purpose:
        实盘策略异常持仓时，运维此前只能停止实例再去交易所 App 手动平仓，风险窗口很长。
        本函数按当前价生成市价平仓单并交给执行器，走与策略止损相同的下单与记账路径。

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        db: 数据库会话 | DB session.
        auth: 认证用户（用于执行器构造与审计）| Authenticated user.

    返回 | Returns:
        dict[str, Any]: 含成交数量、成交明细与错误信息 | Fills, count and errors.

    异常 | Raises:
        CustomException: 实例不存在或无法取得价格 | Instance missing or no price available.
    """
    obj = await get_live_strategy(strategy_id, db)  # 查询实例（不存在则抛异常）| Fetch instance or raise
    ledger = AccountLedger.from_snapshot(
        obj.account, fee_rate=obj.fee_rate, slippage=obj.slippage,
        fee_schedule=_fee_schedule_for_strategy(obj.strategy_name),  # P7：手工平仓也用策略分层费率
    )  # 从快照恢复账本 | Restore the ledger
    if ledger.long_qty <= 1e-12 and ledger.short_qty <= 1e-12:  # 无持仓 | No position
        return {"strategy_id": strategy_id, "closed": 0, "fills": [], "message": "当前无持仓"}  # 直接返回 | Return early
    price = float((obj.last_result or {}).get("price") or 0.0)  # 最近一次 tick 价格 | Last tick price
    if price <= 0:  # 无可用价格 | No usable price
        raise CustomException(msg="缺少可用价格，无法一键平仓；请先运行一次实例获取最新价")  # 明确报错 | Raise explicitly
    # 价格新鲜度（G10）：陈旧价下市价单会严重偏离真实成交价
    tick_time = (obj.last_result or {}).get("tick_time")  # 价格对应时间 | Price timestamp
    if not flatten_price_is_fresh(tick_time):  # 不新鲜 | Stale
        raise CustomException(msg="最近一次 tick 价格已过期，请先运行一次实例刷新行情后再平仓")  # 拒绝 | Reject
    executor = _build_executor(obj, ledger)  # 构造执行器（与 tick 同一套）| Build the executor used by ticks
    orders: list[Any] = []  # 待执行的平仓单 | Close orders to execute
    if ledger.long_qty > 1e-12:  # 有多头则平多 | Close the long
        orders.append(OrderRequest(side="sell", qty=ledger.long_qty, signal_price=price, reason="manual_flatten", symbol=str(obj.symbol or ""), client_order_id=make_flatten_client_id(strategy_id, "sell")))  # 市价平多（带幂等号）| Market close with idempotent id
    if ledger.short_qty > 1e-12:  # 有空头则平空 | Cover the short
        orders.append(OrderRequest(side="buycover", qty=ledger.short_qty, signal_price=price, reason="manual_flatten", symbol=str(obj.symbol or ""), client_order_id=make_flatten_client_id(strategy_id, "buycover")))  # 市价平空（带幂等号）| Market cover with idempotent id
    fills: list[dict[str, Any]] = []  # 成交结果 | Fill results
    errors: list[str] = []  # 失败原因 | Failure reasons
    for order in orders:  # 逐单执行 | Execute one by one
        try:
            fill = await executor.execute(order, price, None)  # 市价成交 | Fill at market
            if fill is not None:  # 成交则记录 | Record the fill
                fills.append(fill_to_dict(fill))  # 转字典 | Convert to dict
        except Exception as exc:  # noqa: BLE001 - 单笔失败不影响其余 | One failure must not block the rest
            errors.append(f"{order.side}: {exc}")  # 收集失败原因 | Collect the reason
            logger.error(f"一键平仓失败({strategy_id} {order.side})：{exc}")  # 记录错误 | Log the error
    obj.account = ledger.snapshot(price=price)  # 写回账本 | Persist the ledger
    obj.last_error = "; ".join(errors) if errors else None  # 记录失败原因供页面查看 | Persist failures for the UI
    await db.commit()  # 提交 | Commit
    logger.warning(f"一键平仓({strategy_id})：成交 {len(fills)} 笔，失败 {len(errors)} 笔")  # 记录审计日志 | Log for auditing
    return {"strategy_id": strategy_id, "closed": len(fills), "fills": fills, "errors": errors}  # 返回结果 | Return the result


async def _sum_sibling_positions(db: AsyncSession, obj: QuantLiveStrategyModel) -> float:
    """汇总同一账户下其它运行中实例的持仓数量（审计 S5）。

    参数 | Parameters:
        db: 数据库会话 | DB session.
        obj: 当前实例 | Current instance.

    返回 | Returns:
        float: 其它实例持仓之和（无则 0）| Sum of sibling positions, 0 when none.
    """
    try:  # 查询失败不应中断交易 | A failed query must not stop trading
        rows = await db.execute(
            select(QuantLiveStrategyModel).where(
                QuantLiveStrategyModel.mode == obj.mode,
                QuantLiveStrategyModel.symbol == obj.symbol,
                QuantLiveStrategyModel.status == 1,
                QuantLiveStrategyModel.is_deleted.is_(False),
                QuantLiveStrategyModel.id != obj.id,
            )
        )
        # 用解密后的 API Key 指纹精确识别"同一账户"：仅按 (mode, symbol) 汇总会把
        # 使用不同账户但交易同一标的的实例也算进来，导致归属守卫误判、合法实例无法开仓。
        # Decrypt keys to fingerprint the account: grouping by (mode, symbol) alone would
        # mistakenly include instances on different accounts trading the same symbol.
        my_key = CryptoUtil.decrypt(obj.api_key) if obj.api_key else ""  # 本实例密钥 | This instance's key

        def _fingerprint(encrypted: str | None) -> str:
            """解密密钥生成指纹（失败返回空串，视为不同账户）| Decrypt and fingerprint."""
            if not encrypted:  # 无密钥 | No key
                return ""  # 空指纹 | Empty fingerprint
            try:  # 解密可能失败 | Decryption may fail
                return hashlib.sha256((CryptoUtil.decrypt(encrypted) or "").encode()).hexdigest()  # 密钥指纹 | Key fingerprint
            except Exception:  # noqa: BLE001 - 解密失败视为不同账户 | Treat decrypt failure as a different account
                return ""  # 空指纹 | Empty fingerprint

        my_fp = hashlib.sha256(my_key.encode()).hexdigest() if my_key else ""  # 本实例指纹 | This instance's fingerprint
        total = 0.0
        for sibling in rows.scalars().all():
            if not my_fp or _fingerprint(sibling.api_key) != my_fp:  # 不同账户则跳过 | Skip different accounts
                continue
            account = dict(sibling.account or {})
            total += abs(float(account.get("long_qty") or 0.0)) + abs(float(account.get("short_qty") or 0.0))
        return total
    except Exception:  # noqa: BLE001 - 归属校验失败降级为不拦截 | Degrade to no guard on failure
        return 0.0


async def _compute_account_share(db: AsyncSession, obj: QuantLiveStrategyModel) -> float:
    """计算本实例在共享账户中的资金权重（L3）。

    用解密后的 API Key 指纹识别"同一账户"，只把同账户、同标的、运行中的
    兄弟实例初始资金计入分母。无兄弟时返回 1.0（单实例，兼容旧口径）。
    """
    try:  # 查询失败保守返回 1.0（按旧口径全量，避免误分配）
        rows = await db.execute(
            select(QuantLiveStrategyModel).where(
                QuantLiveStrategyModel.mode == obj.mode,
                QuantLiveStrategyModel.symbol == obj.symbol,
                QuantLiveStrategyModel.status == 1,
                QuantLiveStrategyModel.is_deleted.is_(False),
                QuantLiveStrategyModel.id != obj.id,
            )
        )
        my_key = CryptoUtil.decrypt(obj.api_key) if obj.api_key else ""  # 本实例密钥 | Own key
        my_fp = hashlib.sha256(my_key.encode()).hexdigest() if my_key else ""  # 指纹 | Fingerprint
        sibling_cashes: list[float] = []  # 兄弟资金 | Sibling cash
        for sibling in rows.scalars().all():  # 遍历兄弟 | Iterate siblings
            sib_key = CryptoUtil.decrypt(sibling.api_key) if sibling.api_key else ""  # 兄弟密钥 | Sibling key
            sib_fp = hashlib.sha256(sib_key.encode()).hexdigest() if sib_key else ""  # 兄弟指纹 | Sibling fp
            if not my_fp or sib_fp != my_fp:  # 不同账户跳过 | Skip different accounts
                continue
            sibling_cashes.append(float(getattr(sibling, "initial_cash", 0.0) or 0.0))  # 初始资金 | Initial cash
        if not my_fp or not sibling_cashes:  # 无同账户兄弟 | No sibling on same account
            return 1.0  # 单实例 | Single instance
        from ..execution.allocation import compute_account_share  # 延迟导入 | Lazy import

        return compute_account_share(float(getattr(obj, "initial_cash", 0.0) or 0.0), sibling_cashes)  # 权重 | Share
    except Exception:  # noqa: BLE001 - 降级为单实例口径 | Degrade to single-instance
        return 1.0


async def reset_risk_state(strategy_id: int, *, db: AsyncSession) -> dict[str, Any]:
    """解除实例的回撤熔断/强平标志（审计 M7）。

    目的 | Purpose:
        触发一次 max_drawdown 熔断或强平后，`AccountLedger.halted/liquidated` 随快照持久化，
        实例会永久拒绝开仓，只能删除重建（历史绩效与流水全部作废）。
        本函数清空这两个标志并以当前净值重置峰值，让实例可以继续运行。

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        db: 数据库会话 | Async DB session.

    返回 | Returns:
        dict[str, Any]: 含实例 ID 与解除前的标志状态 | Instance id and previous flags.

    异常 | Raises:
        CustomException: 实例不存在或已删除 | Instance missing or deleted.
    """
    obj = await get_live_strategy(strategy_id, db)  # 查询实例（不存在则抛异常）| Fetch instance or raise
    account = dict(obj.account or {})  # 读取账户快照 | Read the account snapshot
    previous = {"halted": bool(account.get("halted")), "liquidated": bool(account.get("liquidated"))}  # 记录原状态 | Record previous flags
    # 用账本对象执行 resume，保证峰值重置口径与账本内部逻辑一致
    ledger = AccountLedger.from_snapshot(
        account, fee_rate=obj.fee_rate, slippage=obj.slippage,
        fee_schedule=_fee_schedule_for_strategy(obj.strategy_name),  # P7：恢复账本也用策略分层费率
    )  # 从快照恢复账本 | Restore the ledger
    ledger.resume()  # 清除熔断/强平并重置峰值 | Clear flags and re-base the peak
    obj.account = ledger.snapshot(price=float((obj.last_result or {}).get("price") or 0.0))  # 写回新快照 | Persist the new snapshot
    obj.last_error = None  # 清空错误，便于观察后续运行 | Clear the error for a clean restart
    await db.commit()  # 提交 | Commit
    logger.warning(f"量化实例风险状态已重置({strategy_id})：{previous}")  # 记录审计日志 | Log for auditing
    return {"strategy_id": strategy_id, "previous": previous}  # 返回结果 | Return the result


async def list_trade_records(
    db: AsyncSession,
    *,
    strategy_id: int | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[QuantTradeRecordModel]:
    """查询实时成交流水。

    目的 | Purpose:
        分页查询未删除的成交流水，可按策略 ID 过滤，按 ID 倒序返回。
        Query non-deleted trade records, optionally filtered by strategy id.

    参数 | Parameters:
        db: 数据库会话 | Async DB session.
        strategy_id: 可选策略 ID 过滤 | Optional strategy id filter.
        limit: 返回数量上限，默认 200 | Max number of rows, default 200.
        offset: 跳过条数（分页），默认 0 | Rows to skip (pagination), default 0.

    返回 | Returns:
        list[QuantTradeRecordModel]: 成交流水列表 | List of trade records.
    """
    stmt = select(QuantTradeRecordModel).where(QuantTradeRecordModel.is_deleted.is_(False))  # 构造查询：仅未删除流水 | Build query: non-deleted only
    if strategy_id is not None:  # 若指定策略 ID 则追加过滤 | Append filter when strategy id given
        stmt = stmt.where(QuantTradeRecordModel.strategy_id == strategy_id)  # 按策略 ID 过滤 | Filter by strategy id
    stmt = stmt.order_by(QuantTradeRecordModel.id.desc()).limit(limit).offset(max(0, int(offset)))  # 按 ID 倒序、分页 | Order by id desc with pagination
    return list((await db.execute(stmt)).scalars().all())  # 执行查询并转为列表返回 | Execute and return as a list


def _build_executor(
    obj: QuantLiveStrategyModel,
    ledger: AccountLedger,
) -> PaperExecutor | LiveExecutor:
    """按实例模式构造执行器。

    目的 | Purpose:
        根据实例的 mode 选择并构造对应的执行器（模拟盘/实盘）。
        Choose and build the executor based on the instance mode.

    参数 | Parameters:
        obj: 实时策略实例 | Live strategy instance.
        ledger: 账户账本 | Account ledger.

    返回 | Returns:
        PaperExecutor | LiveExecutor: 构造好的执行器 | The constructed executor.

    流程 | Flow:
        paper 模式直接返回 PaperExecutor；live 模式解密密钥后返回 LiveExecutor。
        Paper returns PaperExecutor; live decrypts secrets then returns LiveExecutor.
    """
    if obj.mode == RunMode.PAPER.value:  # 模拟盘模式走本地虚拟撮合 | Paper mode uses local virtual matching
        # 盘口缺失保守开关（审计 B6）：由配置 QUANT_REQUIRE_DEPTH 控制，默认关闭保持历史口径。
        # Conservative no-book flag (audit B6), configured via QUANT_REQUIRE_DEPTH (default off).
        return PaperExecutor(
            ledger,  # 账户账本 | Ledger
            fee_rate=obj.fee_rate,  # 手续费率 | Fee rate
            require_depth=bool(getattr(settings, "QUANT_REQUIRE_DEPTH", False)),  # 无盘口开仓保守开关 | Require book for entries
        )  # 返回模拟执行器 | Return the paper executor
    api_key = CryptoUtil.decrypt(obj.api_key) if obj.api_key else ""  # 解密 API Key（无则空串）| Decrypt API key or empty string
    api_secret = CryptoUtil.decrypt(obj.api_secret) if obj.api_secret else ""  # 解密 API Secret（无则空串）| Decrypt API secret or empty string
    # 构造实盘执行器：注入账本、解密后的密钥与 dry_run 开关
    # Build the live executor: inject ledger, decrypted secrets and the dry_run flag.
    executor = LiveExecutor(
        ledger,  # 账户账本 | Account ledger
        api_key=api_key,  # 解密后的 API Key | Decrypted API key
        api_secret=api_secret,  # 解密后的 API Secret | Decrypted API secret
        dry_run=bool(obj.dry_run),  # 是否仅模拟下单 | Whether to only simulate orders
        max_price_deviation=resolve_max_price_deviation(getattr(obj, "max_price_deviation", None)),  # 开仓偏离保护（实例优先，回退全局配置）| Entry deviation guard
        pretrade_rules=default_pretrade_rules(),  # L1 事前风控规则集（配置驱动，默认空）| Pre-trade rules
    )
    # 恢复上次对账时刻，使节流跨 tick 生效（审计 M14）| Restore the last sync instant so throttling survives ticks
    executor._last_sync = _LAST_SYNC.get(obj.id, 0.0)
    return executor


async def run_strategy_tick(
    strategy_id: int,
    *,
    db: AsyncSession,
    candles: list | None = None,
    execution_price: float | None = None,
    depth: tuple[float, float] | None = None,
    depth_levels: tuple[list[tuple[float, float]], list[tuple[float, float]]] | None = None,
    risk_only: bool = False,
    force: bool = False,
    fill_basis: str = "",
    spread_ratio: float = 0.0,
    funding_rate: float = 0.0,
) -> TickResult:
    """驱动单个实例运行一次 tick（同一实例串行执行），并持久化账本、结果、成交与状态。

    目的 | Purpose:
        调度器与页面上的"手动运行一次"都会调用本函数。若两者并发进入，
        它们会读到同一份 ``last_result``，``last_signal_bar`` 的幂等判断同时失效，
        同一根 K 线的信号会被重复下单——实盘下即真实的重复建仓。
        因此这里用"每实例一把进程内锁"把 tick 串行化：第二个调用会等待，
        待前一个落库后再运行，此时幂等判断已能看到新的信号 bar。
        Both the scheduler and the UI's "run once" call this function. If they enter
        concurrently they read the same ``last_result``, the ``last_signal_bar``
        idempotency check fails for both, and the same bar's signal is ordered twice —
        a real duplicate position in live mode. A per-instance in-process lock serialises
        ticks: the second caller waits, then runs after the first commit so the
        idempotency check sees the new signal bar.

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        db: 数据库会话 | Async DB session.
        candles: 可选的本地 K 线窗口；传入时不请求币安（便于离线验证）
            | Optional local candle window; when provided, Binance is not called.
        execution_price: 行情流给出的"下一根开盘价"，None 时由实现自行解析
            | Next-open price from the stream; resolved internally when None.
        depth: (买一量, 卖一量) 盘口深度，用于给成交设上限 | Top-of-book depth used to cap fills.
        risk_only: 只跑风控不跑策略（盘中 1 分钟风控检查）| Run risk only (intra-bar 1m risk check).
        force: 忽略数据库行锁占位（手动触发）| Ignore the DB row-lock claim (manual trigger).
        fill_basis: 行情流给出的成交价口径（next_open/mid_fallback）；空串时按 next_open
            | Fill-price basis reported by the stream; empty means next_open.
        spread_ratio: 半价差比例，仅 mid_fallback 时用于把中间价修正为可成交价
            | Half-spread used to turn a mid price into a tradeable one on mid_fallback.

    返回 | Returns:
        TickResult: 本次 tick 结果 | The tick result.

    流程 | Flow:
        取实例锁 -> 等待前一个 tick 结束 -> 执行 tick 实现 -> 返回结果。
        Acquire the instance lock -> wait for any in-flight tick -> run the implementation -> return.
    """
    async with _tick_lock(strategy_id):  # 同一实例的 tick 串行执行 | Serialise ticks per instance
        return await _run_strategy_tick_impl(  # 执行实际 tick 逻辑 | Run the actual tick logic
            strategy_id,  # 实例 ID | Instance id
            db=db,  # 数据库会话 | DB session
            candles=candles,  # 可选本地行情 | Optional local candles
            execution_price=execution_price,  # 事件驱动成交价 | Event-driven fill price
            depth=depth,  # 盘口深度 | Book depth
            depth_levels=depth_levels,  # 多档盘口（审计 B1）| Multi-level book
            risk_only=risk_only,  # 是否只跑风控 | Risk-only flag
            force=force,  # 是否忽略占位 | Whether to bypass the claim
            fill_basis=fill_basis,  # 成交价口径 | Fill-price basis
            spread_ratio=spread_ratio,  # 半价差比例 | Half-spread ratio
            funding_rate=funding_rate,  # 资金费率（审计 B2）| Funding rate
        )


def _skipped_result(obj: QuantLiveStrategyModel, reason: str) -> TickResult:  # 构造"未执行"的结果 | Build a "skipped" result
    """构造一个未执行 tick 的结果，供上层返回与展示 | Build a skipped-tick result for the caller to return and display.

    目的 | Purpose:
        行锁判定为"本根已由其他实例处理"时并没有真正运行策略，但仍需返回结构一致的
        结果对象，避免调用方做分支判断。
        When the row lock says another instance already ran this bar, the strategy did not run,
        but a structurally identical result must still be returned so callers need no branches.

    参数 | Parameters:
        obj (QuantLiveStrategyModel): 实例 | The instance.
        reason (str): 跳过原因 | Reason for skipping.

    返回 | Returns:
        TickResult: 带上次账户快照与说明日志的结果 | Result carrying the previous snapshot and an explanatory log.
    """
    last = obj.last_result or {}  # 上次结果 | Previous result
    return TickResult(  # 构造结果 | Build the result
        mode=obj.mode,  # 运行模式 | Run mode
        symbol=obj.symbol,  # 交易对 | Symbol
        interval=obj.interval,  # 周期 | Interval
        strategy=obj.strategy_name,  # 策略名 | Strategy name
        price=float(last.get("price") or 0.0),  # 上次价格 | Previous price
        equity=float(last.get("equity") or 0.0),  # 上次净值 | Previous equity
        cash=float(last.get("cash") or 0.0),  # 上次现金 | Previous cash
        position=dict(last.get("position") or {}),  # 上次持仓 | Previous position
        fills=[],  # 无成交 | No fills
        logs=[reason],  # 跳过原因 | Skip reason
        rejected=[],  # 无被拒订单 | No rejections
        tick_time=_naive_utc().isoformat(),  # 当前时间 | Current time
        signal_bar=str(last.get("signal_bar") or ""),  # 保留上次信号 bar（幂等不能丢）| Keep the previous signal bar for idempotency
        fill_basis="skipped",  # 口径标记为跳过 | Mark the basis as skipped
        leverage=float(getattr(obj, "leverage", 1.0) or 1.0),  # 实例杠杆 | Instance leverage
        liquidation_price=float(last.get("liquidation_price") or 0.0),  # 上次强平价 | Previous liquidation price
    )


async def _run_strategy_tick_impl(
    strategy_id: int,
    *,
    db: AsyncSession,
    candles: list | None = None,
    execution_price: float | None = None,
    depth: tuple[float, float] | None = None,
    depth_levels: tuple[list[tuple[float, float]], list[tuple[float, float]]] | None = None,
    risk_only: bool = False,
    force: bool = False,
    fill_basis: str = "",
    spread_ratio: float = 0.0,
    funding_rate: float = 0.0,
) -> TickResult:
    """驱动单个实例运行一次 tick，并持久化账本、结果、成交与状态。

    参数 | Parameters:
        strategy_id: 实例 ID | Instance ID.
        db: 数据库会话 | Async DB session.
        candles: 可选的本地 K 线窗口；传入时不请求币安（便于离线验证）
            | Optional local candle window; when provided, Binance is not called.
        execution_price: 事件驱动路径的成交价 | Fill price for the event-driven path.
        depth: 盘口深度 | Book depth.
        risk_only: 只跑风控 | Risk-only flag.
        force: 忽略行锁占位 | Bypass the row-lock claim.
        fill_basis: 行情流给出的成交价口径 | Fill-price basis from the stream.
        spread_ratio: 半价差比例 | Half-spread ratio.

    返回 | Returns:
        TickResult: 本次 tick 结果 | The tick result.

    流程 | Flow:
        行锁抢占 -> 取实例与账本 -> 构造执行器 -> 运行 tick（异常则落库并抛出）->
        持久化账户/结果/状态 -> 落成交流水 -> 提交返回。
        Claim the bar under a row lock -> fetch instance/ledger -> build executor -> run tick
        (persist+raise on error) -> persist account/result/status -> persist fills -> commit.
    """
    claimed, ok = await _claim_tick(  # 用数据库行锁抢占本根 K 线 | Claim this bar under a row lock
        strategy_id,  # 实例 ID | Instance id
        db,  # 数据库会话 | DB session
        force=force,  # 手动触发可绕过 | Manual runs may bypass
        touch=not risk_only,  # 风控心跳不写 last_tick_time | Risk heartbeats leave the claim column alone
    )
    if claimed is None:  # 实例不存在或已删除 | Missing or deleted
        raise CustomException(msg="实时策略实例不存在")  # 抛出业务异常 | Raise a domain exception
    if not ok:  # 本根已被其他实例处理 | Another instance handled this bar
        return _skipped_result(claimed, "本根 K 线已由其他实例处理，跳过以避免重复下单")  # 返回跳过结果 | Return the skipped result
    obj = claimed  # 使用已加锁读取的实例 | Use the instance read under the lock
    try:  # 策略文件可能被改动，读取失败时退化为无风控，让 run_tick 抛出可落库的错误 | Fall back to no risk if loading fails
        info = load_strategy(obj.strategy_name)  # 读取策略类以获取风控配置 | Load the strategy class to read risk config
        risk = RiskSettings.from_strategy(info.cls)  # 从策略类读取止损/熔断配置（与回测同一份）| Read risk config, identical to backtest
    except Exception as exc:  # noqa: BLE001 - 加载失败不应掩盖真正的运行错误 | Do not mask the real runtime error
        logger.warning(f"策略风控配置读取失败({obj.strategy_name})：{exc}")  # 记录告警 | Log a warning
        risk = RiskSettings()  # 退化为无风控 | Fall back to no risk rules
    # 真实下单走的是币安现货接口，没有保证金账户：此时按杠杆记账会与交易所余额长期偏离，
    # 因此强制回落到 1 倍并告警（而不是中断策略，避免已持仓的实例失去风控保护）。
    # Real orders go through Binance spot, which has no margin account. Booking leverage there
    # would drift from the exchange balance forever, so fall back to 1x with a warning instead
    # of aborting the tick (an open position still needs risk protection).
    leverage = float(getattr(obj, "leverage", 1.0) or 1.0)  # 实例配置的杠杆 | Configured leverage
    if obj.mode == RunMode.LIVE.value and not bool(obj.dry_run) and leverage > 1:  # 真实现货下单场景 | Real spot execution
        logger.warning(f"实盘现货不支持杠杆，实例 {obj.id} 已按 1 倍记账（配置为 {leverage} 倍）")  # 记录告警 | Log a warning
        leverage = 1.0  # 强制 1 倍 | Force 1x
    ledger = AccountLedger.from_snapshot(
        obj.account,
        fee_rate=obj.fee_rate,
        slippage=obj.slippage,
        risk=risk,
        leverage=leverage,
        fee_schedule=getattr(info.cls, "fee_schedule", None),  # 策略声明的分层费率表 | Layered fee schedule declared by the strategy
    )  # 从快照恢复账户账本（杠杆以实例配置为准）| Restore the ledger, using the instance's leverage
    # 单笔名义额上限（G7）：从账户快照注入账本，使定仓购买力受限于单笔上限
    ledger.max_order_notional = account_risk_limits(obj).max_order_notional  # 注入单笔上限 | Inject per-order cap
    # 构造执行器可能因缺少密钥/解密失败而抛异常（审计 M18）。必须在落库范围内捕获，
    # 否则实例会"运行中但每根 bar 都失败"，而 last_error 恒为 None，用户看不到任何原因。
    # Building the executor can fail on missing/undecryptable credentials (audit M18). It must be
    # inside the persist-on-error scope, otherwise the instance keeps failing with last_error=None.
    try:
        executor = _build_executor(obj, ledger)  # 按模式构造执行器 | Build executor by mode
    except Exception as exc:  # noqa: BLE001 - 构造失败需落库供页面排查 | Persist build failures for the UI
        obj.status = 2  # 标记异常状态 | Mark error status
        obj.last_error = f"执行器初始化失败：{exc}"  # 记录可读错误 | Store a readable error
        await db.commit()  # 提交错误信息 | Commit the error info
        raise  # 上抛交由调用方处理 | Re-raise for the caller
    # 实盘现货不能做空：策略里若有 sellshort/buycover 分支，回测会成交、实盘会静默拒单，
    # 绩效完全不可比。这里在真实现货实例上告警一次，避免"回测赚钱、实盘空仓"的困惑。
    # Spot live cannot short: a strategy with sellshort/buycover branches trades in the backtest but
    # gets silently rejected live, making performance incomparable. Warn once per instance so the
    # "profitable backtest, idle live account" surprise does not happen.
    if isinstance(executor, LiveExecutor) and not executor.dry_run and ("sellshort" in vars(info.cls) or "buycover" in vars(info.cls)):  # 真实现货 + 含空头分支 | Real spot with short branches
        if obj.id not in _SPOT_SHORT_WARNED:  # 每个实例只告警一次 | Warn once per instance
            _SPOT_SHORT_WARNED.add(obj.id)  # 记录已告警 | Remember the warning
            logger.warning(f"策略 {obj.strategy_name} 含 sellshort/buycover 分支，但实盘现货不支持做空，这些信号将被拒绝")  # 记录告警 | Log the warning
    # 实盘先与交易所对账：用真实可用余额覆盖虚拟资金，避免按 10000 虚拟本金下真实单
    # Reconcile first in live mode: overwrite virtual cash with the real balance before sizing.
    # P2：上一 tick 因一致性问题持久化的阻断标志在下一 tick 继续生效（平仓/止损放行）
    entries_blocked = bool((obj.account or {}).get("consistency_blocked"))  # 一致性阻断标志 | Persisted consistency block
    # 实例短标签（G5）：共享账户时用实例 ID 区分订单归属，对账据此过滤本实例流水
    client_id_tag = f"i{obj.id}"  # 实例标签（如 i7）| Instance tag
    if isinstance(executor, LiveExecutor) and not executor.dry_run:  # 仅真实下单的实盘实例需要对账 | Only real live instances need reconciliation
        last_price = float((obj.last_result or {}).get("price") or 0.0)  # 上次 tick 价格，用于持仓成本兜底 | Last tick price for cost fallback
        # 对账节流 30 秒：1 分钟周期下每根都做一次，同时避免 1m 风控检查触发额外 4 次 REST
        # Throttle to 30s: reconcile once per bar at 1m, avoiding four extra REST calls per 1m risk check.
        account_share = await _compute_account_share(db, obj)  # L3：共享账户资金权重（单实例=1）| Shared-account share
        summary = executor.sync_from_exchange(
            obj.symbol, price=last_price, min_interval=30.0,
            client_id_tag=client_id_tag,  # G5：按实例标签过滤成交流水 | Filter fills by instance
            account_share=account_share,  # L3：<1 时按份额分配现金、按本实例流水归属持仓 | Instance-level allocation
        )  # 余额/成交/挂单全量对账 | Full reconciliation
        _LAST_SYNC[obj.id] = float(getattr(executor, "_last_sync", 0.0) or 0.0)  # 回写对账时刻，跨 tick 节流（审计 M14）| Persist the sync instant
        if summary.get("changed"):  # 有变化时记录，便于审计 | Log when something changed
            logger.info(f"实盘对账修正({obj.symbol})：{summary}")  # 记录修正明细 | Log the adjustments
        # 对账失败必须 fail-closed（审计 M1）：此时账本仍是虚拟本金/旧余额，
        # 若继续按它计算仓位并下真实单，会出现超买或数量错位。
        # 用独立标记 entries_blocked 表示"禁止开仓"，不改写 risk_only，
        # 以免影响占位写入（_touch_tick_time）与风控心跳语义。
        # Reconciliation failure must fail closed (audit M1). Use a dedicated flag instead of
        # rewriting risk_only, which also controls claim writes and heartbeat semantics.
        if summary.get("ok") is False:  # 对账失败 | Reconciliation failed
            entries_blocked = True  # 禁止本轮开仓 | Block entries for this tick
            logger.error(f"实盘对账失败({obj.symbol})，本轮禁止开仓：{summary.get('error')}")  # 记录原因 | Log the reason
            obj.last_error = f"实盘对账失败，本轮禁止开仓：{summary.get('error')}"  # 落库供页面查看 | Persist for the UI
        # 持仓归属守卫（审计 S5）：多个实例共用同一交易所账户时，账户仓位应等于
        # "各实例分配之和 + 用户手工仓位"。若存在无法归属的差额，继续开仓会让实例互相踩踏
        # （A 的止损平掉 B 的仓）。这里按同账户(symbol)汇总其它实例的持仓做校验。
        # Position ownership guard (audit S5): with several instances sharing one venue account,
        # the account position should equal the sum of allocations. An unattributable remainder
        # means instances are stepping on each other, so entries are blocked.
        try:
            account_qty = float((obj.account or {}).get("long_qty") or 0.0)  # 本实例持仓（对账后=账户真实）| This instance's reconciled position
            siblings = await _sum_sibling_positions(db, obj)  # 同账户其它实例分配之和 | Allocations of sibling instances
            evaluation = evaluate_ownership(
                OwnershipSnapshot(
                    account_qty=account_qty,
                    allocated_qty=account_qty,  # 本实例自身已计入 account_qty | This instance is already in account_qty
                    protected_qty=0.0,
                )
            )  # 仅当 siblings>0 才有意义 | Only meaningful when siblings exist
            if siblings > 1e-12 and account_qty > 1e-12:  # 存在同账户其它实例 | Siblings share the account
                # L3 共享账户已按实例分配持仓：本实例 account_qty 是自身归属量，
                # siblings 是其它实例分配之和。分配合计应 <= 账户真实持仓；
                # 若超出说明存在重复归属，必须拦截开仓防止互相平仓。
                # With L3 allocation, account_qty is this instance's own share and siblings
                # are other instances' shares; sum must not exceed the real account position.
                full_account_qty = float(summary.get("account_long_qty") or 0.0) if isinstance(summary, dict) else 0.0
                if full_account_qty <= 0:  # 对账未返回账户全量时保守取分配和 | Fallback: assume sum is full
                    full_account_qty = account_qty + siblings  # 分配和即视为账户量 | Treat allocation sum as account
                evaluation = evaluate_ownership(
                    OwnershipSnapshot(
                        account_qty=full_account_qty,  # 账户真实持仓 | Real account position
                        allocated_qty=account_qty + siblings,  # 各实例分配之和 | Sum of allocations
                        tolerance=1e-8,
                    ),
                    block_over_allocation=True,  # 重复归属必须拦截（L7）| Block double-counting
                )
            if not is_entry_allowed(evaluation):  # 归属不明 | Ownership unclear
                entries_blocked = True  # 禁止开仓，平仓照常 | Block entries, allow exits
                logger.warning(f"持仓归属守卫拦截开仓({obj.symbol})：{evaluation.reason}")  # 记录拦截 | Log the block
                obj.last_error = f"持仓归属不明，本轮禁止开仓：{evaluation.reason}"  # 落库供页面查看 | Persist for the UI
        except Exception as exc:  # noqa: BLE001 - 守卫失败不应中断交易，但需记录 | Guard failure must not stop trading
            logger.warning(f"持仓归属校验失败({obj.symbol})：{exc}")  # 记录告警 | Log a warning
        # 账户级全局风控（审计 M8）：策略级风控只约束单个实例，多实例并发时账户整体仍可能超限。
        # 限额默认全 0（不启用），由部署方按账户风险偏好配置后生效。
        # Account-level risk (audit M8): strategy-level risk only constrains one instance; with
        # several instances the account as a whole can still exceed its budget. Limits default to
        # 0 (disabled) and take effect once configured.
        try:
            account = dict(obj.account or {})  # 账户快照 | Account snapshot
            equity_now = float(account.get("equity") or account.get("initial_cash") or 0.0)  # 当前净值 | Current equity
            # 跨日重置日初净值基准（G7）：单日亏损上限应基于当日净值，而非累计亏损
            refreshed = refresh_daily_start_equity(account, equity_now)  # 刷新日初基准 | Refresh baseline
            if refreshed != account:  # 有变化才写回 | Write back only when changed
                account = refreshed  # 使用新快照 | Use refreshed snapshot
                obj.account = refreshed  # 持久化新基准 | Persist new baseline
            long_qty = float(account.get("long_qty") or 0.0)  # 多头持仓 | Long quantity
            short_qty = float(account.get("short_qty") or 0.0)  # 空头持仓 | Short quantity
            price_now = float((obj.last_result or {}).get("price") or 0.0)  # 最近价格 | Latest price
            position_notional = (abs(long_qty) + abs(short_qty)) * max(0.0, price_now)  # 持仓名义额 | Position notional
            limits = account_risk_limits(obj)  # 账户级限额（从快照读取，L6）| Account limits from snapshot
            risk_eval = evaluate_account_risk(  # 校验账户级限额 | Evaluate account limits
                current_equity=equity_now,
                position_notional=position_notional,
                limits=limits,
            )
            if risk_eval.decision == "BLOCK":  # 超限 | Limit exceeded
                entries_blocked = True  # 禁止开仓，平仓照常 | Block entries, allow exits
                logger.warning(f"账户级风控拦截开仓({obj.symbol})：{risk_eval.reason}")  # 记录拦截 | Log the block
                obj.last_error = f"账户级风控拦截开仓：{risk_eval.reason}"  # 落库供页面查看 | Persist for the UI
        except Exception as exc:  # noqa: BLE001 - 风控校验失败不应中断交易 | Risk check failure must not stop trading
            logger.warning(f"账户级风控校验失败({obj.symbol})：{exc}")  # 记录告警 | Log a warning
    allow_short = bool(obj.allow_short) if obj.mode == RunMode.PAPER.value else bool(obj.allow_short and obj.dry_run)  # 计算是否允许做空：实盘仅 dry_run 时允许 | Decide if shorting is allowed
    # 交易对规则（最小名义额等）来自币安 exchangeInfo，带进程缓存与 TTL：命中时是纯内存读，
    # 不会阻塞事件循环；查询失败退化为"无约束"，不因规则接口抖动而中断交易。
    # 盘中风控心跳只平仓，而平仓豁免最小名义额，所以心跳不查询规则，避免首次心跳被网络拖慢。
    # Venue rules (min notional and friends) come from Binance exchangeInfo behind a process cache:
    # a hit is a pure memory read, so the event loop never blocks, and a failed lookup degrades to
    # "unconstrained" instead of stopping trading over a flaky rules endpoint. Intra-bar heartbeats
    # only exit positions and exits are exempt from the floor, so they skip the lookup entirely.
    venue_rules = await symbol_rules(obj.symbol) if not risk_only else {}  # 心跳不查规则 | Heartbeats skip the lookup
    min_notional = float(venue_rules.get("min_notional") or 0.0)  # 最小名义额（计价币）| Minimum notional in the quote asset
    # LOT_SIZE 数量规整（P1）：从交易所规则读取，三模式同口径建仓
    lot_step = float(venue_rules.get("step_size") or 0.0)  # 数量步长 | Lot step
    lot_min_qty = float(venue_rules.get("min_qty") or 0.0)  # 最小数量 | Lot minimum
    # 运行一次 tick；任何失败都落库以便页面排查，然后重新抛出
    # Run one tick; persist any failure for UI troubleshooting, then re-raise.
    try:
        result = await run_tick(
            mode=obj.mode,  # 运行模式 | Run mode
            executor=executor,  # 执行器实例 | Executor instance
            ledger=ledger,  # 账户账本 | Account ledger
            strategy_name=obj.strategy_name,  # 策略名称 | Strategy name
            symbol=obj.symbol,  # 交易对 | Symbol
            interval=obj.interval,  # K 线周期 | Candle interval
            candles=candles,  # 可选本地 K 线窗口 | Optional local candle window
            allow_short=allow_short,  # 是否允许做空 | Whether shorting is allowed
            drop_unclosed=True,  # 丢弃未收盘 K 线，与回测时序对齐 | Drop the forming candle to match backtest timing
            last_signal_bar=str((obj.last_result or {}).get("signal_bar") or ""),  # 上次已处理的信号 bar（幂等）| Last processed signal bar for idempotency
            execution_price=execution_price,  # 事件驱动成交价（新 bar 开盘）| Event-driven fill price
            depth=depth,  # 盘口深度约束 | Book depth constraint
            depth_levels=depth_levels,  # 多档盘口（审计 B1）| Multi-level book
            risk_only=risk_only,  # 只跑风控（盘中 1m 检查）| Risk-only intra-bar check
            fill_basis_hint=fill_basis,  # 成交价口径（next_open/mid_fallback）| Fill-price basis
            spread_ratio=spread_ratio,  # 半价差（仅 mid_fallback 生效）| Half-spread for mid-based fills
            min_notional=min_notional,  # 交易所最小名义额，模拟盘同口径校验 | Same venue floor for paper mode
            entries_blocked=entries_blocked,  # 对账失败时禁止开仓（退出仍放行）| Block entries after a failed reconciliation
            funding_rate=funding_rate,  # 资金费率（审计 B2）| Funding rate
            lot_step=lot_step,  # LOT_SIZE 数量步长（P1）| Lot step
            lot_min_qty=lot_min_qty,  # LOT_SIZE 最小数量（P1）| Lot minimum
            client_id_tag=client_id_tag,  # G5：实例标签写入订单号 | Instance tag in order id
        )
    except Exception as exc:  # noqa: BLE001 - 任何失败落库，供页面排查 | Persist any failure for UI troubleshooting
        # 区分可重试错误与致命错误：网络抖动/限流/交易所维护属可重试，
        # 若也置 status=2，实例会被轮询循环判定为"已停止"而永久退出，
        # 持仓随之失去风控保护（审计 M5）。可重试错误保持 status=1，仅记录 last_error。
        # Distinguish retryable from fatal errors: flipping status=2 on a transient network
        # error makes the poll loop exit permanently and drops risk protection (audit M5).
        if _is_retryable_error(exc):  # 可重试 | Retryable
            obj.last_error = str(exc)  # 记录错误但不改状态 | Record the error, keep running
            logger.warning(f"量化实时策略 tick 可重试失败({strategy_id})，保持运行：{exc}")  # 告警 | Warn
        else:  # 致命错误 | Fatal
            obj.status = 2  # 标记异常状态 | Mark error status
            obj.last_error = str(exc)  # 记录错误文案 | Store error message
        _touch_tick_time(obj, risk_only=risk_only)  # 心跳失败同样不写占位 | Failed heartbeats leave the claim alone too
        await db.commit()  # 提交错误信息 | Commit the error info
        raise  # 重新抛出异常交由调用方处理 | Re-raise for the caller

    # 持久化账户与最近结果 | Persist account snapshot and latest result
    # 必须传入当前价：AccountLedger.snapshot() 只在 price>0 时计算 equity，
    # 否则 equity 恒为 0，前端"净值/收益"列会对所有实例显示 0.00 / -100%。
    # Pass the current price: snapshot() only computes equity when price > 0, otherwise the
    # UI net-value column shows 0.00 / -100% for every instance.
    obj.account = executor.snapshot(price=float(result.price or 0.0))  # 写回带净值的最新账户快照 | Persist the snapshot including equity
    payload = result.to_dict()  # 转成可落库字典 | Convert into a persistable dict
    if risk_only:  # 盘中风控结果不能覆盖信号 bar | An intra-bar risk result must not overwrite the signal bar
        previous = dict(obj.last_result or {})  # 取上次结果 | Read the previous result
        payload["signal_bar"] = str(previous.get("signal_bar") or "")  # 保留原信号 bar（幂等关键）| Keep the previous signal bar
        payload["risk_bar"] = result.signal_bar  # 单独记录风控所用 bar | Record the risk bar separately
    obj.last_result = payload  # 写回最近一次 tick 结果 | Write back latest tick result
    obj.last_error = result.error  # 写回本次错误信息（可能为 None）| Write back latest error (may be None)
    _touch_tick_time(obj, risk_only=risk_only)  # 心跳不刷新占位，避免吞掉信号 tick | Heartbeats must not refresh the claim
    if obj.status == 2:  # 若之前处于异常状态 | If previously in error status
        obj.status = 1  # 异常后成功运行，自动恢复运行状态 | Recover running status after a successful tick

    # 落成交流水 | Persist trade fills
    for fill in result.fills:  # 遍历本次成交列表 | Iterate over the fills
        trade_time: datetime | None = None  # 成交时间初始化为 None | Initialize trade time to None
        if fill.get("timestamp"):  # 若成交记录带时间戳 | If the fill carries a timestamp
            try:
                trade_time = datetime.fromisoformat(str(fill["timestamp"])).replace(tzinfo=None)  # 解析 ISO 时间并去掉时区 | Parse ISO time and strip tzinfo
            except ValueError:  # 时间戳格式非法时回退 | Fall back when timestamp is malformed
                trade_time = _naive_utc()  # 使用当前 UTC 时间兜底 | Fall back to current UTC time
        db.add(
            QuantTradeRecordModel(
                strategy_id=obj.id,  # 关联策略 ID | Associated strategy id
                mode=result.mode,  # 运行模式 | Run mode
                symbol=result.symbol,  # 交易对 | Symbol
                side=fill["side"],  # 买卖方向 | Buy/sell side
                qty=float(fill["qty"]),  # 成交数量 | Filled quantity
                price=float(fill["price"]),  # 成交价格 | Filled price
                fee=float(fill["fee"]),  # 手续费 | Fee
                pnl=(float(fill["pnl"]) if fill.get("pnl") is not None else None),  # 盈亏（有则转 float）| PnL if present
                reason=fill.get("reason"),  # 成交原因 | Fill reason
                # 订单标识（审计 M17）：便于把 DB 流水与交易所订单逐一核对。
                # Order identifiers (audit M17) so rows can be reconciled against exchange orders.
                client_order_id=(str(fill.get("client_order_id")) if fill.get("client_order_id") else None),  # 幂等单号 | Client order id
                exchange_order_id=(str(fill.get("order_id")) if fill.get("order_id") else None),  # 交易所单号 | Exchange order id
                trade_time=trade_time or _naive_utc(),  # 成交时间（兜底当前时间）| Trade time (fallback now)
                created_id=obj.created_id,  # 创建人（审计）| Creator id (audit)
            )
        )
    # 订单事件落库：与上成交流水同一 commit 原子写入，避免事件丢失或半写入
    # Order events share the same commit with fills for atomic persistence.
    for event in _order_event_rows(result, obj):  # 遍历事件行 | Iterate event rows
        db.add(event)  # 加入会话 | Add to session
    await db.commit()  # 提交账本、结果、流水与事件 | Commit ledger, result, fills and events
    await db.refresh(obj)  # 刷新实例 | Refresh the instance

    # 模拟盘一致性自检（审计 B7）：模拟盘没有交易所对账兜底，崩溃丢流水会让账本与流水
    # 一起漂移且无告警。这里用该实例全量流水复算多头持仓，与账本快照比对，不一致则告警。
    # Paper consistency self-check: no exchange reconciliation exists for paper mode, so replay
    # the instance's full fill history against the ledger snapshot and warn on drift.
    if obj.mode == RunMode.PAPER.value:  # 仅模拟盘 | Paper mode only
        try:  # 自检失败不应影响 tick 结果 | A failed self-check must not break the tick
            rows = await list_trade_records(db, strategy_id=obj.id, limit=1000)  # 取全量流水（上限 1000）| Fetch fills
            replay_trades = [
                {"side": str(getattr(row, "side", "") or ""), "qty": float(getattr(row, "qty", 0.0) or 0.0)}
                for row in rows
            ]  # 转成复算输入 | Convert to replay input
            report = check_paper_consistency(
                ledger_long_qty=float((obj.account or {}).get("long_qty") or 0.0),
                ledger_short_qty=float((obj.account or {}).get("short_qty") or 0.0),  # G13：空头也校验 | Check shorts too
                trades=replay_trades,
            )  # 一致性校验 | Consistency check
            alert = paper_consistency_alert(report)  # 不一致或窗口截断都要告警 | Alert on drift or truncated window
            if alert:  # 需要告警 | Alert required
                logger.error(f"模拟盘账本一致性告警({obj.symbol} id={obj.id})：{alert}")  # 记录错误 | Log error
                # 写回 last_result 让页面可见（commit 后补写，需再提交一次）| Persist to last_result for UI visibility
                latest = dict(obj.last_result or {})  # 取现有结果 | Current result
                latest["error"] = (str(latest.get("error") or "") + "；" if latest.get("error") else "") + alert  # 追加告警 | Append warning
                obj.last_result = latest  # 写回 | Write back
                # P2 灰度：开关开启时把阻断标志持久化到账户快照，下一 tick 继续挡开仓（放平仓）
                block_enabled = bool(getattr(settings, "QUANT_PAPER_CONSISTENCY_BLOCK", False))
                should_block = decide_consistency_block(alert=alert, block_enabled=block_enabled, already_blocked=False)
                if should_block:  # 需要阻断 | Block entries
                    snap = dict(obj.account or {})  # 账户快照 | Account snapshot
                    snap["consistency_blocked"] = True  # 持久化阻断标志 | Persist block flag
                    snap["consistency_block_reason"] = alert  # 记录原因 | Record reason
                    obj.account = snap  # 写回账户快照 | Write back
                    entries_blocked = True  # 本 tick 也阻断（结果尚未落库，下一 tick 由快照继续挡）| Block this tick too
                await db.commit()  # 提交告警与阻断标志 | Commit warning and block flag
        except Exception as exc:  # noqa: BLE001 - 自检异常只告警 | Self-check errors only warn
            logger.warning(f"模拟盘一致性自检失败(id={obj.id})：{type(exc).__name__}: {exc}")  # 记录告警 | Log warning
    return result  # 返回本次 tick 结果 | Return the tick result


def _order_event_rows(result: Any, obj: Any) -> list[QuantOrderEventModel]:
    """把一次 tick 的 rejected/execution_errors/unfilled/fills 摊平成订单事件行。

    纯函数，不触碰数据库：仅按事件类型组装模型对象，落库由调用方在同一事务内完成。
    成交事件映射 client_order_id/order_id；event_time 复用成交流水的 ISO 解析口径
    （非法时间回退当前 UTC）。

    参数:
        result (TickResult): 本次 tick 结果 | Tick result carrying event lists.
        obj (QuantLiveStrategyModel): 实时策略实例，提供 id/mode/symbol/created_id | Instance.

    返回:
        list[QuantOrderEventModel]: 待落库的事件行 | Event rows to persist.
    """
    rows: list[QuantOrderEventModel] = []  # 事件行累积 | Accumulate event rows
    base = {  # 公共字段 | Common fields
        "strategy_id": obj.id,  # 关联实例 ID | Strategy id
        "mode": result.mode,  # 运行模式 | Run mode
        "symbol": result.symbol,  # 交易对 | Symbol
        "created_id": getattr(obj, "created_id", None),  # 审计创建人 | Audit creator
    }

    for message in result.rejected or []:  # 被拒事件 | Rejected events
        rows.append(QuantOrderEventModel(event_type="rejected", reason=str(message), **base))  # 落一行 | Append row

    for message in result.execution_errors or []:  # 执行异常事件 | Execution-error events
        rows.append(QuantOrderEventModel(event_type="execution_error", reason=str(message), **base))  # 落一行 | Append row

    for detail in result.unfilled or []:  # 未成交事件 | Unfilled events
        detail = detail or {}  # 空明细兜底 | Tolerate empty detail
        rows.append(
            QuantOrderEventModel(  # 构造未成交事件 | Build unfilled event
                event_type="unfilled",  # 类型 | Type
                side=str(detail.get("side") or "") or None,  # 方向 | Side
                qty=(float(detail["qty"]) if detail.get("qty") is not None else None),  # 数量 | Quantity
                reason=str(detail.get("reason") or "") or None,  # 原因 | Reason
                **base,  # 公共字段 | Common fields
            )
        )  # 明细结束 | End of detail

    for fill in result.fills or []:  # 成交事件 | Fill events
        fill = fill or {}  # 空成交兜底 | Tolerate empty fill
        event_time: datetime | None = None  # 事件时间 | Event time
        if fill.get("timestamp"):  # 有时间戳才解析 | Parse only when present
            try:  # ISO 解析 | ISO parsing
                event_time = datetime.fromisoformat(str(fill["timestamp"])).replace(tzinfo=None)  # 去掉时区适配无时区列 | Strip tzinfo
            except ValueError:  # 非法时间兜底 | Malformed timestamp
                event_time = _naive_utc()  # 当前 UTC | Current UTC
        rows.append(
            QuantOrderEventModel(  # 构造成交事件 | Build fill event
                event_type="fill",  # 类型 | Type
                side=str(fill.get("side") or "") or None,  # 方向 | Side
                qty=(float(fill["qty"]) if fill.get("qty") is not None else None),  # 成交数量 | Fill qty
                price=(float(fill["price"]) if fill.get("price") is not None else None),  # 成交价格 | Fill price
                reason=str(fill.get("reason") or "") or None,  # 成交原因 | Fill reason
                client_order_id=(str(fill.get("client_order_id")) if fill.get("client_order_id") else None),  # 幂等单号 | Client order id
                exchange_order_id=(str(fill.get("order_id")) if fill.get("order_id") else None),  # 交易所单号 | Exchange order id
                event_time=event_time or _naive_utc(),  # 事件时间兜底 | Event time fallback
                **base,  # 公共字段 | Common fields
            )
        )  # 成交事件结束 | End of fill
    return rows  # 返回全部事件行 | Return all event rows


def _advance_signal_seq(signal_seq: int, current_seq: int, *, success: bool) -> int:
    """仅在信号 tick 成功后推进序号；失败时保留旧值，下一轮重试同一根信号 bar（G4）。

    若失败也推进，则 `full_tick = current_seq != signal_seq` 恒为 False，
    该根信号永久丢失（最长数小时不再重算），可重试错误分类也救不了。
    """
    return current_seq if success else signal_seq  # 成功才推进 | Advance only on success


class RuntimeManager:
    """进程内实时策略调度器：为每个运行中的实例维护一个 asyncio 任务。

    目的 | Purpose:
        在进程内为每个运行中的策略实例创建并维护一个 asyncio 轮询任务，按周期
        驱动 tick，并支持启动、停止、恢复与关闭。
        Create and maintain one asyncio polling task per running strategy
        instance in-process, driving ticks by interval, with start/stop/restore/
        shutdown support.

    关键属性 | Key attributes:
        _tasks: ``dict[int, asyncio.Task]``，实例 ID 到其轮询任务的映射
            | Mapping from strategy id to its polling task.
        _running: ``bool``，调度器运行标志（预留）| Scheduler running flag (reserved).
    """

    def __init__(self) -> None:
        """初始化调度器。

        目的 | Purpose:
            初始化任务表与运行标志为空/关闭状态。
            Initialize the task map to empty and the running flag to False.
        """
        self._tasks: dict[int, asyncio.Task] = {}  # 实例 ID -> 轮询任务映射 | Map of strategy id -> polling task
        self._running = False  # 调度器运行标志（初始关闭）| Scheduler running flag (initially False)

    def is_running(self, strategy_id: int) -> bool:
        """实例是否已有运行任务。

        目的 | Purpose:
            判断实例当前是否存在未完成的任务。
            Check whether an instance currently has an unfinished task.

        参数 | Parameters:
            strategy_id: 实例 ID | Instance ID.

        返回 | Returns:
            bool: 存在且未完成任务时为 True | True if a task exists and is not done.
        """
        task = self._tasks.get(strategy_id)  # 取该实例的任务（可能不存在）| Get the task for the instance (may be absent)
        return task is not None and not task.done()  # 任务存在且未完成才算运行中 | Running only if task exists and is not done

    async def start(self, strategy_id: int) -> None:
        """启动实例轮询任务。

        目的 | Purpose:
            将实例状态置为运行，并为其创建轮询任务（若尚未运行）。
            Set the instance status to running and create a polling task if not
            already running.

        参数 | Parameters:
            strategy_id: 实例 ID | Instance ID.

        返回 | Returns:
            None: 无返回值 | No return value.
        """
        from app.core.database import async_db_session  # 导入异步数据库会话上下文 | Import the async DB session context manager

        async with async_db_session() as db:  # 打开数据库会话 | Open a DB session
            obj = await get_live_strategy(strategy_id, db)  # 查询实例（不存在则抛异常）| Fetch instance or raise
            if obj.status == 1 and self.is_running(strategy_id):  # 已在运行则无需重复处理 | Already running, nothing to do
                return  # 直接返回 | Return early
            obj.status = 1  # 置为运行状态 | Set status to running
            obj.last_error = None  # 清空错误 | Clear last error
            await db.commit()  # 提交状态变更 | Commit the status change

        if self.is_running(strategy_id):  # 会话外再次确认，避免重复建任务 | Re-check outside session to avoid duplicate tasks
            return  # 已运行则直接返回 | Return early
        task = asyncio.create_task(self._loop(strategy_id), name=f"quant-live-{strategy_id}")  # 创建命名轮询任务 | Create a named polling task
        self._tasks[strategy_id] = task  # 记录任务到映射表 | Store the task in the map
        logger.info(f"✅ 量化实时策略启动：{strategy_id} ({obj.mode})")  # 记录启动日志 | Log successful start

    async def stop(self, strategy_id: int) -> None:
        """停止实例轮询任务并落库状态。

        目的 | Purpose:
            取消实例的轮询任务，并将数据库状态置为停止。
            Cancel the instance's polling task and set DB status to stopped.

        参数 | Parameters:
            strategy_id: 实例 ID | Instance ID.

        返回 | Returns:
            None: 无返回值 | No return value.
        """
        from app.core.database import async_db_session  # 导入异步数据库会话上下文 | Import the async DB session context manager

        task = self._tasks.pop(strategy_id, None)  # 取出并移除任务 | Pop the task from the map
        # 清理该实例的进程内标记："已告警"标记属于实例级状态，停止后应释放。
        # 心跳占位已落库（last_risk_time），停止时无需也不能在内存里清理。
        # Drop the per-instance in-process flag; the heartbeat claim now lives in the database
        # (last_risk_time), so there is nothing to clear in memory.
        _SPOT_SHORT_WARNED.discard(strategy_id)  # 清掉告警标记 | Drop the warned flag
        if task and not task.done():  # 任务存在且未完成时取消 | Cancel if the task exists and is unfinished
            task.cancel()  # 请求取消任务 | Request task cancellation
            try:
                await task  # 等待取消完成 | Await the cancellation
            except asyncio.CancelledError:  # 捕获取消异常属正常 | CancelledError is expected
                pass  # 忽略取消异常 | Ignore the cancellation error
        async with async_db_session() as db:  # 打开数据库会话 | Open a DB session
            obj = await db.get(QuantLiveStrategyModel, strategy_id)  # 按主键查询实例 | Fetch instance by primary key
            if obj and not obj.is_deleted:  # 实例存在且未删除才更新 | Update only if instance exists and is not deleted
                # 停止后轮询任务不再运行，风控（止损/熔断）也随之失效。
                # 若此时仍有持仓，必须明确告知用户"敞口已无保护"，否则会出现
                # "点了停止、以为安全了，实际仓位裸奔"（审计 M6）。
                # Stopping also disables risk evaluation. Warn loudly when a position is still
                # open, otherwise the user believes stopping made them safe while exposure remains.
                account = dict(obj.account or {})  # 读取账户快照 | Read the account snapshot
                long_qty = float(account.get("long_qty") or 0.0)  # 多头持仓 | Long position
                short_qty = float(account.get("short_qty") or 0.0)  # 空头持仓 | Short position
                if abs(long_qty) > 1e-12 or abs(short_qty) > 1e-12:  # 仍有持仓 | Position still open
                    warning = (
                        f"实例已停止，但仍有持仓（多头 {long_qty:g} / 空头 {short_qty:g}），"
                        "止损与熔断已停止评估，请手动平仓或重新启动"
                    )
                    obj.last_error = warning  # 落库供页面展示 | Persist for the UI
                    logger.warning(f"量化实例停止但仍有持仓({strategy_id})：多 {long_qty:g} 空 {short_qty:g}")  # 记录告警 | Log a warning
                obj.status = 0  # 置为停止状态 | Set status to stopped
                await db.commit()  # 提交状态变更 | Commit the status change

    async def _loop(self, strategy_id: int) -> None:
        """事件驱动循环：由行情推送的收盘事件驱动 tick，REST 轮询只做兜底。

        目的 | Purpose:
            旧实现 ``sleep(周期)`` 有两个问题：相位随 tick 耗时漂移、收盘后固定延迟，
            策略总是在"行情已经走了一段"之后才决策。改为订阅 kline 收盘事件后，tick
            在收盘瞬间触发；同时订阅 bookTicker 拿到盘口深度。对周期大于 1 分钟的实例，
            额外用 1 分钟收盘事件做**风控专检**，把止损发现延迟从一根大周期缩短到 1 分钟。
            The old ``sleep(period)`` drifted in phase and always decided after a fixed delay.
            Subscribing to the kline close event fires the tick at the close itself and the
            bookTicker subscription supplies depth. For intervals above one minute, 1m closes
            drive risk-only checks, cutting stop-detection lag from one big bar to one minute.

        参数 | Parameters:
            strategy_id: 实例 ID | Instance ID.

        返回 | Returns:
            None: 无返回值 | No return value.

        流程 | Flow:
            读实例 → 订阅行情 → 等待收盘事件 → 新 K 线则全量 tick、否则风控专检 →
            行情不可用时退回 REST 轮询 → 取消/停止时退订并清理任务。
            Read instance → subscribe → wait for a close → full tick on a new bar (risk-only
            otherwise) → fall back to REST polling when the stream is unavailable →
            unsubscribe and clean up on cancellation/stop.
        """
        from app.core.database import async_db_session  # 导入异步数据库会话上下文 | Import the async DB session context manager

        symbol = ""  # 交易对 | Symbol
        interval = "1m"  # K 线周期 | Candle interval
        bar_seconds = 60  # bar 周期秒数 | Bar period in seconds
        async with async_db_session() as db:  # 打开数据库会话读取周期 | Open a DB session to read the interval
            obj = await db.get(QuantLiveStrategyModel, strategy_id)  # 按主键查询实例 | Fetch instance by primary key
            if obj is None or obj.is_deleted:  # 实例不存在则直接退出 | Exit when the instance is missing
                self._tasks.pop(strategy_id, None)  # 清理任务映射 | Clean up the task map
                return  # 结束循环 | End the loop
            symbol = obj.symbol  # 记录交易对 | Remember the symbol
            interval = obj.interval  # 记录周期 | Remember the interval
            bar_seconds = interval_to_seconds(obj.interval)  # 周期秒数 | Bar period in seconds

        drive_interval = interval if bar_seconds <= 60 else "1m"  # 驱动周期：大周期用 1m 做风控心跳 | Driving interval: 1m heartbeats for larger bars
        subscribed = False  # 是否成功订阅推送 | Whether the stream subscription succeeded
        signal_seq = 0  # 已处理的信号序号 | Processed signal counter
        try:  # 订阅失败时退回 REST 轮询，功能不缺失 | Fall back to REST polling when subscribing fails
            await market_stream.subscribe(symbol, interval)  # 订阅信号周期的 K 线 | Subscribe to the signal interval
            if drive_interval != interval:  # 大周期额外订阅 1m 心跳 | Extra 1m heartbeat for larger bars
                await market_stream.subscribe(symbol, drive_interval)  # 订阅 1m | Subscribe to 1m
            subscribed = True  # 标记订阅成功 | Mark success
            signal_seq = market_stream.bar_seq(symbol, interval)  # 以当前序号为基线 | Baseline the counter
        except Exception as exc:  # noqa: BLE001 - 订阅异常不应终止实例 | Subscription errors must not kill the instance
            logger.warning(f"行情订阅失败({symbol})，退回 REST 轮询：{type(exc).__name__}: {exc}")  # 记录告警 | Log a warning

        try:  # 保证退出时一定退订 | Always unsubscribe on exit
            while True:  # 无限循环直到取消或停止 | Loop until cancelled or stopped
                try:  # 单轮异常不中断循环 | One bad round must not stop the loop
                    got = False  # 本轮是否收到收盘事件 | Whether a close event arrived
                    ready = subscribed and market_stream.is_connected()  # 连接是否就绪 | Whether the socket is ready
                    if subscribed and not ready:  # 刚启动/断线时短暂等待重连 | Briefly wait for a reconnect
                        ready = await market_stream.wait_connected(5.0)  # 最多 5 秒 | At most five seconds
                    if ready:  # 已连接才等推送 | Only wait for a push when connected
                        # 超时给一根 K 线加 90 秒余量：超时说明推送异常，立即走 REST 兜底
                        # Timeout is one bar plus 90s of slack: on expiry the stream is unhealthy, so fall back.
                        timeout = float(bar_seconds) + 90.0 if drive_interval == interval else 150.0  # 等待上限 | Wait ceiling
                        # 传入已处理的信号序号，避免"订阅与首次等待之间恰好收盘"被漏掉
                        # Pass the processed signal counter so a close landing during startup is not missed.
                        after = signal_seq if drive_interval == interval else None  # 信号周期用已处理序号 | Use the processed counter on the signal interval
                        got = await market_stream.wait_bar(symbol, drive_interval, timeout=timeout, after_seq=after)  # 等待收盘事件 | Wait for a close
                    if not got:  # 推送不可用或超时：退回 REST 轮询一次 | Stream unavailable or timed out: poll REST once
                        if subscribed and not market_stream.is_connected():  # 连接已断开 | The connection dropped
                            logger.warning(f"行情连接断开({symbol})，本轮走 REST 兜底")  # 记录告警 | Log a warning
                            await market_stream.start()  # 尝试重连 | Try to reconnect
                        async with async_db_session() as db:  # 打开新会话 | Open a session
                            obj = await db.get(QuantLiveStrategyModel, strategy_id)  # 读取实例 | Fetch the instance
                            if obj is None or obj.is_deleted or obj.status != 1:  # 已停止 | Stopped
                                break  # 退出循环 | Break out
                            await run_strategy_tick(strategy_id, db=db)  # 先补一次 REST tick | Poll once right away
                        # 再对齐到下一根收盘，避免相位漂移；先 tick 后睡也避免了启动时白等一整根
                        # Then align to the next close; ticking before sleeping also avoids a wasted bar on startup.
                        await asyncio.sleep(_sleep_seconds_to_next_bar(bar_seconds))  # 对齐到下一根收盘 | Align to the next close
                        continue  # 进入下一轮 | Next round

                    async with async_db_session() as db:  # 每轮打开新会话 | Open a fresh session each round
                        obj = await db.get(QuantLiveStrategyModel, strategy_id)  # 每轮重新读取实例状态 | Re-read instance state each round
                        if obj is None or obj.is_deleted or obj.status != 1:  # 实例失效或不在运行则退出 | Exit if missing, deleted or not running
                            break  # 跳出循环 | Break out
                        current_seq = market_stream.bar_seq(symbol, interval)  # 当前信号序号 | Current signal counter
                        full_tick = drive_interval == interval or current_seq != signal_seq  # 是否到了信号周期收盘 | Whether the signal bar closed
                        bars = market_stream.bars(symbol, interval) if full_tick else market_stream.bars(symbol, drive_interval)  # 取对应窗口 | Pick the matching window
                        # 带口径解析：拿不到新 bar 开盘价时返回 mid_fallback 与半价差，
                        # 由 run_tick 落到结果里并修正买卖价，避免"近似价"被当成"精确开盘价"。
                        # Basis-aware resolution: when the new bar's open is unavailable it returns
                        # mid_fallback plus the half-spread, which run_tick records and applies so an
                        # approximation is never reported as an exact open.
                        price, basis, spread = await market_stream.execution_price_with_basis(symbol, interval if full_tick else drive_interval)  # 解析成交价与口径 | Resolve price and basis
                        # 资金费结算（G6）：到结算时点才把费率传给本轮 tick，避免生产环境恒不结算
                        funding_rate = 0.0  # 默认不结算 | No settlement by default
                        funding_due = funding_settlement_due(
                            dict(obj.account or {}),
                            rate=float(getattr(settings, "QUANT_FUNDING_RATE", 0.0) or 0.0),
                            interval_hours=float(getattr(settings, "QUANT_FUNDING_INTERVAL_HOURS", 8.0) or 8.0),
                        )  # 是否到期 | Whether due
                        if funding_due and full_tick:  # 仅信号 tick 结算（避免心跳重复）| Settle on signal tick only
                            # 结算时点才可能发起 HTTP（API 数据源 + 合约），失败回退配置值不影响结算判定
                            funding_rate = await _resolve_funding_rate(obj)  # 本次结算费率 | Settlement rate
                        await run_strategy_tick(  # 驱动一次 tick | Drive one tick
                            strategy_id,  # 实例 ID | Instance id
                            db=db,  # 会话 | Session
                            candles=bars or None,  # 已收盘窗口（不足时让实现走 REST）| Closed window, or None to fall back
                            execution_price=price or None,  # 事件驱动的开盘价 | Event-driven open price
                            depth=market_stream.depth(symbol),  # 盘口深度 | Book depth
                            depth_levels=market_stream.depth_levels(symbol),  # 多档盘口（审计 B1）| Multi-level book
                            risk_only=not full_tick,  # 非信号周期只做风控 | Risk-only outside the signal bar
                            fill_basis=basis,  # 成交价口径 | Fill-price basis
                            spread_ratio=spread,  # 半价差比例 | Half-spread ratio
                            funding_rate=funding_rate,  # 资金费率（G6）| Funding rate
                        )
                        if funding_due and full_tick:  # 结算成功后标记时间 | Mark settlement time
                            obj.account = mark_funding_settled(dict(obj.account or {}))  # 记录本次结算 | Record
                            await db.commit()  # 提交标记 | Commit
                        # 仅在信号 tick 成功后推进序号（G4）：失败时保留旧值，下一轮重试同一根信号
                        if full_tick:  # 仅信号周期推进 | Only signal ticks advance
                            signal_seq = _advance_signal_seq(signal_seq, current_seq, success=True)  # 成功推进 | Advance on success
                except asyncio.CancelledError:  # 任务被取消时退出 | Exit on task cancellation
                    break  # 跳出轮询循环 | Break out of the loop
                except Exception as exc:  # noqa: BLE001 - 单实例异常不阻塞调度器 | Single instance error must not block the scheduler
                    logger.error(f"❌ 量化实时策略 tick 失败({strategy_id})：{exc}")  # 记录错误但继续轮询 | Log the error and keep polling
                    await asyncio.sleep(1.0)  # 短暂退避，避免异常时忙等 | Brief backoff to avoid a hot loop
        finally:  # 无论何种退出都退订 | Always unsubscribe
            if subscribed:  # 仅退订成功订阅过的键 | Only unsubscribe what was subscribed
                with contextlib.suppress(Exception):  # 退订失败不影响清理 | A failed unsubscribe must not block cleanup
                    await market_stream.unsubscribe(symbol, interval)  # 退订信号周期 | Unsubscribe the signal interval
                    if drive_interval != interval:  # 大周期还需退订 1m | Also unsubscribe the 1m heartbeat
                        await market_stream.unsubscribe(symbol, drive_interval)  # 退订 1m | Unsubscribe 1m
            self._tasks.pop(strategy_id, None)  # 循环结束后清理任务映射 | Remove task from map when loop ends

    async def restore(self) -> None:
        """服务启动时恢复所有 status=1 的实例任务。

        目的 | Purpose:
            查询所有运行中且未删除的实例，并为其恢复轮询任务。
            Restore polling tasks for all running, non-deleted instances on startup.

        返回 | Returns:
            None: 无返回值 | No return value.
        """
        from app.core.database import async_db_session  # 导入异步数据库会话上下文 | Import the async DB session context manager

        async with async_db_session() as db:  # 打开数据库会话 | Open a DB session
            # 查询运行中且未删除的实例 ID 列表
            # Query ids of instances that are running and not deleted.
            rows = (
                await db.execute(
                    select(QuantLiveStrategyModel.id).where(
                        QuantLiveStrategyModel.status == 1,  # 仅状态为运行的实例 | Only running instances
                        QuantLiveStrategyModel.is_deleted.is_(False),  # 且未逻辑删除 | And not soft-deleted
                    )
                )
            ).scalars().all()  # 取回所有匹配的 ID | Retrieve all matching ids
        for strategy_id in rows:  # 遍历需恢复的实例 | Iterate over instances to restore
            if not self.is_running(strategy_id):  # 仅恢复未在运行的任务 | Restore only those not already running
                await self.start(strategy_id)  # 启动该实例的轮询任务 | Start the polling task

    async def shutdown(self) -> None:
        """关闭所有实例任务（不修改数据库状态，重启后可恢复）。

        目的 | Purpose:
            取消并等待所有轮询任务结束，清空任务表；不改数据库状态以便重启恢复。
            Cancel and await all polling tasks, then clear the map, leaving DB
            status untouched so tasks can be restored after restart.

        返回 | Returns:
            None: 无返回值 | No return value.
        """
        for task in list(self._tasks.values()):  # 遍历所有任务的快照 | Iterate over a snapshot of all tasks
            if not task.done():  # 仅取消未完成的任务 | Cancel only unfinished tasks
                task.cancel()  # 请求取消任务 | Request task cancellation
        for task in list(self._tasks.values()):  # 再次遍历等待任务结束 | Iterate again to await completion
            try:
                await task  # 等待任务结束 | Await the task
            except asyncio.CancelledError:  # 捕获取消异常属正常 | CancelledError is expected
                pass  # 忽略取消异常 | Ignore the cancellation error
        self._tasks.clear()  # 清空任务映射表 | Clear the task map


runtime_manager = RuntimeManager()  # 模块级单例调度器 | Module-level singleton scheduler
