<!--
  使用边界入口 —— 主界面只占一行很淡的小链接，不抢注意力。
  点开才用弹窗展示完整内容（半自动说明 + 风险）。

  为什么不做成常驻黄条：一整条黄条太突兀、占顶部空间，还关不掉。
  但风险/边界又不能彻底藏起来（法律上要有知情入口），所以折中成一行小链接：
  永远找得到，但平时不打扰。见 ADR-0017。
-->
<script setup lang="ts">
import { ref } from "vue";
import { GlassDialog } from "@/ui/components/dialog";
import { GlassButton } from "@/ui/components/button";

const open = ref(false);

// 半自动口径：先讲「工具只做前置、关键动作你来点」，再说风险低、可控。
// 这条主线必须和 OnboardingTour 的风险页一致（见 ADR-0017）。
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
</script>

<template>
  <!-- 固定在右下角，不占文档流、不抢顶部空间（见 ADR-0017）。 -->
  <div class="fixed bottom-4 right-4 z-30">
    <button
      type="button"
      class="inline-flex items-center gap-1 text-[11px] text-fg-subtle hover:text-fg-muted transition-colors rounded-full px-2.5 py-1 bg-bg-panel/80 border border-bg-border backdrop-blur-sm"
      @click="open = true"
    >
      <span aria-hidden="true">ⓘ</span>
      <span>使用边界与风险 · 了解详情</span>
    </button>
  </div>

  <GlassDialog v-model="open" title="使用边界与风险" icon="ⓘ" width="32rem">
    <div class="flex flex-col gap-4 text-sm leading-relaxed">
      <!-- 先讲半自动 -->
      <section class="flex flex-col gap-1.5">
        <h4 class="text-xs font-semibold text-fg">这个工具是怎么工作的</h4>
        <p class="text-xs text-fg-muted">
          它是<strong class="text-fg">半自动</strong>的：帮你把重复的准备工作做完，最后一步交给你。
        </p>
        <ul class="flex flex-col gap-1 text-xs text-fg-muted">
          <li v-for="(point, i) in howItWorks" :key="i" class="flex gap-1.5">
            <span class="shrink-0 text-emerald-500" aria-hidden="true">✓</span>
            <span>{{ point }}</span>
          </li>
        </ul>
      </section>

      <!-- 再谈边界/风险 -->
      <section class="flex flex-col gap-1.5 rounded-xl border border-bg-border bg-bg-raised/50 px-3 py-2.5">
        <h4 class="text-xs font-semibold text-fg">使用边界</h4>
        <ul class="flex flex-col gap-1 text-xs text-fg-muted">
          <li v-for="(point, i) in boundaries" :key="i" class="flex gap-1.5">
            <span class="shrink-0" aria-hidden="true">·</span>
            <span>{{ point }}</span>
          </li>
        </ul>
      </section>

      <p class="text-[11px] text-fg-subtle">
        继续使用即表示你已知悉并接受上述边界，完整声明见
        <span class="font-medium text-fg-muted">LEGAL.md</span>。
      </p>
    </div>

    <template #footer>
      <GlassButton variant="solid" size="sm" @click="open = false">
        我知道了
      </GlassButton>
    </template>
  </GlassDialog>
</template>
