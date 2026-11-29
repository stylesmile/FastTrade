"""多市场密钥与持仓的业务服务。

所有查询都按 ``market`` 过滤，保证 web3 / A股 / 期货数据互相隔离。
密钥明文只在写入时经 ``CryptoUtil.encrypt`` 变成密文，响应一律脱敏。
"""

from datetime import UTC, datetime  # 导入时间工具 | Import datetime for the fetch timestamp

from sqlalchemy import select  # 导入查询构造器 | Import query builder
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步会话 | Import async session

from app.core.exceptions import CustomException  # 导入业务异常 | Import domain exception
from app.utils.crypto_util import CryptoUtil  # 导入敏感字段加解密 | Import secret encryption helper

from .exchange_feed import (  # 导入交易所账户拉取、连通性探测与逐仓平仓 | Import the account feed, key probe and per-position close
    close_futures_position,
    fetch_binance_account,
    probe_binance_key,
    resolve_base_url,
)
from .model import EXPECTED_BROKER, QuantExchangeKeyModel, QuantPositionModel  # 导入两张表模型与市场-柜台映射 | Import models and the market-to-broker map
from .schema import (  # 导入请求/响应模型 | Import request and response schemas
    ExchangeKeyCreateSchema,
    ExchangeKeyOutSchema,
    ExchangeKeyUpdateSchema,
    PositionCreateSchema,
    PositionOutSchema,
    PositionUpdateSchema,
)


def _key_out(obj: QuantExchangeKeyModel) -> ExchangeKeyOutSchema:
    """把 ORM 行转成脱敏响应，绝不携带密钥明文 | Convert a row into a masked response."""
    return ExchangeKeyOutSchema(  # 构造响应 | Build the response
        id=obj.id,  # 主键 | ID
        market=obj.market,  # 市场 | Market
        name=obj.name,  # 名称 | Name
        broker=obj.broker,  # 柜台 | Broker
        env=obj.env,  # 使用环境 | Environment
        has_api_key=bool(obj.api_key),  # 是否配置了 Key | Whether a key exists
        has_api_secret=bool(obj.api_secret),  # 是否配置了 Secret | Whether a secret exists
        extra_config=obj.extra_config,  # 扩展配置 | Extras
        status=obj.status,  # 状态 | Status
        description=obj.description,  # 备注 | Description
        created_time=obj.created_time,  # 创建时间 | Created at
    )  # 响应构造结束 | End of response


def _position_out(obj: QuantPositionModel) -> PositionOutSchema:
    """把持仓 ORM 行转成响应 | Convert a position row into a response."""
    return PositionOutSchema(  # 构造响应 | Build the response
        id=obj.id,  # 主键 | ID
        market=obj.market,  # 市场 | Market
        symbol=obj.symbol,  # 标的 | Symbol
        direction=obj.direction,  # 方向 | Direction
        qty=obj.qty,  # 数量 | Quantity
        avg_price=obj.avg_price,  # 均价 | Average price
        status=obj.status,  # 状态 | Status
        description=obj.description,  # 备注 | Description
        created_time=obj.created_time,  # 创建时间 | Created at
    )  # 响应构造结束 | End of response


async def _get_key(db: AsyncSession, market: str, key_id: int) -> QuantExchangeKeyModel:
    """按市场取密钥行，不存在则抛业务异常 | Fetch a credential in a market or raise."""
    obj = (
        await db.execute(select(QuantExchangeKeyModel).where(QuantExchangeKeyModel.id == key_id, QuantExchangeKeyModel.market == market))
    ).scalar_one_or_none()  # 查行 | Fetch the row
    if obj is None:  # 不存在或不属于该市场 | Missing or from another market
        raise CustomException(msg="交易所密钥不存在")  # 抛业务异常 | Raise a domain error
    return obj  # 返回行 | Return the row


async def _get_position(db: AsyncSession, market: str, position_id: int) -> QuantPositionModel:
    """按市场取持仓行，不存在则抛业务异常 | Fetch a position in a market or raise."""
    obj = (
        await db.execute(select(QuantPositionModel).where(QuantPositionModel.id == position_id, QuantPositionModel.market == market))
    ).scalar_one_or_none()  # 查行 | Fetch the row
    if obj is None:  # 不存在或不属于该市场 | Missing or from another market
        raise CustomException(msg="持仓记录不存在")  # 抛业务异常 | Raise a domain error
    return obj  # 返回行 | Return the row


