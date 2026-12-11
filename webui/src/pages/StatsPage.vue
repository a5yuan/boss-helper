<script setup lang="ts">
/**
 * 分析统计页（ADR-0018）：投递量 / 成功率 / 热力图。
 *
 * 现状：壳阶段占位。原 /stats 是 621 行独立原生 HTML（server/stats.html，手绘 SVG 图表），
 * 下一步整体重写成 Vue（见 ADR-0018 决策 4）。重写完成前先给占位 + 旧版入口。
 */
function openLegacyStats() {
  window.open("/stats", "_blank", "noopener");
}
</script>

<template>
  <div class="h-full w-full p-6 min-h-0 flex items-center justify-center">
    <div class="card max-w-md w-full p-8 text-center">
      <h2 class="text-base font-semibold text-fg mb-2">分析统计</h2>
      <p class="text-sm text-fg-muted mb-6 leading-relaxed">
        这里按时间看投递量、成功率和热力图。新版正在搭建中，
        暂时可以先用旧版统计页。
      </p>
      <button type="button" class="btn-primary w-full" @click="openLegacyStats">
        打开旧版统计页 ↗
      </button>
    </div>
  </div>
</template>
