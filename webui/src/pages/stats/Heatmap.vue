<script setup lang="ts">
/**
 * 日历热力图：按周排成行，每行 7 格（周一到周日）。
 *
 * 单色蓝阶、五档，档位按当前区间最大值等分；颜色深浅 = 当天草稿填写 + 已送达。
 * 格子范围由服务端按所选区间给定（7 天就是 7 格），前面没投递的日子空着占位。
 */
import { computed } from "vue";
import type { StatsHeatCell, StatsHeatmap } from "@/api";

const props = defineProps<{
  heatmap: StatsHeatmap | null;
  loading: boolean;
}>();

type Cell = StatsHeatCell | null;

const cells = computed(() => props.heatmap?.cells ?? []);

const weeks = computed<Cell[][]>(() => {
  const list = cells.value;
  if (!list.length) return [];
  // 每周从周一开始：firstDay 0=周日，转成周一=0
  const first = new Date(`${list[0].date}T00:00:00`);
  const lead = (first.getDay() + 6) % 7;
  const rows: Cell[][] = [];
  let cur: Cell[] = Array.from({ length: lead }, () => null);
  for (const c of list) {
    cur.push(c);
    if (cur.length === 7) {
      rows.push(cur);
      cur = [];
    }
  }
  if (cur.length) {
    while (cur.length < 7) cur.push(null);
    rows.push(cur);
  }
  return rows;
});

const maxValue = computed(() =>
  Math.max(0, ...cells.value.map((c) => (c.drafted || 0) + (c.submitted || 0)))
);

/** 蓝阶五档：阈值按当前区间最大值等分，不写死。 */
function level(v: number): number {
  if (!v || !maxValue.value) return 0;
  return Math.min(5, Math.max(1, Math.ceil(v / (maxValue.value / 5))));
}

function cellClass(c: Cell): string {
  if (!c) return "is-blank";
  return `h${level((c.drafted || 0) + (c.submitted || 0))}`;
}

function cellTitle(c: Cell): string {
  if (!c) return "";
  return `${c.date}｜草稿 ${c.drafted || 0}｜已送达 ${c.submitted || 0}｜跳过 ${c.skipped || 0}`;
}

const monthLabels = computed(() =>
  weeks.value.map((week) => {
    const first = week.find((c) => c !== null);
    return first ? `${first.date.slice(5, 7)}月` : "";
  })
);

const emptyText = computed(() =>
  cells.value.length ? "" : props.loading ? "加载中…" : "暂无数据。"
);
</script>

<template>
  <div class="heatmap">
    <div v-if="emptyText" class="heat-empty">{{ emptyText }}</div>

    <template v-else>
      <div class="heat-wrap">
        <div class="months">
          <div v-for="(m, i) in monthLabels" :key="`m${i}`" class="mcell">
            {{ m }}
          </div>
        </div>
        <div class="heat">
          <div v-for="(week, wi) in weeks" :key="`w${wi}`" class="week">
            <div
              v-for="(c, ci) in week"
              :key="`c${wi}-${ci}`"
              class="cell"
              :class="cellClass(c)"
              :title="cellTitle(c)"
            ></div>
          </div>
        </div>
      </div>

      <div class="heat-scale">
        <span>当天填写 / 送达</span>
        <span class="cell h0"></span>
        <span class="cell h1"></span>
        <span class="cell h2"></span>
        <span class="cell h3"></span>
        <span class="cell h4"></span>
        <span class="cell h5"></span>
        <span>少 → 多</span>
      </div>

      <p class="chart-note">
        范围 <b>{{ heatmap?.start }}</b> 到 <b>{{ heatmap?.end }}</b>，共
        {{ cells.length }} 天，每周一行（周一到周日）。颜色深浅为当天草稿填写数与
        已送达数之和（最多 <b>{{ maxValue }}</b> 条），按当前区间最大值分五档。
      </p>
    </template>
  </div>
</template>

<style scoped>
.heatmap {
  --h1: #cfe0f7;
  --h2: #9dc1ef;
  --h3: #6a9fe3;
  --h4: #3d7fd4;
  --h5: #1d5fb8;
}
:global(.dark) .heatmap {
  --h1: #14304f;
  --h2: #1e4a7a;
  --h3: #2f6aa8;
  --h4: #4b8fd4;
  --h5: #7fb6f0;
}

.heat-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 96px;
  font-size: 12px;
  color: var(--fg-muted);
}

.heat-wrap {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  overflow-x: auto;
  padding-bottom: 2px;
}
.months {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 30px;
  flex: none;
  text-align: right;
}
.mcell {
  height: 13px;
  line-height: 13px;
  font-size: 10px;
  color: var(--fg-subtle);
  white-space: nowrap;
}
.heat {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.week {
  display: flex;
  gap: 3px;
}
.cell {
  width: 13px;
  height: 13px;
  border-radius: 2px;
  background: var(--bg-raised);
  border: 1px solid var(--bg-border);
  flex: none;
  transition: transform 0.1s ease;
}
.cell:hover {
  transform: scale(1.25);
}
.cell.is-blank {
  background: transparent;
  border-color: transparent;
}
.cell.h1 {
  background: var(--h1);
}
.cell.h2 {
  background: var(--h2);
}
.cell.h3 {
  background: var(--h3);
}
.cell.h4 {
  background: var(--h4);
}
.cell.h5 {
  background: var(--h5);
}
.heat-scale {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 10px;
  font-size: 11px;
  color: var(--fg-muted);
}
.heat-scale .cell {
  width: 11px;
  height: 11px;
}
.chart-note {
  margin: 8px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--fg-subtle);
}
.chart-note b {
  color: var(--fg-muted);
  font-weight: 600;
}
</style>
