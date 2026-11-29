# Web3 币安量化操作教程（现货 / U 本位合约）

本分册面向 **Web3 量化**市场（币安现货与 U 本位合约），覆盖从数据下载、策略编写、回测、模拟盘到实盘真实下单的完整闭环。三市场（web3 / A股 / 期货）共用同一套策略目录 `user_data/strategies/` 与同一个策略基类，仅数据源、数据表和柜台不同。

> **本分册特色**：web3 是三个市场里唯一具备**完整 CLI**和**真实下单**能力的分册——官方 REST / 公开镜像 / 历史归档三种数据源、`run` 一步下载并回测、参数寻优、`dry_run=false` 真实报单都可用。A股、期货分册请见 [A股教程](../astock/README.md) / [期货教程](../futures/README.md)。

## 市场速查

| 项 | 取值 |
| --- | --- |
| 前端页面 | 量化 → 下载 / 图表 / 回测 / 模拟盘 / 实盘 / 密钥 / 持仓 |
| API 前缀 | `/api/v1/quant`（下文路径均省略 `/api/v1`） |
| 权限前缀 | `module_quant` |
| 数据目录 | `user_data/data/binance/`（合约在 `binance/futures/` 子目录） |
| 交易对格式 | `BTC/USDT`（下载/页面可自动规范化为 `BTCUSDT`） |
| CSV 格式 | 六列 `date,open,high,low,close,volume` |
| 数据源 | `api`（官方 REST）/ `mirror`（公开镜像，仅现货）/ `archive`（历史归档） |
| 柜台 | `binance`，实盘 `api.binance.com` / 模拟盘 `demo-api.binance.com` |
| 数据集表 | `quant_dataset` |
| 回测表 | `quant_backtest` |
| 实时实例表 | `quant_live_strategy` |
| 成交流水表 | `quant_trade_record` |
| 密钥表 | `quant_exchange_key`（`market=web3`），两入口共用 |
| CLI | **完整可用**：`cd backend` 后 `uv run python main.py quant <cmd> --env=dev` |

## 五步闭环

| 步骤 | 教程 | 核心动作 |
| --- | --- | --- |
| 1. 下载/导入 | [01-数据下载与导入](./01-数据下载与导入.md) | 页面下载或 `quant download`；本地 CSV 走 `POST /quant/data/import` |
| 2. 策略编写 | [02-策略编写](./02-策略编写.md) | 在 `user_data/strategies/` 写 `Strategy` 子类 |
| 3. 回测 | [03-回测](./03-回测.md) | `POST /quant/backtest/run`（可多数据集），`optimize` 参数寻优 |
| 4. 模拟盘 | [04-模拟盘](./04-模拟盘.md) | `POST /quant/live/create` + `mode=paper` + tick |
| 5. 实盘 | [05-实盘](./05-实盘.md) | `mode=live` + 关闭 dry-run + 真实下单密钥 + `live:real` 权限 |

## CLI 与 API 双通道

CLI 与页面/HTTP API 调用**同一套 service / 执行引擎**，产生的数据互相可见：CLI 下载写同一批 CSV 并登记数据集，CLI 回测写同一张 `quant_backtest` 表，CLI 创建的实例在页面「模拟盘 / 实盘」也能看到。CLI 适合批处理与定时任务，页面适合交互式查看。

### CLI 命令一览

所有命令在 `backend/` 目录执行，`--env=dev|prod` 决定加载哪份 env 配置：

```bash
cd backend

uv run python main.py quant strategies --env=dev          # 列出自动发现的策略
uv run python main.py quant download --help --env=dev      # 查看下载参数
uv run python main.py quant run --help --env=dev           # 一步下载+回测
uv run python main.py quant init-menu --env=dev            # 既有库补入量化侧栏菜单
```

| 命令 | 作用 | 详见 |
| --- | --- | --- |
| `strategies` | 列出 `user_data/strategies/` 自动发现的策略 | [02](./02-策略编写.md) |
| `download` / `download-archive` | 三种数据源下载币安 K 线 | [01](./01-数据下载与导入.md) |
| `import` | 导入本地 CSV 并登记数据集 | [01](./01-数据下载与导入.md) |
| `backtest` | 对单个数据集执行回测 | [03](./03-回测.md) |
| `run` | 一步下载 + 回测 + 输出摘要 | [03](./03-回测.md) |
| `live-list` / `live-create` / `live-tick` / `live-start` / `live-stop` | 实时实例生命周期 | [04](./04-模拟盘.md) |
| `init-menu` | 为既有数据库补入量化侧栏菜单（幂等） | 本页前置条件 |

