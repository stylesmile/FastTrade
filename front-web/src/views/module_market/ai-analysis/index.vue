<!-- 行情 > AI 分析：自选股侧栏 + 研究模式 + AI 研究对话 -->
<template>
  <div class="ai-analysis-page">
    <!-- 主区：AI 研究对话 -->
    <main class="chat-panel">
      <div class="panel-head">
        <span class="font-semibold">AI 分析</span>
        <el-tag v-if="focusSymbol" size="small" closable @close="focusSymbol = ''">研究标的：{{ focusSymbol }}</el-tag>
      </div>

      <div ref="messagesBox" class="messages">
        <el-empty v-if="messages.length === 0" description="选择自选股标的并点击快捷提示词开始研究，或直接输入问题" :image-size="80" />
        <div v-for="(msg, idx) in messages" :key="idx" class="message" :class="msg.role">
          <div class="message-role">{{ msg.role === "user" ? "我" : "AI" }}</div>
          <div class="message-content">{{ msg.content }}</div>
        </div>
        <div v-if="sending" class="message assistant">
          <div class="message-role">AI</div>
          <div class="message-content text-gray-400">分析中…</div>
        </div>
      </div>

      <!-- 研究模式 + 快捷提示词 -->
      <div class="composer">
        <div class="mode-bar">
          <el-radio-group v-model="activeMode" size="small">
            <el-radio-button v-for="mode in modes" :key="mode.key" :value="mode.key">{{ mode.label }}</el-radio-button>
          </el-radio-group>
        </div>
        <div v-if="starterPrompts.length" class="prompt-bar">
          <el-tag
            v-for="item in starterPrompts"
            :key="item.key"
            class="prompt-pill"
            effect="plain"
            @click="usePrompt(item)"
          >
            {{ item.label }}
          </el-tag>
        </div>
        <el-input
          v-model="draft"
          type="textarea"
          :rows="3"
          :disabled="sending"
          placeholder="输入研究问题，如：分析 BTC/USDT 当前趋势和关键价位"
          @keydown.enter.exact.prevent="send"
        />
        <div class="composer-foot">
          <span class="text-xs text-gray-400">AI 分析仅供参考，不构成投资建议</span>
          <el-button type="primary" :loading="sending" :disabled="!draft.trim()" @click="send">发送</el-button>
        </div>
      </div>
    </main>

    <!-- 右侧：我的自选股 -->
    <aside class="watch-panel">
      <div class="panel-head">
        <span class="font-semibold">我的自选股</span>
        <el-button size="small" @click="loadWatchlist">
          <el-icon><Refresh /></el-icon>
        </el-button>
      </div>
      <el-button type="primary" class="add-btn" @click="addVisible = true">
        <el-icon><Plus /></el-icon>
        <span>添加</span>
      </el-button>
      <el-empty v-if="watchlist.length === 0" description="暂无自选股" :image-size="60" />
      <div v-else class="watch-list">
        <div
          v-for="item in watchlist"
          :key="item.id"
          class="watch-card"
          :class="{ active: item.symbol === focusSymbol }"
          @click="focusOn(item)"
        >
          <div class="watch-identity">
            <strong>{{ item.symbol }}</strong>
            <em>{{ item.name || marketLabel(item.market) }}</em>
          </div>
          <div class="watch-actions">
            <el-tag size="small" type="info">{{ marketLabel(item.market) }}</el-tag>
            <el-button link type="danger" size="small" @click.stop="remove(item)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </div>
        </div>
      </div>
    </aside>

    <AddWatchlistModal :visible="addVisible" :watchlist="watchlist" @close="addVisible = false" @added="loadWatchlist" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { Delete, Plus, Refresh } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import AiChatAPI from "@api/module_ai/chat.ts";
import { MarketAPI, marketLabel, type MarketKey, type WatchlistItem } from "@api/module_market/index.ts";
import AddWatchlistModal from "./components/AddWatchlistModal.vue";
import { buildStarterPrompts, composeAnalysisMessage, researchModes, type StarterPrompt } from "./prompts";
import { buildKeyMissingMessage, hasConfiguredKey, resolveKeyGuardAction } from "./keyGuard";

defineOptions({ name: "MarketAiAnalysis" });

const router = useRouter();

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

const modes = researchModes();
const activeMode = ref("research");
const draft = ref("");
const messages = ref<ChatMessage[]>([]);
const sending = ref(false);
const sessionId = ref<string | null>(null);
const messagesBox = ref<HTMLElement>();

const watchlist = ref<WatchlistItem[]>([]);
const focusSymbol = ref("");
const focusMarket = ref<MarketKey>("crypto");
const addVisible = ref(false);

const starterPrompts = computed<StarterPrompt[]>(() => buildStarterPrompts(focusSymbol.value, focusMarket.value));

