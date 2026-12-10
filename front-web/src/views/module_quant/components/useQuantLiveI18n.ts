/**
 * 模拟盘面板的 i18n 安全封装（审计 U13）。
 *
 * `useI18n()` 在没有安装 i18n 插件的环境（如单测只挂 ElementPlus）会抛错。
 * 这里在 setup 阶段安全尝试：可用时返回真实 `t`，不可用时返回 key 对应的中文兜底，
 * 让组件在无 i18n 环境也能渲染，同时真实应用里正常走国际化。
 */

import { useI18n } from "vue-i18n";

/** quantLive 命名空间的中文兜底（与 zh.json 保持一致） */
const FALLBACK: Record<string, string> = {
  "quantLive.riskTitle": "实盘风险提示",
  "quantLive.riskDesc": "实盘默认以 dry-run 模拟运行，不会真实下单。只有显式关闭 dry-run 并配置币安 API Key/Secret 后才会真实交易；现货不支持做空。请先用模拟盘充分验证策略。",
  "quantLive.createPaper": "新建模拟盘策略",
  "quantLive.createLive": "新建实盘策略",
  "quantLive.listPaper": "模拟盘实例",
  "quantLive.listLive": "实盘实例",
  "quantLive.colName": "名称",
  "quantLive.colStrategy": "策略",
  "quantLive.colSymbol": "交易对",
  "quantLive.colInterval": "周期",
  "quantLive.colLeverage": "杠杆",
  "quantLive.colMode": "运行模式",
  "quantLive.colNature": "运行性质",
  "quantLive.modeLive": "实盘",
  "quantLive.modePaper": "模拟盘",
  "quantLive.natureReal": "真实下单",
  "quantLive.natureSim": "本地模拟（不下真实单）",
  "quantLive.realPermTip": "真实下单需要真实交易权限（module_quant:live:real）",
  "quantLive.colEquity": "净值/收益",
  "quantLive.colStatus": "状态",
  "quantLive.colCreated": "创建时间",
  "quantLive.colLastRun": "最近运行",
  "quantLive.colActions": "操作",
  "quantLive.btnStart": "启动",
  "quantLive.btnStop": "停止",
  "quantLive.btnRunOnce": "运行一次",
  "quantLive.btnDetail": "详情",
  "quantLive.btnEdit": "编辑",
  "quantLive.btnFlatten": "一键平仓",
  "quantLive.btnResetRisk": "解除熔断",
  "quantLive.btnDelete": "删除",
  "quantLive.btnCreate": "创建",
  "quantLive.btnRefresh": "刷新",
  "quantLive.trades": "成交流水",
  "quantLive.unfilled": "未成交明细",
  "quantLive.fillBasis": "成交口径",
  "quantLive.noStrategy": "未发现策略。请在 user_data/strategies 下添加继承 Strategy 的 .py 文件。",
};

/** 返回安全的翻译函数：优先用真实 i18n，降级时用中文兜底。 */
export function useQuantLiveI18n(): (key: string) => string {
  try {
    const { t } = useI18n();  // 真实应用有 i18n 插件 | Real app has the i18n plugin
    return (key: string) => {
      const translated = t(key);  // 翻译 | Translate
      return typeof translated === "string" && translated && translated !== key ? translated : (FALLBACK[key] ?? key);
    };
  } catch {
    // 无 i18n 环境（如单测）降级中文 | Fallback to Chinese without the plugin
    return (key: string) => FALLBACK[key] ?? key;
  }
}
