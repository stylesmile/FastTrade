/** 行情域接口：自选股管理与标的检索（行情 > AI 分析页）。 */
import { request } from "@utils";

/** 市场取值：us_stock-美股，crypto-加密货币，forex-外汇，futures-期货，hk_stock-港股，astock-A股 */
export type MarketKey = "us_stock" | "crypto" | "forex" | "futures" | "hk_stock" | "astock";

/** 标的条目（热门/搜索共用） */
export interface MarketSymbol {
  market: MarketKey;
  symbol: string;
  name: string;
}

/** 自选股条目 */
export interface WatchlistItem {
  id: number;
  market: MarketKey;
  symbol: string;
  name: string;
  created_time: string | null;
}

/** 添加自选股参数 */
export interface WatchlistCreateForm {
  market: MarketKey;
  symbol: string;
  name?: string;
}

/** 市场选项（标签顺序对齐添加自选股弹窗的 tab 顺序） */
export const MARKET_OPTIONS: Array<{ value: MarketKey; label: string }> = [
  { value: "us_stock", label: "美股" },
  { value: "crypto", label: "加密货币" },
  { value: "forex", label: "外汇" },
  { value: "futures", label: "期货" },
  { value: "hk_stock", label: "港股" },
  { value: "astock", label: "A股" },
];

/** 市场取值 → 中文显示名 */
export function marketLabel(market: string): string {
  return MARKET_OPTIONS.find((item) => item.value === market)?.label ?? market;
}

/** Web3 新闻条目（服务端 RSS 代理返回） */
export interface MarketNewsItem {
  /** 新闻标题 */
  title: string;
  /** 原文链接 */
  link: string;
  /** 摘要（最多 300 字） */
  summary: string;
  /** 发布时间，ISO 8601；原站无日期时为空串 */
  pub_date: string;
  /** RSS 来源名称 */
  source: string;
}

/** 新闻分类：web3-行业新闻，btc-比特币，eth-以太坊 */
export type NewsCategory = "web3" | "btc" | "eth";

/** 行情域 API */
export const MarketAPI = {
  /** 查询我的自选股 */
  watchlist() {
    return request<ApiResponse<WatchlistItem[]>>({ url: "/market/watchlist", method: "get" });
  },
  /** 添加自选股（同市场同代码幂等） */
  addWatchlist(data: WatchlistCreateForm) {
    return request<ApiResponse<WatchlistItem>>({ url: "/market/watchlist", method: "post", data });
  },
  /** 删除自选股 */
  removeWatchlist(id: number) {
    return request<ApiResponse<Record<string, never>>>({ url: `/market/watchlist/${id}`, method: "delete" });
  },
  /** 查询指定市场热门标的 */
  hotSymbols(market: MarketKey, limit = 10) {
    return request<ApiResponse<MarketSymbol[]>>({ url: "/market/symbols/hot", method: "get", params: { market, limit } });
  },
  /** 按关键词检索标的（精确代码优先） */
  searchSymbols(market: MarketKey, keyword: string, limit = 20) {
    return request<ApiResponse<MarketSymbol[]>>({ url: "/market/symbols/search", method: "get", params: { market, keyword, limit } });
  },
  /** 查询 Web3 / BTC / ETH 新闻（服务端 RSS 代理，带缓存） */
  news(category: NewsCategory) {
    return request<ApiResponse<MarketNewsItem[]>>({ url: `/market/news/${category}`, method: "get" });
  },
};
