<script setup lang="ts">
/**
 * 复核页（ADR-0018）：AI 打分 + 填招呼语 + 发邮件。
 *
 * 现状：这是壳阶段的占位。原 /review 是 917 行独立原生 HTML（server/review.html），
 * 下一步会整体重写成 Vue 组件（见 ADR-0018 决策 4）。在重写完成前，先给一个
 * 明确的占位，并保留「打开旧复核页」的入口，不让人卡住。
 */
function openLegacyReview() {
  window.open("/review", "_blank", "noopener");
}
</script>

<template>
  <div class="h-full w-full p-6 min-h-0 flex items-center justify-center">
    <div class="card max-w-md w-full p-8 text-center">
      <h2 class="text-base font-semibold text-fg mb-2">复核页</h2>
      <p class="text-sm text-fg-muted mb-6 leading-relaxed">
        这里是 AI 打分、生成招呼语、批量发邮件的入口。新版正在搭建中，
        暂时可以先用旧版复核页。
      </p>
      <button type="button" class="btn-primary w-full" @click="openLegacyReview">
        打开旧版复核页 ↗
      </button>
    </div>
  </div>
</template>
