"""A股/期货量化通用服务：数据集、K线、回测、实时策略。

与 web3 模块共用回测引擎（quant.backtest.engine）与策略加载器
（quant.strategy.loader），仅数据与表不同。实时 tick 用账户账本
（quant.execution.base.AccountLedger）在本地撮合，柜台适配器提供价格。
"""

# ruff: noqa: E402  # 下方 ImportUtil.find_models() 必须先于模型导入执行，注册跨模块 relationship

import asyncio
import csv
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.path_conf import PROJECT_ROOT, QUANT_DATA_DIR
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.utils.import_util import ImportUtil

# 注册全部 ORM 模型：UserMixin.creator 等跨模块 relationship 按名字解析，
# CLI 单独运行不会经过应用工厂自动发现，需显式触发（与 quant.runtime.service 一致）。
ImportUtil.find_models(MappedBase)

from ..quant.backtest.engine import load_candles, run_backtest
from ..quant.backtest.service import backtest_venue_kwargs
from ..quant.execution.base import AccountLedger
from ..quant.execution.exchange import symbol_rules
from ..quant.strategy.loader import load_strategy
from .broker import get_broker
from .config import get_market
from .model import MARKET_MODELS
from .schema import (
    MarketBacktestCreateSchema,
    MarketCandleSchema,
    MarketImportSchema,
    MarketLiveCreateSchema,
    MarketTickSchema,
)

CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]


def _naive_utc() -> datetime:
    """返回 naive UTC，适配 TIMESTAMP WITHOUT TIME ZONE 列。"""
    return datetime.now(UTC).replace(tzinfo=None)


def _relative(path: Path) -> str:
    """绝对路径转项目相对路径。"""
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path.resolve())


def _resolve_path(file_path: str) -> Path:
    """解析并校验本地 CSV 路径，必须在允许数据目录内。"""
    raw = Path(file_path).expanduser()
    candidates = [raw] if raw.is_absolute() else [PROJECT_ROOT / raw, QUANT_DATA_DIR / raw]
    for candidate in candidates:
        resolved = candidate.resolve()
        for allowed in (QUANT_DATA_DIR, PROJECT_ROOT / "backend" / "data" / "quant"):
            try:
                resolved.relative_to(allowed.resolve())
                return resolved
            except ValueError:
                continue
    raise CustomException(msg=f"文件必须位于允许目录内：{QUANT_DATA_DIR}")


def _resolve_dataset_csv(file_path: str) -> Path:
    """解析数据集记录的 CSV 路径，强制落在允许数据目录内。

    与 web3 侧 data.service.resolve_dataset_csv 同策略：DB 中的 file_path
    可能是绝对路径或相对项目根的相对路径，解析后必须位于 QUANT_DATA_DIR
    （或 legacy backend/data/quant）内，防止被手工改写的记录读取任意文件。

    参数:
    - file_path (str): 数据集记录中的 CSV 路径。

    返回:
    - Path: 校验通过的绝对路径。

    异常:
    - CustomException: 路径不在允许目录内时抛出。
    """
    raw = Path(file_path).expanduser()
    path = raw if raw.is_absolute() else PROJECT_ROOT / raw
    resolved = path.resolve()
    for allowed in (QUANT_DATA_DIR, PROJECT_ROOT / "backend" / "data" / "quant"):
        try:
            resolved.relative_to(allowed.resolve())
            break
        except ValueError:
            continue
    else:
        raise CustomException(msg=f"数据文件必须位于允许目录内：{QUANT_DATA_DIR}")
    return resolved


