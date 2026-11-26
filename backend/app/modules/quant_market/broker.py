"""柜台交易可插拔适配层（中泰 XTP / CTP）。

设计目标：上层策略/回测/模拟盘/实盘不感知具体柜台 SDK。每个柜台实现一个
:class:`BrokerAdapter`，默认 :class:`SimulatedBroker` 用本地撮合，保证没有券商
账号与 SDK 时也能跑通完整流程。后续接入真实 SDK 时，只需实现同接口并在
:func:`get_broker` 中注册，无需改动业务代码。

安全约束：密钥类配置不落业务日志；真实报单默认关闭（dry_run=True）。
"""

from typing import Any, Protocol

from app.core.exceptions import CustomException

# 模块级导入 CtpGateway（其 SDK 仍是延迟导入，不会强制依赖 CTP 封装），便于测试注入。
from .ctp_gateway import CtpGateway  # CTP/SimNow 网关 | CTP/SimNow gateway


class BrokerAdapter(Protocol):
    """柜台适配器统一接口。"""

    name: str

    def connect(self, config: dict[str, Any]) -> None:
        """连接柜台。"""
        ...

    def disconnect(self) -> None:
        """断开连接。"""
        ...

    def latest_price(self, symbol: str) -> float:
        """返回最新价。"""
        ...

    def place_order(self, symbol: str, side: str, qty: float, price: float | None = None) -> dict[str, Any]:
        """报单，返回成交回报。"""
        ...


class SimulatedBroker:
    """离线/模拟柜台：用行情价格直接撮合，不下真实单。"""

    name = "simulated"

    def __init__(self) -> None:
        """初始化模拟柜台。"""
        self._prices: dict[str, float] = {}

    def connect(self, config: dict[str, Any]) -> None:
        """读取可选的初始价格表。"""
        prices = config.get("prices") or {}
        if isinstance(prices, dict):
            self._prices = {str(k): float(v) for k, v in prices.items()}

    def disconnect(self) -> None:
        """无连接可断开。"""
        self._prices.clear()

    def latest_price(self, symbol: str) -> float:
        """返回模拟价格；未配置时给出稳定占位价并报错提示。"""
        if symbol not in self._prices:
            raise CustomException(
                msg=f"模拟柜台未配置 {symbol} 的价格，请在 broker_config.prices 中提供，或导入本地数据后使用离线 tick"
            )
        return self._prices[symbol]

    def place_order(self, symbol: str, side: str, qty: float, price: float | None = None) -> dict[str, Any]:
        """模拟成交。"""
        traded = price if price is not None else self.latest_price(symbol)
        return {"symbol": symbol, "side": side, "qty": qty, "price": traded, "status": "filled", "simulated": True}


class XTPBroker(SimulatedBroker):
    """中泰 XTP 适配器占位：未安装 SDK 时退化为模拟，接入时替换实现。"""

    name = "xtp"


class CTPBroker(SimulatedBroker):
    """CTP 适配器：配置 CTP 账号时走真实 CTP/SimNow gateway，否则退化为模拟。

    两种用法：
    - 仅给 ``prices``（无 user_id/password）：本地模拟撮合（旧行为，无需 SDK）；
    - 给 user_id/password（及可选 md_front/td_front/endpoint）：连接 CTP gateway，
      走真实 CTP 协议。连 SimNow 仿真与期货公司实盘用同一套 CTP API，仅前置地址不同。
    """

    name = "ctp"

    def __init__(self) -> None:
        """初始化：先调用父类，再置 gateway 为空。"""
        super().__init__()  # 父类初始化 | Base init
        self._gateway: Any | None = None  # CTP gateway（有账号时才创建）| CTP gateway when configured

    def connect(self, config: dict[str, Any]) -> None:
        """连接：有 CTP 账号则走 gateway，否则退化为本地模拟。"""
        if config.get("user_id") and config.get("password"):  # 有账号密码 | Credentials present
            gateway = CtpGateway()  # 创建 gateway | Build gateway
            gateway.connect(config)  # 连接并登录 | Connect and login
            self._gateway = gateway  # 保存 | Store
            # 订阅本配置中的合约（若指定），便于 latest_price 立即有值 | Subscribe configured symbols
            symbols = [str(s) for s in (config.get("subscribe") or []) if s]  # 订阅列表 | Subscribe list
            if symbols:  # 有订阅 | Has symbols
                gateway.subscribe(symbols)  # 订阅行情 | Subscribe quotes
        else:  # 无账号，退化模拟 | No credentials, fall back to simulated
            super().connect(config)  # 父类读取 prices | Base reads prices

    def disconnect(self) -> None:
        """断开：优先断开 gateway，否则父类清理。"""
        if self._gateway is not None:  # 有 gateway | Gateway present
            self._gateway.disconnect()  # 断开 | Disconnect
            self._gateway = None  # 清空 | Clear
        else:  # 模拟模式 | Simulated mode
            super().disconnect()  # 父类清理 | Base cleanup

    def latest_price(self, symbol: str) -> float:
        """取最新价：gateway 模式走 CTP 行情，否则走模拟价格表。"""
        if self._gateway is not None:  # gateway 模式 | Gateway mode
            return self._gateway.latest_price(symbol)  # 从 CTP 行情缓存取价 | Read CTP quote cache
        return super().latest_price(symbol)  # 模拟价格表 | Simulated prices

    def place_order(self, symbol: str, side: str, qty: float, price: float | None = None) -> dict[str, Any]:
        """报单：gateway 模式走 CTP 报单，否则模拟成交。"""
        if self._gateway is not None:  # gateway 模式 | Gateway mode
            report = self._gateway.place_order(symbol, side, qty, price)  # 真实 CTP 报单 | Real CTP order
            return {
                "symbol": report.symbol,
                "side": report.side,
                "qty": report.qty,
                "price": report.price,
                "status": report.status,
                "order_ref": report.order_ref,
                "exchange_order_id": report.exchange_order_id,
                "simulated": False,
            }  # 转成 Broker 统一回报格式 | Convert to broker report shape
        return super().place_order(symbol, side, qty, price)  # 模拟成交 | Simulated fill


_BROKERS: dict[str, type] = {
    "simulated": SimulatedBroker,
    "xtp": XTPBroker,
    "ctp": CTPBroker,
}


def get_broker(broker_type: str) -> BrokerAdapter:
    """按类型创建柜台适配器。

    未知类型直接报错，避免静默降级造成"以为在实盘其实在模拟"的风险。
    """
    cls = _BROKERS.get(broker_type)
    if cls is None:
        raise CustomException(msg=f"未知柜台类型：{broker_type}，可选：{list(_BROKERS)}")
    return cls()
