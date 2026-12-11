<script setup lang="ts">
/**
 * 柱状图：左柱投递量（草稿贴基线 → 送达叠上面 → 跳过最上），右柱采集到的岗位数。
 *
 * 两组量级差很多（岗位数几十、投递量个位数），同轴画会把投递量压平，
 * 所以采集柱按自己的峰值缩放，只用颜色和图例区分。手写 SVG，无图表库（ADR-0002）。
 */
import { computed } from "vue";
import type { StatsBucket } from "@/api";
import { platformBarColor, xTickIndexes } from "./format";

const props = defineProps<{
  buckets: StatsBucket[];
  /** all / boss / zhaopin / xhs —— 决定柱子的色相 */
  platform: string;
  loading: boolean;
}>();

const W = 720;
const H = 280;
const PAD = { t: 16, r: 14, b: 38, l: 46 };
const plotW = W - PAD.l - PAD.r;
const plotH = H - PAD.t - PAD.b;

const barFill = computed(() => platformBarColor(props.platform));

const totals = computed(() =>
  props.buckets.map((b) => (b.submitted || 0) + (b.drafted || 0) + (b.skipped || 0))
);
const collected = computed(() => props.buckets.map((b) => b.collected_count || 0));

/** 纵轴抬到整齐刻度；采集柱单独按自己的峰值缩放。 */
const scale = computed(() => {
  const yMax = Math.max(1, ...(totals.value.length ? totals.value : [0]));
  const yStep = Math.max(1, Math.ceil(yMax / 4));
  const top = yStep * Math.max(4, Math.ceil(yMax / yStep));
  const cMax = Math.max(1, ...(collected.value.length ? collected.value : [0]));
  return { top, cMax };
});

const yTicks = computed(() =>
  Array.from({ length: 5 }, (_, i) => {
    const v = (scale.value.top * i) / 4;
    return {
      y: PAD.t + plotH - (plotH * i) / 4,
      label: String(Math.round(v)),
    };
  })
);

const xTicks = computed(() => {
  const n = props.buckets.length;
  return xTickIndexes(n).map((i) => ({
    x: PAD.l + (plotW * (i + 0.5)) / n,
    label: props.buckets[i].label,
  }));
});

interface StackRect {
  x: number;
  y: number;
  width: number;
  height: number;
  opacity: number;
  dashed: boolean;
  title: string;
}

interface CollectedRect {
  x: number;
  y: number;
  width: number;
  height: number;
  title: string;
}

const layout = computed(() => {
  const n = props.buckets.length;
  if (!n) return { stack: [] as StackRect[], collectedBars: [] as CollectedRect[] };

  const gap = Math.min(10, (plotW / n) * 0.3);
  const slot = (plotW - gap * (n - 1)) / n;
  const bw = Math.max(2, slot / 2 - 1);

  const stack: StackRect[] = [];
  const collectedBars: CollectedRect[] = [];

  props.buckets.forEach((b, i) => {
    const x0 = PAD.l + i * (slot + gap);

    // 草稿最下贴基线，送达叠上面，跳过最上（ADR-0004）
    let y = PAD.t + plotH;
    const segments = [
      { v: b.drafted || 0, key: "drafted", opacity: 1, dashed: true },
      { v: b.submitted || 0, key: "submitted", opacity: 0.6, dashed: false },
      { v: b.skipped || 0, key: "skipped", opacity: 0.32, dashed: false },
    ] as const;
    for (const seg of segments) {
      if (!seg.v) continue;
      const hgt = (plotH * seg.v) / scale.value.top;
      y -= hgt;
      stack.push({
        x: x0,
        y,
        width: Math.max(1, bw),
        height: Math.max(1, hgt),
        opacity: seg.opacity,
        dashed: seg.dashed,
        title: `${b.label} · ${seg.key} ${seg.v}`,
      });
    }

    const nc = b.collected_count || 0;
    if (nc) {
      const hgt = (plotH * nc) / scale.value.cMax;
      collectedBars.push({
        x: x0 + bw + 2,
        y: PAD.t + plotH - hgt,
        width: Math.max(1, bw),
        height: Math.max(1, hgt),
        title: `${b.label} · 采集 ${nc} 条岗位`,
      });
    }
  });

  return { stack, collectedBars };
});

const hasData = computed(
  () => totals.value.some((v) => v > 0) || collected.value.some((v) => v > 0)
);
const emptyText = computed(() => {
  if (props.buckets.length && hasData.value) return "";
  return !props.buckets.length && props.loading ? "加载中…" : "暂无数据";
});

const note = computed(() =>
  collected.value.some((v) => v > 0)
    ? `左柱为填写 / 送达量（纵轴），右柱为采集到的岗位数（各自缩放，峰值 ${scale.value.cMax} 条）；柱子颜色跟随所选平台`
    : ""
);
</script>

<template>
  <div>
    <svg
      :viewBox="`0 0 ${W} ${H}`"
      class="chart-svg"
      role="img"
      aria-label="填写与送达柱状图"
    >
      <!-- 网格与纵轴刻度：空数据时也保留，否则看起来像加载失败 -->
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
        <rect
          v-for="(r, i) in layout.stack"
          :key="`s${i}`"
          class="bar"
          :x="r.x"
          :y="r.y"
          :width="r.width"
          :height="r.height"
          :fill="barFill"
          :opacity="r.opacity"
          :stroke-dasharray="r.dashed ? '2 2' : undefined"
          stroke="var(--bg-panel)"
          stroke-width="1"
          rx="1.5"
        >
          <title>{{ r.title }}</title>
        </rect>
        <rect
          v-for="(r, i) in layout.collectedBars"
          :key="`c${i}`"
          class="bar"
          :x="r.x"
          :y="r.y"
          :width="r.width"
          :height="r.height"
          fill="var(--c-collected)"
          opacity="0.85"
          rx="1.5"
        >
          <title>{{ r.title }}</title>
        </rect>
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
.bar {
  transition: opacity 0.12s ease;
}
.bar:hover {
  opacity: 1 !important;
}
.chart-note {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--fg-subtle);
}
</style>
