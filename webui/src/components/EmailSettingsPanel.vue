<!--
  邮件设置（ADR-0010）。

  两块内容都**自己存自己**：凭据一个保存按钮，作品附件选完即存。
  刻意没有的东西：
  - 每日上限 / 发送间隔：风控参数，露出来就会被调成「100 封 / 0 秒」
  - 授权码回显：掩码没有可用性价值（改不了，只能重填），只多一条泄露路径
-->
<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { emailApi, type EmailSettings, type EmailTestResult } from "@/api";

const emit = defineEmits<{ (e: "saved"): void }>();

const loading = ref(false);
const saving = ref(false);
const testing = ref(false);
const picking = ref<"video" | "image" | "">("");
const loadError = ref("");

const settings = ref<EmailSettings | null>(null);

// 表单字段：只有这些是「待保存」的，保存成功后以前端值为准
const form = ref({
  user: "",
  sender_name: "",
  github: "",
  host: "",
  port: 465,
  use_tls: true,
  password: "",
});

const showAdvanced = ref(false);
const feedback = ref<{ kind: "ok" | "warn" | "err"; text: string } | null>(null);
const testResult = ref<EmailTestResult | null>(null);

const suggestion = computed(() => settings.value?.suggestion);
const helpText = computed(() => suggestion.value?.help_text || "");
const helpUrl = computed(() => suggestion.value?.help_url || "");
const notRecognized = computed(() => settings.value ? !settings.value.suggestion.recognized : false);
const envOverride = computed(() =>
  Boolean(settings.value?.env_override) || settings.value?.source === "env",
);

function applySettings(s: EmailSettings) {
  settings.value = s;
  form.value = {
    user: s.user,
    sender_name: s.sender_name,
    github: s.github,
    host: s.host,
    port: s.port || 465,
    use_tls: s.use_tls !== false,
    password: "",
  };
  // 认不出服务商、或者服务器被手改过，就把高级展开 —— 别让人猜东西藏哪
  showAdvanced.value = !s.suggestion.recognized && Boolean(s.user);
}

async function load() {
  loading.value = true;
  loadError.value = "";
  try {
    applySettings(await emailApi.settings());
  } catch (e) {
    loadError.value = (e as Error)?.message || "读取失败";
  } finally {
    loading.value = false;
  }
}

/**
 * 邮箱域名变了就重新推导服务器。
 * 只在「用户还没手填服务器」时覆盖 —— 手填过的值不该被自动值顶掉。
 */
async function onUserBlur() {
  const user = form.value.user.trim();
  if (!user.includes("@")) return;
  if (form.value.host.trim() && !notRecognized.value) return;
  try {
    const fresh = await emailApi.settings();
    settings.value = fresh;
    if (fresh.suggestion.recognized) {
      form.value.host = fresh.suggestion.host;
      form.value.port = fresh.suggestion.port;
      form.value.use_tls = fresh.suggestion.use_tls;
      showAdvanced.value = false;
    } else {
      showAdvanced.value = true;
    }
  } catch {
    /* 推导失败不阻断手填 */
  }
}

async function save() {
  saving.value = true;
  feedback.value = null;
  testResult.value = null;
  try {
    const payload: Record<string, unknown> = {
      user: form.value.user.trim(),
      sender_name: form.value.sender_name.trim(),
      github: form.value.github.trim(),
      test: true,
    };
    if (form.value.host.trim()) {
      payload.host = form.value.host.trim();
      payload.port = form.value.port;
      payload.use_tls = form.value.use_tls;
    }
    if (form.value.password) payload.password = form.value.password;

    const res = await emailApi.save(payload);
    if (!res.ok) {
      feedback.value = { kind: "err", text: res.error || "保存失败" };
      return;
    }
    testResult.value = res.test || null;
    if (res.warnings?.length) {
      feedback.value = { kind: "warn", text: res.warnings.join("；") };
    } else if (res.test && !res.test.ok) {
      feedback.value = {
        kind: "warn",
        text: `已保存，但连接测试没通过：${res.test.error || res.test.reason}`,
      };
    } else {
      feedback.value = { kind: "ok", text: "已保存，连接正常" };
    }
    form.value.password = "";
    await load();
    emit("saved");
  } catch (e) {
    feedback.value = { kind: "err", text: (e as Error)?.message || "保存失败" };
  } finally {
    saving.value = false;
  }
}

