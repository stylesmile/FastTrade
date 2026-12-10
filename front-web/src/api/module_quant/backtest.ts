import { request } from "@utils";

/** 量化策略与回测接口。 */
const API_PATH = "/quant";

export const QuantBacktestAPI = {
  /** 查询自动发现的策略 */
  strategies() {
    return request<ApiResponse<QuantStrategyTable[]>>({
      url: `${API_PATH}/strategies`,
      method: "get",
    });
  },

  /** 查询回测记录 */
  list(limit = 100) {
    return request<ApiResponse<QuantBacktestTable[]>>({
      url: `${API_PATH}/backtest/list`,
      method: "get",
      params: { limit },
    });
  },

  /** 执行回测（支持多选数据集，返回每条数据集的记录） */
  run(body: QuantBacktestForm) {
    return request<ApiResponse<QuantBacktestTable[]>>({
      url: `${API_PATH}/backtest/run`,
      method: "post",
      data: body,
    });
  },

  /** 策略参数寻优（对齐 vnpy cta_backtester） */
  optimize(body: QuantOptimizeForm) {
    return request<ApiResponse<QuantOptimizeResult[]>>({
      url: `${API_PATH}/backtest/optimize`,
      method: "post",
      data: body,
    });
  },

  /** 查询回测详情 */
  detail(id: number) {
    return request<ApiResponse<QuantBacktestTable>>({
      url: `${API_PATH}/backtest/detail/${id}`,
      method: "get",
    });
  },

  /** 删除回测记录（软删除） */
  delete(id: number) {
    return request<ApiResponse<null>>({
      url: `${API_PATH}/backtest/delete/${id}`,
      method: "delete",
    });
  },
};

export interface QuantStrategyTable {
  name: string;
  file: string;
  mode: "event" | "signal" | string;
  timeframe: string;
  doc: string;
  /** 固定止损比例，0 表示关闭 */
  stoploss: number;
  /** 移动止损比例，0 表示关闭 */
  trailing_stop: number;
  /** 净值回撤熔断阈值，0 表示关闭 */
  max_drawdown: number;
  /** 指标预热所需 K 线数 */
  startup_candle_count: number;
  /** 是否允许同向加仓 */
  allow_position_add: boolean;
  /** 是否声明 param_space，可用于参数寻优 */
  optimizable: boolean;
}

export interface QuantBacktestForm {
  /** 多选数据集 ID；旧版单数据集接口仍兼容 */
  dataset_ids: number[];
  dataset_id?: number;
  strategy_name: string;
  name?: string;
  initial_cash?: number;
  fee_rate?: number;
  slippage?: number;
  /** 杠杆倍数，1=现货全额，>1=合约保证金（仅合约数据集生效） */
  leverage?: number;
  /** 末根信号成交口径：skip-放弃（默认，与实盘对齐）；close-按末根收盘撮合（历史口径） */
  final_fill_basis?: "close" | "skip";
  /** 资金费率，0=不结算；正多头付/负空头付 */
  funding_rate?: number;
  /** 资金费结算周期小时，默认 8 */
  funding_interval_hours?: number;
  description?: string;
}

/** 参数寻优请求 */
export interface QuantOptimizeForm {
  dataset_id: number;
  strategy_name: string;
  mode?: "grid" | "random";
  trials?: number;
  seed?: number;
  train_ratio?: number;
  objective?: "sharpe" | "total_return";
  initial_cash?: number;
  fee_rate?: number;
  slippage?: number;
  /** 寻优杠杆倍数，1=现货全额 */
  leverage?: number;
  /** 末根成交口径：skip-放弃，close-按收盘撮合 */
  final_fill_basis?: string;
  /** 资金费率，0=不结算 */
  funding_rate?: number;
  /** 资金费结算周期（小时） */
  funding_interval_hours?: number;
}

/** 参数寻优结果 */
export interface QuantOptimizeResult {
  params: Record<string, string | number | boolean>;
  objective: number;
  total_return: number;
  validation_return: number | null;
  metrics: Record<string, number>;
}

export interface QuantTradeRecord {
  date: string;
  side: string;
  qty: number;
  price: number;
  fee: number;
  pnl: number | null;
  reason: string;
  signal_price: number;
}

export interface QuantEquityPoint {
  date: string;
  equity: number;
  cash: number;
  long_qty: number;
  short_qty: number;
}

export interface QuantBacktestResult {
  strategy: string;
  symbol: string;
  interval: string;
  initial_cash: number;
  final_equity: number;
  total_return: number;
  annualized_return: number;
  max_drawdown: number;
  trade_count: number;
  closed_trade_count: number;
  win_rate: number;
  trades: QuantTradeRecord[];
  equity_curve: QuantEquityPoint[];
  logs: string[];
  candle_count: number;
  warmup_candles: number;
  /** 实际生效的杠杆倍数（现货恒为 1） */
  leverage?: number;
  /** 期末理论强平价，0 表示不适用 */
  liquidation_price?: number;
  /** 是否触发过强制平仓 */
  liquidated?: boolean;
  /** 末根成交口径：skip-放弃，close-按收盘撮合 */
  final_fill_basis?: string;
  /** 本次回测使用的资金费率，0=不结算 */
  funding_rate?: number;
  /** 本次回测的资金费结算周期（小时） */
  funding_interval_hours?: number;
}

export interface QuantBacktestTable {
  id: number;
  name: string;
  strategy_name: string;
  symbol: string;
  interval: string;
  market: "spot" | "futures";
  initial_cash: number;
  fee_rate: number;
  /** 回测使用的杠杆倍数 */
  leverage: number;
  status: number;
  result: QuantBacktestResult | null;
  error: string | null;
  started_time?: string | null;
  finished_time?: string | null;
  created_time?: string | null;
}

export default QuantBacktestAPI;
