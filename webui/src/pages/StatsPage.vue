<script setup lang="ts">
/**
 * 分析统计页（ADR-0018 第 2 页）：投递量 / 动作完成率 / token 趋势 / 日历热力图。
 *
 * 数据一次由 GET /api/stats 聚合好（分桶在服务端做），这里只负责画。
 * 平台默认跟随顶部平台标签；也可以临时切到「全部平台」看跨平台合计。
 * 三张图都是手写 SVG（ADR-0002），不引图表库。
 */
import { computed, ref, watch } from "vue";
import { api, type StatsRange, type StatsResponse } from "@/api";
import { useEngine } from "@/stores/engine";
import { useNav } from "@/composables/useNav";
import StatCards from "./stats/StatCards.vue";
import ChartCard from "./stats/ChartCard.vue";
import BarChart from "./stats/BarChart.vue";
import LineChart from "./stats/LineChart.vue";
import Heatmap from "./stats/Heatmap.vue";
import {
  RANGE_LABEL,
  RANGE_OPTIONS,
  platformBarColor,
} from "./stats/format";

const engine = useEngine();
const { activePage } = useNav();

const range = ref<StatsRange>("7d");
const platform = ref("all");
const data = ref<StatsResponse | null>(null);
const loading = ref(false);
const error = ref("");

const totals = computed(() => data.value?.totals ?? null);
const buckets = computed(() => data.value?.buckets ?? []);
const heatmap = computed(() => data.value?.heatmap ?? null);

/** 平台按钮：全部 + 后端下发的平台目录（显示名由适配器给）。 */
const platformOptions = computed(() => [
  { value: "all", label: "全部平台" },
  ...engine.platforms.map((p) => ({
    value: p.name,
    label: p.display_name || p.name,
  })),
]);

const platformLabel = computed(() =>
  platform.value === "all" ? "全部平台" : engine.platformLabel(platform.value)
);

const barColor = computed(() => platformBarColor(platform.value));

/** 折线图的主线：有 ai_call 才画 token；否则退而画采集 + 筛选次数。 */
const lineSeriesLabel = computed(() =>
  buckets.value.some((b) => (b.ai_calls || 0) > 0)
    ? "token 合计（万）"
    : "采集 + 筛选次数"
);

// 跟随顶部平台标签（ADR-0018 决策 3）；页面里切「全部平台」不写回全局。
watch(
  () => engine.params.site,
  (site) => {
    if (site) platform.value = site;
  },
  { immediate: true }
);

/**
 * 选平台：具体平台走 engine.selectPlatform，让顶部标签跟页面保持一致；
 * 「全部平台」只是本页的临时视图，不动全局平台。
 */
function choosePlatform(value: string) {
  if (value === "all") {
    platform.value = "all";
    return;
  }
  if (value !== engine.params.site) engine.selectPlatform(value);
  else platform.value = value;
}

const isActive = computed(() => activePage.value === "stats");

// 页面用 v-show 保活：切回统计页时重新拉一次，避免看到上次的旧快照。
watch(
  [isActive, range, platform],
  () => {
    if (isActive.value) void load();
  },
  { immediate: true }
);

/** 请求序号：连点区间 / 平台时只认最后一次响应，旧响应直接丢弃。 */
let seq = 0;

async function load() {
  const current = ++seq;
  loading.value = true;
  error.value = "";
  try {
    const res = await api.getStats(range.value, platform.value);
    if (current !== seq) return;
    if (!res.ok) throw new Error(res.error || "接口返回失败");
    data.value = res;
  } catch (e) {
    if (current !== seq) return;
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    if (current === seq) loading.value = false;
  }
}
</script>

