import test from "node:test";
import assert from "node:assert/strict";
import { logTone } from "../../webui/src/utils/logTone.ts";

test("[+] 成功是绿色", () => {
  assert.equal(logTone("info", "[+] 已采集 5 条"), "success");
});

test("[!] / [*] 是警告，除非正文含「失败」", () => {
  assert.equal(logTone("info", "[!] 页面未就绪，重试"), "warning");
  assert.equal(logTone("info", "[*] 网络抖动"), "warning");
  assert.equal(logTone("warn", "随便什么"), "warning");
  assert.equal(logTone("info", "[!] 采集失败"), "error");
});

test("失败与 error 级别是红色，且优先级高于 [+] ", () => {
  assert.equal(logTone("info", "填充失败 3 条"), "error");
  assert.equal(logTone("error", "[+] 看起来像成功"), "error");
});

test("普通日志是灰色", () => {
  assert.equal(logTone("info", "开始采集"), "normal");
  assert.equal(logTone("", "滚动一下"), "normal");
});