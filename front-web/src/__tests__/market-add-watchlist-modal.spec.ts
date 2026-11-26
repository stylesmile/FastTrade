/**
 * 添加自选股弹窗行为回归测试。
 *
 * 覆盖：打开时按市场加载热门标的、切换市场重新加载、点击选中、
 * 已添加标的置灰不可选、确定时调用添加接口并派发 added 事件。
 *
 * 说明：el-dialog teleport 到 body，DOM 断言统一走 document 查询。
 */
import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import ElementPlus from "element-plus";

beforeAll(() => {
  class RO {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as any).ResizeObserver = (globalThis as any).ResizeObserver || RO;
});

const { hotSymbols, searchSymbols, addWatchlist } = vi.hoisted(() => ({
  hotSymbols: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [{ market: "crypto", symbol: "BTC/USDT", name: "Bitcoin" }] } })),
  searchSymbols: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: [{ market: "crypto", symbol: "ETH/USDT", name: "Ethereum" }] } })),
  addWatchlist: vi.fn(async () => ({ data: { code: 0, msg: "ok", data: { id: 1 } } })),
}));

vi.mock("@api/module_market/index.ts", () => {
  // 全量自包含 mock：不 importOriginal，避免把 @utils/config 整条依赖链拉进单测
  const MARKET_OPTIONS = [
    { value: "us_stock", label: "美股" },
    { value: "crypto", label: "加密货币" },
    { value: "forex", label: "外汇" },
    { value: "futures", label: "期货" },
    { value: "hk_stock", label: "港股" },
    { value: "astock", label: "A股" },
  ];
  return {
    MARKET_OPTIONS,
    marketLabel: (market: string) => MARKET_OPTIONS.find((item) => item.value === market)?.label ?? market,
    MarketAPI: { hotSymbols, searchSymbols, addWatchlist },
  };
});

import AddWatchlistModal from "@views/module_market/ai-analysis/components/AddWatchlistModal.vue";

/** 弹窗 teleport 到 body，统一从 document 取节点 */
const $ = (selector: string) => document.body.querySelector(selector);

const mountModal = (props: Record<string, unknown> = {}) =>
  mount(AddWatchlistModal, {
    props: { visible: true, watchlist: [], ...props },
    global: { plugins: [ElementPlus] },
    attachTo: document.body,
  });

beforeEach(() => {
  hotSymbols.mockClear();
  searchSymbols.mockClear();
  addWatchlist.mockClear();
});

afterEach(() => {
  document.body.innerHTML = "";
});

describe("AddWatchlistModal", () => {
  it("打开时按默认市场加载热门标的", async () => {
    const wrapper = mountModal();
    await flushPromises();
    expect(hotSymbols).toHaveBeenCalledWith("crypto", 10);
    expect(document.body.textContent).toContain("BTC/USDT");
    wrapper.unmount();
  });

  it("切换市场 tab 触发对应市场的热门标的加载", async () => {
    const wrapper = mountModal();
    await flushPromises();
    hotSymbols.mockClear();
    const tabs = Array.from(document.body.querySelectorAll(".el-tabs__item"));
    const forexTab = tabs.find((tab) => tab.textContent?.trim() === "外汇");
    expect(forexTab).toBeTruthy();
    await (forexTab as HTMLElement).click();
    await flushPromises();
    expect(hotSymbols).toHaveBeenCalledWith("forex", 10);
    wrapper.unmount();
  });

  it("点击搜索按钮调用搜索接口", async () => {
    const wrapper = mountModal();
    await flushPromises();
    const input = $("input") as HTMLInputElement;
    input.value = "eth";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await flushPromises();
    const searchBtn = $(".el-input-group__append button") as HTMLElement;
    await searchBtn.click();
    await flushPromises();
    expect(searchSymbols).toHaveBeenCalledWith("crypto", "eth", 20);
    expect(document.body.textContent).toContain("ETH/USDT");
    wrapper.unmount();
  });

  it("已添加的标的显示「已添加」且不可选", async () => {
    const wrapper = mountModal({
      watchlist: [{ id: 9, market: "crypto", symbol: "BTC/USDT", name: "Bitcoin", created_time: null }],
    });
    await flushPromises();
    const row = $("button.watchlist-result") as HTMLButtonElement;
    expect(row).toBeTruthy();
    expect(row.disabled).toBe(true);
    expect(document.body.textContent).toContain("已添加");
    wrapper.unmount();
  });

  it("选中并确定时调用添加接口并派发 added", async () => {
    // el-dialog 通过 teleport 渲染，VTU 的 wrapper.emitted() 捕获不到 setup 内派发的自定义事件；
    // 通过 onXxx props 直接挂监听器（Vue emit 的底层机制）验证事件契约。
    const addedSpy = vi.fn();
    const closeSpy = vi.fn();
    const wrapper = mountModal({ onAdded: addedSpy, onClose: closeSpy });
    await flushPromises();
    const row = $("button.watchlist-result") as HTMLButtonElement;
    await row.click();
    const buttons = Array.from(document.body.querySelectorAll(".el-dialog__footer .el-button")) as HTMLElement[];
    const confirmBtn = buttons.at(-1);
    expect(confirmBtn).toBeTruthy();
    await confirmBtn!.click();
    await flushPromises();
    expect(addWatchlist).toHaveBeenCalledWith({ market: "crypto", symbol: "BTC/USDT", name: "Bitcoin" });
    expect(addedSpy).toHaveBeenCalledWith({ market: "crypto", symbol: "BTC/USDT", name: "Bitcoin" });
    expect(closeSpy).toHaveBeenCalled();
    wrapper.unmount();
  });
});
