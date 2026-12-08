/**
 * 设置弹窗「简历 / 提示词」两块的纯逻辑。
 *
 * 这里只做字符串与下标运算，不碰网络、不碰 DOM，所以能直接用
 * `node --test` 跑（见 tests/js/ai_content_config.test.mjs）。
 *
 * 三条约定来自 ADR-0007 与 docs/subsystems/ai-content-config.md：
 * - 简历是**路径引用**，界面只存路径 + 标签 + 关键词，不复制文件；
 * - 默认简历按**标签**路由（后端 `default_resume` 是 label，不是下标），
 *   所以空标签必须回退成文件名，否则默认项会悄悄落到第一条；
 * - 保存提示词只发**改过的那一半**：把没动的另一半也发上去，会把
 *   `is_custom_*` 变成 true，用户会以为自己改过系统提示词。
 */

/** 界面上一行简历（关键词先按字符串编辑，提交时才拆成数组）。 */
export interface ResumeDraftRow {
  label: string;
  path: string;
  keywordsText: string;
  /** 服务端现查的结果；false 只标红，不阻止保存（用户可能只是暂时挪走了文件） */
  exists: boolean;
}

/** `PUT /api/ai/resumes` 的一项。 */
export interface ResumeEntryPayload {
  path: string;
  label: string;
  keywords: string[];
}

/** `PUT /api/ai/resumes` 的 body。 */
export interface ResumesPayload {
  resumes: ResumeEntryPayload[];
  default_resume: string;
}

/** `PUT /api/ai/prompts` 的 body：缺的一半表示「这一半不动」。 */
export interface PromptsPayload {
  system?: string;
  user?: string;
}

/** 关键词分隔符：中英文逗号、顿号、分号、换行、制表符都当分隔（用户不会只用一种）。 */
const KEYWORD_SEPARATORS = /[,，、;；\r\n\t]+/;

/**
 * 关键词字符串 → 数组。
 *
 * 去空白、去空项、**按大小写不敏感去重**（`Vue, vue` 是同一个方向），
 * 保留用户写的原始大小写与顺序（后端只做包含匹配，顺序无关但人看着舒服）。
 */
export function parseKeywords(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of String(text ?? "").split(KEYWORD_SEPARATORS)) {
    const word = raw.trim();
    if (!word) continue;
    const key = word.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(word);
  }
  return out;
}

/** 数组 → 界面上的逗号分隔字符串（与 `parseKeywords` 互逆）。 */
export function formatKeywords(list: string[]): string {
  return (list || []).map((k) => String(k ?? "").trim()).filter(Boolean).join(", ");
}

/** 取路径里的文件名（同时认 Windows 的 `\` 和 UNC/forward 的 `/`）。 */
export function fileNameOf(path: string): string {
  const parts = String(path ?? "").split(/[\\/]/);
  return parts[parts.length - 1] || "";
}

/** 文件名去扩展名，用作「添加简历」时预填的标签。 */
export function defaultLabelForPath(path: string): string {
  const name = fileNameOf(path);
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(0, dot) : name;
}

/**
 * 实际写进配置的标签：用户填的优先，空着回退成文件名。
 *
 * 后端也用 basename 兜底，但 `default_resume` 是标签而不是下标——界面算默认项
 * 时若用空串，默认会落到第一条，和用户点的那条不是一个。
 */
export function resumeLabel(row: { label?: string; path?: string }): string {
  const label = String(row?.label ?? "").trim();
  if (label) return label;
  return defaultLabelForPath(String(row?.path ?? ""));
}

/**
 * 路径过长时中间省略（`D:/…/示例用户_Agent.md`）。
 *
 * 头尾两端比中间有用：头是盘符和一级目录，尾是文件名。所以尾部留大头。
 * 返回长度不会超过 `max`（短于 `max` 的原样返回）。
 */
export function ellipsisMiddle(text: string, max = 48): string {
  const value = String(text ?? "");
  if (!Number.isFinite(max) || max <= 0) return "";
  if (value.length <= max) return value;
  if (max === 1) return "…";
  const keep = max - 1; // 一个字符留给省略号
  const head = Math.max(1, Math.floor(keep * 0.3));
  const tail = keep - head;
  if (tail <= 0) return value.slice(0, keep) + "…";
  return value.slice(0, head) + "…" + value.slice(value.length - tail);
}

/**
 * 删掉一行之后，默认项应该落在哪一行（`-1` = 一条不剩）。
 *
 * 规则（任务书）：删的是默认那条时默认落到剩下的第一条；删的是它前面的行时
 * 默认跟着前移一格；其余不动。一条不剩返回 `-1`，界面据此禁止保存。
 */
export function defaultIndexAfterRemove(
  count: number,
  defaultIndex: number,
  removedIndex: number
): number {
  const remaining = count - 1;
  if (remaining <= 0) return -1;
  if (removedIndex === defaultIndex) return 0;
  if (removedIndex < defaultIndex) return defaultIndex - 1;
  return defaultIndex;
}

/** 一条都不剩时不许保存；顺手挡住没有路径的行（后端会回 400「第 N 条没有填路径」）。 */
export function canSaveResumes(rows: ResumeDraftRow[]): boolean {
  if (!rows || rows.length === 0) return false;
  return rows.every((row) => String(row?.path ?? "").trim() !== "");
}

/**
 * 列表 → PUT body。默认项按下标取标签，取不到给空串（后端会回落到第一条）。
 */
export function buildResumesPayload(
  rows: ResumeDraftRow[],
  defaultIndex: number
): ResumesPayload {
  const entries: ResumeEntryPayload[] = (rows || []).map((row) => ({
    label: resumeLabel(row),
    path: String(row?.path ?? "").trim(),
    keywords: parseKeywords(row?.keywordsText ?? ""),
  }));
  const picked = entries[defaultIndex];
  return { resumes: entries, default_resume: picked ? picked.label : "" };
}

/**
 * 只把**改过的那一半**放进 body。
 *
 * 两半都发会把没动的那一半也写成覆盖文件，界面随即显示「已自定义」，
 * 用户会误以为自己改过它。两半都没改时返回空对象，调用方据此提示「没有改动」。
 */
export function buildPromptsPayload(
  loaded: { system: string; user: string },
  next: { system: string; user: string }
): PromptsPayload {
  const payload: PromptsPayload = {};
  if (next.system !== loaded.system) payload.system = next.system;
  if (next.user !== loaded.user) payload.user = next.user;
  return payload;
}
