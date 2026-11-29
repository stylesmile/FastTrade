"""币安账户快照拉取（demo / 实盘）。

官方地址矩阵（币安模拟交易文档 developers.binance.com → spot/demo-mode）：

===========  =======================  ========================
环境          现货 REST（账户/余额）     U 本位合约 REST（持仓）
===========  =======================  ========================
paper（模拟）  demo-api.binance.com     demo-fapi.binance.com
live（实盘）   api.binance.com          fapi.binance.com
===========  =======================  ========================

注意：``demo.binance.com`` 只是模拟交易的**网页入口**，不是 API 主机——
打它会拿到 HTML/空响应（表现为 json 解析报错）。现货与合约必须分开两台主机，
在现货主机上请求 ``/fapi/...`` 永远 404。
签名方式与 ``BinanceOrderClient`` 相同（HMAC-SHA256），密钥明文由调用方解密后传入，
本模块不落盘、不打日志。
"""

import hashlib  # 导入哈希库 | Import hashing for HMAC-SHA256
import hmac  # 导入 HMAC | Import HMAC signing
import time  # 导入时间 | Import time for request timestamps
from datetime import UTC, datetime  # 导入时间工具 | Import datetime for fetched_at
from typing import Any  # 导入任意类型 | Import Any
from urllib.parse import urlencode  # 导入查询串编码 | Import query encoding

import httpx  # 导入 HTTP 客户端 | Import the HTTP client

from app.core.exceptions import CustomException  # 导入业务异常 | Import domain exception

DEMO_BASE_URL = "https://demo-api.binance.com"  # 模拟盘现货主机（官方 demo REST）| Paper spot host (official demo REST)
LIVE_BASE_URL = "https://api.binance.com"  # 实盘现货主机 | Live spot host
DEMO_FUTURES_BASE_URL = "https://demo-fapi.binance.com"  # 模拟盘合约主机 | Paper futures host
LIVE_FUTURES_BASE_URL = "https://fapi.binance.com"  # 实盘合约主机 | Live futures host

SPOT_ACCOUNT_PATH = "/api/v3/account"  # 现货账户 | Spot account
FUTURES_POSITION_PATH = "/fapi/v2/positionRisk"  # 合约持仓 | Futures positions
FUTURES_ORDER_PATH = "/fapi/v1/order"  # 合约下单（逐仓平仓用）| Futures order placement (per-position close)
PING_PATH = "/api/v3/ping"  # 公开探活（无鉴权），用于区分"网络不通"与"密钥无效" | Public ping to separate network failures from auth failures

REQUEST_TIMEOUT = 15.0  # 单次请求超时（秒）| Per-request timeout in seconds


def resolve_base_url(env: str) -> str:
    """把环境名映射到币安现货主机 | Map an env name to the Binance spot host.

    参数 | Parameters:
    - env (str): paper（模拟盘）或 live（实盘）| paper (demo) or live.

    返回 | Returns:
    - str: 币安现货 REST 主机 | The Binance spot REST host.

    异常 | Raises:
    - CustomException: env 未知 | Unknown env.
    """
    if env == "paper":  # 模拟盘 | Paper
        return DEMO_BASE_URL  # demo 现货主机 | Demo spot host
    if env == "live":  # 实盘 | Live
        return LIVE_BASE_URL  # 真实现货主机 | Live spot host
    raise CustomException(msg="未知环境，仅支持 paper / live")  # 拒绝未知环境 | Reject unknown envs


def resolve_futures_base_url(env: str) -> str:
    """把环境名映射到币安合约主机 | Map an env name to the Binance futures host.

    参数 | Parameters:
    - env (str): paper（模拟盘）或 live（实盘）| paper (demo) or live.

    返回 | Returns:
    - str: U 本位合约 REST 主机 | The UM futures REST host.

    异常 | Raises:
    - CustomException: env 未知 | Unknown env.
    """
    if env == "paper":  # 模拟盘 | Paper
        return DEMO_FUTURES_BASE_URL  # demo 合约主机 | Demo futures host
    if env == "live":  # 实盘 | Live
        return LIVE_FUTURES_BASE_URL  # 真实合约主机 | Live futures host
    raise CustomException(msg="未知环境，仅支持 paper / live")  # 拒绝未知环境 | Reject unknown envs