async function testNow() {
  testing.value = true;
  testResult.value = null;
  try {
    const payload: Record<string, unknown> = {};
    if (form.value.password) payload.password = form.value.password;
    if (form.value.host.trim()) {
      payload.host = form.value.host.trim();
      payload.port = form.value.port;
      payload.use_tls = form.value.use_tls;
    }
    const res = await emailApi.test(payload);
    testResult.value = res;
    feedback.value = res.ok
      ? { kind: "ok", text: `连接正常（${res.elapsed ?? "?"} 秒）` }
      : { kind: "err", text: res.error || "连接失败" };
  } catch (e) {
    feedback.value = { kind: "err", text: (e as Error)?.message || "连接失败" };
  } finally {
    testing.value = false;
  }
}

async function pick(kind: "video" | "image") {
  picking.value = kind;
  feedback.value = null;
  try {
    const res = await emailApi.pick(kind);
    if ((res as { cancelled?: boolean }).cancelled) {
      feedback.value = { kind: "warn", text: "没有选择文件" };
      return;
    }
    if ((res as { ok?: boolean }).ok === false) {
      feedback.value = { kind: "err", text: (res as { error?: string }).error || "选文件失败" };
      return;
    }
    await load();
    emit("saved");
  } catch (e) {
    feedback.value = { kind: "err", text: (e as Error)?.message || "选文件失败" };
  } finally {
    picking.value = "";
  }
}

async function remove(kind: "video" | "image") {
  picking.value = kind;
  try {
    await emailApi.remove(kind);
    await load();
    emit("saved");
  } catch (e) {
    feedback.value = { kind: "err", text: (e as Error)?.message || "移除失败" };
  } finally {
    picking.value = "";
  }
}

