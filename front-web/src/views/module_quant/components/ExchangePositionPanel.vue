<!-- 交易所账户快照面板：模拟盘（demo-api.binance.com）/ 实盘（api.binance.com）共用 -->
<template>
  <div class="flex flex-col gap-4 p-4 [&>*]:shrink-0">
    <el-alert
      type="info"
      show-icon
      :closable="false"
      :title="tLive('quantLive.exSnapshotTitle', { label })"
      :description="description"
    />

    <el-card shadow="never">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="font-semibold">{{ tLive('quantLive.exAccountTitle', { label, host: env === "paper" ? "demo-api.binance.com" : "api.binance.com" }) }}</span>
          <div class="flex items-center gap-2">
            <el-select v-model="keyId" :placeholder="tLive('quantLive.phAutoKey')" clearable style="width: 220px" size="small">
              <el-option v-for="key in keyOptions" :key="key.id" :label="`${key.name}（#${key.id}）`" :value="key.id" />
            </el-select>
            <el-button type="primary" size="small" :loading="loading" @click="fetchSnapshot">{{ tLive('quantLive.btnRefreshSnapshot') }}</el-button>
          </div>
        </div>
      </template>

      <el-alert v-if="error" type="error" show-icon :closable="false" :title="error" class="mb-3">
        <template #default>
          <el-button
            v-if="missingKey"
            link
            type="primary"
            size="small"
            class="ml-1"
            @click="goConfigureKey"
          >
            {{ tLive('quantLive.btnConfigureKey') }}
          </el-button>
        </template>
      </el-alert>
      <el-alert v-for="item in snapshot?.warnings ?? []" :key="item" type="warning" show-icon :closable="false" :title="item" class="mb-3" />

      <el-row :gutter="12" class="mb-4">
        <el-col :span="6">
          <el-statistic :title="tLive('quantLive.statUnrealizedPnl')" :value="snapshot?.total_unrealized_pnl ?? 0" :precision="4">
            <template #suffix>
              <span :class="pnlClass(snapshot?.total_unrealized_pnl ?? 0)">USDT</span>
            </template>
          </el-statistic>
        </el-col>
        <el-col :span="6">
          <el-statistic :title="tLive('quantLive.statPositionCount')" :value="snapshot?.positions.length ?? 0" />
        </el-col>
        <el-col :span="6">
          <el-statistic :title="tLive('quantLive.statAssetCount')" :value="snapshot?.balances.length ?? 0" />
        </el-col>
        <el-col :span="6">
          <div class="text-xs text-gray-500">{{ tLive('quantLive.statFetchedAt') }}</div>
          <div class="text-sm">{{ snapshot?.fetched_at ?? "-" }}</div>
        </el-col>
      </el-row>

      <div class="mb-2 font-semibold">{{ tLive('quantLive.sectionPositions') }}</div>
      <el-table :data="snapshot?.positions ?? []" v-loading="loading" border stripe size="small">
        <el-table-column prop="symbol" :label="tLive('quantLive.colContract')" min-width="120" />
        <el-table-column :label="tLive('quantLive.colDirection')" width="80">
          <template #default="{ row }">
            <el-tag :type="row.side === 'long' ? 'danger' : 'success'" size="small">
              {{ row.side === "long" ? tLive('quantLive.sideLong') : tLive('quantLive.sideShort') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="qty" :label="tLive('quantLive.colQty')" width="110" />
        <el-table-column prop="entry_price" :label="tLive('quantLive.colEntryPrice')" width="120" />
        <el-table-column prop="mark_price" :label="tLive('quantLive.colMarkPrice')" width="120" />
        <el-table-column :label="tLive('quantLive.colUnrealizedPnl')" width="130">
          <template #default="{ row }">
            <span :class="pnlClass(row.unrealized_pnl)">{{ row.unrealized_pnl }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="leverage" :label="tLive('quantLive.colLeverage')" width="80" />
        <el-table-column prop="liquidation_price" :label="tLive('quantLive.colLiquidationPrice')" width="120" />
        <el-table-column prop="margin" :label="tLive('quantLive.colMargin')" width="120" />
        <el-table-column :label="tLive('quantLive.colActions')" width="90" fixed="right">
          <template #default="{ row }">
            <el-button
              v-hasPerm="['module_quant:position:update']"
              link
              type="danger"
              size="small"
              :loading="closingSymbol === row.symbol"
              @click="handleClosePosition(row as ExchangePosition)"
            >
              {{ tLive('quantLive.btnClosePosition') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="mt-4 mb-2 font-semibold">{{ tLive('quantLive.sectionBalances') }}</div>
      <el-table :data="snapshot?.balances ?? []" v-loading="loading" border stripe size="small">
        <el-table-column prop="asset" :label="tLive('quantLive.colAsset')" width="120" />
        <el-table-column prop="free" :label="tLive('quantLive.colAvailable')" min-width="120" />
        <el-table-column prop="locked" :label="tLive('quantLive.colLocked')" min-width="120" />
        <el-table-column prop="total" :label="tLive('quantLive.colTotal')" min-width="120" />
      </el-table>

      <div v-if="snapshot" class="mt-3 text-xs text-gray-500">
        {{ tLive('quantLive.snapshotSource', { baseUrl: snapshot.base_url, keyName: snapshot.key_name, keyId: snapshot.key_id }) }}
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useQuantLiveI18n } from "./useQuantLiveI18n.ts";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { createAccountApi, type ExchangeAccountSnapshot, type ExchangeKey, type ExchangePosition } from "@api/module_quant/account.ts";
import { isMissingExchangeKeyError, resolveKeyConfigTarget } from "./positionKeyGuard.ts";
import { filterKeysForEnv } from "./positionKeyFilter.ts";

const props = defineProps<{
  /** 环境：paper-模拟盘（demo-api.binance.com），live-实盘（api.binance.com） */
  env: "paper" | "live";
  /** 接口前缀，如 /quant */
  apiPath: string;
  /** 显示名称，如 模拟盘 / 实盘 */
  label: string;
}>();

const api = createAccountApi(props.apiPath);
const router = useRouter();
const tLive = useQuantLiveI18n();

const snapshot = ref<ExchangeAccountSnapshot | null>(null);
const keyOptions = ref<ExchangeKey[]>([]);
const keyId = ref<number | undefined>(undefined);
const loading = ref(false);
const error = ref("");
const closingSymbol = ref<string | null>(null);

const description = computed(() =>
  props.env === "paper" ? tLive("quantLive.descPaperSnapshot") : tLive("quantLive.descLiveSnapshot"),
);

/** 涨红跌绿：正盈亏红色、负盈亏绿色 */
const pnlClass = (value: number) => (value > 0 ? "text-red-500" : value < 0 ? "text-green-500" : "");

/** 当前错误是否为“尚未配置交易所密钥”，决定是否展示「去配置 API Key」按钮 */
const missingKey = computed(() => isMissingExchangeKeyError(error.value));

/** 跳转密钥配置页（兼容新旧两套菜单，缺失时回退到账户管理路径） */
const goConfigureKey = () => {
  void router.push(resolveKeyConfigTarget((name) => router.hasRoute(name)));
};

const fetchSnapshot = async () => {
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.exchangePositions(props.env, keyId.value);
    snapshot.value = data?.data ?? null;
    if (!snapshot.value) error.value = tLive("quantLive.errNoSnapshot");
  } catch (e: unknown) {
    snapshot.value = null;
    // 拦截器可能 reject 响应对象（业务错误在 e.data.msg）或 Error（文案在 e.message）
    // The interceptor may reject either the response envelope (msg at e.data.msg) or an Error (e.message).
    const raw = e as { data?: { msg?: string }; msg?: string; message?: string };
    error.value = raw?.data?.msg || raw?.msg || raw?.message || tLive("quantLive.errFetchFailed");
  } finally {
    loading.value = false;
  }
};

/**
 * 逐行平仓（真实资金，强制二次确认）。
 * 服务端会重读交易所真实持仓并按 reduceOnly 市价平仓，页面数量仅作展示。
 */
const handleClosePosition = async (row: { symbol: string; side: "long" | "short"; qty: number }) => {
  const isLive = props.env === "live";
  const labelText = `${row.symbol} ${row.side === "long" ? tLive("quantLive.sideLong") : tLive("quantLive.sideShort")} ${row.qty}`;
  try {
    await ElMessageBox.confirm(
      isLive ? tLive("quantLive.confirmCloseLiveMsg", { labelText }) : tLive("quantLive.confirmClosePaperMsg", { labelText }),
      isLive ? tLive("quantLive.confirmCloseLiveTitle") : tLive("quantLive.confirmClosePaperTitle"),
      { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmFlatten"), cancelButtonText: tLive("quantLive.btnCancel"), confirmButtonClass: "el-button--danger" },
    );
  } catch {
    return;
  }
  closingSymbol.value = row.symbol;
  try {
    const payload = {
      env: props.env,
      symbol: row.symbol,
      side: row.side,
      // 显式指定当前下拉框选中的密钥，避免自动挑选与页面展示不一致
      key_id: keyId.value,
    };
    const { data } = await api.closeExchangePosition(payload);
    const closed = data?.data?.closed ?? 0;
    if (closed > 0) {
      ElMessage.success(tLive("quantLive.msgClosedPositions", { symbol: row.symbol, closed }));
    } else {
      ElMessage.info(data?.data?.message || tLive("quantLive.msgNoPositions"));
    }
    await fetchSnapshot();
  } catch (e: unknown) {
    const raw = e as { data?: { msg?: string }; msg?: string; message?: string };
    ElMessage.error(raw?.data?.msg || raw?.msg || raw?.message || tLive("quantLive.msgCloseFailed"));
  } finally {
    closingSymbol.value = null;
  }
};

const fetchKeys = async () => {
  try {
    // 用快照专用端点：web3 页也能列出「账户管理 → 币安」添加的 binance 密钥。
    // 端点已按 env 与完整性过滤，前端不再重复过滤（filterKeysForEnv 仅作兜底）。
    const { data } = await api.snapshotKeys(props.env);
    keyOptions.value = filterKeysForEnv(data?.data, props.env);
  } catch {
    keyOptions.value = [];
  }
};

onMounted(async () => {
  await fetchKeys();
  await fetchSnapshot();
});
</script>
