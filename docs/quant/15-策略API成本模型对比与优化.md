# 策略 API 成本模型：对比 vnpy 与优化说明

> 对比对象：FastTrade（本仓库）与 vnpy（VeighNa）。
> **事实来源说明**：FastTrade 部分为本地源码验证（带文件行号）；vnpy 部分**基于已知设计**，
> 本机无 vnpy 源码且无法联网核对，具体行号需拿到源码后复核。

---

## 0. 一句话结论

两者的成本模型都停留在「**账户/引擎级单一标量费率 + 单一滑点**」，
策略既读不到成本、也不能按单笔覆盖。本次优化把 FastTrade 从「不可配置的标量」
升级为「**可分层配置 + 可按单笔覆盖 + 策略可读成本统计**」，补齐了 vnpy 同样存在的三项空白。

---

## 1. 优化前：FastTrade 的不足

### 1.1 现状（优化前）

| 维度 | 实现 | 位置 |
| --- | --- | --- |
| 费率粒度 | 账户级单值 `fee_rate` | `execution/base.py` 的 `AccountLedger.__init__` |
| 计费公式 | `fee = notional × fee_rate`（纯比例） | `execution/base.py` 的 `execute()` |
| 滑点粒度 | 账户级单值 `slippage` | 同上 |
| 滑点公式 | `price × (1 ± slippage)`（纯比例） | `strategy/trading_base.py` 的 `apply_slippage` |
| 策略可读 | 仅 `fee_rate` / `slippage` 两个只读属性 | `strategy/api.py` |
| 单笔覆盖 | **无**（`OrderRequest` 无费率/滑点字段） | `execution/base.py` 的 `OrderRequest` |

### 1.2 具体不足（5 项）

| # | 不足 | 影响 |
| --- | --- | --- |
| G1 | **不支持开仓/平仓/平今差异化费率** | 国内期货平今常免费或加收，用单一费率会系统性高估/低估成本 |
| G2 | **不支持 maker/taker 双费率** | 加密交易所挂单与吃单费率不同（如 0.02% vs 0.04%），无法建模 |
| G3 | **不支持按手固定费用** | 期货常见「每手 3 元」，纯比例模型无法表达 |
| G4 | **不支持按交易对差异化费率** | 多品种组合无法为不同币种设不同费率 |
| G5 | **策略读不到累计成本** | 策略无法判断「成本是否已侵蚀掉大部分收益」，只能靠外部统计 |

---

## 2. vnpy 的做法（基于已知设计）

| 维度 | vnpy | 说明 |
| --- | --- | --- |
| 费率定义 | `BacktestingEngine.set_parameters(..., rate, slippage, size, pricetick, capital)` 中的 `rate` 标量 | 引擎级参数，不是领域对象 |
| 计费口径 | `成交价 × 成交量 × size × rate` | 比例计费，无按手固定费 |
| 开/平/平今 | **不区分**：`Offset` 枚举（`OPEN/CLOSE/CLOSETODAY`）只影响订单语义与持仓逻辑，**不参与计费** | 与 FastTrade 优化前相同 |
| maker/taker | **不支持** | 单一 `rate` 无法表达双费率 |
| 按合约配置 | 单标的回测不支持；**组合回测**可用 `rates: dict[vt_symbol, float]` | 这是 vnpy 相对更强的点 |
| 滑点语义 | **固定点数**（价格单位），如 `slippage=0.2` 配合 `pricetick=0.2` 即 1 tick | FastTrade 是**比例**，两者语义不同，数值不可直接比较 |
| 单笔覆盖 | **不支持**（`OrderRequest` 无费率/滑点字段） | 与 FastTrade 优化前相同 |
| 策略可读 | **不能**：`CtaTemplate` 无 `fee_rate`/`slippage` 属性 | FastTrade 优化前已支持只读 |
| 成本统计 | `calculate_statistics()` 输出 `total_commission` / `total_slippage` | 事后统计，策略运行时读不到 |
| 深度/冲击 | **无**：BAR 模式触及即全额成交 | FastTrade 有 L1 深度裁剪 + 多档吃单 |
| 未成交剩余 | **无**（全额成交） | FastTrade 有剩余量重试 |
| 资金费 | 无 | FastTrade 有 `settle_funding` |

