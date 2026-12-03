/** 行情 Web3 新闻 API 契约测试：三个分类映射到正确的服务端接口。 */
import { describe, expect, it, vi } from "vitest";

const requestMock = vi.fn();
vi.mock("@utils", () => ({ request: (...args: unknown[]) => requestMock(...args) }));

import { MarketAPI } from "../api/module_market/index.ts";

describe("行情 Web3 新闻 API", () => {
  it("三个分类分别请求 /market/news/{category}", () => {
    for (const category of ["web3", "btc", "eth"] as const) {
      requestMock.mockClear();
      MarketAPI.news(category);
      expect(requestMock).toHaveBeenCalledWith({ url: `/market/news/${category}`, method: "get" });
    }
  });
});
