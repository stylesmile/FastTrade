/** 持仓页密钥环境过滤测试。 */

import { describe, expect, it } from "vitest";
import { filterKeysForEnv } from "../views/module_quant/components/positionKeyFilter.ts";

const keys = [
  { id: 1, env: "paper", status: 1, has_api_key: true, has_api_secret: true },
  { id: 2, env: "live", status: 1, has_api_key: true, has_api_secret: true },
  { id: 3, env: "paper", status: 0, has_api_key: true, has_api_secret: true },
  { id: 4, env: "paper", status: 1, has_api_key: false, has_api_secret: true },
  { id: 5, env: "paper", status: 1, has_api_key: true, has_api_secret: true },
];

describe("持仓页密钥环境过滤", () => {
  it("paper 只保留启用的 paper 密钥", () => {
    const result = filterKeysForEnv(keys, "paper");
    expect(result.map((k) => k.id)).toEqual([1, 5]);
  });

  it("live 只保留 live 密钥", () => {
    expect(filterKeysForEnv(keys, "live").map((k) => k.id)).toEqual([2]);
  });

  it("空输入返回空数组", () => {
    expect(filterKeysForEnv(null, "paper")).toEqual([]);
  });
});
