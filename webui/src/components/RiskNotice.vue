<!--
  常驻风险提示 —— 用户已在首次引导里确认过，所以默认只占一行，不抢注意力。
  外壳复用 NoticeBar（色条 / 底色 / 图标都来自它），这里只写自己的内容。

  为什么不可关闭：这是免责声明，关掉就可能再也看不到。用户能做的只是
  收起 / 展开，而不是让它消失。
-->
<script setup lang="ts">
import { ref } from "vue";
import NoticeBar from "./NoticeBar.vue";

const expanded = ref(false);

const points = [
  "本工具是个人求职辅助工具，仅供本人找工作使用，不用于商业代投。",
  "工具会自动操作 BOSS直聘 / 小红书 / 智联等平台，这类操作可能违反平台的用户协议。",
  "账号存在被限制或封禁的风险。请控制操作频率，只使用本人真实登录的账号。",
  "因使用本工具产生的一切后果由使用者自行承担，作者不承担任何责任。",
  "不要把本工具用于群发骚扰、虚假简历或任何欺骗招聘方的场景。",
];
</script>

<template>
  <NoticeBar level="warning" :dismissible="false" class="!py-2">
    <template #default="{ text }">
      <button
        type="button"
        class="w-full flex items-center justify-between gap-3 text-left"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      >
        <span class="text-xs font-medium truncate" :class="text">
          风险提示：自动操作可能违反平台协议，账号存在被封风险
        </span>
        <span
          class="text-[10px] shrink-0 transition-transform duration-200"
          :class="[text, expanded ? 'rotate-180' : '']"
          aria-hidden="true"
        >
          ▼
        </span>
      </button>

      <div v-if="expanded" class="mt-2">
        <ul class="space-y-1 text-[11px] leading-relaxed text-fg-muted">
          <li v-for="(point, i) in points" :key="i" class="flex gap-1.5">
            <span aria-hidden="true">·</span>
            <span>{{ point }}</span>
          </li>
        </ul>
        <p class="mt-1.5 text-[11px] text-fg-subtle">
          继续使用即表示你已知悉并接受上述风险，详见 LEGAL.md。
        </p>
      </div>
    </template>
  </NoticeBar>
</template>
