<!-- 行情：AI API 密钥管理（复用 AI 助手的模型配置内容组件，保持单一数据源） -->
<template>
  <div class="market-ai-key-page">
    <AiModelConfigContent />
  </div>
</template>

<script setup lang="ts">
import AiModelConfigContent from "@/views/module_ai/chat/components/AiModelConfigContent.vue";
</script>

<style lang="scss" scoped>
.market-ai-key-page {
  max-width: 900px;
  padding: 16px 4px;
}
</style>
