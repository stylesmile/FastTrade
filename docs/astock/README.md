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
| CLI | **无 A股专用 CLI**，全部走 HTTP API（web3 的 `quant` CLI 不适用） |

## 五步闭环

| 步骤 | 教程 | 核心动作 |
| --- | --- | --- |
| 1. 下载/导入 | [01-数据下载与导入](./01-数据下载与导入.md) | 本地 CSV 导入 `POST /quant-astock/import` |
| 2. 策略编写 | [02-策略编写](./02-策略编写.md) | 在 `user_data/strategies/` 写 `Strategy` 子类 |
| 3. 回测 | [03-回测](./03-回测.md) | `POST /quant-astock/backtest` |
| 4. 模拟盘 | [04-模拟盘](./04-模拟盘.md) | `POST /quant-astock/live` + `mode=paper` + tick |
| 5. 实盘 | [05-实盘](./05-实盘.md) | `mode=live` + `dry_run=true` + tick（当前不支持真实报单） |

## 前置条件

- 后端与前端已启动（见 [部署文档](../deployment/01-安装与启动.md)），PostgreSQL 与 Redis 可用。
- 登录管理台，确认角色已具备 `module_quant_astock:*` 权限；菜单缺失时执行一次 `uv run python main.py quant init-menu --env=dev`（在 `backend/` 目录）。
- 角色需具备以下权限码：`module_quant_astock:{data,chart,backtest,paper,live,key,position}:query` 与 `module_quant_astock:backtest:delete`。
- 准备一份 A股 OHLCV CSV（六列格式见 [01](./01-数据下载与导入.md)）。

## 与其他分册的关系

- [web3 量化教程](../web3/README.md)：币安现货/合约，有完整 CLI、参数优化、真实下单。
- [期货量化教程](../futures/README.md)：CTP / SimNow 仿真，本地 CSV 驱动。
- [统一策略接口](../quant/07-统一策略接口.md)：三模式共用 API 契约。
- [统一账本与执行架构](../quant/09-执行架构与一致性.md)：回测/模拟/实盘口径差异。
