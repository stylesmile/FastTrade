"""CTPBroker 接入 CTP gateway 的测试。

验证：
- 无 CTP 账号配置时退化为模拟（保持旧行为）
- 有 user_id/password 时走真实 gateway（可注入假 gateway 验证）
- place_order 映射为 gateway.place_order
"""

from app.modules.quant_market import broker as broker_module


def test_ctp_broker_defaults_to_simulated() -> None:
    """无账号配置时，CTPBroker 走模拟柜台（不要求 SDK）。"""
    broker = broker_module.get_broker("ctp")
    broker.connect({"prices": {"rb2410": 3500.0}})
    assert broker.latest_price("rb2410") == 3500.0
    fill = broker.place_order("rb2410", "buy", 2, 3500.0)
    assert fill["status"] == "filled" and fill["simulated"] is True
    broker.disconnect()


def test_ctp_broker_uses_gateway_when_configured(monkeypatch) -> None:
    """配置 user_id/password 时使用注入的 CTP gateway。"""
    calls: dict = {}

    class FakeGateway:
        """假 gateway 记录调用。"""

        def __init__(self, **kwargs):
            calls["created"] = True

        def connect(self, config):
            calls["connected"] = config

        def subscribe(self, symbols):
            calls["subscribed"] = symbols

        def latest_price(self, symbol):
            return 3600.0

        def place_order(self, symbol, side, qty, price=None, **kwargs):
            calls["order"] = (symbol, side, qty, price, kwargs)
            from app.modules.quant_market.ctp_gateway import OrderReport

            return OrderReport(symbol=symbol, side=side, qty=qty, price=price or 0.0, status="traded")

        def disconnect(self):
            calls["disconnected"] = True

    monkeypatch.setattr(broker_module, "CtpGateway", FakeGateway)  # type: ignore[attr-defined]

    broker = broker_module.get_broker("ctp")  # 新实例
    config = {"user_id": "sim123", "password": "secret", "md_front": "tcp://x:1", "td_front": "tcp://x:2"}
    broker.connect(config)
    assert calls.get("connected") is not None  # 走真实 gateway
    assert broker.latest_price("rb2410") == 3600.0  # 从 gateway 取价
    broker.place_order("rb2410", "buy", 3, 3600.0)
    assert calls.get("order", ())[:3] == ("rb2410", "buy", 3)
    broker.disconnect()
    assert calls.get("disconnected") is True
