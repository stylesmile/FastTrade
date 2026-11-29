/** 三市场交易所密钥与持仓接口（web3 / A股 / 期货共用实现，basePath 区分）。 */
import { request } from "@utils";

/** 交易所密钥（脱敏响应，不含明文密钥） */
export interface ExchangeKey {
  id: number;
  market: string;
  name: string;
  broker: string;
  /** 使用环境：paper-模拟盘，live-实盘 */
  env: "paper" | "live";
  has_api_key: boolean;
  has_api_secret: boolean;
  extra_config: Record<string, unknown> | null;
  status: number;
  description: string | null;
  created_time: string | null;
}

/** 密钥表单：api_key / api_secret 留空表示不改，空字符串表示清空 */
export interface ExchangeKeyForm {
  name: string;
  broker: string;
  /** 使用环境：paper-模拟盘，live-实盘（新增必填） */
  env: "paper" | "live";
  api_key?: string;
  api_secret?: string;
  extra_config?: Record<string, unknown> | null;
  status: number;
  description?: string | null;
}

/** 持仓记录 */
export interface QuantPosition {
  id: number;
  market: string;
  symbol: string;
  direction: "long" | "short";
  qty: number;
  avg_price: number;
  status: number;
  description: string | null;
  created_time: string | null;
}

/** 持仓表单 */
export interface QuantPositionForm {
  symbol: string;
  direction: "long" | "short";
  qty: number;
  avg_price: number;
  status: number;
  description?: string | null;
}

/** 交易所资产余额（归一化，已剔除零余额） */
export interface ExchangeBalance {
  asset: string;
  free: number;
  locked: number;
  total: number;
}

/** 交易所合约持仓（归一化，已剔除零仓位） */
export interface ExchangePosition {
  symbol: string;
  side: "long" | "short";
  qty: number;
  entry_price: number;
  mark_price: number;
  unrealized_pnl: number;
  leverage: number;
  liquidation_price: number;
  margin: number;
}

/** 交易所账户快照：余额 + 合约持仓 + 汇总 */
export interface ExchangeAccountSnapshot {
  env: "paper" | "live";
  base_url: string;
  key_id: number;
  key_name: string;
  balances: ExchangeBalance[];
  positions: ExchangePosition[];
  total_unrealized_pnl: number;
  warnings: string[];
  fetched_at: string;
}

/** 逐仓平仓请求 */
export interface ExchangePositionCloseForm {
  /** 环境：paper-模拟盘，live-实盘 */
  env: "paper" | "live";
  /** 合约交易对，如 BTCUSDT */
  symbol: string;
  /** 持仓方向：long-平多，short-平空 */
  side: "long" | "short";
  /** 指定密钥 ID；不传时按 env 自动挑选 */
  key_id?: number;
}

/** 逐仓平仓结果 */
export interface ExchangePositionCloseResult {
  symbol: string;
  side: string;
  closed: number;
  fills: Array<Record<string, unknown>>;
  message: string | null;
  key_id: number | null;
  key_name: string | null;
  env: string | null;
}

/** 密钥连通性测试参数：表单明文（保存前）或已保存的 key_id */
export interface KeyTestForm {
  key_id?: number;
  api_key?: string;
  api_secret?: string;
}

/** 单个环境的探测结果 */
export interface KeyEnvProbeResult {
  env: "paper" | "live";
  base_url: string;
  ok: boolean;
  message: string;
}

/** 密钥连通性测试结论 */
export interface KeyTestResult {
  passed: boolean;
  message: string;
  results: KeyEnvProbeResult[];
}

/** 为指定市场生成一套账户接口 */
export function createAccountApi(basePath: string) {
  return {
    keys() {
      return request<ApiResponse<ExchangeKey[]>>({ url: `${basePath}/keys`, method: "get" });
    },
    /**
     * 持仓快照可选的密钥（binance 兄弟市场互通，按 env 过滤）。
     * 用于「自动选择密钥」下拉框：web3 页也能看到在「账户管理 → 币安」添加的密钥。
     */
    snapshotKeys(env: "paper" | "live") {
      return request<ApiResponse<ExchangeKey[]>>({ url: `${basePath}/exchange-keys`, method: "get", params: { env } });
    },
    createKey(data: ExchangeKeyForm) {
      return request<ApiResponse<ExchangeKey>>({ url: `${basePath}/keys`, method: "post", data });
    },
    updateKey(id: number, data: Partial<ExchangeKeyForm>) {
      return request<ApiResponse<ExchangeKey>>({ url: `${basePath}/keys/${id}`, method: "patch", data });
    },
    deleteKey(id: number) {
      return request<ApiResponse<{ id: number }>>({ url: `${basePath}/keys/${id}`, method: "delete" });
    },
    /** 逐仓平掉一个交易所合约持仓（真实资金，需二次确认） */
    closeExchangePosition(data: ExchangePositionCloseForm) {
      return request<ApiResponse<ExchangePositionCloseResult>>({
        url: `${basePath}/exchange-position/close`,
        method: "post",
        data,
      });
    },
    positions() {
      return request<ApiResponse<QuantPosition[]>>({ url: `${basePath}/positions`, method: "get" });
    },
    createPosition(data: QuantPositionForm) {
      return request<ApiResponse<QuantPosition>>({ url: `${basePath}/positions`, method: "post", data });
    },
    updatePosition(id: number, data: Partial<QuantPositionForm>) {
      return request<ApiResponse<QuantPosition>>({ url: `${basePath}/positions/${id}`, method: "patch", data });
    },
    deletePosition(id: number) {
      return request<ApiResponse<{ id: number }>>({ url: `${basePath}/positions/${id}`, method: "delete" });
    },
    /**
     * 测试密钥连通性（保存前验证）。
     * 传 api_key/api_secret 测表单明文；编辑时留空则传 key_id 测已保存密钥。
     * 后端会同时探测 demo 与实盘两个环境并逐环境报告。
     */
    testKey(data: KeyTestForm) {
      return request<ApiResponse<KeyTestResult>>({ url: `${basePath}/keys/test`, method: "post", data });
    },
    /**
     * 拉取交易所真实账户快照（余额 + 合约持仓）。
     * env=paper 走 demo-api.binance.com，env=live 走 api.binance.com；仅币安柜台市场开放。
     */
    exchangePositions(env: "paper" | "live", keyId?: number) {
      return request<ApiResponse<ExchangeAccountSnapshot>>({
        url: `${basePath}/exchange-positions`,
        method: "get",
        params: keyId ? { env, key_id: keyId } : { env },
      });
    },
  };
}

export const QuantAccountAPI = createAccountApi("/quant");
export const QuantAStockAccountAPI = createAccountApi("/quant-astock");
export const QuantFuturesAccountAPI = createAccountApi("/quant-futures");
