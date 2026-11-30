# 期货功能使用教程（命令行 + 界面）

本目录集中介绍**期货相关功能**的操作方式，每条流程同时给出**命令行（CLI）**与**管理台界面**两套做法，覆盖：

| 教程 | 内容 | 文件 |
| --- | --- | --- |
| 下载数据 | 币安 U 本位合约下载、本地 CSV 导入、COMEX 黄金 7 年数据 | [01-下载数据](./01-下载数据.md) |
| 回测 | CLI `quant run` / `backtest`、界面回测、绩效字段 | [02-回测](./02-回测.md) |
| 模拟盘 | CLI `quant live-create` + `live-tick`、界面模拟盘 | [03-模拟盘](./03-模拟盘.md) |
| 实盘 | dry-run 护栏、CTP/SimNow、界面实盘 | [04-实盘](./04-实盘.md) |
| 黄金激进版 | 4 个激进策略的回测对比与逐年收益 | [06-黄金策略激进版与逐年收益](./06-黄金策略激进版与逐年收益.md) |

## 两条"期货"链路

项目里"期货"有两个入口，**不要混淆**：

| 链路 | 前缀 / 命令 | 数据 | 用途 |
| --- | --- | --- | --- |
| **币安 U 本位合约** | CLI `quant download --market futures` / `quant run --market futures`，API `/api/v1/quant/*` | 币安合约 K 线（`user_data/data/binance/futures/`） | 支持杠杆、做空、真实下单（web3 域） |
| **CTP 期货** | API `/api/v1/quant-futures/*`，界面「量化 → 量化-期货」 | 本地 CSV（`user_data/data/futures/`） | 对接 CTP / SimNow，当前默认模拟 |

- 币安合约链路是**功能最完整**的期货交易路径：CLI 齐全、支持 10 倍杠杆、支持真实下单（需密钥）。
- CTP 期货链路走**量化-期货**菜单，`CTPBroker` 默认离线模拟，`mode=live & dry_run=false` 会被护栏拒绝（见 [04-实盘](./04-实盘.md)）。
- COMEX 黄金主连（GC00Y）是独立数据源，用 `quant download-gold` 下载 7 年日线，见 [01-下载数据](./01-下载数据.md)。

## 快速开始（5 分钟跑通合约回测）

```bash
cd backend
# 1) 下载币安 BTC 合约最近 365 天 1h 数据 + 回测 + 输出摘要（一步完成）
uv run python main.py quant run --symbol BTC/USDT --market futures --interval 1h --days 365 \
  --strategy 合约ATR趋势突破 --leverage 10

# 2) 7 年黄金期货数据
uv run python main.py quant download-gold --years 7
```

## 前置条件

- 后端与前端已启动（见 [部署文档](../../docs/deployment/01-安装与启动.md)），PostgreSQL 与 Redis 可用。
- 所有 CLI 命令在 `backend/` 目录执行，统一入口 `uv run python main.py quant <子命令>`。
- 界面操作需登录管理台，并具备对应菜单权限（`module_quant:*` 或 `module_quant_futures:*`）；菜单缺失时执行一次：
  ```bash
  cd backend && uv run python main.py quant init-menu --env=dev
  ```
- 需要真实下单时还要配置交易所 API Key（见 [04-实盘](./04-实盘.md)），模拟/回测无需密钥。

## 相关文档

- 更详细的三市场分册：[docs/futures](../../docs/futures/README.md)、[docs/web3](../../docs/web3/README.md)、[docs/astock](../../docs/astock/README.md)
- 策略编写：[docs/quant/02-策略开发.md](../../docs/quant/02-策略开发.md)
- 统一策略接口：[docs/quant/07-统一策略接口.md](../../docs/quant/07-统一策略接口.md)