async def list_keys(db: AsyncSession, market: str) -> list[ExchangeKeyOutSchema]:
    """查询指定市场的密钥列表（脱敏）| List masked credentials of one market."""
    rows = (await db.execute(select(QuantExchangeKeyModel).where(QuantExchangeKeyModel.market == market).order_by(QuantExchangeKeyModel.id.desc()))).scalars().all()  # 查列表 | Fetch rows
    return [_key_out(row) for row in rows]  # 逐行脱敏 | Mask every row


async def create_key(db: AsyncSession, market: str, params: ExchangeKeyCreateSchema, user_id: int | None = None) -> ExchangeKeyOutSchema:
    """新增密钥：明文加密后落库 | Create a credential, encrypting secrets at rest."""
    obj = QuantExchangeKeyModel(  # 构造 ORM 行 | Build the row
        market=market,  # 市场 | Market
        name=params.name,  # 名称 | Name
        broker=params.broker,  # 柜台 | Broker
        env=params.env,  # 使用环境 | Environment
        api_key=CryptoUtil.encrypt(params.api_key) if params.api_key else None,  # 加密 Key | Encrypt the key
        api_secret=CryptoUtil.encrypt(params.api_secret) if params.api_secret else None,  # 加密 Secret | Encrypt the secret
        extra_config=params.extra_config,  # 扩展配置 | Extras
        status=params.status,  # 状态 | Status
        description=params.description,  # 备注 | Description
        created_id=user_id,  # 创建人审计 | Audit creator
    )  # 构造结束 | End of construction
    db.add(obj)  # 加入会话 | Add to session
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读生成字段 | Refresh generated fields
    return _key_out(obj)  # 返回脱敏结果 | Return masked result


async def update_key(db: AsyncSession, market: str, key_id: int, params: ExchangeKeyUpdateSchema, user_id: int | None = None) -> ExchangeKeyOutSchema:
    """更新密钥：未传字段保留，空字符串清空 | Update a credential; omitted fields are kept."""
    obj = await _get_key(db, market, key_id)  # 取行 | Fetch the row
    updates = params.model_dump(exclude_unset=True, exclude_none=True)  # 只取显式设置且非 None 的字段 | Only explicit, non-None fields
    for field in ("api_key", "api_secret"):  # 密钥字段单独处理 | Handle secrets separately
        if field in updates:  # 本次请求包含该字段 | Included in this request
            value = updates.pop(field)  # 取出以免通用写回 | Pop before the generic loop
            setattr(obj, field, CryptoUtil.encrypt(value) if value else None)  # 非空加密、空串清空 | Encrypt or clear
    for field, value in updates.items():  # 其余字段通用写回 | Apply ordinary fields
        setattr(obj, field, value)  # 赋值 | Set the value
    obj.updated_id = user_id  # 更新人审计 | Audit updater
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return _key_out(obj)  # 返回脱敏结果 | Return masked result


async def delete_key(db: AsyncSession, market: str, key_id: int) -> None:
    """删除指定市场的密钥 | Delete a credential of one market."""
    obj = await _get_key(db, market, key_id)  # 取行 | Fetch the row
    await db.delete(obj)  # 删除 | Delete
    await db.commit()  # 提交 | Commit


async def list_positions(db: AsyncSession, market: str) -> list[PositionOutSchema]:
    """查询指定市场持仓 | List positions of one market."""
    rows = (await db.execute(select(QuantPositionModel).where(QuantPositionModel.market == market).order_by(QuantPositionModel.id.desc()))).scalars().all()  # 查列表 | Fetch rows
    return [_position_out(row) for row in rows]  # 逐行转换 | Convert every row


async def create_position(db: AsyncSession, market: str, params: PositionCreateSchema, user_id: int | None = None) -> PositionOutSchema:
    """新增持仓 | Create a position."""
    obj = QuantPositionModel(  # 构造 ORM 行 | Build the row
        market=market,  # 市场 | Market
        symbol=params.symbol,  # 标的 | Symbol
        direction=params.direction,  # 方向 | Direction
        qty=params.qty,  # 数量 | Quantity
        avg_price=params.avg_price,  # 均价 | Average price
        status=params.status,  # 状态 | Status
        description=params.description,  # 备注 | Description
        created_id=user_id,  # 创建人审计 | Audit creator
    )  # 构造结束 | End of construction
    db.add(obj)  # 加入会话 | Add to session
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return _position_out(obj)  # 返回结果 | Return the result


