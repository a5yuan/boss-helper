// 首次向导的就绪判定：三种状态各自独立，缺一个不算全绿
import { test } from "node:test";
import assert from "node:assert/strict";
import { computeReadiness, isAiConfigured } from "../../webui/src/utils/firstRun.ts";

test("三层都齐 → 全绿", () => {
  const r = computeReadiness({ browserPath: "C:/chrome.exe", resumeCount: 2, aiSource: "secrets" });
  assert.equal(r.readyCount, 3);
  assert.equal(r.allReady, true);
});

test("浏览器路径是空串 → 不算就绪", () => {
  const r = computeReadiness({ browserPath: "   ", resumeCount: 1, aiSource: "file" });
  assert.equal(r.rows[0].ok, false);
  assert.equal(r.allReady, false);
});

test("没有简历 → 只有简历这条红", () => {
  const r = computeReadiness({ browserPath: "C:/chrome.exe", resumeCount: 0, aiSource: "env" });
  assert.deepEqual(r.rows.map((x) => x.ok), [true, false, true]);
  assert.equal(r.readyCount, 2);
});

test("source=none → AI 未配置", () => {
  const r = computeReadiness({ browserPath: "x", resumeCount: 1, aiSource: "none" });
  assert.equal(r.rows[2].ok, false);
});

test("source 缺失（老后端）按未配置处理", () => {
  assert.equal(isAiConfigured(undefined), false);
  assert.equal(isAiConfigured(null), false);
});

test("env / secrets / file 都算已配置", () => {
  for (const s of ["env", "secrets", "file"]) assert.equal(isAiConfigured(s), true, s);
});

test("全空 → 0/3", () => {
  const r = computeReadiness({});
  assert.equal(r.readyCount, 0);
  assert.equal(r.allReady, false);
});
