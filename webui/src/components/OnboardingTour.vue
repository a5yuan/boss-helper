<script setup lang="ts">
import { computed, ref, watch, nextTick } from "vue";
import { GlassSpotlight2 } from "@/ui/components/highlight";
import { GlassButton } from "@/ui/components/button";
import { GlassCard } from "@/ui/components/card";
import { GlassCheckbox } from "@/ui/components/checkbox";
import { GlassTag } from "@/ui/components/tag";
import { useEngine } from "@/stores/engine";

const props = defineProps<{
  modelValue: boolean;
}>();

const emit = defineEmits<{
  (e: "update:modelValue", v: boolean): void;
  (e: "update:tab", v: "logs" | "results"): void;
}>();

const currentStep = ref(0);

// 风险页必须当场勾选，才允许「我已了解」；跨会话记忆用 RISK_ACK_KEY
const riskChecked = ref(false);
const riskAcknowledged = ref(false);
const isRiskStep = computed(() => !!steps[currentStep.value]?.requiresAck);
// 已确认过风险的老用户，重新打开引导时停在欢迎页，不再拦一次
const canGoPrev = computed(
  () => currentStep.value > (riskAcknowledged.value ? 1 : 0)
);

type Placement = "right" | "left" | "top" | "bottom";

interface TourStep {
  title: string;
  desc: string;
  target: string | null;
  position: Placement | "center";
  /** 这一步的目标元素在哪个页面。切步时先切过去，否则聚光灯找不到目标（rect 全 0）。 */
  page: "operation" | "jobs";
  /** 风险告知页：必须主动勾选确认才能继续 */
  requiresAck?: boolean;
}

// 使用边界：半自动口径 —— 先讲「工具只做前置、关键动作你来点」，再说风险低、可控。
// 和主界面 RiskNotice 同一套说法（见 ADR-0017），别两处各写一版。
const howItWorks = [
  "工具帮你采集岗位、AI 筛选、生成招呼语和邮件草稿，并把内容预填进输入框。",
  "真正的投递和发送由你本人在复核页点按钮完成 —— 工具不会替你点「发送」。",
];
const boundaries = [
  "个人求职辅助工具，仅供本人找工作使用，不用于商业代投。",
  "使用中请遵守各平台用户协议，控制操作频率，只使用本人真实登录的账号。",
  "因使用本工具产生的一切后果由使用者自行承担，作者不承担任何责任。",
  "不要用于群发骚扰、虚假简历或任何欺骗招聘方的场景。",
];

const RISK_ACK_KEY = "boss-helper:risk-acknowledged";

const steps: TourStep[] = [
  {
    title: "先了解它是怎么工作的",
    desc: "这是一个半自动工具：帮你把准备工作做完，关键动作交给你。勾选确认后继续。",
    target: null,
    position: "center",
    page: "operation",
    requiresAck: true,
  },
  {
    title: "欢迎使用云隼 👋",
    desc: "这是一款轻量、安全、且免去任何代码环境配置的桌面岗位分析整理工具。\n\n只需简单点击几下，即可自动化收集、整理及本地筛选你感兴趣的岗位。让我们用 1 分钟快速熟悉它的使用吧！",
    target: null,
    position: "center",
    page: "operation",
  },
  {
    title: "⚙️ 运行参数配置",
    desc: "在这里，你可以自定义你需要采集的岗位数量、薪资范围、使用的浏览器路径，以及设置最终保存结果的输出目录（默认输出到桌面）。",
    target: "#config-panel",
    position: "right",
    page: "operation",
  },
  {
    title: "🔄 自动与手动模式切换",
    desc: "【开启关键词】输入关键词和城市后，助手将全自动跳转检索；\n\n【关闭关键词】进入完全手动模式。你需要在 boss 页面自行搜索，确认页面是你想采集的数据后，再回到 APP 点击「开始提取」，助手才会开始阅读当前页面。同样支持防漏重和「无缝续接」。",
    target: "#keyword-search-card",
    position: "right",
    page: "operation",
  },
  {
    title: "🚀 一键启动助手",
    desc: "一切配置就绪后，点击此处的「启动助手」按钮。这会拉起一个干净受控的 Chrome/Edge 浏览器窗口。\n\n【首次启动】需要你在这个浏览器内扫码登录一次，之后再运行可完美自动复用登录态！",
    target: "#start-btn",
    position: "bottom",
    page: "operation",
  },
  {
    title: "📊 运行控制与实时日志",
    desc: "点击这里可以在「实时日志」与「岗位列表」之间自如切换。启动后在这里会打印每一条岗位的整理进度。这里也是你暂停、继续或停止整个数据整理的核心控制中心。",
    target: "#control-bar-main",
    position: "bottom",
    page: "operation",
  },
  {
    title: "📂 结果查看、筛选与导出",
    desc: "数据整理完毕后，切换到「岗位列表」Tab，你可以看到所有整理好的记录，通过我们优化后的极简「筛选」按钮可以进行多重秒级本地过滤，并一键导出为 Excel/Markdown。",
    target: "#result-table-panel",
    position: "top",
    page: "jobs",
  },
];