async def update_position(db: AsyncSession, market: str, position_id: int, params: PositionUpdateSchema, user_id: int | None = None) -> PositionOutSchema:
    """更新持仓 | Update a position."""
    obj = await _get_position(db, market, position_id)  # 取行 | Fetch the row
    for field, value in params.model_dump(exclude_unset=True, exclude_none=True).items():  # 只写显式字段 | Only explicit fields
        setattr(obj, field, value)  # 赋值 | Set the value
    obj.updated_id = user_id  # 更新人审计 | Audit updater
    await db.commit()  # 提交 | Commit
    await db.refresh(obj)  # 回读 | Refresh
    return _position_out(obj)  # 返回结果 | Return the result


async def delete_position(db: AsyncSession, market: str, position_id: int) -> None:
    """删除指定市场的持仓 | Delete a position of one market."""
    obj = await _get_position(db, market, position_id)  # 取行 | Fetch the row
    await db.delete(obj)  # 删除 | Delete
    await db.commit()  # 提交 | Commit


def _snapshot_markets(market: str) -> list[str]:
    """返回持仓快照可用的市场列表：binance 柜台下 web3 与 binance 互通，其余仅本市场。

    参数 | Args:
        market (str): 请求市场 | Requested market.

    返回 | Returns:
        list[str]: 候选市场（本市场优先）| Candidate markets, own market first.
    """
    candidates = [market]  # 本市场优先 | Own market first
    if EXPECTED_BROKER.get(market) == "binance":  # binance 柜台兄弟市场互通 | Binance siblings share keys
        candidates += [
            candidate
            for candidate, broker in EXPECTED_BROKER.items()
            if broker == "binance" and candidate != market
        ]
    return candidates


async def _get_snapshot_key(db: AsyncSession, market: str, key_id: int) -> QuantExchangeKeyModel:
    """按 key_id 取快照密钥，允许 binance 兄弟市场 | Fetch a snapshot key by id across binance siblings.

    参数 | Args:
        db (AsyncSession): 数据库会话 | DB session.
        market (str): 请求市场 | Requested market.
        key_id (int): 密钥 ID | Key id.

    返回 | Returns:
        QuantExchangeKeyModel: 命中的密钥行 | The matched credential row.
    """
    obj = (
        await db.execute(
            select(QuantExchangeKeyModel).where(
                QuantExchangeKeyModel.id == key_id,
                QuantExchangeKeyModel.market.in_(_snapshot_markets(market)),
            )
        )
    ).scalar_one_or_none()
    if obj is None:  # 不存在或不属于可用市场 | Missing or outside candidate markets
        raise CustomException(msg="交易所密钥不存在")  # 抛业务异常 | Raise
    return obj


async def list_snapshot_keys(db: AsyncSession, market: str, env: str) -> list[ExchangeKeyOutSchema]:
    """列出持仓快照可选的密钥（binance 兄弟市场 + env 过滤）。

    供前端「自动选择密钥」下拉框使用：web3 页能看到在「账户管理 → 币安」添加的
    binance 柜台密钥，避免下拉框为空被误认为「没有密钥」。

    参数 | Args:
        db (AsyncSession): 数据库会话 | DB session.
        market (str): 请求市场 | Requested market.
        env (str): 环境 paper/live | Environment.

    返回 | Returns:
        list[ExchangeKeyOutSchema]: 脱敏密钥列表（本市场优先）| Masked key list, own market first.
    """
    rows = (
        await db.execute(
            select(QuantExchangeKeyModel)
            .where(
                QuantExchangeKeyModel.market.in_(_snapshot_markets(market)),
                QuantExchangeKeyModel.broker == "binance",
                QuantExchangeKeyModel.status == 1,
            )
            .order_by(QuantExchangeKeyModel.id)
        )
    ).scalars().all()
    # 只列完整、env 匹配的密钥；本市场优先 | Complete + matching env only; own market first
    usable = [row for row in rows if row.api_key and row.api_secret and (row.env == env)]
    usable.sort(key=lambda row: (row.market != market, row.id))
    return [_key_out(row) for row in usable]