<template>
  <div class="stats-page h-full w-full overflow-y-auto">
    <div class="mx-auto w-full max-w-[1440px] px-4 py-4 lg:px-6 lg:py-5 pb-4 space-y-4">
      <!-- 标题 + 两个分段控件：时间范围 / 平台 -->
      <header class="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div class="min-w-0">
          <h1 class="text-lg font-semibold text-fg leading-tight">分析统计</h1>
          <p class="text-xs text-fg-muted mt-1">
            草稿填写与已送达分开计数；页面跟随顶部平台标签，也可切到全部平台。
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <div class="seg" role="group" aria-label="时间范围">
            <button
              v-for="r in RANGE_OPTIONS"
              :key="r.value"
              type="button"
              class="seg-btn"
              :class="{ 'is-on': range === r.value }"
              :aria-pressed="range === r.value"
              @click="range = r.value"
            >
              {{ r.label }}
            </button>
          </div>

          <div class="seg" role="group" aria-label="平台">
            <button
              v-for="p in platformOptions"
              :key="p.value"
              type="button"
              class="seg-btn"
              :class="{ 'is-on': platform === p.value }"
              :aria-pressed="platform === p.value"
              @click="choosePlatform(p.value)"
            >
              {{ p.label }}
            </button>
          </div>
        </div>
      </header>

      <div v-if="error" class="error-bar" role="alert">
        <span class="min-w-0">加载失败：{{ error }}</span>
        <button type="button" class="error-retry" @click="load">重试</button>
      </div>

      <StatCards :totals="totals" :loading="loading" />

      <div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <ChartCard
          title="填写与送达"
          desc="按时间分桶；草稿贴基线，送达叠在上面，跳过最上"
        >
          <template #legend>
            <span class="legend-item">
              <span class="swatch is-drafted" :style="{ background: barColor }"></span>
              草稿填写（未发送）
            </span>
            <span class="legend-item">
              <span class="swatch is-submitted" :style="{ background: barColor }"></span>
              已送达（对方收到）
            </span>
            <span class="legend-item">
              <span class="swatch is-skipped" :style="{ background: barColor }"></span>
              已跳过
            </span>
            <span class="legend-item">
              <span class="swatch is-collected"></span>
              采集到的岗位
            </span>
            <span class="legend-item">
              <span class="swatch is-platform"></span>
              柱子颜色跟随所选平台
            </span>
          </template>
          <BarChart :buckets="buckets" :platform="platform" :loading="loading" />
        </ChartCard>

        <ChartCard title="AI Token 趋势" desc="每个分桶的 token 合计，单位万">
          <template #legend>
            <span class="legend-item">
              <span class="swatch is-ai"></span>
              {{ lineSeriesLabel }}
            </span>
          </template>
          <LineChart :buckets="buckets" :loading="loading" />
        </ChartCard>

        <ChartCard
          class="xl:col-span-2"
          title="填写 / 送达日历"
          desc="单色蓝阶：颜色越深，当天填写与送达越多"
        >
          <Heatmap :heatmap="heatmap" :loading="loading" />
        </ChartCard>
      </div>

      <p v-if="data" class="foot-note">
        区间 <b>{{ RANGE_LABEL[range] }}</b>，平台 <b>{{ platformLabel }}</b>
        ｜ 读入事件 <b>{{ data.event_count || 0 }}</b> 条
        <template v-if="data.bad_lines">｜ 跳过坏行 <b>{{ data.bad_lines }}</b> 条</template>
        ｜ 采集 <b>{{ totals?.collects || 0 }}</b> 次，筛选
        <b>{{ totals?.screens || 0 }}</b> 次
        <span v-if="loading" class="foot-updating">· 更新中…</span>
      </p>
      <p v-else-if="loading" class="foot-note">正在读取事件流…</p>
    </div>
  </div>
</template>

<style scoped>
/* 图表配色：浅色下各自够深、深色下一档提亮。骨架仍走项目统一 token。 */
.stats-page {
  --c-drafted: #1a7f37;
  --c-ai: #b45309;
  --c-boss: #2563eb;
  --c-zhaopin: #b45309;
  --c-xhs: #dc2626;
  --c-collected: #0f766e;
  --c-all: #6d4fc4;
}
:global(.dark) .stats-page {
  --c-drafted: #3fb950;
  --c-ai: #d29922;
  --c-boss: #5b9cf8;
  --c-zhaopin: #d29922;
  --c-xhs: #f87171;
  --c-collected: #2dd4bf;
  --c-all: #9070e0;
}

.seg {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: 11px;
  border: 1px solid var(--bg-border);
  background: var(--bg-raised);
}
.seg-btn {
  padding: 4px 10px;
  border-radius: 8px;
  border: 0;
  background: transparent;
  color: var(--fg-muted);
  font-size: 12px;
  line-height: 1.5;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.12s ease, color 0.12s ease;
}
.seg-btn:hover {
  color: var(--fg);
  background: var(--glass-bg-hover);
}
.seg-btn.is-on {
  background: var(--accent);
  color: var(--accent-fg);
  font-weight: 500;
}
.seg-btn.is-on:hover {
  background: var(--accent);
  color: var(--accent-fg);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.swatch {
  width: 11px;
  height: 11px;
  border-radius: 3px;
  flex: none;
}
.swatch.is-drafted {
  outline: 1px dashed var(--fg-muted);
  outline-offset: 1px;
}
.swatch.is-submitted {
  opacity: 0.6;
}
.swatch.is-skipped {
  opacity: 0.32;
}
.swatch.is-collected {
  background: var(--c-collected);
}
.swatch.is-ai {
  background: var(--c-ai);
}
.swatch.is-platform {
  background: linear-gradient(
    90deg,
    var(--c-boss) 0 33%,
    var(--c-all) 33% 66%,
    var(--c-zhaopin) 66% 100%
  );
}

.error-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 14px;
  border-radius: 12px;
  border: 1px solid rgba(229, 72, 77, 0.3);
  background: rgba(229, 72, 77, 0.08);
  color: var(--danger);
  font-size: 12px;
}
.error-retry {
  flex: none;
  padding: 3px 10px;
  border-radius: 8px;
  border: 1px solid rgba(229, 72, 77, 0.35);
  background: transparent;
  color: var(--danger);
  font-size: 12px;
  cursor: pointer;
}
.error-retry:hover {
  background: rgba(229, 72, 77, 0.12);
}

.foot-note {
  margin: 2px 0 0;
  font-size: 11.5px;
  line-height: 1.8;
  color: var(--fg-subtle);
}
.foot-note b {
  color: var(--fg-muted);
  font-weight: 600;
}
.foot-updating {
  color: var(--fg-subtle);
}
</style>
