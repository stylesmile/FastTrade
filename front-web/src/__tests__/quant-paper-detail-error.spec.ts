/**
 * 实例详情请求失败时的健壮性回归：点击「详情」后若 detail 接口失败，
 * 必须给出明确错误反馈，而不是静默无反应（用户反馈「点击详情没反应」）。
 */
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";
import { ElMessage } from "element-plus";

beforeAll(() => {
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as any).ResizeObserver = (globalThis as any).ResizeObserver || RO;
  (globalThis as any).IntersectionObserver =
    (globalThis as any).IntersectionObserver ||
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
      root = null;
      rootMargin = "";
      thresholds = [];
    };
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

const baseRow = {
  id: 3,
  name: "FAIL-CASE",
  mode: "paper" as const,
  strategy_name: "RSI超卖反弹",
  symbol: "BTCUSDT",
  interval: "1h",
  initial_cash: 10000.0,
  fee_rate: 0.001,
  slippage: 0.0,
  leverage: 1.0,
  dry_run: true,
  allow_short: true,
  status: 0,
  account: { equity: 10000.0, cash: 10000.0, long_qty: 0, short_qty: 0, realized_pnl: 0, initial_cash: 10000.0 },
  has_api_key: false,
  last_result: null,
  last_error: null,
  last_tick_time: null,
  description: null,
  created_time: "2026-11-19 14:33:24",
};

const detailMock = vi.fn(async (_id: number): Promise<unknown> => {
  throw new Error("network down");
});

vi.mock("@api/module_quant/live.ts", () => ({
  default: {
    list: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [baseRow] } })),
    detail: (id: number) => detailMock(id),
    trades: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [] } })),
    create: vi.fn(),
    update: vi.fn(),
    start: vi.fn(),
    stop: vi.fn(),
    tick: vi.fn(),
    remove: vi.fn(),
  },
}));

vi.mock("@api/module_quant/backtest.ts", () => ({
  QuantBacktestAPI: { strategies: vi.fn(async () => ({ data: { code: 0, data: [] } })) },
}));

describe("实例详情 — 请求失败", () => {
  // 详情状态会按 mode 存入 sessionStorage（U10）；每个用例前清理，避免跨用例自动恢复详情
  // 导致额外的 detail 请求，保证「点击一次只请求一次」的断言成立。
  beforeEach(() => {
    sessionStorage.clear();
  });

  it("点击详情后应滚动定位到详情区域，让用户立即看到反馈", async () => {
    detailMock.mockClear();
    // 成功返回详情，详情卡片才会渲染并可滚动定位
    detailMock.mockResolvedValueOnce({ data: { code: 0, msg: "ok", data: baseRow } } as any);
    // jsdom 无 scrollIntoView，注入 spy 断言点击详情后确实调用了滚动定位
    const scrollSpy = vi.fn();
    (Element.prototype as any).scrollIntoView = scrollSpy;

    const LiveStrategyPanel = (await import("@/views/module_quant/components/LiveStrategyPanel.vue")).default;
    const wrapper = mount(LiveStrategyPanel, {
      props: { mode: "paper" as const },
      global: { plugins: [ElementPlus] },
    });
    await flushPromises();

    const detailBtn = wrapper.findAll("button").find((b) => b.text().trim() === "详情");
    expect(detailBtn, "页面应存在「详情」按钮").toBeTruthy();
    await detailBtn!.trigger("click");
    await flushPromises();

    expect(scrollSpy.mock.calls.length, "点击详情后应滚动到详情卡片，避免卡片在视口外看似无反应").toBeGreaterThan(0);
  });

  it("detail 失败时应发出请求并给出错误反馈，不静默", async () => {
    detailMock.mockClear();
    const errorSpy = vi.spyOn(ElMessage, "error").mockImplementation(() => ({}) as any);
    const errors: unknown[] = [];
    const LiveStrategyPanel = (await import("@/views/module_quant/components/LiveStrategyPanel.vue")).default;
    const wrapper = mount(LiveStrategyPanel, {
      props: { mode: "paper" as const },
      global: {
        plugins: [ElementPlus],
        config: {
          errorHandler(err: unknown) {
            errors.push(err);
          },
        },
      },
    });
    await flushPromises();

    const detailBtn = wrapper.findAll("button").find((b) => b.text().trim() === "详情");
    expect(detailBtn, "页面应存在「详情」按钮").toBeTruthy();
    await detailBtn!.trigger("click");
    await flushPromises();

    // 点击必须真正发出 detail 请求
    expect(detailMock).toHaveBeenCalledTimes(1);
    // 失败必须有明确用户可见反馈（不能静默无反应）
    expect(errorSpy.mock.calls.length, "detail 失败应弹出错误提示").toBeGreaterThan(0);
    // 不应产生未处理的组件错误
    expect(errors, "不应有未处理的组件渲染错误").toEqual([]);

    errorSpy.mockRestore();
  });
});