async def _pick_key(db: AsyncSession, market: str, env: str, key_id: int | None) -> QuantExchangeKeyModel:
    """挑选拉取账户用的密钥 | Pick the credential used to fetch the account.

    规则 | Rules:
        1. 显式给 key_id 时直接用那把（不存在则报错）| An explicit key_id wins, missing raises.
        2. 自动挑选范围：binance 柜台下 web3 与 binance 兄弟市场密钥互通（同一交易所），
           本市场密钥优先；其它柜台只看本市场 | For the binance broker, web3 and binance
           sibling markets share credentials (same venue), own market wins; other brokers stay isolated.
        3. 优先选 env 类型与请求一致且启用的 binance 密钥 | Then the enabled binance key whose
           env column matches the request.
        4. 退化匹配旧数据的 ``extra_config.env``（迁移只回填默认值，不猜类型）| Then legacy rows
           carrying ``extra_config.env`` (the migration only defaults the column, it never guesses).
        5. 都没有则报"尚未配置交易所密钥" | Otherwise raise a clear error.
    注意 | Note:
        env 隔离始终生效：paper 请求绝不回退到 live 密钥，反之亦然 | Env isolation is strict.
    """
    if key_id is not None:  # 显式指定 | Explicit pick
        # 用快照专用取法：允许选中兄弟市场的密钥（下拉框会列出这些密钥）| Allow sibling-market keys listed in the dropdown
        obj = await _get_snapshot_key(db, market, key_id)  # 取行（不存在抛业务异常）| Fetch, raises when missing
        if not obj.api_key or not obj.api_secret:  # 密钥不完整 | Incomplete credential
            raise CustomException(msg="该密钥未配置 API Key/Secret，无法拉取持仓")  # 报错 | Raise
        # 显式密钥的 env 必须与请求环境一致（审计 U4）：否则实盘密钥会被发往 demo 主机、
        # 或 demo 密钥被用来查真实账户，导致快照与所选环境不符、甚至泄露真实持仓。
        # 兼容老数据：env 为默认 paper 但 extra_config.env 明确标注时，以标注为准。
        # An explicitly picked key must match the requested env; legacy rows typed only via
        # extra_config.env are honoured so the strict check does not break historical data.
        key_env = (obj.extra_config or {}).get("env") or obj.env  # 生效环境：旧约定优先 | Effective env: legacy hint first
        if key_env != env:  # 环境不一致 | Env mismatch
            raise CustomException(msg=f"密钥 env={key_env} 与请求环境 {env} 不一致，请选用对应环境的密钥")  # 拒绝跨环境使用 | Refuse cross-env use
        return obj  # 返回 | Return
    candidate_markets = _snapshot_markets(market)  # 候选市场（含 binance 兄弟市场）| Candidate markets
    rows = (
        await db.execute(
            select(QuantExchangeKeyModel)
            .where(
                QuantExchangeKeyModel.market.in_(candidate_markets),  # 本市场 + 兄弟市场 | Own and sibling markets
                QuantExchangeKeyModel.broker == "binance",
                QuantExchangeKeyModel.status == 1,
            )
            .order_by(QuantExchangeKeyModel.id)
        )
    ).scalars().all()  # 取启用的币安密钥 | Fetch enabled binance credentials
    usable = [row for row in rows if row.api_key and row.api_secret]  # 过滤掉没填全的 | Drop incomplete ones
    # 同市场密钥优先于兄弟市场，其次按 id | Own-market keys win over siblings, then by id
    usable.sort(key=lambda row: (row.market != market, row.id))
    if not usable:  # 没有可用密钥 | Nothing usable
        raise CustomException(msg="尚未配置交易所密钥，请先在密钥管理中添加 API Key/Secret")  # 报错 | Raise
    matched = [row for row in usable if row.env == env]  # 优先匹配 env 列 | Prefer the explicit env column
    if not matched:  # 老数据没有 env 列值时退化到 extra_config 约定 | Legacy rows typed via extra_config
        matched = [row for row in usable if (row.extra_config or {}).get("env") == env]  # 旧约定匹配 | Legacy convention match
    if not matched:  # G12：无匹配时绝不回退到任意密钥——实盘密钥发往 demo（或反之）会跨环境暴露
        raise CustomException(
            msg=f"未找到 env={env} 的交易所密钥，请为该环境单独配置密钥（不要混用实盘/模拟盘密钥）"
        )  # 明确报错 | Fail closed
    return matched[0]  # 返回首选 | Return the first choice


