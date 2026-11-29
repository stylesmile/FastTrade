# 期货量化操作教程（CTP / SimNow）

本分册面向**量化-期货**市场，覆盖从数据准备到策略实盘验证的完整闭环。三市场（web3 / A股 / 期货）共用同一套策略目录 `user_data/strategies/` 与同一个策略基类，仅数据源、数据表和柜台不同。

> **当前柜台状态**：`CTPBroker` 为可插拔适配层——未配置 CTP 账号时退化为本地模拟；配置 `user_id` / `password` 后走真实 CTP 协议（可连 SimNow 仿真）。由于实盘护栏，**期货目前不能直接真实下单**（`mode=live` 且 `dry_run=false` 会被拒绝），仿真/模拟验证不受影响。详见 [05-实盘](./05-实盘.md) 与 [CTP-SimNow接入](../quant/16-CTP-SimNow接入.md)。

## 市场速查

| 项 | 取值 |
| --- | --- |
| 前端页面 | 量化 → 量化-期货（`/quant-futures`） |
| API 前缀 | `/api/v1/quant-futures`（下文路径均省略 `/api/v1`） |
| 权限前缀 | `module_quant_futures` |
| 数据目录 | `user_data/data/futures/` |
| 代码格式 | 数据集 `rb2410.SHFE`；CTP instrument id `rb2410` |
| 柜台 | `ctp`（可接 SimNow 仿真 / 真实期货 CTP） |
| 数据集表 | `quant_futures_dataset` |
| 回测表 | `quant_futures_backtest` |
| 实时实例表 | `quant_futures_live_strategy` |
| 成交流水表 | `quant_futures_trade_record` |
| CLI | **无期货专用 CLI**，全部走 HTTP API（web3 的 `quant` CLI 不适用） |

## 五步闭环

| 步骤 | 教程 | 核心动作 |
| --- | --- | --- |
| 1. 下载/导入 | [01-数据下载与导入](./01-数据下载与导入.md) | 本地 CSV 导入 `POST /quant-futures/import` |
| 2. 策略编写 | [02-策略编写](./02-策略编写.md) | 在 `user_data/strategies/` 写 `Strategy` 子类 |
| 3. 回测 | [03-回测](./03-回测.md) | `POST /quant-futures/backtest` |
| 4. 模拟盘 | [04-模拟盘](./04-模拟盘.md) | `POST /quant-futures/live` + `mode=paper` + tick |
| 5. 实盘 | [05-实盘](./05-实盘.md) | `mode=live` + CTP/SimNow 配置 + tick（当前不支持真实报单） |

## 前置条件

- 后端与前端已启动（见 [部署文档](../deployment/01-安装与启动.md)），PostgreSQL 与 Redis 可用。
- 登录管理台，确认角色已具备 `module_quant_futures:*` 权限；菜单缺失时执行一次 `uv run python main.py quant init-menu --env=dev`（在 `backend/` 目录）。
- 准备一份期货 OHLCV CSV（格式见 [01](./01-数据下载与导入.md)）。
- 若要做 CTP/SimNow 仿真，按 [16-CTP-SimNow接入](../quant/16-CTP-SimNow接入.md) 注册账号并核对前置地址。

## 与其他分册的关系

- [web3 量化教程](../web3/README.md)：币安现货/合约，有完整 CLI、参数优化、真实下单。
- [A股量化教程](../astock/README.md)：XTP 柜台占位，本地 CSV 驱动。
- [统一策略接口](../quant/07-统一策略接口.md)：三模式共用 API 契约。
- [统一账本与执行架构](../quant/09-执行架构与一致性.md)：回测/模拟/实盘口径差异。
