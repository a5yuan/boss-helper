<!--
  「未配置 AI 模型」提示条。

  只在 `GET /api/ai/config` 的 `source === "none"` 时由 App.vue 挂出来——
  组件自己不发请求，也就不必关心什么时候重拉。
  关闭只当次有效，不写 localStorage：下次启动还想再提醒一次（ADR-0005：
  没配 AI 不拦采集，但要让人知道「这次只采集不筛选」）。
-->
<script setup lang="ts">
import NoticeBar from "./NoticeBar.vue";

const emit = defineEmits<{
  (e: "open-settings"): void;
  (e: "dismiss"): void;
}>();
</script>

<template>
  <NoticeBar level="warning" @dismiss="emit('dismiss')">
    <template #default="{ text }">
      <div class="flex items-center gap-x-3 gap-y-1 flex-wrap">
        <p class="text-sm" :class="text">未配置 AI 模型，本次只采集不筛选</p>
        <button
          type="button"
          class="text-xs px-2.5 py-1 rounded-full border border-current hover:bg-bg-raised transition-colors"
          :class="text"
          @click="emit('open-settings')"
        >
          去配置
        </button>
      </div>
    </template>
  </NoticeBar>
</template>
