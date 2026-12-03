"""策略 API 缺口回归测试。

背景（审计发现）：
1. 回测 TradeAPI 的 sell()/buycover() 丢失了 fee_rate/slippage/is_maker 覆盖，
   而实盘 StrategyAPI 透传这些字段，导致同一策略回测与实盘成本口径不一致。
2. /quant/strategies 只暴露 name/file/mode/timeframe/doc，风控契约、预热根数、
   可寻优性均未暴露，生产上线前无法从 API 核对策略风险参数。
"""

from types import SimpleNamespace

from app.modules.quant.schema import QuantStrategyOutSchema
from app.modules.quant.strategy.api import Candle, TradeAPI
from app.modules.quant.strategy.controller import list_quant_strategies_controller
from app.modules.quant.strategy.loader import StrategyInfo


def _candles() -> list[Candle]:
    """构造 4 根用于下单/撮合的确定性 K 线。"""
    return [
        Candle(date=f"2025-01-0{index + 1}", open=100.0, high=102.0, low=98.0, close=100.0, volume=10.0)
        for index in range(4)
    ]


# ---------------------------------------------------------------------------
# 缺口 1：平仓单必须透传单笔成本覆盖（回测 / 实盘口径一致）
# ---------------------------------------------------------------------------


def test_exit_orders_forward_per_order_cost_overrides() -> None:
    """sell 的手续费/滑点/maker 覆盖必须进入 OrderRequest。"""
    api = TradeAPI(_candles(), initial_cash=100000.0, fee_rate=0.001, slippage=0.0, allow_short=True)
    api.set_index(0)
    api.buy(amount=10.0)
    api.execute_pending(1)
    api.set_index(2)

    assert api.sell(ratio=1.0, fee_rate=0.0, slippage=0.01, is_maker=True) is True
    order = api._pending[-1]
    assert order.fee_rate_override == 0.0, "平多单手续费覆盖丢失"
    assert order.slippage_override == 0.01, "平多单滑点覆盖丢失"
    assert order.is_maker is True, "平多单 maker 标记丢失"


def test_cover_order_forwards_per_order_cost_overrides() -> None:
    """buycover 的手续费/滑点/maker 覆盖必须进入 OrderRequest。"""
    api = TradeAPI(_candles(), initial_cash=100000.0, fee_rate=0.001, slippage=0.0, allow_short=True)
    api.set_index(0)
    api.sellshort(amount=10.0)
    api.execute_pending(1)
    api.set_index(2)

    assert api.buycover(ratio=1.0, fee_rate=0.0002, slippage=0.005, is_maker=True) is True
    order = api._pending[-1]
    assert order.fee_rate_override == 0.0002, "平空单手续费覆盖丢失"
    assert order.slippage_override == 0.005, "平空单滑点覆盖丢失"
    assert order.is_maker is True, "平空单 maker 标记丢失"


def test_exit_cost_overrides_take_effect_on_fill() -> None:
    """端到端：平仓单覆盖值实际改变成交价与手续费。"""
    api = TradeAPI(_candles(), initial_cash=100000.0, fee_rate=0.001, slippage=0.0, allow_short=True)
    api.set_index(0)
    api.buy(amount=10.0)
    api.execute_pending(1)
    before = api.trades[-1]

    api.set_index(2)
    api.sell(fee_rate=0.0, slippage=0.01)
    api.execute_pending(3)
    exit_fill = api.trades[-1]
    assert exit_fill.fee == 0.0, "平仓单手续费覆盖未在成交中生效"
    assert exit_fill.price < before.price, "卖单滑点应压低成交价"


# ---------------------------------------------------------------------------
# 缺口 2：策略查询 API 暴露生产核对所需的元数据
# ---------------------------------------------------------------------------


def _info() -> StrategyInfo:
    """构造一个带完整元数据的策略描述。"""
    cls = type(
        "DemoFuturesStrategy",
        (),
        {
            "name": "演示合约策略",
            "timeframe": "4h",
            "stoploss": 0.03,
            "trailing_stop": 0.02,
            "max_drawdown": 0.1,
            "startup_candle_count": 25,
            "allow_position_add": False,
            "param_space": {"fast": [5, 10]},
        },
    )
    return StrategyInfo(
        name="演示合约策略",
        file="user_data/strategies/099_demo.py",
        mode="event",
        timeframe="4h",
        doc="演示",
        cls=cls,
    )


def test_strategy_out_schema_exposes_risk_and_optimization_metadata() -> None:
    """策略输出 Schema 应包含风控契约、预热根数与可寻优标记。"""
    info = _info()
    schema = QuantStrategyOutSchema.from_info(info)
    assert schema.stoploss == 0.03
    assert schema.trailing_stop == 0.02
    assert schema.max_drawdown == 0.1
    assert schema.startup_candle_count == 25
    assert schema.allow_position_add is False
    assert schema.optimizable is True


async def test_strategy_api_controller_returns_enriched_metadata() -> None:
    """GET /strategies 控制器应返回完整元数据，前端无需再读文件。"""
    info = _info()
    import app.modules.quant.strategy.controller as controller_module

    original = controller_module.load_strategies
    controller_module.load_strategies = lambda: [info]  # type: ignore[assignment]
    try:
        response = await list_quant_strategies_controller(auth=SimpleNamespace())
    finally:
        controller_module.load_strategies = original  # type: ignore[assignment]

    import json

    body = json.loads(response.body)
    item = body["data"][0]
    assert item["stoploss"] == 0.03
    assert item["startup_candle_count"] == 25
    assert item["optimizable"] is True
