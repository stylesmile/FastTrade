<!-- Web3 量化-密钥：统一跳转到「账户管理 → Web3 账户」页面。
     两个入口此前共用同一张表 quant_exchange_key(market=web3)，数据本已同步；
     收敛为单一页面避免"两套密钥"的误解，用户只在账户管理维护一份。 -->
<template>
  <div class="flex flex-col items-center justify-center gap-3 p-8">
    <el-result icon="info" title="密钥已统一到账户管理" sub-title="Web3 交易所密钥现在统一在「账户管理 → Web3 账户」维护，两个入口共用同一份数据。">
      <template #extra>
        <el-button type="primary" @click="goAccount">前往账户管理</el-button>
      </template>
    </el-result>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from "vue-router";
import { resolveKeyPageTarget } from "../components/keyPageRedirect.ts";

const router = useRouter();
const goAccount = () => {
  void router.push(resolveKeyPageTarget((name) => router.hasRoute(name)));
};
</script>
