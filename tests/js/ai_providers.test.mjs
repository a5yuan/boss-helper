/**
 * 设置弹窗「服务商预设 / base_url 归一化」的纯逻辑探针。
 *
 * 跑法（tests/test_js_probes.py 会这么做）：node --test tests/js/*.test.mjs
 * 直接 import TS 源文件，靠 Node 24 的类型剥离，所以这里只用可擦除语法。
 */
import test from "node:test";
import assert from "node:assert/strict";

import {
  AI_PROVIDER_PRESETS,
  CUSTOM_PROVIDER,
  detectProvider,
  hasBaseUrl,
  isCustomProvider,
  normalizeBaseUrl,
  providerOptions,
  providerPresetUrl,
  resolveBaseUrl,
} from "../../webui/src/utils/aiProviders.ts";

test("预设服务商的 base_url 与任务书表格逐字一致", () => {
  const table = {
    deepseek: "https://api.deepseek.com/v1",
    dashscope: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    zhipu: "https://open.bigmodel.cn/api/paas/v4",
    moonshot: "https://api.moonshot.cn/v1",
    openai: "https://api.openai.com/v1",
    ollama: "http://127.0.0.1:11434/v1",
  };
  const actual = {};
  for (const preset of AI_PROVIDER_PRESETS) actual[preset.value] = preset.base_url;
  assert.deepEqual(actual, { ...table, [CUSTOM_PROVIDER]: "" });
});

test("预设里没有默认模型名（ADR-0006：只填 base_url）", () => {
  for (const preset of AI_PROVIDER_PRESETS) {
    assert.deepEqual(
      Object.keys(preset).sort(),
      ["base_url", "label", "value"],
      `${preset.value} 多了字段`
    );
  }
});

test("服务商下拉是 7 项，顺序与预设表一致，末项为自定义", () => {
  const opts = providerOptions();
  assert.equal(opts.length, 7);
  assert.deepEqual(
    opts.map((o) => o.label),
    ["DeepSeek", "通义千问", "智谱 GLM", "月之暗面", "OpenAI", "本地 Ollama", "自定义"]
  );
  assert.equal(opts[opts.length - 1].value, CUSTOM_PROVIDER);
});

test("providerPresetUrl：预设给地址，自定义和未知 id 给空串", () => {
  assert.equal(providerPresetUrl("deepseek"), "https://api.deepseek.com/v1");
  assert.equal(providerPresetUrl("ollama"), "http://127.0.0.1:11434/v1");
  assert.equal(providerPresetUrl(CUSTOM_PROVIDER), "");
  assert.equal(providerPresetUrl(""), "");
  assert.equal(providerPresetUrl(null), "");
  assert.equal(providerPresetUrl("不存在的服务商"), "");
});

test("resolveBaseUrl：选预设自动填地址", () => {
  assert.equal(resolveBaseUrl("moonshot", ""), "https://api.moonshot.cn/v1");
  // 从别的预设切过来也覆盖
  assert.equal(
    resolveBaseUrl("openai", "https://api.deepseek.com/v1"),
    "https://api.openai.com/v1"
  );
});

test("resolveBaseUrl：选「自定义」保留已填地址，不给人清空重打", () => {
  const keep = "https://proxy.example.com/v1";
  assert.equal(resolveBaseUrl(CUSTOM_PROVIDER, keep), keep);
  assert.equal(resolveBaseUrl("", keep), keep);
  assert.equal(resolveBaseUrl(CUSTOM_PROVIDER, ""), "");
});

test("isCustomProvider：空串与 custom 为真，预设为假", () => {
  assert.equal(isCustomProvider(""), true);
  assert.equal(isCustomProvider(null), true);
  assert.equal(isCustomProvider(CUSTOM_PROVIDER), true);
  assert.equal(isCustomProvider("deepseek"), false);
});

test("normalizeBaseUrl：去掉尾部 /chat/completions", () => {
  assert.equal(
    normalizeBaseUrl("https://api.deepseek.com/v1/chat/completions"),
    "https://api.deepseek.com/v1"
  );
  // 叠了斜杠 + 后缀也有
  assert.equal(
    normalizeBaseUrl("https://api.deepseek.com/v1/chat/completions/"),
    "https://api.deepseek.com/v1"
  );
});

