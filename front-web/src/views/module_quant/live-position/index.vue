<!-- Web3 量化：实盘持仓（api.binance.com 账户快照） -->
<template>
  <div class="flex flex-col gap-4 p-4 [&>*]:shrink-0">
    <!-- 说明（审计 F9）：本页展示合约持仓，而实盘策略走现货下单 -->
    <el-alert
      type="warning"
      show-icon
      :closable="false"
      title="实盘持仓说明"
      description="本页展示的是币安合约账户（fapi/v2/positionRisk）的持仓快照；而当前实盘策略通过现货接口下单，其持仓体现在现货余额中，不会出现在这里。若策略正在运行却看不到持仓，请以「实盘」实例详情中的「多头 / 空头」为准。"
    />
    <ExchangePositionPanel env="live" api-path="/quant" label="实盘" />
  </div>
</template>

<script setup lang="ts">
import ExchangePositionPanel from "../components/ExchangePositionPanel.vue";
</script>
