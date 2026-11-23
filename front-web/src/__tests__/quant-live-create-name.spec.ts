/**
 * 实盘/模拟盘新建实例：直接输入新名称后点击「创建」必须发出创建请求。
 *
 * 回归背景：名称曾使用 el-select + allow-create，用户键入文字后直接点按钮时，
 * 文字只停留在输入框（filter 文本），并未写入 v-model，导致 handleCreate 的
 * 必填校验把请求拦下，页面上表现为「无法新建实例」。
 * Regression: typing a new name into an allow-create select and clicking Create
 * left v-model empty, so the required-field guard silently blocked the request.
 */
import { describe, it, expect, vi, beforeAll } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";

// jsdom 缺少的浏览器 API 兜底，避免与业务无关的挂载失败
beforeAll(() => {
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as any).ResizeObserver = (globalThis as any).ResizeObserver || RO;
  if (!(globalThis as any).matchMedia) {
    (globalThis as any).matchMedia = () => ({
      matches: false,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    });
  }
});

const createMock = vi.fn(async (_payload: Record<string, unknown>) => ({ data: { code: 0, msg: "ok", data: {} } }));

vi.mock("@api/module_quant/live.ts", () => ({
  default: {
    list: vi.fn(async () => ({ data: { code: 0, data: [] } })),
    detail: vi.fn(),
    trades: vi.fn(async () => ({ data: { code: 0, data: [] } })),
    create: createMock,
    update: vi.fn(),
    start: vi.fn(),
    stop: vi.fn(),
    tick: vi.fn(),
    remove: vi.fn(),
  },
}));

vi.mock("@api/module_quant/backtest.ts", () => ({
  QuantBacktestAPI: {
    strategies: vi.fn(async () => ({
      data: { code: 0, data: [{ name: "SMA均线交叉", mode: "event", file: "x", timeframe: "", doc: "" }] },
    })),
  },
}));

describe("新建实时策略实例 — 名称输入", () => {
  it("输入新名称后直接点击创建，应携带该名称调用创建接口", async () => {
    const LiveStrategyPanel = (await import("@/views/module_quant/components/LiveStrategyPanel.vue")).default;
    const wrapper = mount(LiveStrategyPanel, {
      props: { mode: "live" as const },
      global: { plugins: [ElementPlus] },
    });
    await flushPromises();

    // 表单第一个输入框就是实例名称
    const nameInput = wrapper.findAll("input")[0]!;
    expect(nameInput).toBeTruthy();
    await nameInput.setValue("my-live-instance");
    await flushPromises();

    const createBtn = wrapper.findAll("button").find((button) => button.text().includes("创建"));
    expect(createBtn).toBeTruthy();
    await createBtn!.trigger("click");
    await flushPromises();

    expect(createMock).toHaveBeenCalledTimes(1);
    expect(createMock.mock.calls[0]?.[0]).toMatchObject({
      name: "my-live-instance",
      mode: "live",
      strategy_name: "SMA均线交叉",
    });
  });
});