async def fetch_exchange_positions(db: AsyncSession, market: str, env: str, key_id: int | None = None) -> dict:
    """从交易所拉取真实账户余额与持仓（demo / 实盘）| Fetch real exchange balances and positions.

    参数 | Parameters:
    - db (AsyncSession): 数据库会话 | DB session.
    - market (str): 市场（仅 binance 柜台支持）| Market (binance broker only).
    - env (str): paper 走 demo-api/demo-fapi.binance.com，live 走 api/fapi.binance.com | paper uses the demo hosts, live uses the production hosts.
    - key_id (int | None): 指定密钥；不传时按 env 自动挑选 | Explicit credential; auto-picked when omitted.

    返回 | Returns:
    - dict: 账户快照（余额、持仓、汇总与告警）| Account snapshot (balances, positions, totals, warnings).
    """
    if EXPECTED_BROKER.get(market) != "binance":  # 只有币安柜台接入了账户拉取 | Only the binance broker is wired up
        raise CustomException(msg="该市场未接入交易所持仓同步")  # 报错 | Raise
    base_url = resolve_base_url(env)  # env -> 主机（未知 env 抛业务异常）| env to host, unknown raises
    key = await _pick_key(db, market, env, key_id)  # 挑密钥 | Pick the credential
    api_key = CryptoUtil.decrypt(key.api_key)  # 解密 Key | Decrypt the key
    api_secret = CryptoUtil.decrypt(key.api_secret)  # 解密 Secret | Decrypt the secret
    snapshot = await fetch_binance_account(base_url, api_key, api_secret)  # 拉取并归一化 | Fetch and normalize
    snapshot["env"] = env  # 回填环境 | Attach the env
    snapshot["base_url"] = base_url  # 回填主机 | Attach the host
    snapshot["key_id"] = key.id  # 回填所用密钥 | Attach the credential id
    snapshot["key_name"] = key.name  # 回填密钥名称 | Attach the credential name
    snapshot["warnings"] = list(snapshot.get("warnings") or [])  # 兜底告警列表 | Normalize warnings
    snapshot["balances"] = list(snapshot.get("balances") or [])  # 兜底余额列表 | Normalize balances
    snapshot["positions"] = list(snapshot.get("positions") or [])  # 兜底持仓列表 | Normalize positions
    snapshot.setdefault("fetched_at", datetime.now(UTC).isoformat())  # 兜底拉取时刻 | Ensure the fetch time
    snapshot["total_unrealized_pnl"] = round(sum(float(row["unrealized_pnl"]) for row in snapshot["positions"]), 8)  # 未实现盈亏合计 | Total unrealized PnL
    return snapshot  # 返回快照 | Return the snapshot


async def close_exchange_position(db: AsyncSession, market: str, env: str, symbol: str, side: str, key_id: int | None = None) -> dict:
    """逐仓平掉一个交易所合约持仓（持仓快照页「平仓」按钮的服务入口）。

    参数 | Parameters:
        db: 数据库会话 | DB session.
        market: 请求市场（web3 / binance，binance 柜台兄弟市场互通）| Requested market.
        env: paper / live | Environment.
        symbol: 合约交易对 | Futures symbol.
        side: long / short | Position side.
        key_id: 显式指定密钥（可选）| Optional explicit credential id.

    返回 | Returns:
        dict: 平仓结果 | Close outcome.
    """
    if EXPECTED_BROKER.get(market) != "binance":  # 只有币安柜台支持合约平仓 | Only binance broker supported
        raise CustomException(msg="该市场未接入交易所合约平仓")  # 报错 | Raise
    if side not in {"long", "short"}:  # 方向白名单 | Side allow-list
        raise CustomException(msg="平仓方向只能是 long 或 short")  # 拒绝 | Reject
    base_url = resolve_base_url(env)  # env -> 主机（未知 env 抛业务异常）| env to host
    key = await _pick_key(db, market, env, key_id)  # 复用快照选密钥（含兄弟市场、env 隔离）| Reuse snapshot key picking
    api_key = CryptoUtil.decrypt(key.api_key)  # 解密 Key | Decrypt
    api_secret = CryptoUtil.decrypt(key.api_secret)  # 解密 Secret | Decrypt
    result = await close_futures_position(base_url, api_key, api_secret, symbol, side)  # 委托逐仓平仓 | Delegate close
    result["key_id"] = key.id  # 回填所用密钥 | Attach credential id
    result["key_name"] = key.name  # 回填密钥名 | Attach credential name
    result["env"] = env  # 回填环境 | Attach env
    return result  # 返回结果 | Return


