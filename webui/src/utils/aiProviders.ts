/**
 * 设置弹窗「服务商 → Base URL」的纯逻辑。
 *
 * 这里只做映射和字符串归一化，不碰网络、不碰 DOM，所以能直接用
 * `node --test` 跑（见 tests/js/ai_providers.test.mjs）。
 *
 * 两条硬约束来自 ADR-0006 与 docs/subsystems/ai-credentials.md：
 * - 预设**只填 base_url**，不填默认模型名（模型名变化快，写死的半年后就错）；
 * - 归一化规则必须和后端 `server/app.py` 的 `_normalize_base_url` 一致，
 *   否则界面显示的地址和真正存下的地址不是一个值，用户会以为没生效。
 */

export interface ProviderPreset {
  /** 存进 `provider` 字段的稳定 id，不用中文名，避免改文案就改坏已存配置 */
  value: string;
  /** 界面显示名 */
  label: string;
  /** 预设地址；空串表示「自定义」，不预填任何内容 */
  base_url: string;
}

/** 「自定义」用的固定 id：地址由用户填，不该被预设覆盖。 */
export const CUSTOM_PROVIDER = "custom";

/** Base URL 末尾这个后缀由 client.py 自己拼，带了会 404（报错看起来像 key 错了）。 */
const CHAT_COMPLETIONS_SUFFIX = "/chat/completions";

/** 预设服务商，base_url 逐字照抄任务书表格，别在这里「顺手优化」。 */
export const AI_PROVIDER_PRESETS: ProviderPreset[] = [
  { value: "deepseek", label: "DeepSeek", base_url: "https://api.deepseek.com/v1" },
  {
    value: "dashscope",
    label: "通义千问",
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1",
  },
  { value: "zhipu", label: "智谱 GLM", base_url: "https://open.bigmodel.cn/api/paas/v4" },
  { value: "moonshot", label: "月之暗面", base_url: "https://api.moonshot.cn/v1" },
  { value: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1" },
  { value: "ollama", label: "本地 Ollama", base_url: "http://127.0.0.1:11434/v1" },
  { value: CUSTOM_PROVIDER, label: "自定义", base_url: "" },
];

/** 服务商下拉的选项（选中值 → 显示名），顺序与预设表一致。 */
export function providerOptions(): { label: string; value: string }[] {
  return AI_PROVIDER_PRESETS.map((p) => ({ label: p.label, value: p.value }));
}

/**
 * 预设服务商对应的地址。自定义、未知 id、空串一律返回空串——
 * 调用方据此判断「选中这个选项后要不要覆盖用户已经填好的地址」。
 */
export function providerPresetUrl(provider: string | null | undefined): string {
  const hit = AI_PROVIDER_PRESETS.find((p) => p.value === (provider || ""));
  return hit ? hit.base_url : "";
}

/** 是否是「地址由用户自己填」的状态（自定义，或者压根还没配）。 */
export function isCustomProvider(provider: string | null | undefined): boolean {
  const value = provider || "";
  return value === "" || value === CUSTOM_PROVIDER;
}

/**
 * 切换服务商后 Base URL 该变成什么。
 *
 * 选预设 → 填预设地址；选「自定义」/未知 → 保留用户当前填的值（多半是在预设地址
 * 上改端口或换成代理域名，清空反而让人重打一遍）。
 * 约定：只碰地址，不动已填的 key 和 model（ai-credentials.md 交互约定第 1 条）。
 */
export function resolveBaseUrl(
  provider: string | null | undefined,
  current: string | null | undefined
): string {
  const preset = providerPresetUrl(provider);
  if (preset) return preset;
  return current || "";
}

/**
 * 规整 Base URL：去首尾空白 → 去尾部斜杠 → 去尾部 `/chat/completions`（可能叠了不止一层，
 * 例如从文档里整段复制过来）→ 再去一次尾部斜杠。
 *
 * 空串、「https:」这种只剩协议的残值都按「未填」处理（返回空串），
 * 让「测试连接」「获取模型」跟着置灰，而不是拿一个必然失败的地址去发请求。
 */
export function normalizeBaseUrl(url: string | null | undefined): string {
  let value = (url || "").trim();
  if (!value) return "";
  // 只剩协议（`https://`、`http:`、`https:/`）：不是可用地址
  if (/^https?:?\/*$/i.test(value)) return "";
  value = value.replace(/\/+$/, "");
  while (value.toLowerCase().endsWith(CHAT_COMPLETIONS_SUFFIX)) {
    value = value.slice(0, -CHAT_COMPLETIONS_SUFFIX.length).replace(/\/+$/, "");
  }
  return value;
}

/** 地址是否已经填到能用（归一化后非空）。 */
export function hasBaseUrl(url: string | null | undefined): boolean {
  return normalizeBaseUrl(url) !== "";
}

/**
 * 判断这份配置该高亮哪个服务商选项。
 *
 * 后端存的是 `provider` 字符串，但用户可能直接从 `config.yaml` 抄了地址、
 * 没写 provider；那时按 base_url 反查预设，让下拉显示「DeepSeek」而不是空的
 * 「请选择」。都认不出来就是自定义。
 */
export function detectProvider(
  provider: string | null | undefined,
  baseUrl: string | null | undefined
): string {
  const value = (provider || "").trim();
  if (value && AI_PROVIDER_PRESETS.some((p) => p.value === value)) return value;
  const normalized = normalizeBaseUrl(baseUrl);
  if (!normalized) return CUSTOM_PROVIDER;
  const hit = AI_PROVIDER_PRESETS.find(
    (p) => p.base_url && normalizeBaseUrl(p.base_url) === normalized
  );
  return hit ? hit.value : CUSTOM_PROVIDER;
}
