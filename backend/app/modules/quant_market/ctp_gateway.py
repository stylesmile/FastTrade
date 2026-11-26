"""CTP 柜台网关：把 CTP SDK 细节隔离在可插拔层（SimNow 仿真 / 真实期货公司）。

设计目标 | Design goals:
- **协议统一**：SimNow 仿真与实盘期货公司都用 CTP API，只换前置地址与账号，
  因此一份网关实现即可覆盖两种环境（与快期/SimNow 的关系见文档）。
- **SDK 可选**：环境未安装 CTP Python 封装（如 openctp-ctpapi）时，模块仍可导入；
  只有真正 connect() 时才延迟导入 SDK，避免把可选依赖变成硬依赖。
- **可测试**：Gateway 依赖注入，单测用 FakeGateway 覆盖连接/登录/行情/报单全流程，
  不依赖真实 CTP 前置或 SDK。

安全约束 | Security:
- 账号/密码只经 connect() 传入 SDK，绝不写日志、绝不落库；
- 默认不下真实单（need_real_trading 闸门由上层 Broker 控制），SimNow 地址仅仿真。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import CustomException
from app.core.logger import logger


@dataclass(frozen=True)
class CtpEndpoint:
    """一个 CTP 前置地址组（行情 + 交易）| A pair of CTP front addresses."""

    md_front: str  # 行情前置，如 tcp://180.168.146.187:10210
    td_front: str  # 交易前置，如 tcp://180.168.146.187:10200
    broker_id: str = "9999"  # 经纪商编号，SimNow 为 9999
    app_id: str = ""  # AppID（新版 CTP 认证需要）
    auth_code: str = ""  # AuthCode（新版 CTP 认证需要）


# SimNow 仿真环境预设 | SimNow simulation presets
# 注意：前置地址会随 SimNow 环境调整而变化，这里给出的是公开历史常用地址，
# 使用前请在 https://www.simnow.com.cn/ 官网" trader 接入"页面核对最新地址。
# 用户可通过 broker_config 覆盖，避免地址失效导致连不上。
SIMNOW_ENDPOINTS: dict[str, CtpEndpoint] = {
    "simnow_7x24": CtpEndpoint(
        md_front="tcp://180.168.146.187:10211",  # 7x24 行情前置（历史地址，需官网核对）
        td_front="tcp://180.168.146.187:10201",  # 7x24 交易前置（历史地址，需官网核对）
        broker_id="9999",
    ),
    "simnow_trading": CtpEndpoint(
        md_front="tcp://180.168.146.187:10210",  # 交易时段行情前置（历史地址，需官网核对）
        td_front="tcp://180.168.146.187:10200",  # 交易时段交易前置（历史地址，需官网核对）
        broker_id="9999",
    ),
}

# CTP 报单方向映射 | CTP order side mapping
_CTP_SIDE = {"buy": "0", "sell": "1"}  # 0=买开/买平，1=卖开/卖平（开平由 OffsetFlag 决定）
# CTP 开平标志 | CTP offset flags
_CTP_OFFSET = {"open": "0", "close": "1", "closetoday": "3"}  # 0=开仓 1=平仓 3=平今
# CTP 报单价格类型 | CTP price type
_CTP_PRICE_TYPE = "2"  # 2=市价（CTP _opt）

# 回调等待超时（秒）| Callback wait timeout
_DEFAULT_TIMEOUT = 10.0


def side_to_ctp(side: str) -> str:
    """把策略方向映射为 CTP 买卖方向（0=买 1=卖）。"""
    return _CTP_SIDE.get(str(side).lower(), "")


def offset_to_ctp(is_entry: bool, close_today: bool = False) -> str:
    """把开平语义映射为 CTP 开平标志。"""
    if is_entry:
        return _CTP_OFFSET["open"]
    return _CTP_OFFSET["closetoday"] if close_today else _CTP_OFFSET["close"]


@dataclass
class OrderReport:
    """一笔 CTP 报单回报 | One CTP order report."""

    symbol: str
    side: str  # buy/sell
    qty: float
    price: float  # 成交均价（OnRtnTrade 回填），未成交为 0
    status: str  # submitted/traded/rejected/canceled
    order_ref: str = ""  # 本地报单引用（OrderRef）
    exchange_order_id: str = ""  # 交易所报单编号
    message: str = ""


class CtpGateway:
    """CTP 网关：连接/登录/行情/报单，SDK 延迟导入。

    上层 Broker 只依赖本类接口，不感知 openctp-ctpapi 的具体类型。
    """

    def __init__(self, *, sdk_factory: Callable[[], Any] | None = None) -> None:
        """初始化网关。

        参数:
            sdk_factory: SDK 工厂函数，返回含 CreaterMdApi/CreaterTraderApi 的模块对象。
                None 时延迟导入 ``openctp_ctpapi``（可选依赖）。
        """
        self._sdk_factory = sdk_factory  # SDK 工厂（可注入）| Injectable SDK factory
        self._md_api: Any = None  # 行情 API 实例 | Market API instance
        self._td_api: Any = None  # 交易 API 实例 | Trading API instance
        self._logged_in = False  # 登录标志 | Login flag
        self._req_id = 0  # 请求编号 | Request id
        self._order_ref = 0  # 报单引用编号 | Order reference counter
        self._prices: dict[str, float] = {}  # 最新行情缓存 | Latest price cache
        self._orders: dict[str, OrderReport] = {}  # 报单回报缓存 | Order reports
        self._event = threading.Event()  # 等待回调的事件 | Callback wait event
        self._endpoint: CtpEndpoint | None = None  # 当前连接的环境 | Current endpoint

    # ---------- 内部工具 ----------
    def _sdk(self) -> Any:
        """取 SDK 模块：优先注入的工厂，否则延迟导入 openctp_ctpapi。"""
        if self._sdk_factory is not None:  # 注入优先 | Injected factory wins
            return self._sdk_factory()  # 返回 SDK 模块 | Return SDK module
        try:  # 延迟导入可选依赖 | Lazy-import optional dependency
            import openctp_ctpapi as sdk  # type: ignore[import-not-found]

            return sdk
        except ImportError as exc:  # 未安装时给出可操作提示 | Actionable error when missing
            raise CustomException(
                msg="未安装 CTP SDK（openctp-ctpapi），无法连接 CTP/SimNow；请先 pip install openctp-ctpapi"
            ) from exc

    def _next_req_id(self) -> int:
        """递增请求编号。"""
        self._req_id += 1
        return self._req_id

    def _next_order_ref(self) -> str:
        """递增报单引用（CTP 要求 8 位字符串）。"""
        self._order_ref += 1
        return str(self._order_ref).zfill(8)

    # ---------- 生命周期 ----------
    def connect(self, config: dict[str, Any]) -> None:
        """连接 CTP 前置并登录。

        配置键 | Config keys:
            endpoint: 预设环境名（simnow_7x24 / simnow_trading），默认 simnow_7x24
            md_front / td_front: 直接指定前置地址（优先于预设）
            broker_id: 经纪商编号
            user_id / password: 账号密码（必填，不写日志）
            app_id / auth_code: 新版 CTP 认证（可选）
        """
        preset = SIMNOW_ENDPOINTS.get(str(config.get("endpoint") or "simnow_7x24"), SIMNOW_ENDPOINTS["simnow_7x24"])  # 预设 | Preset
        self._endpoint = CtpEndpoint(
            md_front=str(config.get("md_front") or preset.md_front),  # 行情前置 | MD front
            td_front=str(config.get("td_front") or preset.td_front),  # 交易前置 | TD front
            broker_id=str(config.get("broker_id") or preset.broker_id),  # 经纪商 | Broker id
            app_id=str(config.get("app_id") or preset.app_id),  # AppID
            auth_code=str(config.get("auth_code") or preset.auth_code),  # AuthCode
        )  # 环境配置 | Endpoint config
        user_id = str(config.get("user_id") or "")  # 账号 | User id
        password = str(config.get("password") or "")  # 密码（不落日志）| Password (never logged)
        if not user_id or not password:  # 缺少账号密码 | Missing credentials
            raise CustomException(msg="CTP 连接必须提供 user_id 与 password")  # 明确报错 | Fail closed

        sdk = self._sdk()  # 取 SDK（延迟导入）| Get SDK

        # 行情 API | Market API
        self._md_api = sdk.CreaterMdApi("")  # CTP SDK 工厂方法名 | CTP factory name
        self._md_api.RegisterFront(self._endpoint.md_front)  # 注册行情前置 | Register MD front
        # 用回调对象接收行情 | Use callback sink for market data
        self._md_api.RegisterSpi(_MdSink(self))  # type: ignore[attr-defined]
        self._md_api.Init()  # 启动行情 connection | Start MD connection

        # 交易 API | Trading API
        self._td_api = sdk.CreaterTraderApi("")  # CTP SDK 工厂方法名 | CTP factory name
        self._td_api.RegisterFront(self._endpoint.td_front)  # 注册交易前置 | Register TD front
        self._td_api.RegisterSpi(_TdSink(self))  # type: ignore[attr-defined]
        self._td_api.SubscribePrivateTopic(2)  # 私有流（回报）| Private topic
        self._td_api.SubscribePublicTopic(2)  # 公有流 | Public topic
        self._td_api.Init()  # 启动交易 connection | Start TD connection

        # 登录（CTP 登录是异步回调，这里发起后等待回调置位）| Login is async; wait for callback
        field = sdk.CThostFtdcReqUserLoginField()  # type: ignore[attr-defined]
        field.BrokerID = self._endpoint.broker_id  # 经纪商 | Broker id
        field.UserID = user_id  # 账号 | User id
        field.Password = password  # 密码 | Password
        self._event.clear()  # 清事件 | Clear event
        self._td_api.ReqUserLogin(field, self._next_req_id())  # 发起登录 | Send login
        if not self._event.wait(_DEFAULT_TIMEOUT):  # 等待登录回报 | Wait for login response
            raise CustomException(msg="CTP 登录超时，请检查前置地址与账号密码")  # 超时 | Timeout
        if not self._logged_in:  # 登录被拒 | Login rejected
            raise CustomException(msg="CTP 登录失败（账号/密码/经纪商错误）")  # 拒绝 | Rejected
        logger.info(f"CTP/SimNow 已连接：{self._endpoint.md_front}")  # 记录连接（不含账号密码）| Log without credentials

    def disconnect(self) -> None:
        """断开连接（幂等）。"""
        if self._td_api is not None:  # 交易 API 存在 | TD API present
            with __import__("contextlib").suppress(Exception):  # 断开失败忽略 | Ignore release errors
                self._td_api.Release()  # 释放 | Release
            self._td_api = None  # 清空 | Clear
        if self._md_api is not None:  # 行情 API 存在 | MD API present
            with __import__("contextlib").suppress(Exception):  # 断开失败忽略 | Ignore release errors
                self._md_api.Release()  # 释放 | Release
            self._md_api = None  # 清空 | Clear
        self._logged_in = False  # 重置登录标志 | Reset login flag

    # ---------- 行情 ----------
    def subscribe(self, symbols: list[str]) -> None:
        """订阅行情（CTP 使用 exchange.instrument 格式，这里由调用方转换好）。"""
        if self._md_api is None or not self._logged_in:  # 未连接/未登录 | Not connected
            raise CustomException(msg="CTP 未连接或未登录，无法订阅行情")  # 报错 | Fail
        self._md_api.SubscribeMarketData(symbols, len(symbols))  # type: ignore[attr-defined]

    def latest_price(self, symbol: str) -> float:
        """返回最新价；无行情时抛业务异常（与 SimulatedBroker 行为一致）。"""
        price = self._prices.get(symbol)  # 读缓存 | Read cache
        if price is None or price <= 0:  # 无有效行情 | No valid quote
            raise CustomException(msg=f"CTP 暂无 {symbol} 的行情，请确认已订阅且合约代码正确")  # 报错 | Fail
        return price  # 返回价格 | Return price

    # ---------- 报单 ----------
    def place_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        price: float | None = None,
        *,
        is_entry: bool = True,
        close_today: bool = False,
    ) -> OrderReport:
        """下一笔 CTP 报单，同步等待回报。

        参数:
            symbol: 合约代码（CTP instrument id，如 rb2410）
            side: buy/sell
            qty: 手数（CTP 以手为单位）
            price: 价格；None 时用市价
            is_entry: 是否开仓（决定 OffsetFlag）
            close_today: 是否平今
        """
        if self._td_api is None or not self._logged_in:  # 未连接 | Not connected
            raise CustomException(msg="CTP 未连接或未登录，无法报单")  # 报错 | Fail
        side_flag = side_to_ctp(side)  # 买卖方向 | Side flag
        if not side_flag:  # 非法方向 | Invalid side
            raise CustomException(msg=f"不支持的报单方向：{side}")  # 报错 | Fail
        if qty <= 0:  # 非法数量 | Invalid quantity
            raise CustomException(msg="报单数量必须为正")  # 报错 | Fail

        sdk = self._sdk()  # 取 SDK | Get SDK
        order_ref = self._next_order_ref()  # 本地报单号 | Order ref
        field = sdk.CThostFtdcInputOrderField()  # type: ignore[attr-defined]
        field.BrokerID = self._endpoint.broker_id if self._endpoint else ""  # 经纪商 | Broker
        field.InstrumentID = symbol  # 合约 | Instrument
        field.OrderSide = side_flag  # 买卖 | Side
        field.OffsetFlag = offset_to_ctp(is_entry, close_today)  # 开平 | Offset
        field.Volume = int(qty)  # 手数 | Lots
        field.OrderPriceType = _CTP_PRICE_TYPE  # 市价 | Market price
        field.TimeCondition = "3"  # 当日有效 | GFD
        field.OrderRef = order_ref  # 本地报单号 | Order ref

        report = OrderReport(symbol=symbol, side=side, qty=qty, price=0.0, status="submitted", order_ref=order_ref)  # 初始回报 | Initial report
        self._orders[order_ref] = report  # 缓存 | Cache
        self._event.clear()  # 清事件 | Clear event
        self._td_api.ReqOrderInsert(field, self._next_req_id())  # type: ignore[attr-defined]
        if not self._event.wait(_DEFAULT_TIMEOUT):  # 等待成交/拒绝回报 | Wait for fill/reject
            report.status = "submitted"  # 超时仍视为已报出 | Timed out but submitted
            return report  # 返回已报状态 | Return submitted
        return report  # 返回最终回报 | Return final report

    # ---------- 回调入口（供 SDK SPI 调用） ----------
    def on_login(self, success: bool) -> None:
        """登录回报（SPI 回调）。"""
        self._logged_in = success  # 记录 | Record
        self._event.set()  # 唤醒等待者 | Wake waiters

    def on_depth(self, symbol: str, price: float) -> None:
        """行情回报（SPI 回调）。"""
        if price > 0:  # 只缓存有效价 | Cache valid prices only
            self._prices[symbol] = price  # 更新缓存 | Update cache

    def on_order(self, order_ref: str, *, status: str, price: float = 0.0, exchange_order_id: str = "", message: str = "") -> None:
        """报单回报（SPI 回调）。"""
        report = self._orders.get(order_ref)  # 找回报 | Find report
        if report is None:  # 未知报单 | Unknown order
            return  # 忽略 | Ignore
        report.status = status  # 更新状态 | Update status
        if price > 0:  # 成交价 | Fill price
            report.price = price  # 记录成交均价 | Record fill price
        if exchange_order_id:  # 交易所单号 | Exchange id
            report.exchange_order_id = exchange_order_id  # 记录 | Record
        if message:  # 错误信息 | Error message
            report.message = message  # 记录 | Record
        self._event.set()  # 唤醒等待者 | Wake waiters


class _MdSink:
    """行情 SPI 回调桩：把 CTP 回调转发给 Gateway（具体 SPI 方法由 SDK 决定）。"""

    def __init__(self, gateway: CtpGateway) -> None:
        """保存 gateway 引用。"""
        self._gateway = gateway  # 网关 | Gateway

    def OnRtnDepthMarketData(self, data: Any) -> None:  # noqa: N802 - CTP SDK 方法名固定
        """行情推送：提取合约与最新价。"""
        symbol = str(getattr(data, "InstrumentID", "") or "")  # 合约 | Instrument
        price = float(getattr(data, "LastPrice", 0.0) or 0.0)  # 最新价 | Last price
        if symbol and price > 0:  # 有效行情 | Valid quote
            self._gateway.on_depth(symbol, price)  # 转发 | Forward


class _TdSink:
    """交易 SPI 回调桩：登录/报单回报转发。"""

    def __init__(self, gateway: CtpGateway) -> None:
        """保存 gateway 引用。"""
        self._gateway = gateway  # 网关 | Gateway

    def OnRspUserLogin(self, data: Any, error: Any, req_id: int, **kwargs: Any) -> None:  # noqa: N802, ARG002
        """登录回报。"""
        self._gateway.on_login(error is None)  # 有错误则登录失败 | Error means failed

    def OnRtnOrder(self, data: Any) -> None:  # noqa: N802 - CTP SDK 方法名固定
        """报单回报（状态变化）。"""
        order_ref = str(getattr(data, "OrderRef", "") or "")  # 报单号 | Order ref
        status_map = {"0": "submitted", "1": "submitted", "3": "canceled", "4": "traded", "5": "submitted"}  # CTP 状态 | CTP states
        status = status_map.get(str(getattr(data, "OrderStatus", "") or ""), "submitted")  # 状态 | Status
        exchange_id = str(getattr(data, "OrderSysID", "") or "")  # 交易所单号 | Exchange id
        self._gateway.on_order(order_ref, status=status, exchange_order_id=exchange_id)  # 转发 | Forward

    def OnRtnTrade(self, data: Any) -> None:  # noqa: N802 - CTP SDK 方法名固定
        """成交回报。"""
        order_ref = str(getattr(data, "OrderRef", "") or "")  # 报单号 | Order ref
        price = float(getattr(data, "Price", 0.0) or 0.0)  # 成交价 | Fill price
        self._gateway.on_order(order_ref, status="traded", price=price)  # 转发成交 | Forward fill

    def OnRspOrderInsert(self, data: Any, error: Any, req_id: int, **kwargs: Any) -> None:  # noqa: N802, ARG002
        """报单错误回报。"""
        order_ref = str(getattr(data, "OrderRef", "") or "")  # 报单号 | Order ref
        message = str(getattr(error, "ErrorMsg", "") or "")  # 错误信息 | Error msg
        self._gateway.on_order(order_ref, status="rejected", message=message)  # 转发拒绝 | Forward reject