### API 分组一览

| 分组 | 主要端点 | 详见 |
| --- | --- | --- |
| 数据 | `POST /quant/data/download`、`POST /quant/data/import`、`GET /quant/data/list`、`GET /quant/data/files`、`GET /quant/data/candles/{id}` | [01](./01-数据下载与导入.md) |
| 回测 | `POST /quant/backtest/run`、`POST /quant/backtest/optimize`、`GET /quant/backtest/list`、`GET /quant/backtest/detail/{id}`、`DELETE /quant/backtest/delete/{id}` | [03](./03-回测.md) |
| 实时 | `POST /quant/live/create`、`GET /quant/live/list`、`POST /quant/live/tick/{id}` 等 | [04](./04-模拟盘.md)、[05](./05-实盘.md) |
| 密钥/持仓 | `/account/web3/keys`、`GET /quant/exchange-positions?env=paper\|live` | [05](./05-实盘.md) |

> 所有 API 需带 `Authorization: Bearer <token>`；返回统一响应信封（`code` / `msg` / `data` / `success`）。未登录 401、缺权限 403。

## 权限分层

除前缀 `module_quant`，web3 还有几条专用规则：

| 场景 | 需要的权限码 |
| --- | --- |
| 模拟盘 / 实盘实例的 create/query/update/start/run/delete | `module_quant:live:*` 或 `module_quant:paper:*`（两者都接受） |
| 实盘且 `dry_run=false` 的 start / tick / flatten | 额外要 `module_quant:live:real` |
| 持仓快照 `env=live` | 额外要 `module_quant:position:live` |
| 密钥连通性测试 | `module_quant:key:query`（只读探测） |

> 缺少 `live:real` 时，创建带密钥的实盘实例可能成功，但**启动/手动 tick 会被 403 拒绝**——这是真实下单的最后一道权限护栏。

## 前置条件

- 后端与前端已启动（见 [部署文档](../deployment/01-安装与启动.md)），PostgreSQL 与 Redis 可用；接口文档在 `http://127.0.0.1:8001/docs`。
- 登录管理台，确认角色已具备 `module_quant:*` 权限；菜单缺失时执行一次 `uv run python main.py quant init-menu --env=dev`（在 `backend/` 目录），然后**重新登录**前端。
- 准备下载数据（[01](./01-数据下载与导入.md)）或一份符合六列格式的本地 CSV。
- 写策略前先确认 `user_data/strategies/` 目录存在，文件命名不要以下划线开头。
- 只有在做**真实实盘**时才需要币安 API Key：按 [05](./05-实盘.md) 创建（只勾读取 + 现货交易、不要提币、绑 IP 白名单），并配置 `DATA_ENCRYPTION_KEY`。

## 与其他分册的关系

- [期货量化教程](../futures/README.md)：CTP / SimNow，无专用 CLI，当前不支持真实报单。
- [A股量化教程](../astock/README.md)：XTP 柜台占位，本地 CSV 驱动。
- [统一策略接口](../quant/07-统一策略接口.md)：三模式共用 API 契约、指标与成交口径。
- [执行架构与一致性](../quant/09-执行架构与一致性.md)：回测 / 模拟 / 实盘的账本与撮合差异。
- [币安密钥配置](../quant/10-币安密钥配置.md)：密钥生成、加密存储与轮换细则。

## 常见问题

- **侧栏看不到「量化」菜单**：全新安装会自动入库；既有库需跑 `init-menu` 并重新登录，普通用户还要在「系统管理 → 角色管理」勾选量化菜单授权。
- **`quant` 命令找不到**：必须在 `backend/` 目录执行，且已 `uv sync`；用 `uv run python main.py quant --help` 验证。
- **CLI 与页面数据不一致**：两者共用 service，通常是因为 `--env` 指到了不同数据库，检查 env 文件与页面后端是否同一套。
- **API 返回 403**：按上方「权限分层」核对权限码，尤其是实盘真实下单的 `live:real` 与持仓快照的 `position:live`。
- **下载报 451（地域限制）**：现货换 `--source mirror` 或 `archive`，合约只能用 `archive`，详见 [01](./01-数据下载与导入.md) 常见问题。
