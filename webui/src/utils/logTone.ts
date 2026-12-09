/**
 * 日志行的颜色分级。
 *
 * 采集器打的日志前缀比 `level` 字段更能说明性质：`[+]` 成功、`[!]`/`[*]`
 * 警告。所以先看正文，再看 level。放成纯函数，测试不用起界面。
 */

export type LogTone = "success" | "warning" | "error" | "normal";

/**
 * - 红色：level 是 error，或正文含「失败」（`[!] 采集失败` 属于错误）
 * - 绿色：`[+]`
 * - 琥珀：`[!]` / `[*]` 或 level 是 warn
 * - 其余：普通灰
 */
export function logTone(level: string, msg: string): LogTone {
  const text = msg || "";
  if (level === "error" || text.includes("失败")) return "error";
  if (text.includes("[+]")) return "success";
  if (level === "warn" || text.includes("[!]") || text.includes("[*]")) {
    return "warning";
  }
  return "normal";
}