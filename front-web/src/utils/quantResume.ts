/**
 * 量化数据下载断点续传工具。
 *
 * 水位数据来自 GET /api/v1/quant/data/watermark；页面用它展示
 * 「已下载至 X（N 根）」，下载期间轮询以反映已下载根数的增长。
 */

/** 下载水位（与后端 watermark 端点响应字段一致）。 */
export interface QuantWatermark {
  /** 交易对 */
  symbol: string;
  /** K 线周期 */
  interval: string;
  /** 已下载覆盖到的日期；空字符串表示尚无下载记录 */
  watermark_date: string;
  /** 数据集已累计的根数 */
  row_count: number;
}

/** 格式化水位展示文案；无水位时回退为空态提示。 */
export const formatWatermarkText = (watermark: QuantWatermark | null | undefined): string => {
  if (!watermark?.watermark_date) return "暂无下载记录";
  return `已下载至 ${watermark.watermark_date}（${watermark.row_count} 根）`;
};