def _futures_base_url_for(spot_base_url: str) -> str:
    """由现货主机推导同环境的合约主机 | Derive the futures host for the same environment.

    demo-api -> demo-fapi；其余（api / 未知）-> fapi。调用方只传一个 base_url，
    这里保证 /fapi 路径永远打到 fapi 主机，而不是在现货主机上打 /fapi（永远 404）。
    demo-api maps to demo-fapi and anything else (api / unknown) maps to fapi, so /fapi paths
    always land on the futures host instead of a spot host where they can only 404.
    """
    return DEMO_FUTURES_BASE_URL if "demo" in spot_base_url else LIVE_FUTURES_BASE_URL  # 逐环境分流 | Split by environment


def _sign(secret: str, params: dict[str, Any]) -> str:
    """生成 HMAC-SHA256 签名 | Generate an HMAC-SHA256 signature."""
    query = urlencode(params)  # 参数编码为查询串 | Encode params
    return hmac.new(secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()  # 签名 | Sign


def _raise_for_auth(payload: dict[str, Any], status_code: int) -> None:
    """把 401/-2015 之类的鉴权失败翻译成可操作的业务异常 | Translate auth failures into a domain error."""
    msg = str(payload.get("msg") or "")  # 交易所返回的原始说明 | Raw exchange message
    code = payload.get("code")  # 交易所错误码 | Exchange error code
    if status_code == 401 or code in (-2015, -2014) or "API-key" in msg or "permissions" in msg:  # 鉴权类失败 | Auth-class failure
        raise CustomException(  # 抛业务异常 | Raise a domain error
            msg="交易所密钥无效或权限不足，请检查 Key/Secret 是否正确、是否授予读取权限、是否绑定了当前出口 IP"
        )  # 结束抛出 | End raise
    detail = msg or (f"错误码 {code}" if code else "无响应内容")  # 拼可读明细，避免出现 None | Readable detail, never "None"
    raise CustomException(msg=f"交易所接口返回错误（HTTP {status_code}）：{detail}")  # 其他错误 | Other errors


async def _get(client: Any, base_url: str, path: str, api_key: str, api_secret: str) -> Any:
    """发起一次带签名的 GET 并返回 JSON（列表或字典）| Issue one signed GET and return its JSON (list or dict)."""
    params: dict[str, Any] = {"timestamp": int(time.time() * 1000)}  # 时间戳防重放 | Timestamp
    params["signature"] = _sign(api_secret, params)  # 签名 | Sign
    headers = {"X-MBX-APIKEY": api_key}  # API Key 头 | API key header
    try:  # 网络异常要翻译成业务异常 | Translate network errors too
        response = await client.get(f"{base_url}{path}", params=params, headers=headers)  # 发起请求 | Issue the request
    except httpx.HTTPError as exc:  # 网络/超时 | Network or timeout
        raise CustomException(msg=f"交易所接口请求失败（{type(exc).__name__}）") from exc  # 抛业务异常 | Raise a domain error
    # 空体/HTML 响应（常见于代理或网关拦截）不能让 json 解析器的裸报错冒泡给用户
    # Empty or HTML bodies (classic proxy/gateway interception) must not leak the raw json parser error.
    parse_error: ValueError | None = None  # 解析失败时才有值 | Set only when parsing fails
    try:  # 尝试解析 JSON | Try to parse JSON
        payload = response.json()  # 解析 JSON | Parse JSON
    except ValueError as exc:  # JSONDecodeError 的父类：内容不是 JSON | Parent of JSONDecodeError: body is not JSON
        payload = None  # 标记为不可解析 | Mark as unparseable
        parse_error = exc  # 保留异常用于链式抛出 | Keep it for chaining
    # 错误响应：HTTP 4xx/5xx，或带 code+msg 的字典（币安业务错误）；成功载荷可能是列表（positionRisk）
    # Error responses: HTTP 4xx/5xx, or dicts carrying code+msg (Binance errors); success can be a list (positionRisk).
    if response.status_code >= 400 or (isinstance(payload, dict) and payload.get("code") and payload.get("msg")):  # 错误响应 | Error response
        _raise_for_auth(payload if isinstance(payload, dict) else {}, response.status_code)  # 统一转业务异常 | Normalize into a domain error
    if payload is None:  # HTTP 成功但内容不是 JSON | HTTP succeeded but the body is not JSON
        raise CustomException(  # 抛可读的业务异常 | Raise a readable domain error
            msg=f"交易所返回了非 JSON 响应（HTTP {response.status_code}），通常是网络网关/代理拦截了对币安的访问，请检查网络出口或代理配置"
        ) from parse_error  # 保留原始异常链 | Keep the original chain
    return payload  # 原样返回（列表或字典）| Return as-is (list or dict)


def _normalize_balances(account: dict[str, Any]) -> list[dict[str, float | str]]:
    """把 /api/v3/account 的 balances 归一化，剔除零余额 | Normalize balances, dropping zero rows."""
    rows: list[dict[str, float | str]] = []  # 结果列表 | Result list
    for item in account.get("balances") or []:  # 遍历余额 | Iterate balances
        asset = str(item.get("asset") or "")  # 资产 | Asset
        free = float(item.get("free") or 0.0)  # 可用 | Free
        locked = float(item.get("locked") or 0.0)  # 冻结 | Locked
        total = free + locked  # 合计 | Total
        if not asset or total <= 0:  # 空资产或零余额跳过 | Skip empty assets and zero rows
            continue  # 跳过 | Skip
        rows.append({"asset": asset, "free": free, "locked": locked, "total": total})  # 追加归一化行 | Append the normalized row
    return rows  # 返回 | Return


def _normalize_positions(payload: Any) -> list[dict[str, Any]]:
    """把 positionRisk 归一化，剔除零仓位并推导方向 | Normalize positions, dropping flat rows and deriving the side."""
    rows: list[dict[str, Any]] = []  # 结果列表 | Result list
    items = payload if isinstance(payload, list) else []  # 容错：非列表视为无持仓 | Tolerate non-list payloads
    for item in items:  # 遍历持仓 | Iterate positions
        qty = float(item.get("positionAmt") or 0.0)  # 仓位数量（带符号）| Signed amount
        if qty == 0:  # 零仓位剔除 | Drop flat rows
            continue  # 跳过 | Skip
        rows.append(  # 归一化持仓行 | Normalized position row
            {
                "symbol": str(item.get("symbol") or ""),  # 交易对 | Symbol
                "side": "long" if qty > 0 else "short",  # 方向由符号推导 | Side from sign
                "qty": abs(qty),  # 数量取绝对值 | Absolute quantity
                "entry_price": float(item.get("entryPrice") or 0.0),  # 开仓均价 | Entry price
                "mark_price": float(item.get("markPrice") or 0.0),  # 标记价 | Mark price
                "unrealized_pnl": float(item.get("unRealizedProfit") or 0.0),  # 未实现盈亏 | Unrealized PnL
                "leverage": float(item.get("leverage") or 0.0),  # 杠杆 | Leverage
                "liquidation_price": float(item.get("liquidationPrice") or 0.0),  # 强平价 | Liquidation price
                "margin": float(item.get("isolatedMargin") or 0.0),  # 保证金 | Margin
            }
        )  # 结束追加 | End append
    return rows  # 返回 | Return


async def probe_binance_key(base_url: str, api_key: str, api_secret: str, *, client: Any = None) -> dict[str, Any]:
    """探测密钥在指定主机上是否可用 | Probe whether a key works on one host.

    目的 | Purpose:
        弹窗"测试连接"用的轻量探测：只打余额接口判鉴权，再顺带试一次合约接口，
        让用户知道这把 Key 能不能查合约持仓。任何失败都翻译成结果字典，不抛异常。
        A lightweight probe for the dialog's Test button: auth is judged by the balances
        endpoint, then the futures endpoint is tried once so the user knows whether the key
        can read positions. Failures become result fields, never exceptions.

    参数 | Parameters:
    - base_url (str): 币安主机（demo 或 api）| Binance host (demo or api).
    - api_key (str): API Key 明文 | Plaintext API key.
    - api_secret (str): API Secret 明文 | Plaintext API secret.
    - client (Any | None): 可复用客户端 | Reusable client.

    返回 | Returns:
    - dict: ``{"env", "base_url", "ok", "message"}`` | Probe result.
    """
    env = "paper" if "demo" in base_url else "live"  # 由主机推环境 | Derive env from the host
    owns_client = client is None  # 是否自建客户端 | Whether we own the client
    target = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers={"User-Agent": "FastTradeQuant/1.0"})  # 复用或新建 | Reuse or create
    try:  # 保证客户端关闭 | Ensure the client closes
        try:  # 先判鉴权：余额接口通就说明 Key/Secret 可用 | Auth first: a working balances call proves the key
            await _get(target, base_url, SPOT_ACCOUNT_PATH, api_key, api_secret)  # 探余额接口 | Probe balances
        except CustomException as exc:  # 鉴权/网络失败 | Auth or network failure
            # 再打一次公开探活（无鉴权）：不通 = 网络/代理问题；通 = 密钥问题。避免让用户白查密钥
            # Hit the public ping (no auth) once more: unreachable = network/proxy; reachable = bad key.
            # This stops users from hunting for a key problem when the network is the culprit.
            ping_ok = True  # 预设探活成功 | Assume the ping works
            try:  # 探活失败只影响文案 | The ping only shapes the message
                await _get(target, base_url, PING_PATH, api_key, api_secret)  # 公开探活 | Public ping
            except CustomException:  # 探活也不通 | The ping failed too
                ping_ok = False  # 判定为网络问题 | Treat as a network problem
            if not ping_ok:  # 网络不通 | Network unreachable
                return {"env": env, "base_url": base_url, "ok": False, "message": f"连接失败：{exc.msg}；公开探活接口也不可达，大概率是网络/代理拦截了对币安的访问"}  # 网络结论 | Network conclusion
            return {"env": env, "base_url": base_url, "ok": False, "message": f"连接失败：{exc.msg}"}  # 密钥结论 | Credential conclusion
        futures_msg = "合约接口正常"  # 默认合约可用 | Default futures usable
        try:  # 顺带探测合约权限 | Probe futures permission too
            await _get(target, _futures_base_url_for(base_url), FUTURES_POSITION_PATH, api_key, api_secret)  # 探合约持仓（fapi 主机）| Probe positions on the futures host
        except CustomException as exc:  # 合约权限缺失很常见 | A missing futures permission is common
            futures_msg = f"合约接口不可用（{exc.msg}）"  # 记录为提示而非失败 | Report as a hint, not a failure
        return {"env": env, "base_url": base_url, "ok": True, "message": f"连接成功，余额接口正常；{futures_msg}"}  # 成功结果 | Success result
    finally:  # 无论成败都要关闭自建客户端 | Always close an owned client
        if owns_client:  # 自建 | Owned
            await target.aclose()  # 关闭 | Close


