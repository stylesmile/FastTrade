/** 后端错误消息提取测试。 */

import { describe, expect, it } from "vitest";
import { extractApiErrorMessage } from "../utils/apiError.ts";

describe("extractApiErrorMessage", () => {
  it("优先取 data.msg", () => {
    expect(extractApiErrorMessage({ data: { msg: "下载失败：451" } }, "默认")).toBe("下载失败：451");
  });

  it("兼容 response.data.msg", () => {
    expect(extractApiErrorMessage({ response: { data: { msg: "网络错误" } } }, "默认")).toBe("网络错误");
  });

  it("兼容顶层 msg / message", () => {
    expect(extractApiErrorMessage({ msg: "业务错误" }, "默认")).toBe("业务错误");
    expect(extractApiErrorMessage(new Error("异常") as unknown, "默认")).toBe("异常");
  });

  it("无文案时返回 fallback", () => {
    expect(extractApiErrorMessage(null, "默认")).toBe("默认");
    expect(extractApiErrorMessage({}, "默认")).toBe("默认");
  });
});
