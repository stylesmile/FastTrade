"""回测任务服务：校验数据集与策略，执行回测并持久化结果 | Backtest service: validates datasets and strategies, runs backtests and persists results."""

import asyncio  # 导入 asyncio，用于把 CPU 密集的回测放到线程中执行，避免阻塞事件循环 | Import asyncio to run CPU-heavy backtests in threads without blocking the loop
from datetime import UTC, datetime  # 导入 UTC 时区与 datetime，用于生成时间戳 | Import UTC timezone and datetime for generating timestamps

from sqlalchemy import select  # 导入 select，用于构造查询 | Import select to build queries
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步数据库会话类型 | Import the async database session type

from app.core.base_schema import AuthSchema  # 导入认证信息模型，用于审计字段 | Import the auth schema for audit fields
from app.core.exceptions import CustomException  # 导入业务异常类 | Import the business exception class

from ..data.service import get_dataset, resolve_dataset_csv  # 导入数据集查询与 CSV 路径解析函数 | Import dataset lookup and CSV path resolution helpers
from ..execution.exchange import symbol_rules  # 导入交易对规则查询（带缓存，与实盘同源）| Import cached venue rules (same source as live)
from ..model import QuantBacktestModel  # 导入回测记录 ORM 模型 | Import the backtest record ORM model
from ..schema import QuantBacktestCreateSchema, QuantOptimizeSchema, QuantPortfolioBacktestCreateSchema  # 导入回测/优化/组合参数模型 | Import backtest, optimize and portfolio schemas
from ..strategy.loader import load_strategy  # 导入策略动态加载函数 | Import the strategy dynamic loader
from .engine import load_candles_with_meta, run_backtest  # 导入 K 线加载（带去重元数据）与回测执行函数 | Import candle loading with dedup meta and backtest runner
from .optimizer import optimize_parameters  # 导入参数寻优函数 | Import parameter optimizer
from .portfolio import merge_equity_curves, summarize_portfolio  # 导入组合净值合并与摘要纯函数 | Import portfolio merge and summary helpers


