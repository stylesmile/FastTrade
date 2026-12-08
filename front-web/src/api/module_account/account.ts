/** 账户管理五类账户的统一配置与接口：五类共用同一套密钥存储，按 market 区分。 */
import { createAccountApi } from "@api/module_quant/account.ts";

/** 账户类型配置：key 同时作为 market 值、菜单子路由与组件目录名 */
export interface AccountTypeConfig {
  /** 市场标识，与后端 market 字段一致 */
  key: "web3" | "binance" | "astock" | "stock" | "futures";
  /** 中文显示名 */
  label: string;
  /** 后端 API 基础路径 */
  apiPath: string;
  /** 该市场允许的柜台类型 */
  broker: string;
  /** 后端 market 字段取值（与 key 相同，显式声明便于契约对齐） */
  market: string;
  /** 菜单图标 */
  icon: string;
  /** 页面说明 */
  description: string;
}

/** 五类账户配置，顺序与后端菜单树保持一致 */
export const ACCOUNT_TYPES: AccountTypeConfig[] = [
  { key: "web3", label: "Web3", apiPath: "/account/web3", broker: "binance", market: "web3", icon: "ri:exchange-2-line", description: "Web3 账户密钥配置" },
  { key: "binance", label: "币安", apiPath: "/account/binance", broker: "binance", market: "binance", icon: "ri:coin-line", description: "币安交易所密钥配置" },
  { key: "astock", label: "A股", apiPath: "/account/astock", broker: "xtp", market: "astock", icon: "ri:stock-line", description: "A 股账户密钥配置（XTP 模拟适配层，未接真实 SDK，密钥仅占位）" },
  { key: "stock", label: "股票", apiPath: "/account/stock", broker: "stock", market: "stock", icon: "ri:stock-line", description: "股票账户密钥配置" },
  { key: "futures", label: "期货", apiPath: "/account/futures", broker: "ctp", market: "futures", icon: "ri:bar-chart-box-line", description: "期货账户密钥配置（CTP 模拟适配层，未接真实 SDK，密钥仅占位）" },
];

/** 按 market 取账户配置，未知 market 返回 undefined */
export function getAccountType(key: string): AccountTypeConfig | undefined {
  return ACCOUNT_TYPES.find((item) => item.key === key);
}

/** 按 market 取 API 基础路径 */
export function apiPathFor(key: string): string {
  return getAccountType(key)?.apiPath ?? "";
}

/** 按 market 取柜台类型 */
export function brokerFor(key: string): string {
  return getAccountType(key)?.broker ?? "";
}

/** 五类账户各自的 API 实例，键为 market */
export const ACCOUNT_API = Object.fromEntries(ACCOUNT_TYPES.map((item) => [item.key, createAccountApi(item.apiPath)])) as Record<
  AccountTypeConfig["key"],
  ReturnType<typeof createAccountApi>
>;
