<!-- 实时策略通用面板：模拟盘/实盘共用，仅 mode 与风险提示不同 -->
<template>
  <!-- 卡片统一 shrink-0：避免布局 flex 链压扁卡片导致内容裁切 -->
  <div class="flex flex-col gap-4 p-4 [&>*]:shrink-0">
    <el-alert
      v-if="mode === 'live'"
      type="warning"
      show-icon
      :closable="false"
      :title="tLive('quantLive.riskTitle')"
      :description="tLive('quantLive.riskDesc')"
    />

    <el-card shadow="never">
      <template #header>
        <div class="flex items-center justify-between">
          <span class="font-semibold">{{ mode === 'paper' ? tLive('quantLive.createPaper') : tLive('quantLive.createLive') }}</span>
          <span class="text-xs text-gray-500">{{ tLive('quantLive.formSubtitle') }}</span>
        </div>
      </template>
      <el-form :model="form" label-width="96px" inline>
        <el-form-item :label="tLive('quantLive.colNameInstance')">
          <!-- 用自动补全而非 el-select allow-create：用户直接键入新名称时 v-model 立即生效，
               否则文字只停留在输入框（filter 文本），点创建会被必填校验拦下 -->
          <el-autocomplete
            v-model="form.name"
            :fetch-suggestions="queryExistingNames"
            :placeholder="tLive('quantLive.phNameInstance')"
            clearable
            style="width: 200px"
          />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colStrategy')">
          <el-select v-model="form.strategy_name" filterable :placeholder="tLive('quantLive.phSelectStrategy')" style="width: 200px">
            <el-option v-for="item in strategies" :key="item.name" :label="`${item.name} (${item.mode})`" :value="item.name" />
          </el-select>
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colSymbol')">
          <el-input v-model="form.symbol" placeholder="BTC/USDT" style="width: 130px" />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colInterval')">
          <el-select v-model="form.interval" style="width: 90px">
            <el-option v-for="i in intervals" :key="i" :label="i" :value="i" />
          </el-select>
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colInitialCash')">
          <el-input-number v-model="form.initial_cash" :min="1" :step="1000" style="width: 140px" />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colFeeRate')">
          <el-input-number v-model="form.fee_rate" :min="0" :max="0.1" :step="0.0001" :precision="4" style="width: 130px" />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colSlippage')">
          <el-input-number v-model="form.slippage" :min="0" :max="0.1" :step="0.0001" :precision="4" style="width: 130px" />
          <span class="ml-2 text-xs text-gray-500">{{ tLive('quantLive.tipSlippageZero') }}</span>
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colLeverage')">
          <el-input-number
            v-model="form.leverage"
            :min="1"
            :max="125"
            :step="1"
            :precision="0"
            :disabled="mode === 'live' && !form.dry_run"
            style="width: 110px"
          />
          <span class="ml-2 text-xs text-gray-500">
            {{ mode === 'live' && !form.dry_run ? tLive('quantLive.tipLeverageSpotFixed') : (form.leverage ?? 1) > 1 ? tLive('quantLive.tipLeverageMargin') : tLive('quantLive.tipLeverageSpotFull') }}
          </span>
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colShort')">
          <el-switch v-model="form.allow_short" />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colRemark')">
          <el-input v-model="form.description" :placeholder="tLive('quantLive.phRemarkOptional')" style="width: 200px" />
        </el-form-item>
        <el-form-item v-if="mode === 'live'" label="dry-run">
          <el-switch v-model="form.dry_run" />
          <span class="ml-2 text-xs text-gray-500">{{ form.dry_run ? tLive('quantLive.tipDryRunSim') : tLive('quantLive.natureReal') }}</span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="creating" @click="handleCreate">{{ tLive('quantLive.btnCreate') }}</el-button>
        </el-form-item>
      </el-form>
      <el-collapse v-if="mode === 'live'" class="mt-1">
        <el-collapse-item :title="tLive('quantLive.riskCollapseTitle')" name="risk">
          <el-form :model="form" label-width="110px" inline>
            <el-form-item :label="tLive('quantLive.colMaxDailyLoss')">
              <el-input-number v-model="form.max_daily_loss" :min="0" :step="100" style="width: 150px" />
              <span class="ml-2 text-xs text-gray-500">{{ tLive('quantLive.tipMaxDailyLoss') }}</span>
            </el-form-item>
            <el-form-item :label="tLive('quantLive.colMaxPositionNotional')">
              <el-input-number v-model="form.max_position_notional" :min="0" :step="1000" style="width: 150px" />
            </el-form-item>
            <el-form-item :label="tLive('quantLive.colMaxOrderNotional')">
              <el-input-number v-model="form.max_order_notional" :min="0" :step="1000" style="width: 150px" />
            </el-form-item>
          </el-form>
        </el-collapse-item>
      </el-collapse>
      <div v-if="mode === 'live' && !form.dry_run" class="grid grid-cols-1 md:grid-cols-2 gap-3 mt-1">
        <el-form-item :label="tLive('quantLive.colKeySource')">
          <el-select v-model="form.key_id" clearable :placeholder="tLive('quantLive.phKeySource')" style="width: 100%">
            <el-option v-for="k in keyOptions" :key="k.id" :label="k.name" :value="k.id" />
          </el-select>
          <span class="text-xs text-gray-400">{{ tLive('quantLive.tipKeySource') }}</span>
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="form.api_key" type="password" show-password :placeholder="tLive('quantLive.phApiSecretOnly')" />
        </el-form-item>
        <el-form-item label="API Secret">
          <el-input v-model="form.api_secret" type="password" show-password :placeholder="tLive('quantLive.phApiSecretOnly')" />
        </el-form-item>
      </div>
      <div v-if="strategies.length === 0" class="text-xs text-orange-500">
        {{ tLive('quantLive.noStrategy') }}
      </div>
    </el-card>

    <el-card shadow="never">
      <template #header>
        <div class="flex items-center justify-between">
          <span class="font-semibold">{{ mode === 'paper' ? tLive('quantLive.listPaper') : tLive('quantLive.listLive') }}</span>
          <el-button link type="primary" @click="fetchList">{{ tLive('quantLive.btnRefresh') }}</el-button>
        </div>
      </template>
      <el-table :data="items" v-loading="listLoading" border stripe size="small">
        <el-table-column prop="id" label="ID" width="64" />
        <el-table-column prop="name" :label="tLive('quantLive.colName')" min-width="150" />
        <el-table-column prop="strategy_name" :label="tLive('quantLive.colStrategy')" width="150" />
        <el-table-column prop="symbol" :label="tLive('quantLive.colSymbol')" width="100" />
        <el-table-column prop="interval" :label="tLive('quantLive.colInterval')" width="70" />
        <el-table-column :label="tLive('quantLive.colMode')" width="110">
          <template #default="{ row }">
            <div>{{ row.mode === 'live' ? tLive('quantLive.modeLive') : tLive('quantLive.modePaper') }}</div>
            <div class="text-xs" :class="row.mode === 'live' && row.dry_run === false ? 'text-red-500' : 'text-gray-500'">
              {{ modeNatureText(row) }}
            </div>
          </template>
        </el-table-column>
        <el-table-column :label="tLive('quantLive.colLeverage')" width="70">
          <template #default="{ row }">{{ formatLeverage(row.leverage) }}</template>
        </el-table-column>
        <el-table-column :label="tLive('quantLive.colEquity')" width="150">
          <template #default="{ row }">
            <template v-if="row.account">
              <div>{{ formatAmount(row.account.equity) }}</div>
              <div :class="row.account.equity >= row.account.initial_cash ? 'text-red-600' : 'text-green-600'" class="text-xs">
                {{ formatPercent(row.account.equity / row.account.initial_cash - 1) }}
              </div>
            </template>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column :label="tLive('quantLive.colStatus')" width="90">
          <template #default="{ row }">
            <span :class="statusClass(row.status)">{{ statusText(row.status) }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="tLive('quantLive.colCreated')" width="160">
          <template #default="{ row }">
            <!-- 实例建立时间，用于核对策略是何时开始验证的；空值回退为「-」 -->
            <span>{{ formatDateTime(row.created_time) }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="tLive('quantLive.colLastRun')" width="160">
          <template #default="{ row }">
            <!-- 优先展示最近一次 tick（含盘中风控心跳），last_tick_time 只记录信号周期 -->
            <div>{{ row.last_result?.tick_time || row.last_tick_time || '-' }}</div>
            <!-- 错误原因用可点击的弹出层而非 title：移动端/触屏无 hover，title 等于看不到 -->
            <el-popover v-if="row.last_error" placement="left" trigger="click" :width="360">
              <template #reference>
                <span class="text-xs text-red-500 cursor-pointer underline">{{ tLive('quantLive.colErrorHint') }}</span>
              </template>
              <div class="text-xs break-all whitespace-pre-wrap">{{ row.last_error }}</div>
            </el-popover>
          </template>
        </el-table-column>
        <el-table-column :label="tLive('quantLive.colActions')" width="260" fixed="right">
          <template #default="{ row }">
            <span v-hasPerm="needsRealPerm(row) ? ['module_quant:live:real'] : []" style="display: contents">
              <el-button
                v-hasPerm="perm('start')"
                link
                type="primary"
                :disabled="row.status === 1 || needsRealPerm(row)"
                :title="needsRealPerm(row) ? tLive('quantLive.realPermTip') : ''"
                @click="handleStart(row)"
              >
                {{ tLive('quantLive.btnStart') }}
              </el-button>
            </span>
            <el-button
              v-hasPerm="perm('start')"
              link
              type="warning"
              :disabled="row.status === 0"
              @click="handleStop(row)"
            >
              {{ tLive('quantLive.btnStop') }}
            </el-button>
            <span v-hasPerm="needsRealPerm(row) ? ['module_quant:live:real'] : []" style="display: contents">
              <el-button
                v-hasPerm="perm('run')"
                link
                type="success"
                :loading="tickingId === row.id"
                :disabled="needsRealPerm(row)"
                :title="needsRealPerm(row) ? tLive('quantLive.realPermTip') : ''"
                @click="handleTick(row)"
              >
                {{ tLive('quantLive.btnRunOnce') }}
              </el-button>
            </span>
            <el-button link @click="handleSelect(row)">{{ tLive('quantLive.btnDetail') }}</el-button>
            <el-button
              v-hasPerm="perm('update')"
              link
              type="primary"
              @click="handleEdit(row)"
            >
              {{ tLive('quantLive.btnEdit') }}
            </el-button>
            <span v-hasPerm="needsRealPerm(row) ? ['module_quant:live:real'] : []" style="display: contents">
              <el-button
                v-hasPerm="perm('update')"
                link
                type="danger"
                :disabled="needsRealPerm(row)"
                :title="needsRealPerm(row) ? tLive('quantLive.realPermTip') : ''"
                @click="handleFlatten(row)"
              >
                {{ tLive('quantLive.btnFlatten') }}
              </el-button>
            </span>
            <el-button
              v-hasPerm="perm('update')"
              link
              type="warning"
              @click="handleResetRisk(row)"
            >
              {{ tLive('quantLive.btnResetRisk') }}
            </el-button>
            <el-button v-hasPerm="perm('delete')" link type="danger" @click="handleDelete(row)">{{ tLive('quantLive.btnDelete') }}</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card v-if="current" ref="detailCardRef" shadow="never">      <template #header>
        <div class="flex items-center justify-between">
          <span class="font-semibold">{{ tLive('quantLive.detailTitle', { name: current.name }) }}</span>
          <el-button link @click="closeDetail">{{ tLive('quantLive.btnClose') }}</el-button>
        </div>
      </template>
      <div class="flex items-center gap-3 mb-3 text-xs">
        <span class="text-gray-500">{{ tLive('quantLive.colMode') }}：</span>
        <span>{{ current.mode === 'live' ? tLive('quantLive.modeLive') : tLive('quantLive.modePaper') }}</span>
        <span class="text-gray-500">{{ tLive('quantLive.colNature') }}：</span>
        <span :class="current.mode === 'live' && current.dry_run === false ? 'text-red-500' : 'text-gray-600'">
          {{ modeNatureText(current) }}{{ current.has_api_key ? tLive('quantLive.detailApiKeyConfigured') : '' }}
        </span>
      </div>
      <div class="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4" v-if="current.account">
        <div class="border rounded p-3">
          <div class="text-xs text-gray-500">{{ tLive('quantLive.detailEquity') }}</div>
          <div class="text-lg font-semibold">{{ formatAmount(current.account.equity) }}</div>
        </div>
        <div class="border rounded p-3">
          <div class="text-xs text-gray-500">{{ tLive('quantLive.detailCash') }}</div>
          <div class="text-lg font-semibold">{{ formatAmount(current.account.cash) }}</div>
        </div>
        <div class="border rounded p-3">
          <div class="text-xs text-gray-500">{{ tLive('quantLive.detailLongShort') }}</div>
          <div class="text-lg font-semibold">{{ formatQty(current.account.long_qty) }} / {{ formatQty(current.account.short_qty) }}</div>
        </div>
        <div class="border rounded p-3">
          <div class="text-xs text-gray-500">{{ tLive('quantLive.detailRealizedPnl') }}</div>
          <div class="text-lg font-semibold">{{ formatAmount(current.account.realized_pnl) }}</div>
        </div>
        <div class="border rounded p-3">
          <div class="text-xs text-gray-500">{{ tLive('quantLive.detailCreated') }}</div>
          <div class="text-sm font-semibold">{{ formatDateTime(current.created_time) }}</div>
        </div>
      </div>
      <div v-if="current.last_result" class="mb-4">
        <div class="text-xs text-gray-500 mb-1">
          {{ tLive('quantLive.detailLastTick', { price: current.last_result.price, equity: current.last_result.equity, leverage: formatLeverage(current.last_result.leverage ?? current.leverage) }) }}
          <template v-if="(current.last_result.liquidation_price ?? 0) > 0">
            · {{ tLive('quantLive.detailLiquidationPrice', { price: current.last_result.liquidation_price!.toFixed(2) }) }}
          </template>
          · {{ current.last_result.tick_time }}
        </div>
        <pre class="p-2 bg-gray-50 border rounded text-xs overflow-auto max-h-32">{{ (current.last_result.logs || []).join("\n") || tLive('quantLive.detailNoLogs') }}</pre>
        <div v-if="current.last_result.error" class="text-xs text-red-500 mt-1">{{ current.last_result.error }}</div>
        <!-- 未成交明细与成交口径（审计 F5）：后端刻意记录这些透明度信息，此前前端完全不展示 -->
        <div v-if="unfilledRows.length" class="mt-2">
          <div class="text-xs text-orange-600 mb-1">{{ tLive('quantLive.unfilledCount', { count: unfilledRows.length }) }}</div>
          <el-table :data="unfilledRows" border size="small" max-height="140">
            <el-table-column prop="side" :label="tLive('quantLive.colDirection')" width="90" />
            <el-table-column prop="qty" :label="tLive('quantLive.colUnfilledQty')" width="130" />
            <el-table-column prop="reason" :label="tLive('quantLive.colReason')" min-width="160" />
          </el-table>
        </div>
        <div v-if="current.last_result.fill_basis" class="text-xs text-gray-500 mt-1">
          {{ tLive('quantLive.fillBasisPrefix', { basis: fillBasisText(current.last_result.fill_basis) }) }}
        </div>
        <!-- 被拒订单（审计 U6）：策略下单被账本/交易过滤器拒绝时的摘要 -->
        <div v-if="rejectedRows.length" class="text-xs text-red-500 mt-1">
          {{ tLive('quantLive.rejectedOrders', { count: rejectedRows.length, reasons: rejectedRows.join('、') }) }}
        </div>
      </div>
      <div class="flex items-center justify-between mb-1">
        <div class="text-xs text-gray-500">{{ tLive('quantLive.trades') }}{{ tLive('quantLive.tradePageInfo', { page: tradePage + 1, size: tradePageSize }) }}</div>
        <div class="flex items-center gap-1">
          <el-button size="small" :disabled="tradePage === 0" @click="prevTradePage">{{ tLive('quantLive.btnPrevPage') }}</el-button>
          <el-button size="small" :disabled="trades.length < tradePageSize" @click="nextTradePage">{{ tLive('quantLive.btnNextPage') }}</el-button>
        </div>
      </div>
      <el-table :data="trades" border stripe size="small" max-height="300">
        <el-table-column prop="trade_time" :label="tLive('quantLive.colTime')" min-width="170" />
        <el-table-column prop="side" :label="tLive('quantLive.colDirection')" width="100" />
        <el-table-column prop="qty" :label="tLive('quantLive.colQty')" width="120" />
        <el-table-column prop="price" :label="tLive('quantLive.colPrice')" width="110" />
        <el-table-column prop="fee" :label="tLive('quantLive.colFee')" width="100" />
        <el-table-column prop="pnl" :label="tLive('quantLive.colPnl')" width="100" />
        <el-table-column prop="reason" :label="tLive('quantLive.colReason')" min-width="140" />
      </el-table>
    </el-card>

    <!-- 编辑实例（审计 F3）：后端 update 接口此前完全没有前端入口 -->
    <el-dialog v-model="editVisible" :title="tLive('quantLive.dlgEditInstance')" width="520px">
      <el-form :model="editForm" label-width="100px">
        <el-form-item :label="tLive('quantLive.colNameInstance')">
          <el-input v-model="editForm.name" :placeholder="tLive('quantLive.phInstanceName')" />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colFeeRate')">
          <el-input-number v-model="editForm.fee_rate" :min="0" :max="0.1" :step="0.0001" :precision="4" />
        </el-form-item>
        <el-form-item :label="tLive('quantLive.colSlippage')">
          <el-input-number v-model="editForm.slippage" :min="0" :max="0.1" :step="0.0001" :precision="4" />
        </el-form-item>
        <el-form-item v-if="mode === 'live'" label="dry-run">
          <el-switch v-model="editForm.dry_run" />
          <span class="ml-2 text-xs text-gray-500">{{ editForm.dry_run ? tLive('quantLive.tipDryRunSim') : tLive('quantLive.natureReal') }}</span>
        </el-form-item>
        <el-collapse v-if="mode === 'live'" style="width: 100%">
          <el-collapse-item :title="tLive('quantLive.riskCollapseTitle')" name="risk">
            <el-form-item :label="tLive('quantLive.colMaxDailyLoss')">
              <el-input-number v-model="editForm.max_daily_loss" :min="0" :step="100" />
            </el-form-item>
            <el-form-item :label="tLive('quantLive.colMaxPositionNotional')">
              <el-input-number v-model="editForm.max_position_notional" :min="0" :step="1000" />
            </el-form-item>
            <el-form-item :label="tLive('quantLive.colMaxOrderNotional')">
              <el-input-number v-model="editForm.max_order_notional" :min="0" :step="1000" />
            </el-form-item>
          </el-collapse-item>
        </el-collapse>
        <el-form-item :label="tLive('quantLive.colRemark')">
          <el-input v-model="editForm.description" type="textarea" :rows="2" :placeholder="tLive('quantLive.colRemark')" />
        </el-form-item>
        <el-form-item v-if="mode === 'live'" label="API Key">
          <el-input v-model="editForm.api_key" type="password" show-password :placeholder="tLive('quantLive.phLeaveBlank')" />
        </el-form-item>
        <el-form-item v-if="mode === 'live'" label="API Secret">
          <el-input v-model="editForm.api_secret" type="password" show-password :placeholder="tLive('quantLive.phLeaveBlank')" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">{{ tLive('quantLive.btnCancel') }}</el-button>
        <el-button type="primary" :loading="editSaving" @click="handleEditSubmit">{{ tLive('quantLive.btnSave') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import QuantLiveAPI, {
  type QuantLiveStrategyForm,
  type QuantLiveStrategyTable,
  type QuantLiveStrategyUpdateForm,
  type QuantLiveTradeRecord,
} from "@api/module_quant/live.ts";
import { QuantBacktestAPI, type QuantStrategyTable } from "@api/module_quant/backtest.ts";
import { formatDateTime } from "@utils/common";
import { recallDetailId, rememberDetailId } from "./detailPersistence.ts";
import { useQuantLiveI18n } from "./useQuantLiveI18n.ts";

/** 模拟盘/实盘面板文案（审计 U13）：核心标题、风险提示与按钮走 i18n，中英成对。 */
const tLive = useQuantLiveI18n();

const props = defineProps<{ mode: "paper" | "live" }>();

/** 权限码前缀（审计 U1）：模拟盘用 module_quant:paper:*，实盘用 module_quant:live:*。 */
const permPrefix = computed(() => (props.mode === "paper" ? "module_quant:paper" : "module_quant:live"));
const perm = (action: string): string[] => [`${permPrefix.value}:${action}`];

// 与后端 schema.BINANCE_INTERVALS 保持一致（审计 F12）：此前前端硬编码 7 种，
// 用户无法创建 3m/2h/6h 等策略，通过 API 创建的实例也显示不出当前值。
// Kept in sync with backend schema.BINANCE_INTERVALS (audit F12).
const intervals = ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"];
const items = ref<QuantLiveStrategyTable[]>([]);
const strategies = ref<QuantStrategyTable[]>([]);
const listLoading = ref(false);
const creating = ref(false);
const tickingId = ref<number | null>(null);
let pollTimer: number | null = null;  // 自动刷新定时器（审计 F7）| Auto-refresh timer
const current = ref<QuantLiveStrategyTable | null>(null);
const trades = ref<QuantLiveTradeRecord[]>([]);

/** 未成交明细（审计 F5）：后端在 last_result.unfilled 中记录，此前前端不展示。 */
const unfilledRows = computed<Array<Record<string, unknown>>>(() => {
  const rows = current.value?.last_result?.unfilled;
  return Array.isArray(rows) ? (rows as Array<Record<string, unknown>>) : [];
});

/** 被拒订单（审计 U6）：后端 rejected 列表，此前前端完全不展示。 */
const rejectedRows = computed<string[]>(() => {
  const rows = current.value?.last_result?.rejected;
  return Array.isArray(rows) ? rows.filter(Boolean) : [];
});

/** 成交口径文案（审计 F5）。 */
const fillBasisText = (basis?: string): string =>
  ({ next_open: tLive("quantLive.fillBasisNextOpen"), mid_fallback: tLive("quantLive.fillBasisMidFallback") })[basis ?? ""] ?? basis ?? "-";
/** 详情卡片 DOM 引用：详情卡片位于页面底部，打开后需滚动定位，否则用户看不到变化 */
const detailCardRef = ref<{ $el?: HTMLElement } | null>(null);

const form = ref<QuantLiveStrategyForm>({
  name: "",
  mode: props.mode,
  strategy_name: "",
  symbol: "BTC/USDT",
  interval: "1h",
  initial_cash: 10000,
  fee_rate: 0.001,
  slippage: 0,
  leverage: 1,
  allow_short: props.mode === "paper",
  dry_run: true,
  api_key: "",
  api_secret: "",
  key_id: null,
  description: "",
  // 账户级风控限额（L6）：默认 0 表示不启用
  max_daily_loss: 0,
  max_position_notional: 0,
  max_order_notional: 0,
});

/** 密钥表下拉项（审计 L2）：实盘创建时可复用已登记密钥 */
interface KeyOption { id: number; name: string }
const keyOptions = ref<KeyOption[]>([]);
const fetchKeyOptions = async () => {
  if (props.mode !== "live") return;
  try {
    // 动态导入避免在单测环境（部分 mock @utils）加载账户 API 的整条配置链
    const { QuantAccountAPI } = await import("@api/module_quant/account.ts");
    const { data: res } = await QuantAccountAPI.snapshotKeys("live");
    keyOptions.value = (res?.data ?? []).map((k: { id: number; name: string }) => ({ id: k.id, name: k.name }));
  } catch {
    keyOptions.value = [];
  }
};

type LiveRow = Record<string, any>;

/** 已有实例名称（去重、去空），供「实例名称」自动补全候选 */
const existingNames = computed<string[]>(() => {
  const names = items.value.map((it) => String(it.name ?? "")).filter(Boolean);
  return Array.from(new Set(names));
});

/** 名称自动补全候选：按输入过滤已有名称，也允许直接输入不存在的新名称。 */
const queryExistingNames = (queryText: string, callback: (items: Array<{ value: string }>) => void): void => {
  const keyword = String(queryText || "").trim().toLowerCase();
  callback(existingNames.value.filter((name) => !keyword || name.toLowerCase().includes(keyword)).map((value) => ({ value })));
};

const formatPercent = (value: number): string => `${(value * 100).toFixed(2)}%`;
/**
 * 金额格式化：账本快照是 JSON 列且无 schema 约束，早期实例落库时不含后来新增的字段
 * （如 realized_pnl）。直接 .toFixed() 会对 undefined 抛 TypeError 导致详情卡片空白，
 * 因此缺失/非法值统一回退为 0。
 */
const formatAmount = (value?: number | null): string => (Number.isFinite(Number(value)) ? Number(value).toFixed(2) : "0.00");
/** 持仓数量格式化：缺失字段同样回退为 0.0000，避免历史快照渲染报错。 */
const formatQty = (value?: number | null): string => (Number.isFinite(Number(value)) ? Number(value).toFixed(4) : "0.0000");
/** 杠杆文案：1 倍即现货全额。 */
const formatLeverage = (value?: number | null): string => (value && value > 0 ? `${value}x` : "1x");
const statusText = (status: number): string =>
  status === 1 ? tLive("quantLive.statusRunning") : status === 2 ? tLive("quantLive.statusError") : tLive("quantLive.statusStopped");
const statusClass = (status: number): string =>
  status === 1 ? "text-green-600" : status === 2 ? "text-red-500" : "text-gray-500";

const fetchList = async () => {
  listLoading.value = true;
  try {
    const { data: res } = await QuantLiveAPI.list(props.mode);
    items.value = res?.data ?? [];
  } finally {
    listLoading.value = false;
  }
};

const fetchStrategies = async () => {
  const { data: res } = await QuantBacktestAPI.strategies();
  strategies.value = res?.data ?? [];
  if (!form.value.strategy_name) {
    const first = strategies.value.at(0);
    if (first) form.value.strategy_name = first.name;
  }
};

const handleCreate = async () => {
  if (!form.value.name || !form.value.strategy_name || !form.value.symbol) {
    ElMessage.warning(tLive("quantLive.msgFillRequired"));
    return;
  }
  // 创建即开启真实交易时先二次确认，防止误建真单实例（对齐编辑切真单确认风格）
  if (props.mode === "live" && form.value.mode === "live" && form.value.dry_run === false) {
    try {
      await ElMessageBox.confirm(
        tLive("quantLive.confirmCreateRealMsg"),
        tLive("quantLive.confirmCreateRealTitle"),
        { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmCreate"), cancelButtonText: tLive("quantLive.btnCancel") },
      );
    } catch {
      return;
    }
  }
  creating.value = true;
  try {
    // 实盘真实下单走现货撮合，后端会强制 1 倍；这里提前收敛，避免库里存着用不上的杠杆值
    const payload: QuantLiveStrategyForm = {
      ...form.value,
      leverage: props.mode === "live" && !form.value.dry_run ? 1 : (form.value.leverage ?? 1),
    };
    await QuantLiveAPI.create(payload);
    ElMessage.success(tLive("quantLive.msgCreated"));
    await fetchList();
  } finally {
    creating.value = false;
  }
};

/** 实盘真实下单是否需要二次确认：仅 live 且关闭 dry-run 时。 */
const needsRealTradeConfirm = (row: LiveRow): boolean => props.mode === "live" && row.dry_run === false;

/**
 * 真单实例是否需要额外真实交易权限（module_quant:live:real）。
 * 后端 start/tick/flatten 强制校验；无权限时外层 v-hasPerm 会移除整个按钮容器，
 * 这里仅用于给可见按钮附加 tooltip 与按行决定是否套权限门禁（审计 M19）。
 */
const needsRealPerm = (row: LiveRow): boolean => needsRealTradeConfirm(row);

/** 运行性质文案：关闭 dry-run 的 live 实例为真实下单，其余为本地模拟。 */
const modeNatureText = (row: LiveRow): string =>
  row.mode === "live" && row.dry_run === false ? tLive("quantLive.natureReal") : tLive("quantLive.natureSim");

const handleStart = async (row: LiveRow) => {
  if (needsRealTradeConfirm(row)) {
    try {
      await ElMessageBox.confirm(
        tLive("quantLive.confirmStartMsg", { name: row.name, symbol: row.symbol }),
        tLive("quantLive.confirmStartTitle"),
        { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmStart"), cancelButtonText: tLive("quantLive.btnCancel") },
      );
    } catch {
      return;
    }
  }
  await QuantLiveAPI.start(row.id);
  ElMessage.success(tLive("quantLive.msgStarted"));
  await fetchList();
};

const handleStop = async (row: LiveRow) => {
  // 实盘真单实例停止后风控立即失效，敞口裸奔；停止前二次确认（审计 U12/F14）。
  if (needsRealTradeConfirm(row)) {
    try {
      await ElMessageBox.confirm(
        tLive("quantLive.confirmStopMsg", { name: row.name }),
        tLive("quantLive.confirmStopTitle"),
        { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmStop"), cancelButtonText: tLive("quantLive.btnCancel") },
      );
    } catch {
      return;
    }
  }
  await QuantLiveAPI.stop(row.id);
  // 停止后风控随之失效；若后端提示仍有持仓，必须显式告知用户敞口未平
  ElMessage.warning(tLive("quantLive.msgStopped"));
  await fetchList();
};

const handleTick = async (row: LiveRow) => {
  if (needsRealTradeConfirm(row)) {
    try {
      await ElMessageBox.confirm(
        tLive("quantLive.confirmTickMsg", { name: row.name, symbol: row.symbol }),
        tLive("quantLive.confirmTickTitle"),
        { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmOrder"), cancelButtonText: tLive("quantLive.btnCancel") },
      );
    } catch {
      return;
    }
  }
  tickingId.value = row.id;
  try {
    const { data: res } = await QuantLiveAPI.tick(row.id);
    if (res?.data?.error) ElMessage.error(tLive("quantLive.msgRunError", { error: res.data.error }));
    else ElMessage.success(tLive("quantLive.msgRunDone"));
    await fetchList();
    // 运行一次可能产生新成交：只要详情卡片展示的是该实例就刷新流水（审计 U9）。
    if (current.value?.id === row.id) {
      await handleSelect(row);
    }
  } finally {
    tickingId.value = null;
  }
};

/** 关闭详情卡片并清除持久化状态（审计 U10）。 */
const closeDetail = () => {
  current.value = null;  // 清空当前详情 | Clear current detail
  trades.value = [];  // 清空成交流水 | Clear trades
  tradePage.value = 0;  // 重置分页 | Reset pagination
  rememberDetailId(props.mode, null, sessionStorage);  // 清除持久化 | Clear persisted id
};

/** 打开实例详情：请求失败时必须给出可见反馈，否则用户只看到「点击没反应」 */
const handleSelect = async (row: LiveRow) => {
  try {
    const { data: res } = await QuantLiveAPI.detail(row.id);
    // 详情接口异常返回（如实例已删除）时回退到列表行，保证详情卡片仍能打开
    current.value = res?.data ?? items.value.find((item) => item.id === row.id) ?? null;
    rememberDetailId(props.mode, current.value?.id ?? null, sessionStorage);  // 详情状态持久化（审计 U10）
    tradePage.value = 0;  // 打开新详情时回到第一页 | Reset pagination on new detail
    await loadTrades(row.id);
    // 详情卡片在页面底部，打开后滚动到可见区域，避免用户以为「点击没反应」
    await nextTick();
    detailCardRef.value?.$el?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  } catch {
    // 后端未启动/网络异常/权限不足都会走到这里；明确提示而不是静默中断
    ElMessage.error(tLive("quantLive.msgDetailLoadError"));
  }
};

/** 成交流水分页（审计 U8）：无 total 字段，用"满页即可能有下一页"驱动翻页。 */
const tradePage = ref(0);  // 当前页（0 基）| Current page
const tradePageSize = 50;  // 每页条数 | Page size
const loadTrades = async (id: number) => {
  const { data: res } = await QuantLiveAPI.trades(id, tradePageSize, tradePage.value * tradePageSize);
  trades.value = res?.data ?? [];
};
const nextTradePage = async () => {
  tradePage.value += 1;  // 下一页 | Next page
  if (current.value) await loadTrades(current.value.id);
};
const prevTradePage = async () => {
  tradePage.value = Math.max(0, tradePage.value - 1);  // 上一页，不小于 0 | Previous page, floor at 0
  if (current.value) await loadTrades(current.value.id);
};

/* ---------- 编辑实例（审计 F3） ---------- */
const editVisible = ref(false);  // 编辑对话框显隐 | Edit dialog visibility
const editSaving = ref(false);  // 保存中 | Saving flag
const editingId = ref<number | null>(null);  // 正在编辑的实例 ID | Instance id being edited
const editForm = ref<QuantLiveStrategyUpdateForm>({});  // 编辑表单 | Edit form

/** 打开编辑对话框：仅回填可修改字段，密钥留空表示不修改。 */
const handleEdit = (row: LiveRow) => {
  editingId.value = row.id;
  editForm.value = {
    name: row.name,
    fee_rate: row.fee_rate,
    slippage: row.slippage,
    dry_run: row.dry_run,
    description: row.description ?? "",
    api_key: "",
    api_secret: "",
    max_daily_loss: row.max_daily_loss ?? 0,
    max_position_notional: row.max_position_notional ?? 0,
    max_order_notional: row.max_order_notional ?? 0,
  };
  editVisible.value = true;
};

/** 保存编辑：关闭 dry-run 需二次确认（等价于把实例切到真实交易）。 */
const handleEditSubmit = async () => {
  if (editingId.value == null) return;
  const target = items.value.find((item) => item.id === editingId.value);
  const turningReal = props.mode === "live" && target?.dry_run !== false && editForm.value.dry_run === false;
  if (turningReal) {
    try {
      await ElMessageBox.confirm(
        tLive("quantLive.confirmEditRealMsg"),
        tLive("quantLive.confirmEditRealTitle"),
        { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmSwitch"), cancelButtonText: tLive("quantLive.btnCancel") },
      );
    } catch {
      return;
    }
  }
  editSaving.value = true;
  try {
    // 密钥留空时不提交该字段，避免后端把空串当作"清空密钥"
    const payload: QuantLiveStrategyUpdateForm = { ...editForm.value };
    if (!payload.api_key) delete payload.api_key;
    if (!payload.api_secret) delete payload.api_secret;
    // 切换为真实交易需显式确认（审计 M21），后端会校验该标记
    if (turningReal) payload.confirm_real_trading = true;
    await QuantLiveAPI.update(editingId.value, payload);
    ElMessage.success(tLive("quantLive.msgSaved"));
    editVisible.value = false;
    await fetchList();
  } finally {
    editSaving.value = false;
  }
};

/** 一键平仓（审计 F4）：立即市价平掉全部持仓，需强确认。 */
const handleFlatten = async (row: LiveRow) => {
  const realTrade = needsRealTradeConfirm(row);
  try {
    await ElMessageBox.confirm(
      realTrade
        ? tLive("quantLive.confirmFlattenRealMsg", { name: row.name, symbol: row.symbol })
        : tLive("quantLive.confirmFlattenMsg", { name: row.name }),
      realTrade ? tLive("quantLive.confirmFlattenRealTitle") : tLive("quantLive.btnFlatten"),
      { type: "warning", confirmButtonText: tLive("quantLive.btnConfirmFlatten"), cancelButtonText: tLive("quantLive.btnCancel") },
    );
  } catch {
    return;
  }
  const { data: res } = await QuantLiveAPI.flatten(row.id);
  const closed = res?.data?.closed ?? 0;
  const errors = res?.data?.errors ?? [];
  if (errors.length) ElMessage.warning(tLive("quantLive.msgFlattenPartial", { closed, failed: errors.length, errors: errors.join("; ") }));
  else ElMessage.success(tLive("quantLive.msgFlattenDone", { closed }));
  await fetchList();
  if (current.value?.id === row.id) await handleSelect(row);
};

/** 解除回撤熔断/强平状态（审计 M7）：熔断后实例会永久拒绝开仓，需显式确认。 */
const handleResetRisk = async (row: LiveRow) => {
  try {
    await ElMessageBox.confirm(
      tLive("quantLive.confirmResetRiskMsg", { name: row.name }),
      tLive("quantLive.confirmResetRiskTitle"),
      { type: "warning", confirmButtonText: tLive("quantLive.btnRelease"), cancelButtonText: tLive("quantLive.btnCancel") },
    );
  } catch {
    return;
  }
  await QuantLiveAPI.resetRisk(row.id);
  ElMessage.success(tLive("quantLive.msgRiskReset"));
  await fetchList();
};

const handleDelete = async (row: LiveRow) => {
  await ElMessageBox.confirm(tLive("quantLive.confirmDeleteMsg", { name: row.name }), tLive("quantLive.confirmDeleteTitle"), { type: "warning" });
  await QuantLiveAPI.remove(row.id);
  if (current.value?.id === row.id) closeDetail();
  ElMessage.success(tLive("quantLive.msgDeleted"));
  await fetchList();
};

onMounted(() => {
  void fetchList().then(() => {
    // 刷新后恢复上次打开的详情（审计 U10）：仅在实例仍存在时恢复，避免残留脏 ID。
    const savedId = recallDetailId(props.mode, sessionStorage);
    if (savedId != null) {
      const row = items.value.find((item) => item.id === savedId);
      if (row) void handleSelect(row);
      else rememberDetailId(props.mode, null, sessionStorage);
    }
  });
  void fetchStrategies();
  void fetchKeyOptions();
  // 运行中的实例净值/最近 tick 需要持续更新（审计 F7）：仅在存在运行中实例时每 10s 刷新，
  // 避免无意义轮询；页面卸载时清理定时器。
  // Running instances need live updates (audit F7): poll every 10s only while something is
  // running, and clear the timer on unmount.
  pollTimer = window.setInterval(() => {
    if (items.value.some((item) => item.status === 1)) void fetchList();
  }, 10000);
});

onBeforeUnmount(() => {
  if (pollTimer != null) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
});
</script>
