<!-- 行情 > Web3 新闻列表：三个新闻页共用的展示组件 -->
<template>
  <div class="news-feed-page">
    <div class="page-head">
      <div>
        <h2 class="title">{{ title }}</h2>
        <p class="subtitle">{{ subtitle }}</p>
      </div>
      <el-button :loading="loading" @click="load">
        <el-icon><Refresh /></el-icon>
        <span>刷新</span>
      </el-button>
    </div>

    <el-alert v-if="error" class="error-tip" type="warning" :closable="false" show-icon :title="error" />

    <el-skeleton v-if="loading && items.length === 0" :rows="8" animated />
    <el-empty v-else-if="!loading && items.length === 0" description="暂无新闻，可稍后刷新重试" :image-size="90" />

    <div v-else class="news-list">
      <a
        v-for="(item, index) in items"
        :key="`${item.link}-${index}`"
        class="news-card"
        :href="item.link"
        target="_blank"
        rel="noopener noreferrer"
      >
        <div class="news-main">
          <div class="news-title">{{ item.title }}</div>
          <div v-if="item.summary" class="news-summary">{{ item.summary }}</div>
          <div class="news-meta">
            <el-tag size="small" effect="plain">{{ item.source }}</el-tag>
            <span v-if="item.pub_date" class="news-date">{{ formatDate(item.pub_date) }}</span>
          </div>
        </div>
        <el-icon class="news-arrow"><ArrowRight /></el-icon>
      </a>
    </div>

    <div class="page-foot">新闻来自公开 RSS 源，服务端代理抓取并缓存 10 分钟；内容仅供参考，不构成投资建议。</div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ArrowRight, Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { MarketAPI, type MarketNewsItem, type NewsCategory } from "@api/module_market/index.ts";

defineOptions({ name: "MarketWeb3NewsFeed" });

const props = defineProps<{
  /** 新闻分类 */
  category: NewsCategory;
  /** 页面标题 */
  title: string;
  /** 页面副标题 */
  subtitle: string;
}>();

const items = ref<MarketNewsItem[]>([]);
const loading = ref(false);
const error = ref("");

/** 拉取新闻列表；失败时保留已有内容并提示 */
async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    const res = await MarketAPI.news(props.category);
    items.value = res.data?.data ?? [];
  } catch (err) {
    error.value = "新闻加载失败，请检查网络或稍后重试";
    ElMessage.error(error.value);
  } finally {
    loading.value = false;
  }
}

/** 把 ISO 日期格式化为本地可读时间 */
function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

onMounted(load);
</script>

<style scoped lang="scss">
.news-feed-page {
  padding: 16px 20px;
  height: 100%;
  box-sizing: border-box;
  overflow-y: auto;
}
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}
.subtitle {
  margin: 6px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.error-tip {
  margin-bottom: 12px;
}
.news-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.news-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  color: inherit;
  text-decoration: none;
  transition: border-color 0.2s, box-shadow 0.2s;
  &:hover {
    border-color: var(--el-color-primary);
    box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  }
}
.news-main {
  min-width: 0;
}
.news-title {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
}
.news-summary {
  margin-top: 6px;
  color: var(--el-text-color-regular);
  font-size: 13px;
  line-height: 1.6;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.news-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
}
.news-date {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.news-arrow {
  color: var(--el-text-color-placeholder);
  flex-shrink: 0;
}
.page-foot {
  margin-top: 18px;
  color: var(--el-text-color-placeholder);
  font-size: 12px;
  text-align: center;
}
</style>
