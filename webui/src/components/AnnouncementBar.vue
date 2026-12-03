<script setup lang="ts">
import { ref } from "vue";
import NoticeBar from "./NoticeBar.vue";

export interface Announcement {
  id: string;
  title: string;
  content: string;
  level: "info" | "warning" | "important";
  created_at: string;
  expires_at?: string;
  is_pinned: boolean;
}

const props = defineProps<{
  announcement: Announcement;
}>();

const emit = defineEmits<{
  dismiss: [];
}>();

const expanded = ref(false);

// 格式化时间
function formatDate(dateStr: string) {
  try {
    const d = new Date(dateStr);
    return d.toLocaleDateString("zh-CN", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return dateStr;
  }
}
</script>

<template>
  <!-- 色条 / 底色 / 图标 / 关闭按钮都来自 NoticeBar，这里只写公告自己的内容 -->
  <NoticeBar :level="props.announcement.level" @dismiss="emit('dismiss')">
    <template #default="{ text: titleColor }">
      <!-- 标题行 -->
      <button
        class="w-full flex items-center justify-between gap-2 text-left"
        @click="expanded = !expanded"
      >
        <div class="flex items-center gap-2">
          <h3 class="font-medium text-sm" :class="titleColor">
            {{ announcement.title }}
          </h3>
          <span
            v-if="announcement.is_pinned"
            class="text-[10px] px-1.5 py-0.5 rounded bg-pink-100 dark:bg-pink-900/40 text-pink-600 dark:text-pink-300"
          >
            置顶
          </span>
        </div>
        <span
          class="text-fg-subtle transition-transform duration-200"
          :class="expanded ? 'rotate-180' : ''"
        >
          ▼
        </span>
      </button>

      <!-- 摘要（收起时） -->
      <p v-if="!expanded" class="mt-1 text-xs text-fg-subtle line-clamp-1">
        {{ announcement.content.replace(/[#*`]/g, "").slice(0, 100) }}...
      </p>

      <!-- 展开详情 -->
      <div v-if="expanded" class="mt-2 text-xs text-fg-muted space-y-2">
        <!-- 格式化的时间 -->
        <p class="text-[10px] opacity-60">
          发布时间: {{ formatDate(announcement.created_at) }}
        </p>
        <!-- 内容（Markdown 简化渲染） -->
        <div class="prose prose-sm dark:prose-invert max-w-none">
          <template v-for="(line, i) in announcement.content.split('\n')" :key="i">
            <p v-if="line.trim()" class="my-1">{{ line }}</p>
          </template>
        </div>
      </div>
    </template>
  </NoticeBar>
</template>

<style scoped>
.line-clamp-1 {
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
