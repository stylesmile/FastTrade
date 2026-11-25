<!-- Web3 量化：模拟盘持仓（demo-api.binance.com 账户快照） -->
<template>
  <div class="flex flex-col gap-4 p-4 [&>*]:shrink-0">
    <!-- 说明（审计 F8）：本页展示的是币安 demo 账户快照，与模拟盘策略的本地虚拟账本无关 -->
    <el-alert
      type="info"
      show-icon
      :closable="false"
      title="模拟盘持仓说明"
      description="本页展示的是币安 demo 账户（demo-api.binance.com）的真实持仓快照，需要配置 demo 环境密钥。模拟盘策略使用的是本地虚拟账本，其持仓请在「模拟盘」实例详情的「多头 / 空头」中查看。两者数据来源不同，不代表同一账户。"
    />
    <ExchangePositionPanel env="paper" api-path="/quant" label="模拟盘" />
  </div>
</template>

<script setup lang="ts">
import ExchangePositionPanel from "../components/ExchangePositionPanel.vue";
</script>