def backtest_venue_kwargs(rules: dict) -> dict[str, float]:
    """把 symbol_rules 结果映射为 run_backtest 的过滤器实参。

    缺少/非法的字段一律退化为 0（无约束），保证规则查询失败时回测不中断。
    回测注入与实盘同源的 MIN_NOTIONAL / LOT_SIZE，避免实盘会拒的碎单在回测中成交。

    参数:
        rules: symbol_rules() 返回的规则字典 | Symbol rule dict.

    返回:
        dict: min_notional / lot_step / lot_min_qty 三个 float 实参 | Backtest kwargs.
    """
    def _num(key: str) -> float:
        """安全转 float，非法值取 0。"""
        try:
            return float((rules or {}).get(key) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    return {
        "min_notional": _num("min_notional"),
        "lot_step": _num("step_size"),
        "lot_min_qty": _num("min_qty"),
    }


def _naive_utc() -> datetime:
    """返回 naive UTC，适配 TIMESTAMP WITHOUT TIME ZONE 列 | Return naive UTC to fit TIMESTAMP WITHOUT TIME ZONE columns.

    返回 | Returns:
        datetime: 不带时区信息的当前 UTC 时间 | Current UTC time without timezone info.
    """
    return datetime.now(UTC).replace(tzinfo=None)  # 取当前 UTC 时间并去掉 tzinfo | Get current UTC time and strip tzinfo


def _market_of(dataset) -> str:
    """优先取数据集的市场字段，旧数据兜底按 source 判断 | Prefer the dataset's market field; fall back to inferring from source for legacy data.

    参数 | Args:
        dataset: 数据集 ORM 对象 | The dataset ORM object.

    返回 | Returns:
        str: "spot" 或 "futures" | Either "spot" or "futures".
    """
    market = getattr(dataset, "market", None)  # 读取 market 字段，兼容旧对象无此属性 | Read the market field, tolerant of legacy objects lacking it
    if market in {"spot", "futures"}:  # 字段值合法 | Field value is valid
        return market  # 直接返回 | Return it directly
    return "futures" if "futures" in str(getattr(dataset, "source", "")).lower() else "spot"  # 兜底：source 含 futures 判为合约，否则现货 | Fallback: futures if source contains "futures", else spot


async def create_backtests(
    params: QuantBacktestCreateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> list[QuantBacktestModel]:
    """按选中的数据集逐个执行回测，每个数据集生成一条独立记录 | Run a backtest per selected dataset, producing one record each.

    单个数据集失败不会中断其他数据集：失败记录 status=2 并保存 error，
    页面可逐个查看结果。交易对、周期、市场均来自数据集本身。
    A failure in one dataset does not abort the others: failed records get status=2 with the error saved,
    so the UI can inspect them individually. Pair, interval and market all come from the dataset itself.

    参数 | Args:
        params (QuantBacktestCreateSchema): 回测创建参数 | Backtest creation parameters.
        db (AsyncSession): 异步数据库会话 | Async database session.
        auth (AuthSchema | None): 当前用户，用于审计字段 | Current user, used for audit fields.

    返回 | Returns:
        list[QuantBacktestModel]: 每个数据集对应的回测记录 | One backtest record per dataset.
    """
    info = load_strategy(params.strategy_name)  # 加载策略类及其元信息（mode/cls/name）| Load the strategy class and its metadata (mode/cls/name)
    # 先统一校验，避免跑到 halfway 才因某个数据集不存在而中断 | Validate all datasets up front to avoid mid-run failure
    datasets = [await get_dataset(db, dataset_id) for dataset_id in params.dataset_ids]  # 一次性查询所有数据集，缺失会立即抛异常 | Fetch all datasets at once; a missing one raises immediately
    multi = len(datasets) > 1  # 是否为多数据集回测（决定命名是否带后缀）| Whether this is a multi-dataset run (affects naming)
    timestamp = f"{datetime.now(UTC):%m%d%H%M%S}"  # 生成时间戳用于自动命名 | Generate a timestamp for auto-naming
    user_id = getattr(getattr(auth, "user", None), "id", None)  # 安全提取当前用户 ID | Safely extract the current user ID

    results: list[QuantBacktestModel] = []  # 收集所有回测记录 | Accumulate all backtest records
    for dataset in datasets:  # 逐数据集执行回测 | Iterate over datasets and run a backtest for each
        market = _market_of(dataset)  # 判断该数据集的市场类型 | Determine the dataset's market type
        # 杠杆只对合约有意义：现货数据集即便传了 10 倍也强制为 1，避免"现货 + 保证金记账"的怪口径
        # Leverage only makes sense on futures: a spot dataset is forced to 1x so the run never
        # mixes the spot and margin accounting models.
        leverage = params.leverage if market == "futures" else 1.0  # 实际生效的杠杆 | Effective leverage
        if params.name:  # 用户提供了自定义名称 | User supplied a custom name
            name = f"{params.name}_{dataset.symbol}_{dataset.interval}" if multi else params.name  # 多选时附加交易对与周期以区分 | Append pair and interval when multi to distinguish records
        else:  # 未提供名称，自动生成 | No name given, generate automatically
            name = f"{dataset.symbol}_{dataset.interval}_{info.name}_{timestamp}"  # 交易对_周期_策略_时间戳 | pair_interval_strategy_timestamp

        obj = QuantBacktestModel(  # 创建回测记录对象（状态=运行中）| Create a backtest record object (status=running)
            name=name,  # 回测名称 | Backtest name
            strategy_name=info.name,  # 策略类名 | Strategy class name
            symbol=dataset.symbol,  # 交易对 | Trading pair
            interval=dataset.interval,  # K 线周期 | Candle interval
            market=market,  # 市场类型 | Market type
            initial_cash=params.initial_cash,  # 初始资金 | Initial capital
            fee_rate=params.fee_rate,  # 手续费率 | Fee rate
            leverage=leverage,  # 杠杆倍数（现货为 1）| Leverage (1 for spot)
            status=0,  # 状态 0=运行中 | Status 0 = running
            started_time=_naive_utc(),  # 记录开始时间 | Record start time
            description=params.description,  # 备注 | Description
            created_id=user_id,  # 审计：创建人 ID | Audit: creator ID
        )  # 回测记录构造结束 | End of record construction
        db.add(obj)  # 加入会话 | Add to the session
        await db.commit()  # 提交，先拿到主键 | Commit first to obtain the primary key
        await db.refresh(obj)  # 刷新对象，填充数据库生成的字段 | Refresh to populate DB-generated fields

        try:  # 单个数据集的回测过程，失败不中断整体 | Backtest a single dataset; failure does not abort the whole batch
            csv_path = resolve_dataset_csv(dataset.file_path)  # 解析数据集相对路径为绝对 CSV 路径 | Resolve the dataset's relative path to an absolute CSV path
            candles, dedup_meta = await asyncio.to_thread(load_candles_with_meta, csv_path)  # 在线程中加载 K 线并取去重元数据 | Load candles with dedup meta in a thread
            # 注入与实盘同源的交易所过滤规则（带缓存；失败退化为无约束，不中断）
            venue = backtest_venue_kwargs(await symbol_rules(dataset.symbol))
            result = await asyncio.to_thread(  # 在线程中执行回测 | Run the backtest in a thread
                run_backtest,  # 回测函数 | Backtest function
                candles,  # K 线序列 | Candle series
                info.cls,  # 策略类 | Strategy class
                mode=info.mode,  # 策略模式 | Strategy mode
                symbol=dataset.symbol,  # 交易对 | Trading pair
                interval=dataset.interval,  # K 线周期 | Candle interval
                initial_cash=params.initial_cash,  # 初始资金 | Initial capital
                fee_rate=params.fee_rate,  # 手续费率 | Fee rate
                slippage=params.slippage,  # 滑点比例 | Slippage ratio
                # 现货不允许做空，合约允许 | Spot disallows shorting; futures allows it
                allow_short=market == "futures",  # 仅合约允许做空 | Only futures markets allow shorting
                leverage=leverage,  # 杠杆倍数（合约生效，现货 1 倍）| Leverage (applies to futures, 1x on spot)
                final_fill_basis=params.final_fill_basis,  # 末根口径（默认 skip，与实盘一致）| Final-bar basis
                **venue,  # 交易所过滤规则：min_notional/lot_step/lot_min_qty | Venue filters
                funding_rate=params.funding_rate,  # 资金费率（0=不结算）| Funding rate
                funding_interval_hours=params.funding_interval_hours,  # 结算周期（默认8h，与实盘对齐）| Funding interval
                dedup_count=dedup_meta.get("dedup_count", 0),  # 载入阶段去重数，修正质量报告 | Dedup count for quality report
            )  # 回测执行结束 | End of backtest call
        except Exception as exc:  # noqa: BLE001 - 任何失败都要落库，便于页面排查 | Any failure must be persisted for UI diagnosis
            obj.status = 2  # 标记失败 | Mark as failed
            obj.error = str(exc)  # 保存错误信息 | Save the error message
            obj.finished_time = _naive_utc()  # 记录结束时间 | Record finish time
            await db.commit()  # 提交失败状态 | Commit the failed status
            await db.refresh(obj)  # 刷新对象 | Refresh the object
            results.append(obj)  # 加入结果列表 | Append to results
            continue  # 继续下一个数据集 | Continue to the next dataset

        obj.status = 1  # 标记成功 | Mark as success
        obj.result = result  # 保存回测结果 | Save the backtest result
        obj.error = None  # 清空错误（理论上本来就是空）| Clear any error (normally already empty)
        obj.finished_time = _naive_utc()  # 记录结束时间 | Record finish time
        await db.commit()  # 提交成功状态与结果 | Commit the success status and result
        await db.refresh(obj)  # 刷新对象 | Refresh the object
        results.append(obj)  # 加入结果列表 | Append to results

    return results  # 返回所有数据集的回测记录 | Return all backtest records


async def create_portfolio_backtest(
    params: QuantPortfolioBacktestCreateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> QuantBacktestModel:
    """按权重把总资金拆分给各数据集分别回测，再合并净值写一条组合记录。

    任一成员失败即写一条失败组合记录（status=2，error 汇总失败原因），不合并曲线；
    全部成功则合并净值曲线、计算摘要，并在 result 中记录成员 backtest_id 引用。
    复用 ``create_backtests`` 保持与单数据集回测一致的口径。

    参数:
        params: 组合回测参数，含 dataset_ids 与一一对应的 weights | Portfolio params.
        db: 异步数据库会话 | Async DB session.
        auth: 当前用户，用于审计字段 | Current user for audit fields.

    返回:
        QuantBacktestModel: 组合回测记录（成功或失败）| Portfolio backtest record.
    """
    user_id = getattr(getattr(auth, "user", None), "id", None)  # 审计创建人 | Audit creator
    members: list[QuantBacktestModel] = []  # 成员回测记录 | Member records
    for dataset_id, weight in zip(params.dataset_ids, params.weights, strict=False):  # 逐成员构造单数据集请求 | Build per-member request
        member_params = QuantBacktestCreateSchema(  # 复用普通回测参数模型 | Reuse standard schema
            dataset_ids=[dataset_id],  # 单数据集 | Single dataset
            strategy_name=params.strategy_name,  # 同策略 | Same strategy
            initial_cash=float(params.initial_cash) * float(weight),  # 按权重分配资金 | Weighted capital
            fee_rate=params.fee_rate,  # 手续费率 | Fee rate
            slippage=params.slippage,  # 滑点 | Slippage
            leverage=params.leverage,  # 杠杆 | Leverage
            final_fill_basis=params.final_fill_basis,  # 末根口径 | Final fill basis
            funding_rate=params.funding_rate,  # 资金费率 | Funding rate
            funding_interval_hours=params.funding_interval_hours,  # 结算周期 | Funding interval
            description=params.description,  # 备注 | Description
            name=f"{params.name or '组合'}_w{weight:g}_{dataset_id}",  # 名称带权重便于区分 | Name carries weight
        )  # 成员请求构造结束 | End of member request
        created = await create_backtests(member_params, db=db, auth=auth)  # 复用现有回测实现 | Reuse existing backtest runner
        if created:  # 正常情况下会返回一条 | Normally one record
            members.append(created[0])  # 收集成员记录 | Collect member record

    failed = [item for item in members if item.status == 2]  # 失败成员 | Failed members
    record = QuantBacktestModel(  # 组合记录 | Portfolio record
        name=f"{params.name or '组合回测'}_PORTFOLIO",  # 组合名称 | Portfolio name
        strategy_name=params.strategy_name,  # 策略类名 | Strategy name
        symbol="PORTFOLIO",  # 组合标记 | Portfolio marker
        interval="MIX",  # 混合周期标记 | Mixed interval marker
        market="spot",  # 默认现货口径 | Default spot market
        initial_cash=params.initial_cash,  # 组合总资金 | Total capital
        fee_rate=params.fee_rate,  # 手续费率 | Fee rate
        leverage=params.leverage,  # 杠杆 | Leverage
        status=2 if failed else 0,  # 有失败则失败，否则运行中 | Failed if any member failed
        started_time=_naive_utc(),  # 开始时间 | Start time
        description=params.description,  # 备注 | Description
        created_id=user_id,  # 审计创建人 | Audit creator
    )  # 组合记录构造结束 | End of record construction
    db.add(record)  # 加入会话 | Add to session

    if failed:  # 任一成员失败 | Any member failed
        record.status = 2  # 标记失败 | Mark failed
        record.error = "；".join(f"成员 {item.id} 失败：{item.error}" for item in failed)  # 汇总失败原因 | Aggregate errors
    else:  # 全部成功 | All succeeded
        components = [  # 成员结果列表 | Member results
            {"initial_cash": item.initial_cash, "equity_curve": (item.result or {}).get("equity_curve") or []}
            for item in members
        ]  # 组件结束 | End of components
        curve = merge_equity_curves(components, params.weights, float(params.initial_cash))  # 合并净值 | Merge curves
        summary = summarize_portfolio(curve, float(params.initial_cash), interval="MIX")  # 摘要 | Summarize
        record.status = 1  # 标记成功 | Mark success
        record.result = {  # 组合结果 JSON | Portfolio result JSON
            **summary,  # 摘要指标 | Summary metrics
            "equity_curve": curve,  # 合并净值曲线 | Merged equity curve
            "total_cash": params.initial_cash,  # 总资金 | Total cash
            "weights": params.weights,  # 权重 | Weights
            "members": [  # 成员引用 | Member references
                {"dataset_id": dataset_id, "backtest_id": item.id, "weight": weight}
                for dataset_id, item, weight in zip(params.dataset_ids, members, params.weights, strict=False)
            ],  # 成员结束 | End of members
        }  # 结果结束 | End of result
        record.error = None  # 清空错误 | Clear error
    record.finished_time = _naive_utc()  # 结束时间 | Finish time
    await db.commit()  # 提交组合记录 | Commit portfolio record
    await db.refresh(record)  # 刷新主键等数据库字段 | Refresh generated fields
    return record  # 返回组合记录 | Return portfolio record


async def create_backtest(
    params: QuantBacktestCreateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> QuantBacktestModel:
    """单数据集回测（CLI 等旧调用方兼容），内部复用多选实现 | Single-dataset backtest (legacy CLI compatibility), internally reusing the multi-select implementation.

    参数 | Args:
        params (QuantBacktestCreateSchema): 回测创建参数 | Backtest creation parameters.
        db (AsyncSession): 异步数据库会话 | Async database session.
        auth (AuthSchema | None): 当前用户 | Current user.

    返回 | Returns:
        QuantBacktestModel: 单条回测记录 | A single backtest record.

    异常 | Raises:
        CustomException: 回测失败时抛出 | Raised when the backtest fails.
    """
    results = await create_backtests(params, db=db, auth=auth)  # 复用多选实现 | Reuse the multi-select implementation
    obj = results[0]  # 取第一条（也是唯一一条）结果 | Take the first (and only) result
    if obj.status == 2:  # 回测失败 | Backtest failed
        raise CustomException(msg=f"回测失败：{obj.error}")  # 抛出带错误原因的业务异常 | Raise a business exception with the error reason
    return obj  # 返回成功记录 | Return the successful record


async def list_backtests(db: AsyncSession, *, limit: int = 100) -> list[QuantBacktestModel]:
    """查询回测记录 | List backtest records.

    参数 | Args:
        db (AsyncSession): 异步数据库会话 | Async database session.
        limit (int): 返回条数上限 | Maximum number of records to return.

    返回 | Returns:
        list[QuantBacktestModel]: 按 ID 倒序的回测记录 | Backtest records ordered by ID descending.
    """
    stmt = (  # 构造查询：未删除、按 ID 倒序、限制条数 | Build query: not deleted, ordered by ID descending, limited
        select(QuantBacktestModel)  # 选择回测模型 | Select the backtest model
        .where(QuantBacktestModel.is_deleted.is_(False))  # 过滤软删除记录 | Exclude soft-deleted records
        .order_by(QuantBacktestModel.id.desc())  # 按 ID 倒序（最新在前）| Order by ID descending (newest first)
        .limit(limit)  # 限制返回条数 | Limit the number of rows
    )  # 查询构造结束 | End of query construction
    return list((await db.execute(stmt)).scalars().all())  # 执行查询并把结果转成列表 | Execute the query and convert scalars to a list


async def optimize_strategy(params: QuantOptimizeSchema, db: AsyncSession) -> list[dict]:
    """对指定数据集与策略执行参数寻优（对齐 vnpy cta_backtester），返回排序后的结果。

    参数:
        params: 寻优请求参数 | Optimization request.
        db: 数据库会话 | DB session.

    返回:
        list[dict]: 每组参数的 (params/objective/total_return/validation_return/metrics) | Ranked results.
    """
    dataset = await get_dataset(db, params.dataset_id)  # 查询数据集 | Fetch dataset
    csv_path = resolve_dataset_csv(dataset.file_path)  # 解析 CSV 路径 | Resolve CSV path
    candles, _ = await asyncio.to_thread(load_candles_with_meta, csv_path)  # 加载 K 线 | Load candles
    info = load_strategy(params.strategy_name)  # 加载策略类（缺 param_space 会由 optimizer 报错）| Load strategy class
    # 与生产回测同口径（G11）：现货恒 1 倍且禁空，合约按请求杠杆；注入交易所过滤规则
    # Match production backtest assumptions: spot forced to 1x/no short; venue filters injected.
    market = _market_of(dataset)
    leverage = params.leverage if market == "futures" else 1.0
    venue = backtest_venue_kwargs(await symbol_rules(dataset.symbol))

    results = await asyncio.to_thread(  # CPU 密集寻优放线程 | Run optimizer in a thread
        optimize_parameters,  # 寻优函数 | Optimizer function
        candles,  # K 线 | Candles
        info.cls,  # 策略类 | Strategy class
        mode=params.mode,  # 寻优模式 | Search mode
        trials=params.trials,  # 采样次数 | Trials
        seed=params.seed,  # 随机种子 | Seed
        train_ratio=params.train_ratio,  # 训练占比 | Train ratio
        objective=params.objective,  # 排序目标 | Objective
        symbol=dataset.symbol,  # 交易对 | Symbol
        interval=dataset.interval,  # 周期 | Interval
        initial_cash=params.initial_cash,  # 初始资金 | Initial capital
        fee_rate=params.fee_rate,  # 手续费率 | Fee rate
        slippage=params.slippage,  # 滑点 | Slippage
        leverage=leverage,  # 杠杆（现货 1 倍）| Leverage
        allow_short=market == "futures",  # 现货禁空、合约允许 | Spot no short
        final_fill_basis=params.final_fill_basis,  # 末根口径 | Final-bar basis
        funding_rate=params.funding_rate,  # 资金费率 | Funding rate
        funding_interval_hours=params.funding_interval_hours,  # 结算周期 | Funding interval
        **venue,  # 交易所过滤规则：min_notional/lot_step/lot_min_qty | Venue filters
    )  # 寻优结束 | End of optimization
    # dataclass 转 dict 供 JSON 响应 | Convert dataclasses to dicts for JSON response
    return [  # 列表推导 | List comprehension
        {  # 单条结果 | Single result
            "params": r.params,  # 参数组合 | Parameter set
            "objective": r.objective,  # 目标值 | Objective value
            "total_return": r.total_return,  # 训练集收益 | Train return
            "validation_return": r.validation_return,  # 验证集收益 | Validation return
            "metrics": r.metrics,  # 附带指标 | Extra metrics
        }  # 单条结束 | End
        for r in results  # 遍历结果 | Iterate results
    ]  # 返回列表 | Return list


async def get_backtest(db: AsyncSession, backtest_id: int) -> QuantBacktestModel:
    """按 ID 查询回测记录 | Get a backtest record by ID.

    参数 | Args:
        db (AsyncSession): 异步数据库会话 | Async database session.
        backtest_id (int): 回测记录 ID | Backtest record ID.

    返回 | Returns:
        QuantBacktestModel: 找到的回测记录 | The found backtest record.

    异常 | Raises:
        CustomException: 记录不存在或已删除时抛出 | Raised when the record is missing or deleted.
    """
    obj = await db.get(QuantBacktestModel, backtest_id)  # 按主键查询 | Query by primary key
    if obj is None or obj.is_deleted:  # 记录不存在或已软删除 | Record missing or soft-deleted
        raise CustomException(msg="回测记录不存在")  # 抛业务异常 | Raise a business exception
    return obj  # 返回记录 | Return the record


async def delete_backtest(db: AsyncSession, backtest_id: int) -> None:
    """软删除单条回测记录 | Soft-delete one backtest record.

    目的 | Purpose:
        回测结果不再展示时只置 is_deleted，保留数据以便追溯；list/get 会过滤软删除记录。
        Mark is_deleted instead of physically deleting, so results stay auditable and list/get hide them.

    参数 | Args:
        db (AsyncSession): 异步数据库会话 | Async database session.
        backtest_id (int): 回测记录 ID | Backtest record ID.

    返回 | Returns:
        None: 无显式返回值 | No explicit return value.

    异常 | Raises:
        CustomException: 记录不存在或已删除时抛出 | Raised when the record is missing or already deleted.
    """
    obj = await get_backtest(db, backtest_id)  # 复用查询校验（不存在/已删除会抛异常）| Reuse lookup validation
    obj.is_deleted = True  # 置软删除标记 | Set the soft-delete flag
    await db.commit()  # 提交事务 | Commit the transaction
