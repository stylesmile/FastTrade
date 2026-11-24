<!-- 添加自选股弹窗：市场 Tab + 搜索 + 热门标的 + 选择确认（对齐 QuantDinger 参考交互） -->
<template>
  <el-dialog :model-value="visible" title="添加自选股" width="640px" :close-on-click-modal="!saving" @close="close" @update:model-value="closeOnMask">
    <el-tabs v-model="market" @tab-change="loadHot">
      <el-tab-pane v-for="item in MARKET_OPTIONS" :key="item.value" :label="item.label" :name="item.value" :disabled="saving" />
    </el-tabs>

    <p class="text-xs text-gray-400 mb-3">搜索或输入标的代码（如：AAPL、BTC/USDT、EUR/USD），或从下方热门标的中选择</p>

    <el-input
      v-model="keyword"
      :disabled="saving"
      placeholder="搜索或输入标的代码（如：AAPL、BTC/USDT、EUR/USD）"
      clearable
      @keyup.enter="search"
    >
      <template #append>
        <el-button :loading="loading" @click="search">搜索</el-button>
      </template>
    </el-input>

    <div class="watchlist-results" v-loading="loading">
      <div class="text-xs text-gray-500 mb-2 mt-3">{{ keyword.trim() ? "搜索结果" : "热门标的" }}</div>
      <el-empty v-if="!loading && rows.length === 0" :description="keyword.trim() ? '未找到匹配标的' : '暂无热门标的'" :image-size="60" />
      <button
        v-for="row in rows"
        :key="`${row.market}:${row.symbol}`"
        type="button"
        class="watchlist-result"
        :class="{ selected: selected && selected.symbol === row.symbol && selected.market === row.market }"
        :disabled="saving || alreadyAdded(row)"
        @click="select(row)"
      >
        <span class="watchlist-result-main">
          <strong>{{ row.symbol }}</strong>
          <span>{{ row.name }}</span>
        </span>
        <el-tag v-if="alreadyAdded(row)" size="small" type="info">已添加</el-tag>
        <el-icon v-else-if="selected && selected.symbol === row.symbol && selected.market === row.market" color="var(--el-color-primary)"><CircleCheck /></el-icon>
      </button>
    </div>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!selected || (selected && alreadyAdded(selected))" @click="save">确定</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { CircleCheck } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { MarketAPI, MARKET_OPTIONS, type MarketKey, type MarketSymbol, type WatchlistItem } from "@api/module_market/index.ts";

const props = defineProps<{
  /** 弹窗可见性 */
  visible: boolean;
  /** 已有自选股（用于「已添加」置灰） */
  watchlist: WatchlistItem[];
  /** 打开时默认选中的市场 */
  initialMarket?: MarketKey;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "added", item: MarketSymbol): void;
}>();

const market = ref<MarketKey>("crypto");
const keyword = ref("");
const rows = ref<MarketSymbol[]>([]);
const selected = ref<MarketSymbol | null>(null);
const loading = ref(false);
const saving = ref(false);

/** 判断标的是否已在自选股里 */
const alreadyAdded = (item: MarketSymbol) => props.watchlist.some((row) => row.market === item.market && row.symbol === item.symbol);

/** 加载当前市场的热门标的（函数声明，供上方 immediate watch 调用而不触发 TDZ） */
async function loadHot() {
  keyword.value = "";
  selected.value = null;
  loading.value = true;
  try {
    const { data } = await MarketAPI.hotSymbols(market.value, 10);
    rows.value = data?.data ?? [];
  } catch {
    rows.value = [];
  } finally {
    loading.value = false;
  }
}

/** 打开时重置状态并加载热门标的（immediate：挂载时 visible 已为 true 的场景也要初始化） */
watch(
  () => props.visible,
  (visible) => {
    if (!visible) return;
    market.value = props.initialMarket && MARKET_OPTIONS.some((o) => o.value === props.initialMarket) ? props.initialMarket : "crypto";
    keyword.value = "";
    selected.value = null;
    rows.value = [];
    loadHot();
  },
  { immediate: true },
);

/** 按关键词搜索标的 */
const search = async () => {
  selected.value = null;
  const kw = keyword.value.trim();
  loading.value = true;
  try {
    const { data } = kw ? await MarketAPI.searchSymbols(market.value, kw, 20) : await MarketAPI.hotSymbols(market.value, 10);
    rows.value = data?.data ?? [];
  } catch {
    rows.value = [];
  } finally {
    loading.value = false;
  }
};

/** 选中一条标的 */
const select = (row: MarketSymbol) => {
  if (alreadyAdded(row)) return;
  selected.value = row;
};

/** 确认添加 */
const save = async () => {
  if (!selected.value || alreadyAdded(selected.value) || saving.value) return;
  saving.value = true;
  try {
    await MarketAPI.addWatchlist({ market: selected.value.market, symbol: selected.value.symbol, name: selected.value.name });
    ElMessage.success("添加成功");
    emit("added", selected.value);
    saving.value = false; // 先解除保存中状态，否则 close() 的 saving 守卫会拦截关闭
    close();
  } catch {
    ElMessage.error("添加失败，请稍后重试");
  } finally {
    saving.value = false;
  }
};

const close = () => {
  if (saving.value) return;
  emit("close");
};

const closeOnMask = (value: boolean) => {
  if (!value) close();
};
</script>

<style scoped lang="scss">
.watchlist-results {
  min-height: 180px;
  max-height: 330px;
  overflow-y: auto;
}

.watchlist-result {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 12px;
  margin: 6px 0;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: transparent;
  color: inherit;
  text-align: start;
  cursor: pointer;

  &.selected {
    border-color: var(--el-color-primary);
    outline: 2px solid var(--el-color-primary);
    outline-offset: -2px;
  }

  &:disabled {
    cursor: default;
    opacity: 0.6;
  }
}

.watchlist-result-main {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;

  span {
    color: var(--el-text-color-secondary);
    font-size: 12px;
    overflow-wrap: anywhere;
  }
}
</style>