// ── GlassSpotlight 的气泡 ref ─────────────────────────────
const bubbleEl = ref<HTMLElement | null>(null);
const spotlightRef = ref<InstanceType<typeof GlassSpotlight2> | null>(null);

// ── 当前目标 DOM 元素 ───────────────────────────────────────
const currentTargetEl = ref<HTMLElement | null>(null);
const transitionDuration = ref(150);

// ── 气泡位置计算 ────────────────────────────────────────────
const bubbleStyle = ref<Record<string, string | number>>({});

const measureBubble = () => {
  if (!bubbleEl.value) return { w: 350, h: 200 };
  const r = bubbleEl.value.getBoundingClientRect();
  return { w: r.width || 350, h: r.height || 200 };
};

const scrollIntoViewIfNeeded = (el: HTMLElement) => {
  const rect = el.getBoundingClientRect();
  const viewportH = window.innerHeight;
  const viewportW = window.innerWidth;
  const margin = 80;
  if (
    rect.top < margin ||
    rect.bottom > viewportH - margin ||
    rect.left < 0 ||
    rect.right > viewportW
  ) {
    el.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
  }
};

const updateBubblePosition = () => {
  if (!props.modelValue) return;
  const step = steps[currentStep.value];
  if (!step) return;

  // 居中步骤（欢迎页）
  if (!step.target) {
    bubbleStyle.value = {
      top: "50%",
      left: "50%",
      transform: "translate(-50%, -50%)",
    };
    return;
  }

  const el = document.querySelector(step.target) as HTMLElement | null;
  if (!el) return;

  currentTargetEl.value = el;
  scrollIntoViewIfNeeded(el);

  const rect = el.getBoundingClientRect();
  const offset = 8;
  const viewportW = window.innerWidth;
  const viewportH = window.innerHeight;
  const padding = 16;
  const gap = 16;
  const { w: bubbleW, h: bubbleH } = measureBubble();

  const spaceRight = viewportW - rect.right - offset - gap - padding;
  const spaceLeft = rect.left - offset - gap - padding;
  const spaceBottom = viewportH - rect.bottom - offset - gap - padding;
  const spaceTop = rect.top - offset - gap - padding;

  const preferred = step.position === "center" ? "right" : step.position;
  const candidates: { placement: Placement; fits: boolean; space: number }[] = (
    ["right", "left", "bottom", "top"] as Placement[]
  ).map((p) => {
    const needW = p === "left" || p === "right";
    const need = needW ? bubbleW : bubbleH;
    const space =
      p === "right"
        ? spaceRight
        : p === "left"
        ? spaceLeft
        : p === "bottom"
        ? spaceBottom
        : spaceTop;
    return { placement: p, fits: space >= need, space };
  });

  let chosen = candidates.find((c) => c.placement === preferred && c.fits);
  if (!chosen) {
    const fits = candidates.filter((c) => c.fits);
    chosen = fits.length
      ? fits.reduce((a, b) => (a.space > b.space ? a : b))
      : candidates.reduce((a, b) => (a.space > b.space ? a : b));
  }

  const placement = chosen.placement;
  let top = 0;
  let left = 0;
  let transform = "none";

  if (placement === "right") {
    top = rect.top + rect.height / 2;
    left = rect.right + offset + gap;
    transform = "translateY(-50%)";
  } else if (placement === "left") {
    top = rect.top + rect.height / 2;
    left = rect.left - offset - gap;
    transform = "translate(-100%, -50%)";
  } else if (placement === "top") {
    top = rect.top - offset - gap;
    left = rect.left + rect.width / 2;
    transform = "translate(-50%, -100%)";
  } else {
    top = rect.bottom + offset + gap;
    left = rect.left + rect.width / 2;
    transform = "translate(-50%, 0)";
  }

  let topPx = top;
  let leftPx = left;
  const minTop = padding;
  const maxTop = viewportH - bubbleH - padding;
  if (placement === "left" || placement === "right") {
    topPx = Math.max(minTop, Math.min(maxTop, topPx));
  } else {
    const minLeft = bubbleW / 2 + padding;
    const maxLeft = viewportW - bubbleW / 2 - padding;
    leftPx = Math.max(minLeft, Math.min(maxLeft, leftPx));
    // top / bottom 也要夹：目标比气泡还高时（如整个岗位表），不夹的话
    // 气泡会被顶出屏幕，只剩下一半（step 7 就是这样）。
    // "top" 用 translateY(-100%)，砌点在气泡底边，可行区间不同。
    topPx = placement === "top"
      ? Math.max(bubbleH + padding, Math.min(viewportH - padding, topPx))
      : Math.max(minTop, Math.min(maxTop, topPx));
  }

  bubbleStyle.value = {
    top: `${topPx}px`,
    left: `${leftPx}px`,
    transform,
  };
};

