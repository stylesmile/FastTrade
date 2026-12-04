# A股量化操作教程（XTP 占位 / 本地 CSV）

本分册面向**量化-A股**市场，覆盖从数据准备到策略实盘验证的完整闭环。三市场（web3 / A股 / 期货）共用同一套策略目录 `user_data/strategies/` 与同一个策略基类，仅数据源、数据表和柜台不同。

> **当前柜台状态**：`XTPBroker` 是 `SimulatedBroker` 的**占位空壳**，尚未接入真实 XTP SDK。由于实盘护栏，**A股目前不能直接真实下单**（`mode=live` 且 `dry_run=false` 会被后端 `quant_market/service.py::create_live` 拒绝），仿真/模拟验证不受影响。详见 [05-实盘](./05-实盘.md)。

## 市场速查

| 项 | 取值 |
| --- | --- |
| 前端页面 | 量化 → 量化-A股（`/quant-astock`） |
| API 前缀 | `/api/v1/quant-astock`（下文路径均省略 `/api/v1`） |
| 权限前缀 | `module_quant_astock` |
| 数据目录 | `user_data/data/astock/` |
| 代码格式 | `600519.SH`（Shanghai 后缀；深市用 `.SZ`） |
| CSV 列 | `date,open,high,low,close,volume`（六列固定表头） |
| 柜台 | `xtp`（当前为 `SimulatedBroker` 占位，未接真实 SDK） |
| 数据集表 | `quant_astock_dataset` |
| 回测表 | `quant_astock_backtest` |
| 实时实例表 | `quant_astock_live_strategy` |
| 成交流水表 | `quant_astock_trade_record` |
| CLI | `quant download-astock`（东方财富下载）、`quant backtest-astock`（回测）；模拟盘/实盘走 HTTP API |

## 五步闭环

| 步骤 | 教程 | 核心动作 |
| --- | --- | --- |
| 1. 下载/导入 | [01-数据下载与导入](./01-数据下载与导入.md) | 命令行 `quant download-astock` 或本地 CSV 导入 `POST /quant-astock/import` |
| 2. 策略编写 | [02-策略编写](./02-策略编写.md) | 在 `user_data/strategies/` 写 `Strategy` 子类 |
| 3. 回测 | [03-回测](./03-回测.md) | `POST /quant-astock/backtest` 或命令行 `quant backtest-astock` |
| 4. 模拟盘 | [04-模拟盘](./04-模拟盘.md) | `POST /quant-astock/live` + `mode=paper` + tick |
| 5. 实盘 | [05-实盘](./05-实盘.md) | `mode=live` + `dry_run=true` + tick（当前不支持真实报单） |

## 前置条件

- 后端与前端已启动（见 [部署文档](../deployment/01-安装与启动.md)），PostgreSQL 与 Redis 可用。
- 登录管理台，确认角色已具备 `module_quant_astock:*` 权限；菜单缺失时执行一次 `uv run python main.py quant init-menu --env=dev`（在 `backend/` 目录）。
- 角色需具备以下权限码：`module_quant_astock:{data,chart,backtest,paper,live,key,position}:query` 与 `module_quant_astock:backtest:delete`。
- 准备一份 A股 OHLCV CSV（六列格式见 [01](./01-数据下载与导入.md)）。

## 三只 A股策略（命令行实操）

| 编号 | 策略 | 实测（600519 日线 2023-01~2024-11） |
| --- | --- | --- |
| 001 | A-share-001 均线趋势 | -21.55%（趋势策略在下跌市受损） |
| 002 | A-share-002 RSI 均值回归 | +20.06%（夏普 1.77，回撤仅 7.62%） |
| 003 | A-share-003 布林突破 | -18.71%（假突破较多） |

完整可复现步骤（下载 → 回测 → 结果解读）见 **[06-A股策略实操（命令行下载与回测）](./06-A股策略实操（命令行下载与回测）.md)**；3 年数据回测与每月收益见 **[07-三年数据回测与每月收益](./07-三年数据回测与每月收益.md)**（完整 36 个月明细见 [_monthly_data.md](./_monthly_data.md)）。新增 17 只策略（004~020）与批量回测见 **[08-新增17个A股策略与批量回测](./08-新增17个A股策略与批量回测.md)**（结果 [_batch2_results.md](./_batch2_results.md)）。策略优化（6 只趋势策略加市场状态过滤）与前后对比见 **[09-策略优化与回测对比](./09-策略优化与回测对比.md)**（对比 [_opt_results.md](./_opt_results.md)）。

## 与其他分册的关系

- [web3 量化教程](../web3/README.md)：币安现货/合约，有完整 CLI、参数优化、真实下单。
- [期货量化教程](../futures/README.md)：CTP / SimNow 仿真，本地 CSV 驱动。
- [统一策略接口](../quant/07-统一策略接口.md)：三模式共用 API 契约。
- [统一账本与执行架构](../quant/09-执行架构与一致性.md)：回测/模拟/实盘口径差异。
