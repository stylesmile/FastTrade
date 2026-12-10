<!-- 交易所密钥通用面板：web3 / A股 / 期货三市场共用，通过 apiPath 与 broker 区分 -->
<template>
  <div class="flex flex-col gap-4 p-4 [&>*]:shrink-0">
    <el-alert
      type="warning"
      show-icon
      :closable="false"
      title="密钥安全提示"
      description="密钥明文只在新建/更新时提交，加密后落库；列表不回显明文。更新时留空表示保留原密钥，填写新值才覆盖。请勿把密钥写入 env、代码或日志。"
    />

    <el-card shadow="never">
      <template #header>
        <div class="flex items-center justify-between">
          <span class="font-semibold">{{ label }}交易所密钥</span>
          <el-button v-hasPerm="[`${permPrefix}:key:create`]" type="primary" size="small" @click="openCreate">新增密钥</el-button>
        </div>
      </template>

      <el-table :data="items" v-loading="loading" border stripe size="small">
        <el-table-column prop="name" label="名称" min-width="150" />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag :type="row.env === 'live' ? 'danger' : 'info'" size="small">
              {{ row.env === "live" ? "实盘" : "模拟盘" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="broker" label="柜台" width="110" />
        <el-table-column label="API Key" width="100">
          <template #default="{ row }">
            <el-tag :type="row.has_api_key ? 'success' : 'info'" size="small">
              {{ row.has_api_key ? "已配置" : "未配置" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Secret" width="100">
          <template #default="{ row }">
            <el-tag :type="row.has_api_secret ? 'success' : 'info'" size="small">
              {{ row.has_api_secret ? "已配置" : "未配置" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">
              {{ row.status === 1 ? "启用" : "停用" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="备注" min-width="160" show-overflow-tooltip />
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button v-hasPerm="[`${permPrefix}:key:update`]" link type="primary" size="small" @click="openEdit(row as ExchangeKey)">编辑</el-button>
            <el-button v-hasPerm="[`${permPrefix}:key:delete`]" link type="danger" size="small" @click="remove(row as ExchangeKey)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑密钥' : '新增密钥'" width="560px">
      <el-form :model="form" label-width="110px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="同市场内唯一，如 binance-main" />
        </el-form-item>
        <el-form-item label="类型" required>
          <el-radio-group v-model="form.env">
            <el-radio-button value="paper">模拟盘</el-radio-button>
            <el-radio-button value="live">实盘</el-radio-button>
          </el-radio-group>
          <div class="ml-3 text-xs text-gray-400">模拟盘密钥只用于 demo 环境，实盘密钥用于真实账户</div>
        </el-form-item>
        <el-form-item label="柜台类型">
          <el-input :model-value="broker" disabled />
        </el-form-item>
        <el-form-item :label="editingId ? '新 API Key' : 'API Key'">
          <el-input v-model="form.api_key" type="password" show-password :placeholder="editingId ? '留空保留原值' : '仅真实下单需要'" />
        </el-form-item>
        <el-form-item :label="editingId ? '新 Secret' : 'API Secret'">
          <el-input v-model="form.api_secret" type="password" show-password :placeholder="editingId ? '留空保留原值' : '仅真实下单需要'" />
        </el-form-item>
        <el-form-item label="扩展配置">
          <el-input v-model="extraText" type="textarea" :rows="3" placeholder='JSON，如 {"tradeAddress": "..."}；非敏感配置' />
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.status" :active-value="1" :inactive-value="0" active-text="启用" inactive-text="停用" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.description" placeholder="用途说明" />
        </el-form-item>
        <el-form-item label="连通性">
          <div class="w-full">
            <el-button :loading="testing" @click="runTest">测试连接</el-button>
            <span class="ml-2 text-xs text-gray-400">建议先测试通过再保存；测试只读、不下单</span>
            <el-alert
              v-if="testResult"
              class="mt-2"
              :type="testResult.passed ? 'success' : 'error'"
              show-icon
              :closable="false"
              :title="testResult.message"
            >
              <div v-for="item in testResult.results" :key="item.env" class="text-xs leading-5">
                {{ item.env === "paper" ? "模拟盘" : "实盘" }}（{{ item.base_url }}）：{{ item.ok ? "✅" : "❌" }} {{ item.message }}
              </div>
            </el-alert>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { createAccountApi, type ExchangeKey, type ExchangeKeyForm, type KeyTestResult } from "@api/module_quant/account.ts";

const props = defineProps<{ apiPath: string; broker: string; label: string }>();
const api = createAccountApi(props.apiPath);

/**
 * 权限前缀按 apiPath 推导，与后端 build_router 的 perm_prefix 保持一致：
 * /quant* → module_quant；/quant-astock 或 /account/astock|stock → module_quant_astock；
 * /quant-futures 或 /account/futures → module_quant_futures。
 */
const permPrefix = computed(() => {
  const p = props.apiPath;
  if (p.includes("futures")) return "module_quant_futures";
  if (p.includes("astock") || p.includes("/stock")) return "module_quant_astock";
  return "module_quant";
});

const items = ref<ExchangeKey[]>([]);
const loading = ref(false);
const saving = ref(false);
const testing = ref(false);
const testResult = ref<KeyTestResult | null>(null);
const dialogVisible = ref(false);
const editingId = ref<number | null>(null);
const extraText = ref("");
const form = ref<ExchangeKeyForm>({ name: "", broker: props.broker, status: 1, env: "paper" });

// 密钥字段一变就清掉旧测试结果，避免"改了密钥还显示上一次通过"的误导
// Clear stale results the moment credentials change: a green badge must never outlive its inputs.
watch(
  () => [form.value.api_key, form.value.api_secret],
  () => {
    testResult.value = null;
  },
);

const fetchList = async () => {
  loading.value = true;
  try {
    const { data } = await api.keys();
    items.value = data?.data ?? [];
  } finally {
    loading.value = false;
  }
};

const resetForm = () => {
  editingId.value = null;
  form.value = { name: "", broker: props.broker, status: 1, env: "paper" };
  extraText.value = "";
  testResult.value = null;
};

const openCreate = () => {
  resetForm();
  dialogVisible.value = true;
};

const openEdit = (row: ExchangeKey) => {
  editingId.value = row.id;
  form.value = {
    name: row.name,
    broker: row.broker,
    env: row.env,
    status: row.status,
    description: row.description ?? "",
  };
  extraText.value = row.extra_config ? JSON.stringify(row.extra_config) : "";
  testResult.value = null;
  dialogVisible.value = true;
};

/** 测试连接：表单填了明文就测明文，编辑留空则测已保存的密钥 */
const runTest = async () => {
  const hasPlain = Boolean(form.value.api_key && form.value.api_secret);
  const partial = Boolean(form.value.api_key) !== Boolean(form.value.api_secret);
  if (partial) {
    ElMessage.warning("API Key 与 Secret 请同时填写");
    return;
  }
  if (!hasPlain && !editingId.value) {
    ElMessage.warning("请先填写 API Key 与 Secret 再测试");
    return;
  }
  testing.value = true;
  try {
    const payload = hasPlain
      ? { api_key: form.value.api_key, api_secret: form.value.api_secret }
      : { key_id: editingId.value! };
    const { data } = await api.testKey(payload);
    testResult.value = data?.data ?? null;
    if (testResult.value?.passed) ElMessage.success("测试通过");
    else ElMessage.warning("测试未通过，请查看结果说明");
  } catch (e: unknown) {
    testResult.value = null;
    // 拦截器可能 reject 响应对象（业务错误在 e.data.msg）或 Error（文案在 e.message）
    // The interceptor may reject either the response envelope (msg at e.data.msg) or an Error (e.message).
    const raw = e as { data?: { msg?: string }; msg?: string; message?: string };
    ElMessage.error(raw?.data?.msg || raw?.msg || raw?.message || "测试请求失败");
  } finally {
    testing.value = false;
  }
};

const submit = async () => {
  if (!form.value.name) {
    ElMessage.warning("请填写密钥名称");
    return;
  }
  let extra: Record<string, unknown> | null = null;
  if (extraText.value.trim()) {
    try {
      extra = JSON.parse(extraText.value) as Record<string, unknown>;
    } catch {
      ElMessage.warning("扩展配置必须是合法 JSON");
      return;
    }
  }
  const payload: ExchangeKeyForm = { ...form.value, broker: props.broker, extra_config: extra };
  saving.value = true;
  try {
    if (editingId.value) {
      await api.updateKey(editingId.value, payload);
      ElMessage.success("更新成功");
    } else {
      await api.createKey(payload);
      ElMessage.success("创建成功");
    }
    dialogVisible.value = false;
    await fetchList();
  } finally {
    saving.value = false;
  }
};

const remove = async (row: ExchangeKey) => {
  await ElMessageBox.confirm(`确认删除密钥「${row.name}」？`, "提示", { type: "warning" });
  await api.deleteKey(row.id);
  ElMessage.success("已删除");
  await fetchList();
};

onMounted(fetchList);
</script>