def _read_csv(path: Path) -> list[dict[str, Any]]:
    """读取标准 OHLCV CSV。"""
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise CustomException(msg=f"CSV 缺少必需列：{', '.join(missing)}")
        for line_no, raw in enumerate(reader, start=2):
            try:
                rows.append({
                    "date": str(raw["date"]).strip(),
                    "open": float(raw["open"]),
                    "high": float(raw["high"]),
                    "low": float(raw["low"]),
                    "close": float(raw["close"]),
                    "volume": float(raw["volume"]),
                })
            except (TypeError, ValueError) as exc:
                raise CustomException(msg=f"CSV 第 {line_no} 行格式无效：{exc}") from exc
    return rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """写入标准 OHLCV CSV（临时文件 + os.replace 原子替换，避免半截文件）。"""
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent,
        prefix=f".{path.name}.", suffix=".tmp", delete=False,
    )
    try:  # 失败时清理临时文件 | Cleanup on failure
        writer = csv.DictWriter(tmp, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp.close()
        os.replace(tmp.name, path)  # 原子替换 | Atomic replace
    finally:
        if not tmp.closed:
            tmp.close()
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


def _merge(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 date 去重合并。"""
    merged: dict[str, dict[str, Any]] = {}
    for group in groups:
        for row in group:
            merged[row["date"]] = row
    return sorted(merged.values(), key=lambda item: item["date"])


def _dataset_name(market: str, symbol: str, interval: str) -> str:
    """生成稳定数据集名。"""
    return f"{market}_{symbol}_{interval}".lower().replace("/", "").replace(".", "")


async def import_dataset(
    market_key: str,
    params: MarketImportSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> dict[str, Any]:
    """导入本地 CSV 到市场数据目录并登记数据集。"""
    market = get_market(market_key)
    model = MARKET_MODELS[market_key]["dataset"]
    source_path = _resolve_path(params.file_path)
    rows = _read_csv(source_path)
    if not rows:
        raise CustomException(msg="CSV 文件为空")

    target = market.data_dir / f"{params.symbol.replace('/', '_')}_{params.interval}.csv"
    merged = _merge(_read_csv(target), rows)
    _write_csv(target, merged)

    name = _dataset_name(market_key, params.symbol, params.interval)
    result = await db.execute(select(model).where(model.name == name))
    obj = result.scalar_one_or_none()
    values = {
        "symbol": params.symbol,
        "interval": params.interval,
        "source": params.source,
        "file_path": _relative(target),
        "row_count": len(merged),
        "start_time": _csv_time(merged[0]["date"]),
        "end_time": _csv_time(merged[-1]["date"]),
        "description": params.description,
    }
    user_id = getattr(getattr(auth, "user", None), "id", None)
    if obj is None:
        obj = model(name=name, status=1, created_id=user_id, **values)
        db.add(obj)
    else:
        for key, value in values.items():
            setattr(obj, key, value)
        if user_id is not None:
            obj.updated_id = user_id
    await db.commit()
    await db.refresh(obj)
    return {"id": obj.id, "name": name, "row_count": len(merged), "file_path": _relative(target)}


def _csv_time(value: str) -> datetime:
    """ISO8601 字符串转 naive UTC。"""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed
    except ValueError:
        return _naive_utc()


async def download_dataset(
    market_key: str,
    symbol: str,
    interval: str,
    *,
    db: AsyncSession,
    start: str = "19900101",
    end: str = "20500101",
    auth: AuthSchema | None = None,
) -> dict[str, Any]:
    """从行情源下载 K 线并登记为市场数据集（当前仅 A股接东方财富）。

    下载行按 date 与本地已有数据去重合并，写入市场数据目录并登记数据集。
    """
    if market_key != "astock":  # 目前仅 A股接入下载 | Only A-share has a downloader
        raise CustomException(msg=f"{market_key} 市场暂不支持下载，请导入本地 CSV")
    from .download import fetch_astock_klines  # 延迟导入，避免无网络场景加载 httpx | Lazy import

    rows = await fetch_astock_klines(symbol, interval, start=start, end=end)
    if not rows:  # 无数据 | No data
        raise CustomException(msg=f"未获取到 {symbol} {interval} 的行情数据")
    market = get_market(market_key)  # 市场配置 | Market config
    model = MARKET_MODELS[market_key]["dataset"]  # 数据集模型 | Dataset model

    target = market.data_dir / f"{symbol.replace('/', '_')}_{interval}.csv"  # 目标 CSV | Target CSV
    merged = _merge(_read_csv(target), rows)  # 去重合并 | Merge and dedupe
    _write_csv(target, merged)  # 写回 CSV | Write CSV

    name = _dataset_name(market_key, symbol, interval)  # 数据集名 | Dataset name
    existing = await db.execute(select(model).where(model.name == name))  # 查已存在 | Query existing
    obj = existing.scalar_one_or_none()  # 取对象 | Get object
    values = {
        "symbol": symbol,  # 代码 | Symbol
        "interval": interval,  # 周期 | Interval
        "source": "eastmoney",  # 数据来源 | Source tag
        "file_path": _relative(target),  # 相对路径 | Relative path
        "row_count": len(merged),  # 行数 | Row count
        "start_time": _csv_time(merged[0]["date"]),  # 起始时间 | Start time
        "end_time": _csv_time(merged[-1]["date"]),  # 结束时间 | End time
        "description": f"A股下载：{symbol} {interval}",  # 备注 | Description
    }
    user_id = getattr(getattr(auth, "user", None), "id", None)  # 审计用户 | Audit user
    if obj is None:  # 新建 | Create
        obj = model(name=name, status=1, created_id=user_id, **values)
        db.add(obj)
    else:  # 更新 | Update
        for key, value in values.items():
            setattr(obj, key, value)
        if user_id is not None:
            obj.updated_id = user_id
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return {
        "id": obj.id, "name": name, "symbol": symbol, "interval": interval,
        "row_count": len(merged), "downloaded": len(rows), "file_path": _relative(target),
    }


async def list_datasets(market_key: str, db: AsyncSession, *, limit: int = 100) -> list[Any]:
    """查询市场数据集列表。"""
    model = MARKET_MODELS[market_key]["dataset"]
    stmt = select(model).where(model.is_deleted.is_(False)).order_by(model.id.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


def list_local_csv_files(market_key: str) -> list[dict[str, Any]]:
    """列出允许导入的 CSV 文件（QUANT_DATA_DIR 下，供页面选择）。"""
    result: list[dict[str, Any]] = []
    if not QUANT_DATA_DIR.exists():
        return result
    for path in QUANT_DATA_DIR.rglob("*.csv"):
        if not path.is_file():
            continue
        stat = path.stat()
        result.append({
            "path": _relative(path),
            "name": path.name,
            "size": stat.st_size,
            "modified_time": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
        })
    return sorted(result, key=lambda item: item["modified_time"], reverse=True)


async def get_dataset(market_key: str, db: AsyncSession, dataset_id: int) -> Any:
    """按 ID 查询数据集。"""
    model = MARKET_MODELS[market_key]["dataset"]
    obj = await db.get(model, dataset_id)
    if obj is None or obj.is_deleted:
        raise CustomException(msg="数据集不存在")
    return obj


async def read_candles(market_key: str, db: AsyncSession, dataset_id: int, *, limit: int = 2000) -> dict[str, Any]:
    """读取数据集 K 线供图表使用。"""
    obj = await get_dataset(market_key, db, dataset_id)
    path = _resolve_dataset_csv(obj.file_path)  # 走白名单校验，禁止读取允许目录外的 CSV | Guard against path traversal
    rows = _read_csv(path)
    total = len(rows)
    shown = rows[-limit:] if total > limit else rows
    return {
        "dataset_id": obj.id,
        "name": obj.name,
        "symbol": obj.symbol,
        "interval": obj.interval,
        "total": total,
        "candles": [MarketCandleSchema(**row) for row in shown],
    }


def market_backtest_kwargs(params: MarketBacktestCreateSchema, rules: dict) -> dict[str, Any]:
    """把 A股/期货回测参数与交易所规则组装为引擎实参（与 web3 同口径）。

    规则查询失败（空字典）时退化为 0（无约束），不中断回测；末根口径与资金费
    参数与生产回测一致，避免实盘会拒的碎单在回测成交、末根口径与实盘相悖。

    参数:
        params: 市场回测请求参数 | Backtest request.
        rules: symbol_rules 返回的规则字典 | Venue rule dict.

    返回:
        dict: run_backtest 的口径实参 | Engine kwargs.
    """
    kwargs = dict(backtest_venue_kwargs(rules))
    kwargs.update(
        {
            "final_fill_basis": params.final_fill_basis,
            "funding_rate": params.funding_rate,
            "funding_interval_hours": params.funding_interval_hours,
        }
    )
    return kwargs


async def create_backtest(
    market_key: str,
    params: MarketBacktestCreateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> Any:
    """创建并同步执行回测。"""
    dataset = await get_dataset(market_key, db, params.dataset_id)
    info = load_strategy(params.strategy_name, directory=get_market(market_key).strategy_dir)
    model = MARKET_MODELS[market_key]["backtest"]
    name = params.name or f"{dataset.symbol}_{dataset.interval}_{info.name}_{datetime.now(UTC):%m%d%H%M%S}"
    user_id = getattr(getattr(auth, "user", None), "id", None)
    obj = model(
        name=name,
        strategy_name=info.name,
        symbol=dataset.symbol,
        interval=dataset.interval,
        initial_cash=params.initial_cash,
        fee_rate=params.fee_rate,
        status=0,
        started_time=_naive_utc(),
        description=params.description,
        created_id=user_id,
    )
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    try:
        path = _resolve_dataset_csv(dataset.file_path)  # 白名单校验：禁止读取允许目录外的 CSV | Guard against path traversal
        candles = await asyncio.to_thread(load_candles, path)
        # 与 web3 同口径：注入交易所过滤规则、末根成交口径与资金费参数。
        # A股/期货品种在币安规则源查不到时退化为 0（无约束），不中断回测。
        venue = market_backtest_kwargs(params, await symbol_rules(dataset.symbol))
        result = await asyncio.to_thread(
            run_backtest,
            candles,
            info.cls,
            mode=info.mode,
            symbol=dataset.symbol,
            interval=dataset.interval,
            initial_cash=params.initial_cash,
            fee_rate=params.fee_rate,
            slippage=params.slippage,
            leverage=params.leverage,
            # 做空口径：显式指定优先；未指定时按市场推断——A股现货禁空，期货允许做空。
            # 与 live 实例 allow_short 默认值保持一致，避免回测能开空、模拟盘却开不了。
            allow_short=params.allow_short if params.allow_short is not None else (market_key == "futures"),
            **venue,
        )
    except CustomException:
        # 业务异常（如行情文件不合法）原样透传，不能被下面的宽泛分支二次包装，
        # 否则错误码与语义会被反转（AST 护栏：宽泛 except 转换异常必须前置守卫）。
        raise  # 业务异常原样上抛 | Re-raise business exceptions unchanged
    except Exception as exc:  # noqa: BLE001 - 失败也要落库
        obj.status = 2
        obj.error = str(exc)
        obj.finished_time = _naive_utc()
        await db.commit()
        await db.refresh(obj)
        raise CustomException(msg=f"回测失败：{exc}") from exc
    obj.status = 1
    obj.result = result
    obj.finished_time = _naive_utc()
    await db.commit()
    await db.refresh(obj)
    return obj


async def list_backtests(market_key: str, db: AsyncSession, *, limit: int = 100) -> list[Any]:
    """查询回测列表。"""
    model = MARKET_MODELS[market_key]["backtest"]
    stmt = select(model).where(model.is_deleted.is_(False)).order_by(model.id.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


async def get_backtest(market_key: str, db: AsyncSession, backtest_id: int) -> Any:
    """按 ID 查询单个市场的回测记录，不存在或已删除时抛出业务异常。"""
    model = MARKET_MODELS[market_key]["backtest"]
    obj = await db.get(model, backtest_id)
    if obj is None or obj.is_deleted:
        raise CustomException(msg="回测记录不存在")
    return obj


async def delete_backtest(market_key: str, db: AsyncSession, backtest_id: int) -> None:
    """软删除单个市场的回测记录（仅置 is_deleted，保留数据可追溯）。"""
    obj = await get_backtest(market_key, db, backtest_id)
    obj.is_deleted = True
    await db.commit()


async def create_live(
    market_key: str,
    params: MarketLiveCreateSchema,
    *,
    db: AsyncSession,
    auth: AuthSchema | None = None,
) -> Any:
    """创建实时策略实例。"""
    # 柜台"假实盘"护栏：XTPBroker/CTPBroker 目前只是 SimulatedBroker 空壳，未接真实 SDK，
    # run_tick 无条件走本地虚拟撮合。若允许创建 mode=live 且 dry_run=False 的实例，
    # 用户会误以为在真实报单、实际全是虚拟成交（且无真实资金校验/回报/对账）。
    # 这里 fail-closed 拒绝：接入真实 SDK 后需同步放开此护栏。
    if params.mode == "live" and not params.dry_run:  # 要求真实下单 | Real orders requested
        raise CustomException(
            msg=f"{market_key} 柜台尚未接入真实 SDK，不支持关闭 dry-run 的真实下单；"
                f"请使用 paper 实例或保持 dry_run=True（本地模拟验证）"
        )  # 明确拒绝，避免误导 | Fail closed
    model = MARKET_MODELS[market_key]["live"]
    user_id = getattr(getattr(auth, "user", None), "id", None)
    # 实例名查重（审计 U5）：与 web3 一致，按 (市场, 模式, 名称) 在未删除记录中查重，
    # 避免同名实例导致误启动/误删除。不同模式（paper/live）允许同名。
    duplicated = await db.execute(
        select(model.id).where(
            model.name == params.name,
            model.mode == params.mode,
            model.is_deleted.is_(False),
        )
    )
    if duplicated.scalar_one_or_none() is not None:  # 已存在同名 | Duplicate name
        raise CustomException(msg=f"已存在同名{params.mode}实例「{params.name}」，请换一个名称")  # 拒绝 | Reject
    ledger = AccountLedger(
        initial_cash=params.initial_cash,
        fee_rate=params.fee_rate,
        slippage=params.slippage,
        leverage=params.leverage,
    )
    # 杠杆随配置落 broker_config（无新增列/迁移），tick 时据此恢复账本，保证与回测同杠杆
    broker_config = dict(params.broker_config or {})  # 避免修改入参 | Avoid mutating the input
    broker_config["leverage"] = params.leverage  # 写入实例杠杆 | Persist effective leverage
    obj = model(
        name=params.name,
        mode=params.mode,
        strategy_name=params.strategy_name,
        symbol=params.symbol,
        interval=params.interval,
        initial_cash=params.initial_cash,
        fee_rate=params.fee_rate,
        slippage=params.slippage,
        dry_run=params.dry_run,
        allow_short=params.allow_short,
        status=0,
        broker_config=broker_config,
        account=ledger.snapshot(),
        description=params.description,
        created_id=user_id,
    )
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return obj


async def list_live(market_key: str, db: AsyncSession, *, limit: int = 100) -> list[Any]:
    """查询实时策略实例列表。"""
    model = MARKET_MODELS[market_key]["live"]
    stmt = select(model).where(model.is_deleted.is_(False)).order_by(model.id.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


async def run_tick(
    market_key: str,
    strategy_id: int,
    params: MarketTickSchema,
    *,
    db: AsyncSession,
) -> Any:
    """手动运行一次 tick。

    行情优先级：显式 price > 离线 CSV > 柜台适配器（XTP/CTP，默认模拟）。
    撮合复用 web3 的 run_tick + PaperExecutor，保证三套市场策略结果一致。
    """
    from ..quant.execution.runner import PaperExecutor
    from ..quant.execution.runner import run_tick as engine_run_tick

    market = get_market(market_key)
    live_model = MARKET_MODELS[market_key]["live"]
    trade_model = MARKET_MODELS[market_key]["trade"]
    obj = await db.get(live_model, strategy_id)
    if obj is None or obj.is_deleted:
        raise CustomException(msg="实时策略实例不存在")

    candles_path: Path | None = None
    if params.candles_file:
        raw = Path(params.candles_file).expanduser()
        candles_path = raw if raw.is_absolute() else PROJECT_ROOT / raw

    price = params.price
    candles = None
    if candles_path is not None:
        candles = await asyncio.to_thread(load_candles, candles_path)

    # 未显式指定 CSV 时，自动使用该市场同代码已导入的数据集，保证页面开箱可用
    if candles is None:
        dataset_model = MARKET_MODELS[market_key]["dataset"]
        ds = (
            await db.execute(
                select(dataset_model)
                .where(dataset_model.symbol == obj.symbol, dataset_model.is_deleted.is_(False))
                .order_by(dataset_model.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if ds is not None:
            ds_path = _resolve_dataset_csv(ds.file_path)  # 白名单校验：禁止读取允许目录外的 CSV | Guard against path traversal
            candles = await asyncio.to_thread(load_candles, ds_path)

    if candles:
        if price is None:
            price = float(candles[-1].close)
    else:
        # 无离线数据时回退到柜台适配器取价（需在 broker_config.prices 配置）
        if price is None:
            broker = get_broker(market.broker_type)
            broker.connect(obj.broker_config or {})
            try:
                price = broker.latest_price(obj.symbol)
            finally:
                broker.disconnect()

    ledger = AccountLedger.from_snapshot(
        obj.account,
        fee_rate=obj.fee_rate,
        slippage=obj.slippage,
        leverage=float((obj.broker_config or {}).get("leverage") or 1.0),  # 使用创建时杠杆，与回测口径一致
    )
    # 实盘 dry_run 时用模拟撮合；真实 SDK 接入后可替换为对应执行器
    executor = PaperExecutor(ledger, fee_rate=obj.fee_rate)
    result = await engine_run_tick(
        mode=obj.mode,
        executor=executor,
        ledger=ledger,
        strategy_name=obj.strategy_name,
        symbol=obj.symbol,
        interval=obj.interval,
        candles=candles,
        allow_short=bool(obj.allow_short),
        execution_price=price,  # CSV 历史末根已收盘，显式给成交价走事件驱动路径，避免 stale_bar 跳过交易
    )
    result_dict = result.to_dict()
    if result.error:
        obj.status = 2
        obj.last_error = result.error
    else:
        obj.status = 1
        obj.last_error = None
    obj.account = ledger.snapshot(price=price)
    obj.last_result = result_dict
    obj.last_tick_time = _naive_utc()

    for fill in result_dict.get("fills") or []:
        if not isinstance(fill, dict):
            continue
        db.add(trade_model(
            strategy_id=obj.id,
            mode=obj.mode,
            symbol=obj.symbol,
            side=str(fill.get("side", "")),
            qty=float(fill.get("qty") or 0),
            price=float(fill.get("price") or 0),
            fee=float(fill.get("fee") or 0),
            pnl=float(fill["pnl"]) if fill.get("pnl") is not None else None,
            reason=params.reason or str(fill.get("reason") or "")[:200],
            trade_time=_naive_utc(),
        ))
    await db.commit()
    await db.refresh(obj)
    return obj
