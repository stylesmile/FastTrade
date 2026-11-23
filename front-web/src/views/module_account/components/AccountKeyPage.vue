<!-- 账户管理通用配置页：按 market 从统一配置取 API 路径与柜台，复用密钥面板 -->
<template>
  <div v-if="config" class="flex flex-col gap-3 p-4">
    <div class="flex items-center gap-2 text-sm text-[var(--el-text-color-secondary)]">
      <span class="font-semibold text-[var(--el-text-color-primary)]">{{ config.label }}账户</span>
      <span class="text-[var(--el-color-info)]">·</span>
      <span>{{ config.description }}</span>
    </div>
    <ExchangeKeyPanel :api-path="config.apiPath" :broker="config.broker" :label="config.label" />
  </div>
  <el-empty v-else description="未知的账户类型" />
</template>

<script setup lang="ts">
import ExchangeKeyPanel from "../../module_quant/components/ExchangeKeyPanel.vue";
import { getAccountType } from "@api/module_account/account.ts";

/** 账户市场标识（web3 / binance / astock / stock / futures） */
const props = defineProps<{ market: string }>();
const config = getAccountType(props.market);
</script>