// ── 步骤切换时先把页面切到目标所在页，再定位气泡 ───────────
// 之前只在这里写死了一个 `emit("update:tab", "results")`（只在第 6 步），
// 而第 6 步的目标 #control-bar-main 在**操作页** → 切到了岗位页、聚光灯找不到目标，
// 气泡叠在左上角。现在每一步都带 page，按步切页；回退也切回去。
function syncPage(stepIndex: number) {
  const step = steps[stepIndex];
  if (!step) return;
  emit("update:tab", step.page === "jobs" ? "results" : "logs");
}

watch(currentStep, (newStep, oldStep) => {
  if (newStep === 4 || oldStep === 4) {
    transitionDuration.value = 0;
  } else {
    transitionDuration.value = 150;
  }
  // 切页要等 DOM 显隐生效再量位置，否则量到的是上一页的 rect
  syncPage(newStep);
  nextTick(() => {
    requestAnimationFrame(() => updateBubblePosition());
  });
});

watch(
  () => props.modelValue,
  (val) => {
    if (val) {
      try {
        riskAcknowledged.value =
          localStorage.getItem(RISK_ACK_KEY) === "true";
      } catch {
        // 隐私模式 / localStorage 不可用：按「没确认过」处理，宁可多问一次
        riskAcknowledged.value = false;
      }
      riskChecked.value = false;
      // 没确认过风险就从风险页开始；确认过的老用户直接从欢迎页开始
      currentStep.value = riskAcknowledged.value ? 1 : 0;
      // 打开引导时先把页面摆到当前步的目标页（比如从岗位页打开，
      // 第 1/2 步之后的配置步骤都在操作页，不切过去就全都找不到目标）
      syncPage(currentStep.value);
      nextTick(() => {
        requestAnimationFrame(() => {
          updateBubblePosition();
        });
      });
    }
  }
);

// ── 按钮逻辑 ────────────────────────────────────────────────
const handleNext = () => {
  if (isRiskStep.value) {
    // 兜底：按钮虽已置灰，键盘/脚本触发也走同一条闸门
    if (!riskChecked.value) return;
    riskAcknowledged.value = true;
    try {
      localStorage.setItem(RISK_ACK_KEY, "true");
    } catch {
      // 存不进去只影响下次要不要再问一次，不影响本次继续
    }
  }
  if (currentStep.value < steps.length - 1) {
    currentStep.value++;
  } else {
    handleClose();
  }
};

const handlePrev = () => {
  if (canGoPrev.value) {
    currentStep.value--;
  }
};

const handleClose = () => {
  emit("update:modelValue", false);
  localStorage.setItem("boss-helper:onboarding-completed", "true");
  const engine = useEngine();
  engine.params.onboarding_completed = true;
};
</script>