> **两者共同的空白**：G1（开/平/平今）、G2（maker/taker）、G4（单笔覆盖）。
> 这三项是本次优化的重点。

---

## 3. 本次优化内容

### 3.1 新增费用模型模块（补 G1/G2/G3/G4）

新增 `backend/app/modules/quant/execution/fee_model.py`：

```python
FeeRate(rate=0.0004, per_unit=0.0, maker_rate=0.0002, maker_per_unit=None)
FeeSchedule(open=FeeRate(...), close=FeeRate(...), close_today=FeeRate(...), by_symbol={...})
```

支持：

- **开仓/平仓/平今** 分别配置（`close_today` 缺省时回退 `close`）
- **maker/taker** 双费率（`maker_rate` 缺省时回退 `rate`）
- **按手固定费用**（`per_unit`）+ 比例费率可叠加
- **按交易对覆盖**（`by_symbol`，key 自动归一化大小写与分隔符）
- `action_from_reason()` 从 `OrderRequest.reason` + 当前持仓自动推断动作分类

**关键设计**：默认 `FeeSchedule()` 全 0；**不声明费率表时完全沿用旧的标量费率**，
因此接入后不改变任何既有回测结果。

### 3.1.1 已接入账本主路径（自动生效）

费率表不是"手动调用的工具函数"，而是已接入 `AccountLedger`：

```python
AccountLedger(..., fee_schedule=FeeSchedule(...))
```

`execute()` 的计费优先级为：

1. `fee_override`（交易所回填的真实手续费）
2. `order.fee_rate_override`（单笔覆盖）
3. `ledger.fee_schedule`（**分层费率表**，按动作/maker/品种自动选费率）
4. `ledger.fee_rate`（标量兜底，旧行为）

**策略只需声明类属性即可让回测使用分层费率**：

```python
class MyFuturesStrategy(Strategy):
    fee_schedule = FeeSchedule(
        open=FeeRate(rate=0.0001, per_unit=3.0),
        close=FeeRate(rate=0.0001, per_unit=3.0),
        close_today=FeeRate(rate=0.0, per_unit=3.0),
    )
```

回测引擎（`backtest/engine.py`）会自动读取 `strategy_cls.fee_schedule` 并传入账本。

### 3.2 单笔成本覆盖（补 G4 的单笔维度）

`OrderRequest` 新增三个字段（回测的 `Order` 同步）：

```python
fee_rate_override: float | None = None   # 单笔费率覆盖，None 用账户级
slippage_override: float | None = None   # 单笔滑点覆盖
is_maker: bool = False                    # 是否 maker 成交
```

`AccountLedger.execute()` 优先使用覆盖值；`0` 是合法覆盖值（如 maker 免费），不会被当作「未设置」。

### 3.3 策略下单接口扩展

四个下单方法统一新增三个可选参数（回测与模拟盘/实盘两侧都支持）：

```python
api.buy(ratio=0.5, fee_rate=0.0002, slippage=0.001, is_maker=True)
api.sell(...)、api.sellshort(...)、api.buycover(...)  # 同形
```

### 3.4 策略可读成本统计（补 G5）

新增属性（回测 `TradeAPI` 与模拟盘/实盘 `StrategyAPI` 都有）：

| 属性 | 含义 |
| --- | --- |
| `api.fee_rate` / `api.slippage` | 当前生效费率/滑点（原有） |
| `api.total_fee` | 累计手续费 |
| `api.total_slippage_cost` | 累计滑点成本估算（成交额 × 滑点比例） |
| `api.fee_to_equity` | 手续费占初始资金比例（回测侧） |

账本新增 `turnover`（累计成交额），随快照持久化。

---

## 4. 优化后对比表