/** 拉取自选股列表 */
const loadWatchlist = async () => {
  try {
    const { data } = await MarketAPI.watchlist();
    watchlist.value = data?.data ?? [];
    // 聚焦标的被删除后回落到第一条
    if (focusSymbol.value && !watchlist.value.some((item) => item.symbol === focusSymbol.value)) {
      const first = watchlist.value[0];
      focusSymbol.value = first?.symbol ?? "";
      if (first) focusMarket.value = first.market;
    }
  } catch {
    ElMessage.error("自选股加载失败");
  }
};

/** 聚焦研究标的 */
const focusOn = (item: WatchlistItem) => {
  focusSymbol.value = item.symbol;
  focusMarket.value = item.market;
};

/** 删除自选股 */
const remove = async (item: WatchlistItem) => {
  try {
    await ElMessageBox.confirm(`确定删除自选股 ${item.symbol} 吗？`, "提示", { type: "warning" });
  } catch {
    return;
  }
  try {
    await MarketAPI.removeWatchlist(item.id);
    ElMessage.success("删除成功");
    await loadWatchlist();
  } catch {
    ElMessage.error("删除失败");
  }
};

/** 使用快捷提示词提问 */
const usePrompt = (item: StarterPrompt) => {
  draft.value = item.prompt;
  activeMode.value = item.mode;
  send();
};

const scrollToBottom = async () => {
  await nextTick();
  messagesBox.value?.scrollTo({ top: messagesBox.value.scrollHeight });
};

/** 发送研究问题到 AI 对话 */
const send = async () => {
  const question = draft.value.trim();
  if (!question || sending.value) return;
  draft.value = "";
  messages.value.push({ role: "user", content: question });
  sending.value = true;
  await scrollToBottom();
  try {
    const message = composeAnalysisMessage({
      symbol: focusSymbol.value,
      market: focusMarket.value,
      mode: activeMode.value,
      question,
    });
    const { data } = await AiChatAPI.chat({ message, session_id: sessionId.value });
    const answer = data?.data?.response ?? "（无响应）";
    sessionId.value = data?.data?.session_id ?? sessionId.value;
    messages.value.push({ role: "assistant", content: answer });
  } catch {
    messages.value.push({ role: "assistant", content: "分析失败，请检查 AI 模型配置后重试。" });
  } finally {
    sending.value = false;
    await scrollToBottom();
  }
};

/** 检查 AI 密钥配置，未配置则询问是否跳转密钥管理页 */
const checkAiKey = async () => {
  try {
    const { data } = await AiChatAPI.getModelConfig();
    const configured = hasConfiguredKey(data?.data);
    const action = await resolveKeyGuardAction(configured, () =>
      ElMessageBox.confirm(buildKeyMissingMessage(), "未配置 AI 密钥", {
        type: "warning",
        confirmButtonText: "去配置",
        cancelButtonText: "稍后再说",
      })
    );
    if (action === "navigate") {
      await router.push({ name: "MarketAiKey" });
    }
  } catch {
    // 配置查询失败不阻塞页面：用户仍可浏览自选股，发消息时会有错误提示
  }
};

onMounted(() => {
  void loadWatchlist();
  void checkAiKey();
});
</script>

<style scoped lang="scss">
.ai-analysis-page {
  display: flex;
  gap: 16px;
  height: 100%;
  min-height: 0;
  padding: 16px;
}

.chat-panel {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-bg-color);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.messages {
  flex: 1;
  min-height: 200px;
  overflow-y: auto;
  padding: 16px;
}

.message {
  margin-bottom: 14px;

  .message-role {
    font-size: 12px;
    color: var(--el-text-color-secondary);
    margin-bottom: 4px;
  }

  .message-content {
    padding: 10px 12px;
    border-radius: 8px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    line-height: 1.6;
    font-size: 13px;
  }

  &.user .message-content {
    background: var(--el-color-primary-light-9);
  }

  &.assistant .message-content {
    background: var(--el-fill-color-light);
  }
}

.composer {
  border-top: 1px solid var(--el-border-color-lighter);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mode-bar {
  overflow-x: auto;
}

.prompt-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.prompt-pill {
  cursor: pointer;
}

.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.watch-panel {
  width: 280px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-bg-color);
  overflow: hidden;

  .add-btn {
    margin: 12px 16px;
  }
}

.watch-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 12px 12px;
}

.watch-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  margin-bottom: 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  cursor: pointer;

  &.active {
    border-color: var(--el-color-primary);
    background: var(--el-color-primary-light-9);
  }

  .watch-identity {
    display: flex;
    flex-direction: column;
    min-width: 0;

    em {
      font-style: normal;
      font-size: 12px;
      color: var(--el-text-color-secondary);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
  }

  .watch-actions {
    display: flex;
    align-items: center;
    gap: 4px;
  }
}
</style>