async def fetch_binance_account(base_url: str, api_key: str, api_secret: str, *, client: Any = None) -> dict[str, Any]:
    """拉取账户余额与合约持仓并归一化 | Fetch balances and futures positions, normalized.

    目的 | Purpose:
        统一 demo / 实盘两套账户快照口径：余额取现货账户，持仓取 U 本位合约 positionRisk。
        合约接口被拒（常见于只开了现货权限的 Key）时降级为空持仓并记录告警，
        不让整个页面失败——余额仍然可用。
        Unify the demo and live account snapshots: balances from the spot account, positions
        from UM futures positionRisk. A denied futures call (common for spot-only keys) degrades
        to empty positions with a warning instead of failing the whole page.

    参数 | Parameters:
    - base_url (str): 币安主机（demo 或 api）| Binance host (demo or api).
    - api_key (str): API Key 明文 | Plaintext API key.
    - api_secret (str): API Secret 明文 | Plaintext API secret.
    - client (Any | None): 可复用的 httpx 客户端，None 时临时创建 | Reusable client, temp when None.

    返回 | Returns:
    - dict: ``{"balances": [...], "positions": [...], "warnings": [...]}`` | Normalized snapshot.

    流程 | Flow:
        开客户端 → 拉现货余额 → 拉合约持仓（失败转告警）→ 归一化 → 汇总返回。
        Open client → fetch spot balances → fetch futures positions (failure becomes a warning)
        → normalize → return with totals.
    """
    owns_client = client is None  # 是否自建客户端（需要自己关闭）| Whether we own the client
    target = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers={"User-Agent": "FastTradeQuant/1.0"})  # 复用或新建 | Reuse or create
    warnings: list[str] = []  # 告警列表 | Warning list
    try:  # 保证客户端关闭 | Ensure the client closes
        account = await _get(target, base_url, SPOT_ACCOUNT_PATH, api_key, api_secret)  # 拉现货账户 | Fetch the spot account
        balances = _normalize_balances(account)  # 归一化余额 | Normalize balances
        positions: list[dict[str, Any]] = []  # 默认无持仓 | Default no positions
        try:  # 合约失败不应拖垮整个快照 | Futures failure must not sink the snapshot
            raw_positions = await _get(target, _futures_base_url_for(base_url), FUTURES_POSITION_PATH, api_key, api_secret)  # 拉合约持仓（fapi 主机）| Fetch futures positions on the futures host
            positions = _normalize_positions(raw_positions)  # 归一化持仓 | Normalize positions
        except CustomException as exc:  # 合约接口被拒/失败 | Futures endpoint denied or failed
            warnings.append(f"合约持仓查询失败：{exc.msg}")  # 记录告警 | Record a warning
        return {  # 返回快照 | Return the snapshot
            "balances": balances,  # 余额 | Balances
            "positions": positions,  # 持仓 | Positions
            "warnings": warnings,  # 告警 | Warnings
            "fetched_at": datetime.now(UTC).isoformat(),  # 拉取时刻 | Fetch time
        }  # 结束返回 | End return
    finally:  # 无论成败都要关闭自建客户端 | Always close an owned client
        if owns_client:  # 自建 | Owned
            await target.aclose()  # 关闭 | Close


