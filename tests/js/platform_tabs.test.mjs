import test from "node:test";
import assert from "node:assert/strict";
import {
  MAX_TABS,
  addOpenPlatform,
  failedStageLabel,
  normalizeFailedStage,
  normalizeOpenPlatforms,
  removeOpenPlatform,
  tabProgressText,
  tabVisual,
} from "../../webui/src/utils/platformTabs.ts";

const AVAILABLE = ["boss", "xhs", "zhaopin"];

test("normalizeOpenPlatforms 过滤非法项、去重、保序", () => {
  assert.deepEqual(
    normalizeOpenPlatforms(["xhs", "xhs", "nope", 42, "boss"], AVAILABLE, "boss"),
    ["xhs", "boss"],
  );
});

test("normalizeOpenPlatforms 空值回退到上次用的平台", () => {
  assert.deepEqual(normalizeOpenPlatforms(null, AVAILABLE, "xhs"), ["xhs"]);
  assert.deepEqual(normalizeOpenPlatforms([], AVAILABLE, "xhs"), ["xhs"]);
  // 上次用的平台已不存在：退到第一个
  assert.deepEqual(normalizeOpenPlatforms([], AVAILABLE, "gone"), ["boss"]);
});

test("normalizeOpenPlatforms 最多 MAX_TABS 格", () => {
  const many = ["boss", "xhs", "zhaopin", "boss"];
  assert.equal(normalizeOpenPlatforms(many, AVAILABLE, "boss").length, MAX_TABS);
});

test("addOpenPlatform 已打开 / 已满 / 空平台时原样返回", () => {
  const open = ["boss"];
  assert.equal(addOpenPlatform(open, "boss"), open);
  assert.equal(addOpenPlatform(open, ""), open);
  const full = ["boss", "xhs", "zhaopin"];
  assert.equal(addOpenPlatform(full, "boss"), full);
  assert.deepEqual(addOpenPlatform(open, "xhs"), ["boss", "xhs"]);
});

test("removeOpenPlatform 至少保留一格", () => {
  const only = ["boss"];
  assert.equal(removeOpenPlatform(only, "boss"), only);
  assert.deepEqual(removeOpenPlatform(["boss", "xhs"], "boss"), ["xhs"]);
  // 不在集合里的平台：原样
  const open = ["boss", "xhs"];
  assert.equal(removeOpenPlatform(open, "zhaopin"), open);
});

test("tabVisual 四态映射", () => {
  assert.equal(tabVisual(null), "idle");
  assert.equal(tabVisual({ state: "idle" }), "idle");
  assert.equal(tabVisual({ state: "stopped" }), "idle");
  assert.equal(tabVisual({ state: "running" }), "running");
  assert.equal(tabVisual({ state: "paused" }), "running");
  assert.equal(tabVisual({ state: "waiting" }), "running");
  assert.equal(tabVisual({ state: "done" }), "done");
  assert.equal(tabVisual({ state: "error" }), "error");
});

test("tabProgressText 跟状态走", () => {
  assert.equal(tabProgressText(null), "空闲");
  assert.equal(tabProgressText({ state: "idle" }), "空闲");
  assert.equal(
    tabProgressText({ state: "running", progress: { done: 32, total: 50 } }),
    "32/50",
  );
  assert.equal(
    tabProgressText({ state: "done", progress: { done: 20, total: 20 } }),
    "20/20",
  );
  assert.equal(
    tabProgressText({ state: "running", progress: { done: 0, total: 0 } }),
    "运行中",
  );
  assert.equal(
    tabProgressText({
      state: "error",
      failedStage: "fill",
      errorMsg: "AI 接口超时",
    }),
    "填充失败",
  );
});

test("异常原因：没有失败段时用 errorMsg，过长截断", () => {
  assert.equal(
    tabProgressText({ state: "error", failedStage: null, errorMsg: " 采集器崩了 " }),
    "采集器崩了",
  );
  const long = "x".repeat(30);
  const text = tabProgressText({ state: "error", errorMsg: long });
  assert.equal(text.length, 13); // 12 + 省略号
  assert.ok(text.endsWith("…"));
  assert.equal(tabProgressText({ state: "error" }), "异常");
});

test("failedStage 的文案与收窄", () => {
  assert.equal(failedStageLabel("collect"), "采集失败");
  assert.equal(failedStageLabel("screen"), "筛选失败");
  assert.equal(failedStageLabel("fill"), "填充失败");
  assert.equal(failedStageLabel(null), "异常");
  assert.equal(normalizeFailedStage("fill"), "fill");
  assert.equal(normalizeFailedStage("unknown"), null);
  assert.equal(normalizeFailedStage(undefined), null);
});