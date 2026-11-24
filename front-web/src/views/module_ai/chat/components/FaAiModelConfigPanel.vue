<template>
  <FaDrawer
    v-model="drawerVisible"
    :title="$t('common.aiConfig.title')"
    size="60%"
    destroy-on-close
  >
    <!-- 复用统一配置内容组件，与行情「AI API 密钥管理」页面共享同一份逻辑 -->
    <AiModelConfigContent @changed="emit('changed')" />
  </FaDrawer>
</template>

<script setup lang="ts">
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import AiModelConfigContent from "./AiModelConfigContent.vue";

const emit = defineEmits<{
  (e: "changed"): void;
  (e: "update:modelValue", value: boolean): void;
}>();

interface Props {
  modelValue?: boolean;
}

const props = withDefaults(defineProps<Props>(), { modelValue: false });
const drawerVisible = computed({
  get: () => props.modelValue,
  set: (val: boolean) => emit("update:modelValue", val),
});
</script>
