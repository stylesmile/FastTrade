import { describe, expect, it, vi } from "vitest";

// createAccountApi 仅惰性调用 request，这里替身即可；避免 @utils 触发 env 依赖链
vi.mock("@utils", () => ({ request: () => Promise.resolve({ data: {} }) }));

import { ACCOUNT_TYPES, ACCOUNT_API, brokerFor, apiPathFor } from "@api/module_account/account.ts";

describe("账户管理五类账户配置", () => {
  it("恰好包含五类账户，顺序与菜单一致", () => {
    expect(ACCOUNT_TYPES.map((item) => item.key)).toEqual(["web3", "binance", "astock", "stock", "futures"]);
  });

  it("每类账户的 apiPath 与 broker 正确映射", () => {
    expect(ACCOUNT_TYPES.map((item) => item.apiPath)).toEqual([
      "/account/web3",
      "/account/binance",
      "/account/astock",
      "/account/stock",
      "/account/futures",
    ]);
    expect(ACCOUNT_TYPES.map((item) => item.broker)).toEqual(["binance", "binance", "xtp", "stock", "ctp"]);
    expect(ACCOUNT_TYPES.map((item) => item.market)).toEqual(["web3", "binance", "astock", "stock", "futures"]);
  });

  it("helper 按 market 返回路径与 broker", () => {
    expect(apiPathFor("stock")).toBe("/account/stock");
    expect(brokerFor("stock")).toBe("stock");
    expect(apiPathFor("binance")).toBe("/account/binance");
    expect(brokerFor("astock")).toBe("xtp");
  });

  it("每类账户导出独立 API 实例", () => {
    expect(Object.keys(ACCOUNT_API)).toEqual(["web3", "binance", "astock", "stock", "futures"]);
  });
});
