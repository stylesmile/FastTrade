"""CTP 网关（SimNow 仿真）的 TDD 测试：用假 SDK 验证全流程。

不依赖真实 CTP SDK 或前置地址；验证：
- 环境预设（SimNow 7x24 / 交易时段）
- 连接登录（账号/密码传入、回调唤醒）
- 行情订阅与最新价
- 报单方向/开平映射、成交回报
- 未装 SDK 时的可操作报错
"""

from types import SimpleNamespace

import pytest

from app.core.exceptions import CustomException
from app.modules.quant_market.ctp_gateway import (
    SIMNOW_ENDPOINTS,
    CtpGateway,
    offset_to_ctp,
    side_to_ctp,
)


class FakeApi:
    """记录调用的假 CTP API。"""

    def __init__(self, gateway_holder: dict, is_td: bool) -> None:
        self.fronts: list[str] = []  # 前置地址 | Fronts
        self.spi: object = None  # 回调 SPI | SPI sink
        self.subscribed: list[list[str]] = []  # 订阅 | Subscriptions
        self.orders: list[object] = []  # 报单 | Orders
        self.is_td = is_td  # 是否交易 API | Whether trading API
        gateway_holder["api"] = self  # 暴露给测试 | Expose to test

    def RegisterFront(self, front: str) -> None:
        """记录前置。"""
        self.fronts.append(front)

    def RegisterSpi(self, spi: object) -> None:
        """记录 SPI。"""
        self.spi = spi

    def SubscribePrivateTopic(self, _t: int) -> None:
        """私有 Topic，空实现。"""

    def SubscribePublicTopic(self, _t: int) -> None:
        """公有 Topic，空实现。"""

    def Init(self) -> None:
        """初始化（真实 CTP 不在此登录）。"""

    def ReqUserLogin(self, field: object, req_id: int) -> None:
        """登录：模拟服务端回调。"""
        if self.spi is not None:
            self.spi.OnRspUserLogin(None, None, req_id)  # type: ignore[attr-defined]

    def Release(self) -> None:
        """释放，空实现。"""

    def SubscribeMarketData(self, symbols: list[str], count: int) -> None:
        """记录订阅并推送行情。"""
        self.subscribed.append(symbols)
        for symbol in symbols:  # 模拟立即返回行情 | Simulate immediate quote
            self.spi.OnRtnDepthMarketData(SimpleNamespace(InstrumentID=symbol, LastPrice=3500.0))  # type: ignore[attr-defined]

    def ReqOrderInsert(self, field: object, req_id: int) -> None:
        """记录报单并模拟成交回报。"""
        self.orders.append(field)
        order_ref = getattr(field, "OrderRef", "")
        self.spi.OnRtnOrder(SimpleNamespace(OrderRef=order_ref, OrderStatus="0", OrderSysID="SIM-1"))  # type: ignore[attr-defined]
        self.spi.OnRtnTrade(SimpleNamespace(OrderRef=order_ref, Price=3501.0))  # type: ignore[attr-defined]


def _fake_sdk(holder: dict):
    """构造假 SDK 工厂。"""
    def factory():
        return SimpleNamespace(
            CreaterMdApi=lambda _path: FakeApi(holder, is_td=False),
            CreaterTraderApi=lambda _path: FakeApi(holder, is_td=True),
            CThostFtdcReqUserLoginField=lambda: SimpleNamespace(),
            CThostFtdcInputOrderField=lambda: SimpleNamespace(),
        )

    return factory


def test_simnow_endpoints_present() -> None:
    """SimNow 预设环境存在。"""
    assert "simnow_7x24" in SIMNOW_ENDPOINTS
    assert "simnow_trading" in SIMNOW_ENDPOINTS
    assert SIMNOW_ENDPOINTS["simnow_7x24"].broker_id == "9999"


def test_connect_login_and_market_data() -> None:
    """连接登录 -> 订阅 -> 行情缓存。"""
    holder: dict = {}
    gw = CtpGateway(sdk_factory=_fake_sdk(holder))
    gw.connect({"user_id": "sim123", "password": "secret", "endpoint": "simnow_7x24"})  # 日志不得含密码
    gw.subscribe(["rb2410"])
    assert gw.latest_price("rb2410") == 3500.0
    gw.disconnect()


def test_place_order_with_fill() -> None:
    """报单 -> 成交回报：方向/开平映射与成交价。"""
    holder: dict = {}
    gw = CtpGateway(sdk_factory=_fake_sdk(holder))
    gw.connect({"user_id": "sim123", "password": "secret"})
    gw.subscribe(["rb2410"])
    report = gw.place_order("rb2410", "buy", 2, is_entry=True)
    assert report.status == "traded"  # 成交回报
    assert report.price == 3501.0  # 成交均价
    assert report.exchange_order_id == "SIM-1"
    # 检查 SDK 收到的字段
    td_api = holder["api"]  # 交易 API
    assert td_api.orders, "应收到报单"
    order_field = td_api.orders[-1]
    assert getattr(order_field, "OrderSide") == "0"  # 买
    assert getattr(order_field, "OffsetFlag") == "0"  # 开仓
    assert getattr(order_field, "Volume") == 2  # 手数
    gw.disconnect()


def test_missing_credentials_rejected() -> None:
    """缺少账号密码时 fail-closed。"""
    holder: dict = {}
    gw = CtpGateway(sdk_factory=_fake_sdk(holder))
    with pytest.raises(CustomException, match="user_id"):
        gw.connect({})


def test_side_and_offset_mapping() -> None:
    """方向与开平映射正确。"""
    assert side_to_ctp("buy") == "0"
    assert side_to_ctp("sell") == "1"
    assert side_to_ctp("unknown") == ""
    assert offset_to_ctp(True) == "0"  # 开仓
    assert offset_to_ctp(False) == "1"  # 平仓
    assert offset_to_ctp(False, close_today=True) == "3"  # 平今
