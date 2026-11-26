<!-- 模拟盘策略虚拟账本持仓（审计 U7）：直接读策略实例账本快照，无需另配 demo 密钥 -->
<template>
  <el-card shadow="never">
    <template #header>
      <div class="flex items-center justify-between">
        <span class="font-semibold">策略虚拟账本持仓</span>
        <el-button link type="primary" :loading="loading" @click="load">刷新</el-button>
      </div>
    </template>
    <div class="text-xs text-gray-500 mb-2">
      以下为模拟盘策略自身账本（本地虚拟撮合）的持仓，与下方 demo 交易所账户快照不同源、不代表同一账户。
    </div>
    <el-table :data="rows" border stripe size="small" max-height="300" v-loading="loading">
      <el-table-column prop="name" label="实例" min-width="140" />
      <el-table-column prop="symbol" label="交易对" width="120" />
      <el-table-column label="多头" width="120">
        <template #default="{ row }">{{ row.long_qty.toFixed(4) }}</template>
      </el-table-column>
      <el-table-column label="空头" width="120">
        <template #default="{ row }">{{ row.short_qty.toFixed(4) }}</template>
      </el-table-column>
      <el-table-column label="净值" width="120">
        <template #default="{ row }">{{ row.equity.toFixed(2) }}</template>
      </el-table-column>
      <el-table-column label="已实现盈亏" width="120">
        <template #default="{ row }">{{ row.realized_pnl.toFixed(2) }}</template>
      </el-table-column>
    </el-table>
    <div v-if="!rows.length && !loading" class="text-xs text-gray-400 mt-2">当前没有持仓中的模拟盘策略实例。</div>
  </el-card>
</template>

<script setup lang="ts">
import { ref } from "vue";
import QuantLiveAPI from "@api/module_quant/live.ts";
import { collectPaperPositions, type PaperPositionView } from "./paperStrategyPositions.ts";

const rows = ref<PaperPositionView[]>([]);
const loading = ref(false);

const load = async () => {
  loading.value = true;
  try {
    const { data: res } = await QuantLiveAPI.list("paper", 500);
    rows.value = collectPaperPositions(res?.data as Parameters<typeof collectPaperPositions>[0]);
  } finally {
    loading.value = false;
  }
};

defineExpose({ load });

// 首次加载
void load();
</script>