async def test_exchange_key(db: AsyncSession | None, market: str, params: dict | object) -> dict:
    """测试密钥连通性（保存前验证）| Test credential connectivity before saving.

    目的 | Purpose:
        新增/编辑密钥弹窗的"测试连接"：支持两种输入——表单里的明文 Key/Secret（还没保存）
        或已保存密钥的 key_id（编辑时表单留空）。两个环境（demo / 实盘）各探测一次，
        逐环境报告结果，任意一个成功即视为可用。
        The dialog's Test button: accepts either plaintext credentials from the form (not yet
        saved) or a key_id for an already-stored credential (blank form while editing). Both
        environments (demo and live) are probed and reported; any success counts as usable.

    参数 | Parameters:
    - db (AsyncSession | None): 数据库会话（仅 key_id 模式需要）| DB session, only needed for key_id mode.
    - market (str): 市场（仅 binance 柜台支持）| Market (binance broker only).
    - params (dict | object): ``{key_id?, api_key?, api_secret?}`` | Test parameters.

    返回 | Returns:
    - dict: ``{passed, message, results[]}`` | Test outcome with per-env results.

    流程 | Flow:
        校验市场与凭据来源 → 解密（key_id 模式）→ 探测 demo → 探测实盘 → 汇总。
        Validate market and credential source → decrypt (key_id mode) → probe demo → probe live → summarize.
    """
    if EXPECTED_BROKER.get(market) != "binance":  # 只有币安柜台接入了连通性探测 | Only the binance broker is wired up
        raise CustomException(msg="该市场暂不支持连通性测试")  # 报错 | Raise
    data = params.model_dump(exclude_unset=True) if hasattr(params, "model_dump") else dict(params or {})  # 归一化入参 | Normalize input
    api_key = data.get("api_key") or None  # 表单明文 Key | Plaintext key from the form
    api_secret = data.get("api_secret") or None  # 表单明文 Secret | Plaintext secret from the form
    key_id = data.get("key_id")  # 已保存密钥 | Stored credential
    if api_key and api_secret:  # 优先用表单明文（保存前验证的主场景）| Prefer the form plaintext (the main pre-save case)
        pass  # 直接使用 | Use as-is
    elif key_id is not None:  # 其次用已保存密钥 | Then the stored credential
        key = await _get_key(db, market, int(key_id))  # 取行 | Fetch the row
        if not key.api_key or not key.api_secret:  # 密钥不完整 | Incomplete credential
            raise CustomException(msg="该密钥未配置 API Key/Secret，无法测试")  # 报错 | Raise
        api_key = CryptoUtil.decrypt(key.api_key)  # 解密 Key | Decrypt the key
        api_secret = CryptoUtil.decrypt(key.api_secret)  # 解密 Secret | Decrypt the secret
    else:  # 两者都没给 | Neither given
        raise CustomException(msg="请填写 API Key/Secret 或指定已保存的密钥")  # 报错 | Raise
    raw_results = [  # 逐环境探测 | Probe each environment
        ("paper", await probe_binance_key(resolve_base_url("paper"), api_key, api_secret)),  # 模拟盘 | Paper (demo host)
        ("live", await probe_binance_key(resolve_base_url("live"), api_key, api_secret)),  # 实盘 | Live host
    ]  # 探测结束 | End probes
    # 结果里的环境/主机由调用方回填，不依赖探测实现回显——探测层只负责 ok/message
    # Env/host are filled in by the caller instead of being echoed back by the probe, which only
    # owns ok/message. This keeps the contract minimal and the output complete either way.
    results = [  # 归一化逐环境明细 | Normalized per-env details
        {
            "env": env,  # 环境 | Env
            "base_url": resolve_base_url(env),  # 主机 | Host
            "ok": bool(item.get("ok")),  # 是否成功 | Success flag
            "message": str(item.get("message") or ""),  # 说明 | Message
        }
        for env, item in raw_results  # 遍历探测结果 | Iterate probe results
    ]  # 归一化结束 | End normalization
    passed = any(bool(item["ok"]) for item in results)  # 任一环境可用即通过 | Any success counts
    detail = "；".join(f"{'模拟盘' if item['env'] == 'paper' else '实盘'}（{item['base_url']}）：{'成功' if item['ok'] else '失败'}" for item in results)  # 逐环境摘要 | Per-env summary
    return {  # 返回测试结论 | Return the outcome
        "passed": passed,  # 是否可用 | Whether usable
        "message": f"测试{'通过' if passed else '失败'}：{detail}",  # 结论文案 | Outcome message
        "results": results,  # 逐环境明细 | Per-env details
    }  # 结束返回 | End return