function humanSize(bytes: number): string {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

watch(
  () => form.value.user,
  () => {
    if (!form.value.user.includes("@")) return;
    // 域名变化时浏览器不给提示，这里只在本地清掉「已配置」的错觉
    if (settings.value?.has_password === false) testResult.value = null;
  },
);

onMounted(load);
defineExpose({ reload: load });
</script>

<template>
  <section class="space-y-5">
    <p v-if="loadError" class="text-[12px] text-bad">{{ loadError }}</p>

    <!-- 环境变量覆盖：不提示的话会出现「我改了密码怎么还登录失败」 -->
    <div
      v-if="envOverride"
      class="rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-2.5 text-[12px] text-amber-300"
    >
      当前凭据来自环境变量（{{ settings?.env_keys.join(" / ") || "BOSS_SMTP_*" }}），
      在这里修改<strong>不会生效</strong>。要么去掉环境变量，要么改那边的值。
    </div>

    <div class="rounded-xl border border-bg-border bg-bg-raised/60 p-4 space-y-4">
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-semibold text-fg">发件账号</h3>
        <span class="text-[11px] text-fg-subtle">
          来源：{{ { env: "环境变量", secrets: "加密存储", file: "配置文件", none: "未配置" }[settings?.source || "none"] }}
        </span>
      </div>

      <div>
        <label class="field-label">发件邮箱 *</label>
        <input
          v-model="form.user"
          class="input"
          placeholder="me@qq.com"
          autocomplete="off"
          @blur="onUserBlur"
        />
        <p class="text-[11px] text-fg-subtle mt-1">
          简历投递的发件人就是它，HR 回复也回这里
        </p>
      </div>

      <div>
        <label class="field-label">
          授权码 *
          <span v-if="settings?.has_password" class="text-[11px] text-emerald-400 ml-1">已配置</span>
        </label>
        <input
          v-model="form.password"
          type="password"
          class="input"
          :placeholder="settings?.has_password ? '已配置，重新填写可覆盖' : '不是登录密码，是单独生成的授权码'"
          autocomplete="new-password"
        />
        <p class="text-[11px] text-fg-subtle mt-1 leading-relaxed">
          {{ helpText }}
          <a
            v-if="helpUrl"
            :href="helpUrl"
            target="_blank"
            rel="noreferrer"
            class="text-fg-muted underline decoration-dotted"
          >怎么获取？</a>
        </p>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="field-label">发件人显示名 *</label>
          <input v-model="form.sender_name" class="input" placeholder="张三" />
        </div>
        <div>
          <label class="field-label">GitHub（可选）</label>
          <input v-model="form.github" class="input" placeholder="https://github.com/you" />
        </div>
      </div>

      <button
        type="button"
        class="text-[11px] text-fg-subtle hover:text-fg transition-colors"
        @click="showAdvanced = !showAdvanced"
      >
        {{ showAdvanced ? "收起高级设置" : "高级：SMTP 服务器（一般不填）" }}
      </button>

      <div v-if="showAdvanced" class="grid grid-cols-3 gap-3">
        <div class="col-span-2">
          <label class="field-label">SMTP 服务器</label>
          <input v-model="form.host" class="input" placeholder="smtp.qq.com" />
        </div>
        <div>
          <label class="field-label">端口</label>
          <input v-model.number="form.port" type="number" class="input" placeholder="465" />
        </div>
        <p class="col-span-3 text-[11px] text-fg-subtle leading-relaxed">
          465 走 SSL，587 走 STARTTLS。填错端口的表现是「连不上」，不是「授权码错」。
          <span v-if="notRecognized" class="text-amber-400">没认出这个邮箱服务商，需要手动填写。</span>
        </p>
      </div>

      <div class="flex items-center gap-2 pt-1">
        <button class="btn btn-primary" :disabled="saving" @click="save">
          {{ saving ? "保存中…" : "保存" }}
        </button>
        <button class="glass-btn" :disabled="testing" @click="testNow">
          {{ testing ? "测试中…" : "测试连接" }}
        </button>
      </div>

      <p
        v-if="feedback"
        class="text-[12px] leading-relaxed"
        :class="{
          'text-emerald-400': feedback.kind === 'ok',
          'text-amber-400': feedback.kind === 'warn',
          'text-bad': feedback.kind === 'err',
        }"
      >
        {{ feedback.text }}
      </p>
    </div>

    <!-- 作品附件：两个槽位语义不同，投递方式不同 -->
    <div class="rounded-xl border border-bg-border bg-bg-raised/60 p-4 space-y-4">
      <div>
        <h3 class="text-sm font-semibold text-fg">作品附件（可选）</h3>
        <p class="text-[11px] text-fg-subtle mt-1 leading-relaxed">
          视频作为附件随信发；截图内嵌在正文里，收件人不用点开就能看到。
        </p>
      </div>

      <div v-for="slot in ([
        { kind: 'video' as const, label: '演示视频', hint: `上限 ${settings?.limits.video_mb ?? 25}MB，收件人要下载才能看` },
        { kind: 'image' as const, label: '展示截图', hint: `上限 ${settings?.limits.image_mb ?? 5}MB，会直接显示在正文里` },
      ])" :key="slot.kind" class="space-y-1.5">
        <label class="field-label !mb-0">{{ slot.label }}</label>
        <div class="flex items-center gap-2">
          <div class="flex-1 min-w-0 text-[12px]">
            <template v-if="slot.kind === 'video' ? settings?.demo_video?.path : settings?.showcase_image?.path">
              <span class="text-fg truncate">
                {{ slot.kind === 'video' ? settings?.demo_video?.name : settings?.showcase_image?.name }}
              </span>
              <span class="text-fg-subtle ml-2">
                {{ humanSize(slot.kind === 'video' ? (settings?.demo_video?.size ?? 0) : (settings?.showcase_image?.size ?? 0)) }}
              </span>
              <span
                v-if="!(slot.kind === 'video' ? settings?.demo_video?.exists : settings?.showcase_image?.exists)"
                class="text-bad ml-2"
              >文件不见了</span>
            </template>
            <span v-else class="text-fg-subtle">未选择</span>
          </div>
          <button
            class="btn text-[12px]"
            :disabled="picking !== ''"
            @click="pick(slot.kind)"
          >
            {{ picking === slot.kind ? "…" : "选择文件" }}
          </button>
          <button
            v-if="slot.kind === 'video' ? settings?.demo_video?.path : settings?.showcase_image?.path"
            class="btn text-[12px]"
            :disabled="picking !== ''"
            @click="remove(slot.kind)"
          >移除</button>
        </div>
        <p class="text-[11px] text-fg-subtle">{{ slot.hint }}</p>
      </div>
    </div>
  </section>
</template>