test("normalizeBaseUrl：去掉尾部斜杠和首尾空白", () => {
  assert.equal(normalizeBaseUrl("  https://api.openai.com/v1/  "), "https://api.openai.com/v1");
  assert.equal(normalizeBaseUrl("https://api.openai.com/v1///"), "https://api.openai.com/v1");
});

test("normalizeBaseUrl：空值、只剩协议的残值都算未填", () => {
  for (const value of ["", "   ", null, undefined, "https://", "http://", "https:"]) {
    assert.equal(normalizeBaseUrl(value), "", `输入 ${JSON.stringify(value)} 应为空串`);
  }
});

test("normalizeBaseUrl：保留协议与内部路径，不越权改动", () => {
  assert.equal(
    normalizeBaseUrl("http://127.0.0.1:11434/v1"),
    "http://127.0.0.1:11434/v1"
  );
  // 中间路径里有 chat/completions 但不在末尾时不动它
  assert.equal(
    normalizeBaseUrl("https://gw.example.com/chat/completions/v1"),
    "https://gw.example.com/chat/completions/v1"
  );
  // 幂等
  const once = normalizeBaseUrl("https://api.deepseek.com/v1/chat/completions/");
  assert.equal(normalizeBaseUrl(once), once);
});

test("normalizeBaseUrl 与后端 _normalize_base_url 口径一致", () => {
  // backend: strip → rstrip("/") → while endswith("/chat/completions") strip
  const samples = [
    "https://api.deepseek.com/v1",
    "https://api.deepseek.com/v1/",
    "https://api.deepseek.com/v1/chat/completions",
    "  https://open.bigmodel.cn/api/paas/v4  ",
    "http://127.0.0.1:11434/v1/chat/completions/chat/completions",
  ];
  for (const raw of samples) {
    let value = raw.trim();
    value = value.replace(/\/+$/, "");
    while (value.endsWith("/chat/completions")) {
      value = value.slice(0, -"/chat/completions".length).replace(/\/+$/, "");
    }
    assert.equal(normalizeBaseUrl(raw), value, raw);
  }
});

test("hasBaseUrl：归一化后非空才算填好（未配置时按钮该置灰）", () => {
  assert.equal(hasBaseUrl("https://api.deepseek.com/v1/chat/completions"), true);
  assert.equal(hasBaseUrl(""), false);
  assert.equal(hasBaseUrl("   "), false);
  assert.equal(hasBaseUrl("https://"), false);
});

test("detectProvider：后端给了合法 provider 就原样用", () => {
  assert.equal(detectProvider("zhipu", ""), "zhipu");
  assert.equal(detectProvider("zhipu", "https://api.deepseek.com/v1"), "zhipu");
});

test("detectProvider：provider 为空时按 base_url 反查，认不出算自定义", () => {
  assert.equal(detectProvider("", "https://api.deepseek.com/v1/"), "deepseek");
  assert.equal(
    detectProvider("", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"),
    "dashscope"
  );
  assert.equal(detectProvider("", ""), CUSTOM_PROVIDER);
  assert.equal(detectProvider("", "https://proxy.internal/v1"), CUSTOM_PROVIDER);
  // provider 是个没见过的 id（老配置 / 手写 yaml）：按地址认
  assert.equal(detectProvider("my-proxy", "http://127.0.0.1:11434/v1"), "ollama");
});

test("detectProvider：显式选了「自定义」就保持自定义，不被地址翻回预设", () => {
  // 否则下拉会显示成预设服务商，地址跟着被锁住不让改，自定义配置就没法改了
  assert.equal(detectProvider(CUSTOM_PROVIDER, "http://127.0.0.1:11434/v1"), CUSTOM_PROVIDER);
  assert.equal(detectProvider(CUSTOM_PROVIDER, "https://api.deepseek.com/v1"), CUSTOM_PROVIDER);
});