<template>
  <GlassSpotlight2
    ref="spotlightRef"
    :model-value="modelValue"
    :target-el="currentTargetEl"
    :bubble-position="bubbleStyle"
    :show-pulse="true"
    :padding="8"
    :transition-duration="transitionDuration"
    glow-size="auto"
  >
    <!-- 默认气泡插槽 -->
    <div
      v-if="modelValue && steps[currentStep]?.target !== null"
      ref="bubbleEl"
      class="absolute w-[350px] max-w-[calc(100vw-32px)] z-[9997] flex pointer-events-auto"
      :class="transitionDuration > 0 ? 'transition-all duration-300 ease-out' : ''"
      :style="bubbleStyle"
    >
      <GlassCard padded class="flex flex-col gap-4 w-full !p-5 tour-card">
        <div class="flex items-center justify-between">
          <GlassTag variant="brand">
            步骤 {{ currentStep + 1 }} / {{ steps.length }}
          </GlassTag>
          <GlassButton variant="ghost" size="sm" @click="handleClose">
            跳过指引
          </GlassButton>
        </div>

        <div class="flex flex-col gap-2">
          <h3 class="text-base font-bold text-fg leading-snug">
            {{ steps[currentStep].title }}
          </h3>
          <p class="text-sm text-fg-muted whitespace-pre-wrap leading-relaxed">
            {{ steps[currentStep].desc }}
          </p>
        </div>

        <div class="flex items-center justify-between mt-2 pt-3 border-t border-bg-border/30">
          <div class="flex gap-1.5">
            <GlassButton
              v-if="currentStep > 0"
              variant="ghost"
              size="sm"
              @click="handlePrev"
            >
              上一步
            </GlassButton>
          </div>
          <GlassButton variant="solid" size="sm" @click="handleNext">
            {{ currentStep === steps.length - 1 ? "完成开启" : "下一步" }}
          </GlassButton>
        </div>
      </GlassCard>
    </div>

    <!-- 欢迎页气泡（居中，无 target） -->
    <div
      v-else-if="modelValue"
      class="fixed left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-[420px] max-w-[calc(100vw-32px)] z-[9997] flex pointer-events-auto"
    >
      <GlassCard padded class="flex flex-col gap-5 w-full !p-6 tour-card">
        <div class="flex items-center justify-between">
          <GlassTag variant="brand">
            步骤 {{ currentStep + 1 }} / {{ steps.length }}
          </GlassTag>
          <!-- 风险页不给「跳过」：这不是可选项，必须当场确认 -->
          <GlassButton
            v-if="!isRiskStep"
            variant="ghost"
            size="sm"
            @click="handleClose"
          >
            跳过指引
          </GlassButton>
        </div>

        <div class="flex flex-col gap-2">
          <h3 class="text-lg font-bold text-fg leading-snug">
            {{ steps[currentStep].title }}
          </h3>
          <p class="text-sm text-fg-muted whitespace-pre-wrap leading-relaxed">
            {{ steps[currentStep].desc }}
          </p>
        </div>

        <!-- 使用边界页：半自动说明 + 边界 + 主动勾选确认（见 ADR-0017） -->
        <template v-if="isRiskStep">
          <div class="flex flex-col gap-2">
            <h4 class="text-xs font-semibold text-fg">这个工具是怎么工作的</h4>
            <ul class="flex flex-col gap-1.5">
              <li
                v-for="(point, i) in howItWorks"
                :key="i"
                class="flex gap-1.5 text-xs leading-relaxed text-fg-muted"
              >
                <span class="shrink-0 text-emerald-500" aria-hidden="true">✓</span>
                <span>{{ point }}</span>
              </li>
            </ul>
          </div>
          <div class="flex flex-col gap-2 rounded-xl border border-bg-border bg-bg-raised/50 px-3 py-2.5">
            <h4 class="text-xs font-semibold text-fg">使用边界</h4>
            <ul class="flex flex-col gap-1.5">
              <li
                v-for="(point, i) in boundaries"
                :key="i"
                class="flex gap-1.5 text-xs leading-relaxed text-fg-muted"
              >
                <span class="shrink-0" aria-hidden="true">·</span>
                <span>{{ point }}</span>
              </li>
            </ul>
          </div>
          <div class="flex items-start gap-2 text-xs leading-relaxed text-fg-muted">
            <GlassCheckbox v-model="riskChecked" class="mt-0.5" />
            <!-- 点文字也能勾选：GlassCheckbox 是 button，原生 label 不会替它转发点击 -->
            <span class="cursor-pointer select-none" @click="riskChecked = !riskChecked">
              我已了解它是半自动工具、投递发送由我本人确认，并接受上述使用边界
            </span>
          </div>
        </template>

        <div class="flex items-center justify-between mt-2 pt-3 border-t border-bg-border/30">
          <div class="flex gap-1.5">
            <GlassButton
              v-if="canGoPrev"
              variant="ghost"
              size="sm"
              @click="handlePrev"
            >
              上一步
            </GlassButton>
          </div>
          <GlassButton
            variant="solid"
            size="sm"
            :disabled="isRiskStep && !riskChecked"
            @click="handleNext"
          >
            {{
              isRiskStep
                ? "我已了解并继续"
                : currentStep === steps.length - 1
                ? "完成开启"
                : "下一步"
            }}
          </GlassButton>
        </div>
      </GlassCard>
    </div>
  </GlassSpotlight2>
</template>

<style scoped>
/* 引导卡片跟主界面用同一套浅色玻璃卡，不再反色（见 ADR-0017）。
   只加一点投影，让它在聚光灯遮罩上浮起来、有层次。 */
.tour-card {
  box-shadow:
    0 16px 48px -12px rgba(17, 17, 19, 0.28),
    inset 0 1px 0 rgba(255, 255, 255, 0.7) !important;
}
</style>

