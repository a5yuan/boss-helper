---
name: lessons-to-guards
description: Turn a debugging or review session into durable project memory. Use after fixing a bug, after a review round, or when the user asks "把这次踩的坑记下来 / 沉淀成 lint / 形成规则". Covers the two-layer record (project LESSONS.md vs personal memory), the decision table for what can be automated, how to add a guard test that fires on the real regression, and how to prove it fires.
---

# 从教训到护栏

目标不是「记下来」，是**同一个坑不踩第二次**。能机器判的必须变成测试；
判不了的才留人工检查项，并写清为什么判不了。

## 一、先分两层，别混着记

| 内容 | 记在哪 | 理由 |
|---|---|---|
| 这个项目自己的坑（接口语义、测试口径、组件接线、发布流程） | 仓库 `LESSONS.md` | 跟着代码走，下一个 agent/同事读得到 |
| 跨项目 / 这台机器的问题（终端缓冲、代理、权限、工具链怪癖） | 个人记忆（Alma 的 `MEMORY.md` / 当日笔记） | 换个项目还会遇到，但不属于这个仓库 |

`LESSONS.md` 在 `.gitignore` 里（AGENTS.md 定的「个人协作痕迹」），所以它只在本机。
要让它跟代码一起走，先改 `.gitignore`——但先确认里面没有真实 PII。

## 二、每条坑先问「机器能不能判」

按三档处理，别偷懒全写成文字：

1. **能判** → 落成测试/脚本，标 `【护栏】`
2. **只能人看** → 写进 `docs/review-checklist.md` 或该条「以后怎么做」，标 `【人工】`
   （例：截图里的 PII——要 OCR，不可靠；「全部是假数据」这种结论——无法自动验证）
3. **环境问题** → 不进仓库

判断标准：**这个错误发生后，有没有一个纯函数的输入能暴露它？**
- 有（请求参数、源码结构、文件内容）→ 护栏
- 没有（人看图、人的判断）→ 人工

## 三、写护栏的四条硬规矩

1. **按行为断言，不绑实现写法。** 反例：引导那步只认
   `currentStep.value === N ... emit("update:tab")`，而实现是「每步声明 `page` + `syncPage()`」——
   行为对、断言红，白返工一次。要断言「目标元素所在页是 operation」。
2. **断言要能证明「不可能发生」，不只是「结果不对」。** 例：未知平台必须 400 **且
   `get_config` 一次都没被调用**——因为建目录就发生在 `get_config` 里，只看返回值证明不了没建目录。
3. **失败信息要说人话 + 不二次扩散。** 报 `文件:行 + 打码后的地址`，并告诉人怎么修
   （改假数据 / 加白名单 / 删掉死代码）。
4. **不许带红条进主干。** 有争议的（比如「删还是接回死代码」）先记成 `【人工】`，
   等决定后再补护栏。

## 四、证明护栏真的会响（必做）

写完不等于有效。**故意制造一次回归，看它红**，再撤销：

```bash
# 例：PII 扫描（探针里写一个真实域名形状的地址，别用 example.com，它被放行）
printf '联系 hr@<真实域名>\n' > docs/__pii_probe.md
.venv/Scripts/python -m unittest tests.test_no_real_pii   # 必须 FAILED
rm docs/__pii_probe.md
.venv/Scripts/python -m unittest tests.test_no_real_pii   # 必须 OK
```

**这一步真抓到过 bug**：第一版扫描器用 `git ls-files`，只看已跟踪文件，
探针（还没 `git add`）根本不在扫描范围里——护栏永远是绿的。改成
`git ls-files` + `git ls-files --others --exclude-standard` 才生效。
所以：**先证明它会响，再相信它。**

不这么做的护栏，常见死法是：路径写错、扫描范围为空、异常被 `except` 吞掉——
永远是绿的，等于没有。

## 五、登记与收口

1. `LESSONS.md` 顶部「护栏总表」加一行：坑 → 护栏文件 → `【护栏】/【人工】`
2. 结构性决定写 ADR（本项目从 `0019-lessons-become-guards.md` 起）
3. 跑全量：`.venv/Scripts/python scripts/run_tests.py`（**不要**用 `unittest discover -s tests`，
   中文路径下会失败，且 `test_update_api` 的 `os._exit` 会杀掉进程）
4. 提交说明写清：新增了哪条护栏、对应哪个坑

## 本项目的现成护栏

| 坑 | 护栏 |
|---|---|
| 公开文档出现真实邮箱 | `tests/test_no_real_pii.py` + `tests/pii_allowlist.txt` |
| `/api/results` 未知平台建垃圾目录 / 目录穿越 | `tests/test_results_platform_guard.py` |
| 切文件当平台、切平台不重载、email-send 造任务、引导切错页 | `tests/test_ui_wiring_guards.py` |
| 跑测试的两个陷阱 | `scripts/run_tests.py` |