| 维度 | vnpy | FastTrade（优化后） |
| --- | --- | --- |
| 费率粒度 | 引擎级标量；组合回测可 dict 按品种 | 账户级 + **按品种覆盖** + **按单笔覆盖** |
| 开/平/平今 | 不区分 | **支持**（`FeeSchedule.open/close/close_today`） |
| maker/taker | 不支持 | **支持**（`maker_rate` / `maker_per_unit`） |
| 按手固定费 | 不支持 | **支持**（`per_unit`） |
| 滑点语义 | 固定点数 | 固定比例（**单笔可覆盖**） |
| 单笔覆盖 | 不支持 | **支持**（`fee_rate_override` / `slippage_override`） |
| 策略可读成本 | 不能 | **能**（`total_fee` / `total_slippage_cost` / `fee_to_equity`） |
| 深度约束 | 无 | L1 裁剪 + 多档吃单 |
| 未成交剩余 | 无 | 跨 tick 重试 |
| 资金费 | 无 | `settle_funding` |
| 最小名义额 | 无 | 有 |

---

## 5. 使用示例

### 5.1 期货：开仓 0.01%、平今免费、每手 3 元

```python
from app.modules.quant.execution.fee_model import FeeRate, FeeSchedule

schedule = FeeSchedule(
    open=FeeRate(rate=0.0001, per_unit=3.0),
    close=FeeRate(rate=0.0001, per_unit=3.0),
    close_today=FeeRate(rate=0.0, per_unit=3.0),  # 平今免比例费
)
fee = schedule.fee(action="close_today", notional=500000.0, qty=2.0, symbol="IF2412")
```

### 5.2 加密：maker/taker 双费率

```python
schedule = FeeSchedule(open=FeeRate(rate=0.0004, maker_rate=0.0002))
taker = schedule.fee(action="open", notional=10000.0, qty=1.0, is_maker=False)  # 4.0
maker = schedule.fee(action="open", notional=10000.0, qty=1.0, is_maker=True)   # 2.0
```

### 5.3 策略内按单笔指定成本

```python
class MyStrategy(Strategy):
    def on_bar(self, api, candles, index):
        # 挂单成交，走 maker 费率
        api.buy(ratio=0.3, fee_rate=0.0002, is_maker=True)
        # 策略可实时评估成本侵蚀
        api.log(f"累计手续费 {api.total_fee:.4f}，占资金 {api.fee_to_equity:.4%}")
```

---

## 6. 测试覆盖

| 测试文件 | 用例数 | 覆盖内容 |
| --- | --- | --- |
| `test_quant_fee_model.py` | 13 | 开/平/平今、maker/taker、按手费、按品种、默认等价、动作推断 |
| `test_quant_fee_schedule_integration.py` | 7 | 费率表接入账本：开/平/平今/maker/按品种/单笔优先级/标量兜底 |
| `test_quant_fee_schedule_backtest.py` | 3 | 策略声明费率表 → 回测端到端生效 |
| `test_quant_per_order_cost.py` | 6 | 单笔费率/滑点覆盖、0 值语义、负值钳制、回测透传 |
| `test_quant_strategy_cost_stats.py` | 6 | 策略可读费率、累计手续费、成交额、滑点成本、占比 |

全量回归：**150 个测试通过**（含既有 parity 测试，无回归）。

---

## 7. 未做的部分与理由

| 项 | 理由 |
| --- | --- |
| 阶梯费率/VIP 等级 | 需要账户等级数据源，且属平台侧配置，不适合放在策略成本模型里 |
| 资金费率数据源对接 | 已在 `funding.py` 提供结算算法，费率由调用方传入（避免改变历史回测可复现性） |
| vnpy 源码级核对 | 本机无 vnpy 源码且无法联网；如需源码级结论，需提供源码路径 |

> 注：`FeeSchedule` **已接入** `AccountLedger` 主路径与回测引擎，策略声明类属性即自动生效；
> 不声明时沿用标量费率，零回归。

---

## 8. 参考

- 相关实现：[`fee_model.py`](../../backend/app/modules/quant/execution/fee_model.py)、
  [`base.py`](../../backend/app/modules/quant/execution/base.py)、
  [`trading_base.py`](../../backend/app/modules/quant/strategy/trading_base.py)
- 相关文档：[模拟盘与实盘](./06-模拟盘与实盘.md)、[统一策略接口](./07-统一策略接口.md)、
  [执行架构与一致性](./09-执行架构与一致性.md)
