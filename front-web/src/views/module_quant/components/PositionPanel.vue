<!-- 持仓通用面板：web3 / A股 / 期货三市场共用，通过 apiPath 区分 -->
<template>
  <div class="flex flex-col gap-4 p-4 [&>*]:shrink-0">
    <el-alert
      type="info"
      show-icon
      :closable="false"
      title="持仓登记说明"
      description="此处维护手动登记或校正的持仓快照，不直接改写实时策略实例的账本。数量必须大于 0；同一市场内「标的 + 方向」唯一。"
    />

    <el-card shadow="never">
      <template #header>
        <div class="flex items-center justify-between">
          <span class="font-semibold">{{ label }}持仓管理</span>
          <el-button v-hasPerm="[`${permPrefix}:position:create`]" type="primary" size="small" @click="openCreate">新增持仓</el-button>
        </div>
      </template>

      <el-table :data="items" v-loading="loading" border stripe size="small">
        <el-table-column prop="symbol" label="交易标的" min-width="150" />
        <el-table-column label="方向" width="90">
          <template #default="{ row }">
            <el-tag :type="row.direction === 'long' ? 'danger' : 'success'" size="small">
              {{ row.direction === 'long' ? "多头" : "空头" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="qty" label="数量" width="120" />
        <el-table-column prop="avg_price" label="均价" width="120" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">
              {{ row.status === 1 ? "持有" : "已平" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="备注" min-width="160" show-overflow-tooltip />
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button v-hasPerm="[`${permPrefix}:position:update`]" link type="primary" size="small" @click="openEdit(row as QuantPosition)">编辑</el-button>
            <el-button v-hasPerm="[`${permPrefix}:position:delete`]" link type="danger" size="small" @click="remove(row as QuantPosition)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑持仓' : '新增持仓'" width="520px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="交易标的" required>
          <el-input v-model="form.symbol" :placeholder="symbolPlaceholder" />
        </el-form-item>
        <el-form-item label="方向">
          <el-radio-group v-model="form.direction">
            <el-radio-button value="long">多头</el-radio-button>
            <el-radio-button value="short">空头</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="数量" required>
          <el-input-number v-model="form.qty" :min="0.00000001" :precision="6" :step="0.1" />
        </el-form-item>
        <el-form-item label="均价">
          <el-input-number v-model="form.avg_price" :min="0" :precision="6" :step="0.01" />
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.status" :active-value="1" :inactive-value="0" active-text="持有" inactive-text="已平" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.description" placeholder="可选" />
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
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { createAccountApi, type QuantPosition, type QuantPositionForm } from "@api/module_quant/account.ts";

const props = defineProps<{ apiPath: string; label: string; symbolPlaceholder?: string }>();
const api = createAccountApi(props.apiPath);

/** 权限前缀按 apiPath 推导（与后端 build_router 的 perm_prefix 一致）。 */
const permPrefix = computed(() => {
  const p = props.apiPath;
  if (p.includes("futures")) return "module_quant_futures";
  if (p.includes("astock")) return "module_quant_astock";
  return "module_quant";
});

const items = ref<QuantPosition[]>([]);
const loading = ref(false);
const saving = ref(false);
const dialogVisible = ref(false);
const editingId = ref<number | null>(null);
const symbolPlaceholder = computed(() => props.symbolPlaceholder ?? "如 BTC/USDT");
const form = ref<QuantPositionForm>({ symbol: "", direction: "long", qty: 0, avg_price: 0, status: 1 });

const fetchList = async () => {
  loading.value = true;
  try {
    const { data } = await api.positions();
    items.value = data?.data ?? [];
  } finally {
    loading.value = false;
  }
};

const openCreate = () => {
  editingId.value = null;
  form.value = { symbol: "", direction: "long", qty: 0, avg_price: 0, status: 1 };
  dialogVisible.value = true;
};

const openEdit = (row: QuantPosition) => {
  editingId.value = row.id;
  form.value = {
    symbol: row.symbol,
    direction: row.direction,
    qty: row.qty,
    avg_price: row.avg_price,
    status: row.status,
    description: row.description ?? "",
  };
  dialogVisible.value = true;
};

const submit = async () => {
  if (!form.value.symbol || form.value.qty <= 0) {
    ElMessage.warning("请填写标的并设置大于 0 的数量");
    return;
  }
  saving.value = true;
  try {
    if (editingId.value) {
      await api.updatePosition(editingId.value, form.value);
      ElMessage.success("更新成功");
    } else {
      await api.createPosition(form.value);
      ElMessage.success("创建成功");
    }
    dialogVisible.value = false;
    await fetchList();
  } finally {
    saving.value = false;
  }
};

const remove = async (row: QuantPosition) => {
  await ElMessageBox.confirm(`确认删除持仓「${row.symbol}」？`, "提示", { type: "warning" });
  await api.deletePosition(row.id);
  ElMessage.success("已删除");
  await fetchList();
};

onMounted(fetchList);
</script>
