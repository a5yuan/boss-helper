<script setup lang="ts">
/**
 * 图表卡片外壳：标题 / 说明 / 图例 + 图本身。
 * 三张图共用同一层玻璃表面和标题节奏，避免各画各的。
 */
defineProps<{
  title: string;
  desc?: string;
}>();
</script>

<template>
  <section class="card chart-card">
    <header class="chart-head">
      <h2 class="chart-title">{{ title }}</h2>
      <p v-if="desc" class="chart-desc">{{ desc }}</p>
      <div v-if="$slots.legend" class="chart-legend">
        <slot name="legend" />
      </div>
    </header>
    <div class="chart-body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.chart-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 14px 16px 12px;
}
.chart-head {
  flex: none;
}
.chart-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--fg);
}
.chart-desc {
  margin: 2px 0 0;
  font-size: 11.5px;
  color: var(--fg-muted);
}
.chart-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 8px 0 2px;
  font-size: 11.5px;
  color: var(--fg-muted);
}
.chart-body {
  flex: 1;
  min-height: 0;
}
</style>
