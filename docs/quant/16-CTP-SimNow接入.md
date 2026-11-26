# CTP / SimNow 期货仿真接入

## 背景

「快期」是期货交易**客户端终端**，SimNow（<https://www.simnow.com.cn/>）是上期所旗下上海期货信息技术有限公司提供的**仿真交易平台**。二者背后都是 **CTP 协议**——SimNow 仿真与期货公司实盘用**同一套 CTP API**，区别仅在前置地址与账号。

本项目期货模块原来只有 `SimulatedBroker` 空壳（本地虚拟撮合）。现在新增可插拔的 CTP gateway，支持两种模式：

| 模式 | 配置 | 行为 |
|---|---|---|
| 本地模拟（默认） | `broker_config` 只给 `prices` | 与旧版一致，无需 SDK，按配置价虚拟撮合 |
| CTP/SimNow 仿真 | 给 `user_id` / `password` | 走真实 CTP 协议连 SimNow，有真实委托/成交回报与资金账户 |

## 前置条件

1. 在 <https://www.simnow.com.cn/> 注册账号（获得 `user_id` / `password`）
2. 在官网「交易接入」页核对**最新的行情/交易前置地址**——SimNow 地址会调整，文档内置的 `simnow_7x24` / `simnow_trading` 是历史常用预设，可能已失效
3. 安装 CTP Python 封装（SDK 是可选依赖，按需安装）：

```bash
cd backend
uv pip install openctp-ctpapi
```

> 当前 Python 3.14 环境下该包可能无 wheel；可改用匹配 CTP 版本的其它 Python 封装，只要提供
> `CreaterMdApi` / `CreaterTraderApi` / `CThostFtdcReqUserLoginField` / `CThostFtdcInputOrderField`
> 四个入口即可，通过 `CtpGateway(sdk_factory=...)` 注入。

## 配置方式

在创建期货实时策略实例时，`broker_config` 填写：

```json
{
  "endpoint": "simnow_7x24",
  "user_id": "你的SimNow账号",
  "password": "你的SimNow密码",
  "broker_id": "9999",
  "subscribe": ["rb2410", "cu2510"]
}
```

也可直接指定前置地址（覆盖预设）：

```json
{
  "md_front": "tcp://<行情前置IP>:<端口>",
  "td_front": "tcp://<交易前置IP>:<端口>",
  "user_id": "...",
  "password": "...",
  "subscribe": ["rb2410"]
}
```

- `user_id` / `password` 只用于 CTP 登录，**不写日志、不落库**（仅存于实例 `broker_config`，该字段注释为非密钥明文——若部署环境需持久化密码，请改用环境变量/密钥管理注入，不要提交到受版本控制的文件）
- `subscribe` 列出要订阅行情的合约（CTP instrument id，如 `rb2410`）；`latest_price` 从 gateway 的行情缓存读取

## 代码结构

- [ctp_gateway.py](../../backend/app/modules/quant_market/ctp_gateway.py)：CTP gateway，隔离 SDK 细节
  - `SIMNOW_ENDPOINTS`：SimNow 环境预设
  - `CtpGateway.connect()`：连接前置、登录（账号密码不落日志）
  - `CtpGateway.subscribe()` / `latest_price()`：行情
  - `CtpGateway.place_order()`：报单，等待成交/拒绝回报
  - `_MdSink` / `_TdSink`：SPI 回调桩，把 CTP 回调转发给 gateway
- [broker.py](../../backend/app/modules/quant_market/broker.py)：`CTPBroker` 按配置选择 gateway 或模拟回退
- 测试：[test_quant_ctp_gateway.py](../../backend/tests/test_quant_ctp_gateway.py)、[test_quant_ctp_broker.py](../../backend/tests/test_quant_ctp_broker.py)（用假 SDK 覆盖全流程，不依赖真实前置）

## 安全边界

- 连 SimNow（仿真）与期货公司（实盘）用同一套 CTP 代码；**实盘前置地址与真实账号由用户提供**，本项目不内置任何真实期货公司地址
- 真实下单仍需通过上层 `dry_run=False` 护栏；未接 SDK 时 `connect()` 给出可操作报错而非静默失败
- 账号密码不写业务日志；不要把密码提交到 `broker_config` 的初始化脚本或版本库

## 验证

```bash
cd backend
uv run pytest tests/test_quant_ctp_gateway.py tests/test_quant_ctp_broker.py -q
```

始终 Green（假 SDK 注入），无需真实前置。
