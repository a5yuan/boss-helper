<script setup lang="ts">
/**
 * 折线图：每个分桶的 AI token 合计（万）。
 *
 * 一个 ai_call 事件都没有时退而画「采集 + 筛选次数」——空图看起来像加载失败。
 * 折线下面铺一层淡色面积，鼠标悬停每个点能看到原始 token 数。
 */
import { computed } from "vue";
import type { StatsBucket } from "@/api";
import { niceScale, xTickIndexes } from "./format";

const props = defineProps<{
  buckets: StatsBucket[];
  loading: boolean;
}>();

const W = 720;
const H = 280;
const PAD = { t: 16, r: 14, b: 38, l: 46 };
const plotW = W - PAD.l - PAD.r;
const plotH = H - PAD.t - PAD.b;

const hasAi = computed(() => props.buckets.some((b) => (b.ai_calls || 0) > 0));

const series = computed(() => {
  const values = props.buckets.map((b) =>
    hasAi.value
      ? ((b.tokens_in || 0) + (b.tokens_out || 0)) / 10000
      : (b.collects || 0) + (b.screens || 0)
  );
  return {
    label: hasAi.value ? "token 合计（万）" : "采集 + 筛选次数",
    values,
  };
});

const scale = computed(() => niceScale(Math.max(0, ...(series.value.values.length ? series.value.values : [0]))));

/** 刻度的小数位：0.5 / 0.05 这类步进也要显示得出来。 */
const decimals = computed(() => {
  const step = scale.value.step;
  return step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
});

const yTicks = computed(() =>
  Array.from({ length: 5 }, (_, i) => ({
    y: PAD.t + plotH - (plotH * i) / 4,
    label: ((scale.value.top * i) / 4).toFixed(decimals.value),
  }))
);

const xAt = (i: number) =>
  props.buckets.length <= 1
    ? PAD.l + plotW / 2
    : PAD.l + (plotW * (i + 0.5)) / props.buckets.length;
const yAt = (v: number) => PAD.t + plotH - (plotH * v) / scale.value.top;

const xTicks = computed(() =>
  xTickIndexes(props.buckets.length).map((i) => ({
    x: xAt(i),
    label: props.buckets[i].label,
  }))
);

const points = computed(() =>
  series.value.values.map((v, i) => ({
    x: xAt(i),
    y: yAt(v),
    title: hasAi.value
      ? `${props.buckets[i].label} · ${(
          (props.buckets[i].tokens_in || 0) + (props.buckets[i].tokens_out || 0)
        ).toLocaleString()} token`
      : `${props.buckets[i].label} · ${v} 次`,
  }))
);

const areaPath = computed(() => {
  const pts = points.value;
  if (!pts.length) return "";
  const baseline = PAD.t + plotH;
  const line = pts.map((p) => `${p.x},${p.y}`).join(" L ");
  return `M ${pts[0].x},${baseline} L ${line} L ${pts[pts.length - 1].x},${baseline} Z`;
});

const emptyText = computed(() => {
  const hasValue = series.value.values.some((v) => v > 0);
  if (props.buckets.length && hasValue) return "";
  return !props.buckets.length && props.loading ? "加载中…" : "暂无数据";
});

const note = computed(() => {
  if (emptyText.value) return "";
  if (!hasAi.value) return "还没有 ai_call 事件，暂画采集 + 筛选次数";
  const calls = props.buckets.reduce((sum, b) => sum + (b.ai_calls || 0), 0);
  const tokens = props.buckets.reduce(
    (sum, b) => sum + (b.tokens_in || 0) + (b.tokens_out || 0),
    0
  );
  return `${calls} 次 AI 调用 · 合计 ${tokens.toLocaleString()} token`;
});
</script>

<template>
  <div>
    <svg
      :viewBox="`0 0 ${W} ${H}`"
      class="chart-svg"
      role="img"
      :aria-label="`${series.label}折线图`"
    >
      <g class="grid">
        <template v-for="t in yTicks" :key="`g${t.y}`">
          <line :x1="PAD.l" :x2="W - PAD.r" :y1="t.y" :y2="t.y" />
          <text class="tick" :x="PAD.l - 6" :y="t.y + 3.5" text-anchor="end">
            {{ t.label }}
          </text>
        </template>
      </g>
      <g class="axis">
        <line
          :x1="PAD.l"
          :x2="W - PAD.r"
          :y1="PAD.t + plotH"
          :y2="PAD.t + plotH"
        />
        <line :x1="PAD.l" :x2="PAD.l" :y1="PAD.t" :y2="PAD.t + plotH" />
      </g>
      <text
        v-for="t in xTicks"
        :key="`x${t.x}`"
        class="tick"
        :x="t.x"
        :y="H - PAD.b + 14"
        text-anchor="middle"
      >
        {{ t.label }}
      </text>

      <template v-if="!emptyText">
        <path :d="areaPath" fill="var(--c-ai)" opacity="0.16" />
        <polyline
          :points="points.map((p) => `${p.x},${p.y}`).join(' ')"
          fill="none"
          stroke="var(--c-ai)"
          stroke-width="2"
          stroke-linejoin="round"
          stroke-linecap="round"
        />
        <circle
          v-for="(p, i) in points"
          :key="`p${i}`"
          :cx="p.x"
          :cy="p.y"
          r="2.8"
          fill="var(--c-ai)"
        >
          <title>{{ p.title }}</title>
        </circle>
      </template>

      <text v-if="emptyText" class="empty-note" :x="W / 2" :y="H / 2">
        {{ emptyText }}
      </text>
    </svg>
    <p v-if="note" class="chart-note">{{ note }}</p>
  </div>
</template>

<style scoped>
.chart-svg {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}
.grid line {
  stroke: var(--bg-border);
  stroke-width: 1;
}
.axis line {
  stroke: var(--bg-border);
  stroke-width: 1;
}
.tick {
  fill: var(--fg-subtle);
  font-size: 10px;
}
.empty-note {
  fill: var(--fg-muted);
  font-size: 12px;
  text-anchor: middle;
}
.chart-note {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--fg-subtle);
}
</style>
