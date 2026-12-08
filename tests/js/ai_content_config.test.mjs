/**
 * 设置弹窗「简历 / 提示词」纯逻辑的探针。
 *
 * 跑法（tests/test_js_probes.py 会这么做）：node --test tests/js/*.test.mjs
 * 直接 import TS 源文件，靠 Node 24 的类型剥离，所以这里只用可擦除语法。
 */
import test from "node:test";
import assert from "node:assert/strict";

import {
  buildPromptsPayload,
  buildResumesPayload,
  canSaveResumes,
  defaultIndexAfterRemove,
  defaultLabelForPath,
  ellipsisMiddle,
  fileNameOf,
  formatKeywords,
  parseKeywords,
  resumeLabel,
} from "../../webui/src/utils/aiContentConfig.ts";

const row = (over = {}) => ({
  label: "",
  path: "D:/path/to/resumes/a.md",
  keywordsText: "",
  exists: true,
  ...over,
});

test("关键词：中英文逗号都能拆，空白项丢掉", () => {
  assert.deepEqual(parseKeywords("前端, vue，React、typescript; h5"), [
    "前端",
    "vue",
    "React",
    "typescript",
    "h5",
  ]);
  assert.deepEqual(parseKeywords("  ,, 前端 ,,"), ["前端"]);
  assert.deepEqual(parseKeywords(""), []);
});

test("关键词：换行和顿号也当分隔符", () => {
  assert.deepEqual(parseKeywords("agent\nrag\tllm；大模型"), ["agent", "rag", "llm", "大模型"]);
});

test("关键词：大小写不敏感去重，保留首次出现的写法", () => {
  assert.deepEqual(parseKeywords("Vue, vue, VUE, React"), ["Vue", "React"]);
});

test("关键词：数组 → 字符串是逗号加空格，空项不留逗号", () => {
  assert.equal(formatKeywords(["前端", "vue", ""]), "前端, vue");
  assert.equal(formatKeywords([]), "");
  // 互逆：拆完再拼回来还是同一批词
  assert.deepEqual(parseKeywords(formatKeywords(["agent", "rag"])), ["agent", "rag"]);
});

test("路径：Windows 反斜杠和无扩展名的名字都能取出文件名", () => {
  assert.equal(fileNameOf("D:\\简历\\示例用户_前端.md"), "示例用户_前端.md");
  assert.equal(fileNameOf("D:/path/to/resumes/示例用户_前端.md"), "示例用户_前端.md");
  assert.equal(defaultLabelForPath("D:/path/to/resumes/示例用户_Agent开发.md"), "示例用户_Agent开发");
  assert.equal(defaultLabelForPath("D:/path/to/resumes/README"), "README");
});

test("标签：空标签回退文件名（默认项按标签路由，空串会落到第一条）", () => {
  assert.equal(resumeLabel({ label: " 前端 ", path: "D:/x/b.md" }), "前端");
  assert.equal(resumeLabel({ label: "", path: "D:/x/示例用户_前端.md" }), "示例用户_前端");
  assert.equal(resumeLabel({ label: "   ", path: "D:/x/Agent.md" }), "Agent");
});

test("路径省略：短路径原样返回，长路径中间省略且不超长", () => {
  const short = "D:/path/to/resumes/示例用户_Agent.md";
  assert.equal(ellipsisMiddle(short, 48), short);
  const long = "D:/path/to/resume-library/示例用户_Agent开发工程师_简历_2026.10_优化版.md";
  const cut = ellipsisMiddle(long, 30);
  assert.equal(cut.length, 30);
  assert.ok(cut.includes("…"), cut);
  assert.ok(cut.startsWith("D:/"), `头部要留住盘符: ${cut}`);
  assert.ok(cut.endsWith(".md"), `尾部要留住扩展名: ${cut}`);
});

test("路径省略：极端 max 不会返回更长或抛异常", () => {
  const long = "D:/a/b/c/文件名很长很长.md";
  assert.equal(ellipsisMiddle(long, 1), "…");
  assert.ok(ellipsisMiddle(long, 2).length <= 2);
  assert.equal(ellipsisMiddle(long, 0), "");
});

test("默认项重选：删掉默认那行 → 落到剩下的第一条", () => {
  assert.equal(defaultIndexAfterRemove(3, 0, 0), 0);
  assert.equal(defaultIndexAfterRemove(3, 2, 2), 0);
});

test("默认项重选：删掉默认之前的行 → 默认跟着前移一格", () => {
  assert.equal(defaultIndexAfterRemove(3, 2, 0), 1);
  assert.equal(defaultIndexAfterRemove(2, 1, 0), 0);
});

test("默认项重选：删掉默认之后的行 → 默认不动", () => {
  assert.equal(defaultIndexAfterRemove(3, 0, 2), 0);
  assert.equal(defaultIndexAfterRemove(3, 1, 2), 1);
});

test("默认项重选：一条不剩 → -1（界面据此禁止保存）", () => {
  assert.equal(defaultIndexAfterRemove(1, 0, 0), -1);
});

test("保存前校验：空列表不许保存，有路径就允许（不存在的路径也允许）", () => {
  assert.equal(canSaveResumes([]), false);
  assert.equal(canSaveResumes([row({ path: "" })]), false);
  assert.equal(canSaveResumes([row()]), true);
  // exists:false 只是标红，不阻止保存
  assert.equal(canSaveResumes([row({ exists: false })]), true);
});

test("PUT body：关键词从字符串拆成数组，默认项按下标取标签", () => {
  const rows = [
    row({ label: "", path: "D:/path/to/resumes/示例用户_Agent.md", keywordsText: "agent, rag,llm" }),
    row({ label: "前端", path: "D:/path/to/resumes/示例用户_前端.md", keywordsText: "前端，vue" }),
  ];
  assert.deepEqual(buildResumesPayload(rows, 1), {
    resumes: [
      { label: "示例用户_Agent", path: "D:/path/to/resumes/示例用户_Agent.md", keywords: ["agent", "rag", "llm"] },
      { label: "前端", path: "D:/path/to/resumes/示例用户_前端.md", keywords: ["前端", "vue"] },
    ],
    default_resume: "前端",
  });
  // 下标越界（一条不剩时就是 -1）给空串，后端会回落到第一条，不会崩
  assert.equal(buildResumesPayload([], -1).default_resume, "");
});

test("提示词 PUT body：只发改过的那一半", () => {
  const loaded = { system: "S", user: "U {resume}" };
  assert.deepEqual(buildPromptsPayload(loaded, { system: "S", user: "U {resume} {jd}" }), {
    user: "U {resume} {jd}",
  });
  assert.deepEqual(buildPromptsPayload(loaded, { system: "S2", user: "U {resume}" }), {
    system: "S2",
  });
});

test("提示词 PUT body：两半都没改返回空对象（不把没动的一半写成「已自定义」）", () => {
  const loaded = { system: "S", user: "U" };
  assert.deepEqual(buildPromptsPayload(loaded, { ...loaded }), {});
});
