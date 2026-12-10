import { request } from "@utils";

/** 量化实时策略接口：模拟盘(paper)与实盘(live)共用。 */
const API_PATH = "/quant/live";

export const QuantLiveAPI = {
  /** 查询实例列表，可按模式过滤 */
  list(mode?: "paper" | "live", limit = 100) {
    return request<ApiResponse<QuantLiveStrategyTable[]>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: { mode, limit },
    });
  },

  /** 查询实例详情 */
  detail(id: number) {
    return request<ApiResponse<QuantLiveStrategyTable>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  /** 创建实例 */
  create(body: QuantLiveStrategyForm) {
    return request<ApiResponse<QuantLiveStrategyTable>>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  /** 更新实例 */
  update(id: number, body: QuantLiveStrategyUpdateForm) {
    return request<ApiResponse<QuantLiveStrategyTable>>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  /** 启动实例 */
  start(id: number) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/start/${id}`,
      method: "post",
    });
  },

  /** 停止实例 */
  stop(id: number) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/stop/${id}`,
      method: "post",
    });
  },

  /** 手动运行一次 tick */
  tick(id: number) {
    return request<ApiResponse<QuantTickResult>>({
      url: `${API_PATH}/tick/${id}`,
      method: "post",
    });
  },

  /** 解除回撤熔断/强平状态（审计 M7） */
  resetRisk(id: number) {
    return request<ApiResponse<{ strategy_id: number; previous: Record<string, boolean> }>>({
      url: `${API_PATH}/reset-risk/${id}`,
      method: "post",
    });
  },

  /** 一键平掉全部持仓（审计 F4） */
  flatten(id: number) {
    return request<ApiResponse<{ strategy_id: number; closed: number; fills: unknown[]; errors?: string[] }>>({
      url: `${API_PATH}/flatten/${id}`,
      method: "post",
    });
  },

  /** 查询成交流水（支持分页偏移，审计 U8） */
  trades(id: number, limit = 200, offset = 0) {
    return request<ApiResponse<QuantLiveTradeRecord[]>>({
      url: `${API_PATH}/trades/${id}`,
      method: "get",
      params: { limit, offset },
    });
  },

  /** 删除实例 */
  remove(id: number) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/delete/${id}`,
      method: "delete",
    });
  },
};

export interface QuantAccountSnapshot {
  initial_cash: number;
  cash: number;
  equity: number;
  long_qty: number;
  short_qty: number;
  long_cost: number;
  short_proceeds: number;
  realized_pnl: number;
  total_fee: number;
  /** 杠杆倍数，1 表示现货全额 */
  leverage?: number;
  /** 已占用保证金 */
  margin_used?: number;
  /** 是否已被强制平仓 */
  liquidated?: boolean;
}

export interface QuantTickResult {
  mode: string;
  symbol: string;
  interval: string;
  strategy: string;
  price: number;
  equity: number;
  cash: number;
  position: Record<string, number>;
  fills: Array<{
    side: string;
    qty: number;
    price: number;
    fee: number;
    pnl: number | null;
    reason: string;
  }>;
  logs: string[];
  rejected: string[];
  /** 未成交明细（深度不足/最小名义额/补单失败等）| Unfilled details */
  unfilled?: Array<{ side: string; qty: number; reason: string }>;
  /** 本次成交价口径：next_open（精确）或 mid_fallback（近似）| Fill-price basis */
  fill_basis?: string;
  error: string | null;
  tick_time: string;
  /** 本次运行生效的杠杆倍数 */
  leverage?: number;
  /** 当前持仓的理论强平价，0 表示不适用 */
  liquidation_price?: number;
}

export interface QuantLiveStrategyTable {
  id: number;
  name: string;
  mode: "paper" | "live";
  strategy_name: string;
  symbol: string;
  interval: string;
  initial_cash: number;
  fee_rate: number;
  slippage: number;
  /** 杠杆倍数，1 表示现货全额 */
  leverage: number;
  dry_run: boolean;
  allow_short: boolean;
  status: number;
  account: QuantAccountSnapshot | null;
  has_api_key: boolean;
  last_result: QuantTickResult | null;
  last_error: string | null;
  last_tick_time: string | null;
  description: string | null;
  created_time: string | null;
}

export interface QuantLiveStrategyForm {
  name: string;
  mode: "paper" | "live";
  strategy_name: string;
  symbol: string;
  interval: string;
  initial_cash?: number;
  fee_rate?: number;
  slippage?: number;
  /** 杠杆倍数，1=现货，>1=合约保证金（净值跌破维持保证金会被强平） */
  leverage?: number;
  dry_run?: boolean;
  allow_short?: boolean;
  api_key?: string | null;
  api_secret?: string | null;
  /** 从密钥表选择的密钥ID；传入后复制其密文到实例，与表单明文 api_key/api_secret 二选一 */
  key_id?: number | null;
  description?: string | null;
  /** 账户单日最大亏损（计价币），0 表示不启用；存于 account 快照 JSON，无需 DB 迁移 */
  max_daily_loss?: number;
  /** 账户最大持仓名义额，0 表示不启用 */
  max_position_notional?: number;
  /** 账户单笔最大名义额，0 表示不启用 */
  max_order_notional?: number;
}

export interface QuantLiveStrategyUpdateForm {
  name?: string;
  fee_rate?: number;
  slippage?: number;
  dry_run?: boolean;
  allow_short?: boolean;
  api_key?: string;
  api_secret?: string;
  description?: string;
  /** 确认切换为真实交易（dry_run=False 时必填 true，审计 M21）| Real-trading confirmation */
  confirm_real_trading?: boolean;
  /** 以下风控限额：不传表示不改，0 表示关闭该项 */
  max_daily_loss?: number;
  max_position_notional?: number;
  max_order_notional?: number;
}

export interface QuantLiveTradeRecord {
  id: number;
  strategy_id: number;
  mode: string;
  symbol: string;
  side: string;
  qty: number;
  price: number;
  fee: number;
  pnl: number | null;
  reason: string | null;
  trade_time: string | null;
}

export default QuantLiveAPI;
