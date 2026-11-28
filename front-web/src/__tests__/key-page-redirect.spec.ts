/** Web3 密钥页统一跳转测试。 */

import { describe, expect, it } from "vitest";
import { ACCOUNT_WEB3_PATH, ACCOUNT_WEB3_ROUTE, resolveKeyPageTarget } from "../views/module_quant/components/keyPageRedirect.ts";

describe("Web3 密钥页统一跳转", () => {
  it("命名路由存在时用命名路由", () => {
    expect(resolveKeyPageTarget(() => true)).toEqual({ name: ACCOUNT_WEB3_ROUTE });
  });

  it("命名路由缺失时回退路径", () => {
    expect(resolveKeyPageTarget(() => false)).toEqual({ path: ACCOUNT_WEB3_PATH });
  });
});