async def close_futures_position(
    base_url: str,
    api_key: str,
    api_secret: str,
    symbol: str,
    side: str,
    *,
    client: Any = None,
) -> dict[str, Any]:
    """逐仓平掉一个 U 本位合约持仓（币安 fapi 市价单）。

    安全契约 | Safety contract：
    - 平仓数量以交易所 ``positionRisk`` 的**当前真实持仓**为准，绝不使用页面传入量，
      避免过期快照导致超平或误平（用户看到 1 手、实际已变 3 手时仍按真实 3 手平）。
    - 强制 ``reduceOnly=true``：即便数量/方向算错，交易所也不会把它当成反向开仓。
    - 多头发 SELL、空头发 BUY；hedge 模式透传 ``positionSide`` 避免平错腿。
    - 合约路径只打合约主机（demo→demo-fapi，live→fapi），不在现货主机打 /fapi。

    参数 | Parameters:
        base_url: 现货主机（用于推导合约主机）| Spot host used to derive futures host.
        api_key: 明文 API Key | Plaintext key.
        api_secret: 明文 API Secret | Plaintext secret.
        symbol: 合约交易对，如 BTCUSDT | Futures symbol.
        side: long / short | Position side to close.
        client: 可复用异步客户端 | Reusable async client.

    返回 | Returns:
        dict: ``{symbol, side, closed, fills}`` | Close outcome.
    """
    futures_base = _futures_base_url_for(base_url)  # 推导合约主机 | Derive futures host
    owns_client = client is None  # 是否自建客户端 | Whether the client is owned here
    target = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers={"User-Agent": "FastTradeQuant/1.0"})
    try:
        # 1) 重新读真实持仓（不信任页面快照）| Re-read the live position, never trust the snapshot
        raw = await _get(target, futures_base, FUTURES_POSITION_PATH, api_key, api_secret)
        wanted = str(symbol or "").replace("/", "").upper()  # 归一化交易对 | Normalize symbol
        target_qty = 0.0  # 命中的真实数量（带符号）| Matched signed quantity
        position_side = "BOTH"  # 仓位模式 | Position mode
        for item in raw if isinstance(raw, list) else []:
            if str(item.get("symbol") or "").upper() != wanted:  # 只匹配目标合约 | Match target symbol only
                continue
            amount = float(item.get("positionAmt") or 0.0)  # 带符号数量 | Signed amount
            if (side == "long" and amount > 0) or (side == "short" and amount < 0):  # 方向一致 | Same side
                target_qty = amount  # 记录真实数量 | Record real qty
                position_side = str(item.get("positionSide") or "BOTH")  # 仓位模式 | Position mode
                break
        if abs(target_qty) <= 0:  # 已无持仓 | Nothing to close
            return {"symbol": wanted, "side": side, "closed": 0, "fills": [], "message": "当前无持仓"}
        # 2) 平仓方向：多头 SELL、空头 BUY | Close side: long→SELL, short→BUY
        order_side = "SELL" if side == "long" else "BUY"  # 反向单 | Opposite side
        qty = abs(target_qty)  # 真实数量（正数）| Real absolute quantity
        params: dict[str, Any] = {
            "symbol": wanted,  # 合约 | Symbol
            "side": order_side,  # 平仓方向 | Close side
            "type": "MARKET",  # 市价单 | Market order
            "quantity": f"{qty:.8f}".rstrip("0").rstrip("."),  # 数量格式 | Quantity format
            "reduceOnly": "true",  # 只减仓，绝不反向开仓 | Reduce-only, never opens a reverse position
            "timestamp": int(time.time() * 1000),  # 时间戳 | Timestamp
            "recvWindow": 5000,  # 接收窗口 | Receive window
        }
        if position_side in {"LONG", "SHORT"}:  # hedge 模式透传仓位方向 | Pass position side in hedge mode
            params["positionSide"] = position_side
        params["signature"] = _sign(api_secret, params)  # 签名 | Sign
        headers = {"X-MBX-APIKEY": api_key}  # API Key 头 | Key header
        try:  # 下单 | Place order
            response = await target.request("POST", f"{futures_base}{FUTURES_ORDER_PATH}", params=params, headers=headers)
        except httpx.HTTPError as exc:  # 网络异常 | Network error
            raise CustomException(msg=f"平仓下单请求失败（{type(exc).__name__}）") from exc
        payload = response.json() if response.status_code < 400 else {}  # 解析 | Parse
        if response.status_code >= 400 or (isinstance(payload, dict) and payload.get("code") and payload.get("msg")):
            _raise_for_auth(payload if isinstance(payload, dict) else {}, response.status_code)  # 统一错误翻译 | Normalize errors
        return {
            "symbol": wanted,  # 合约 | Symbol
            "side": side,  # 原持仓方向 | Original side
            "closed": 1,  # 平仓笔数 | Closed count
            "fills": [{"order_id": payload.get("orderId"), "qty": qty, "status": payload.get("status")}],  # 成交明细 | Fill detail
        }
    finally:  # 关闭自建客户端 | Close owned client
        if owns_client:  # 自建 | Owned
            await target.aclose()  # 关闭 | Close
