<!-- Web3 量化：实盘持仓（api.binance.com 账户快照） -->
<template>
  <ExchangePositionPanel env="live" api-path="/quant" label="实盘" />
</template>

<script setup lang="ts">
import ExchangePositionPanel from "../components/ExchangePositionPanel.vue";
</script>
