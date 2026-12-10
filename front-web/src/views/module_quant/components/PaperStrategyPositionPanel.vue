<!-- 模拟盘策略虚拟账本持仓（审计 U7）：直接读策略实例账本快照，无需另配 demo 密钥 -->
<template>
  <el-card shadow="never">
    <template #header>
      <div class="flex items-center justify-between">
        <span class="font-semibold">{{ tLive('quantLive.paperLedgerTitle') }}</span>
        <el-button link type="primary" :loading="loading" @click="load">{{ tLive('quantLive.btnRefresh') }}</el-button>
      </div>
    </template>
    <div class="text-xs text-gray-500 mb-2">
      {{ tLive('quantLive.paperLedgerTip') }}
    </div>
    <el-table :data="rows" border stripe size="small" max-height="300" v-loading="loading">
      <el-table-column prop="name" :label="tLive('quantLive.colInstance')" min-width="140" />
      <el-table-column prop="symbol" :label="tLive('quantLive.colSymbol')" width="120" />
      <el-table-column :label="tLive('quantLive.paperColLong')" width="120">
        <template #default="{ row }">{{ row.long_qty.toFixed(4) }}</template>
      </el-table-column>
      <el-table-column :label="tLive('quantLive.paperColShort')" width="120">
        <template #default="{ row }">{{ row.short_qty.toFixed(4) }}</template>
      </el-table-column>
      <el-table-column :label="tLive('quantLive.colEquity')" width="120">
        <template #default="{ row }">{{ row.equity.toFixed(2) }}</template>
      </el-table-column>
      <el-table-column :label="tLive('quantLive.detailRealizedPnl')" width="120">
        <template #default="{ row }">{{ row.realized_pnl.toFixed(2) }}</template>
      </el-table-column>
    </el-table>
    <div v-if="!rows.length && !loading" class="text-xs text-gray-400 mt-2">{{ tLive('quantLive.paperNoPositions') }}</div>
  </el-card>
</template>

<script setup lang="ts">
import { ref } from "vue";
import QuantLiveAPI from "@api/module_quant/live.ts";
import { collectPaperPositions, type PaperPositionView } from "./paperStrategyPositions.ts";
import { useQuantLiveI18n } from "./useQuantLiveI18n.ts";

const tLive = useQuantLiveI18n();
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
