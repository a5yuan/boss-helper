# 子系统：邮件发送

改动 SMTP 凭据读取、发送闸门、发信与发送记录之前读本文件。决策背景见
[ADR-0009](../adr/0009-xiaohongshu-email-channel.md) 第 3 节。

## 职责

把一份复核后的邮件草稿（`src/email/compose.py` 的产物）**安全地发出去**：

1. `guard.check_send`：纯逻辑闸门，判断这封信能不能发（收件人去重、同域每天 1 封、
   每日上限、最小间隔）；
2. `sender.send_mail`：按三层凭据连 SMTP 发信，把失败翻译成中文分类；
3. `sender.record_sent` / `load_history`：`output/email_sent.jsonl` 的追加与读取。

**不负责**：生成草稿（`compose.py`）、前端交互与「全部发送」按钮（P5）、
投递状态机（`tracking.json`）、AI 评分。也不负责自动重试。

P5 起多了一层 HTTP：`server/app.py` 的 `/api/email/*` 负责把采集岗位变成草稿
（`routing.py`）并起后台线程批量发送，发送规则本身仍全部由 `guard` / `sender` 决定。

## 不变量

- **失败不自动重试**。ADR-0009 第 3 节：重试最容易触发风控。`sender.py` 里不出现重试循环，
  失败就是一次失败，由人决定要不要再发。
- **发送前必须人工确认**。CLI 默认交互确认，`--yes` 才跳过；P5 的「全部发送」是唯一的
  批量入口。AI 判 `apply` 不等于发信。
- **同一收件邮箱只发一次**（永久）。去重看的是历史里的成功行，不看时间窗口。
- **收件人被服务器拒收后不再重试**。历史上的失败行 `category == "recipient"` 时，
  同一地址直接拒（`recipient_hard_failed`）。`network` / `unknown` 是临时问题，
  允许重试，不能因为一次网络抖动永久拉黑一个地址。
- **同一公司域每天最多 1 封**。按 `@` 后域名判断，当天已发过就拒。
- **每天硬上限**，默认 10 封。超了拒发并记账（`record_sent` 照样写一行 `ok=False`）。
- **凭据三层整层取一**：环境变量 `BOSS_SMTP_*` > `secrets.dat` 的 `smtp` 段 >
  `config.yaml` 的 `email` 段。命中哪层整层用它，不跨层拼。
- **密码不落日志**。`load_email_config()` 的返回值里有密码，但 CLI 的 `config show`、
  tracer、异常消息里都不出现明文。
- **简历 PDF 由「文本路径换后缀」找到**（`pdf_for_entry`）：文本可以是 `.md` / `.txt`，
  后者是上传 PDF 时自动抽取的产物，与 PDF 同名同目录。
- **附件最多 1 份简历 PDF + 1 个演示视频**，视频体积上限 10MB（超限拒发并说明原因）。
  原约定是「视频一律走链接」，2026-12-08 因没有公网托管改为随信发，ADR-0009 有变更记录。
- **展示图走 cid 内嵌**，不进附件列表。纯文本分支照常保留，不依赖图片也能读。
- **正文不放追踪像素、不带统计链接**。

## 发送之后：状态回写与回复记录

- **发送成功自动标「已投」**。批量里每封 `ok` 之后写 `tracking.json`，
  人不用再去复核页按 A。失败不标，只留发送记录。
- **人自己写的备注不被覆盖**。状态回写和回复记录都只在 note 为空时填摘要。
- **回复分两层存**：
  - `tracking.json` 存**当前状态**（`reply_kind` / `reply_label` / `replied_at`），
    复核页据此渲染角标，只保留最后一次回复。
  - `email_replies.jsonl` 存**事件流**，只追加。同一个 HR 先自动回复、再约面试，
    历史不能互相覆盖 —— 排查「聊到哪一步」靠它。
- **按收件邮箱反查岗位**，大小写不敏感。一个邮箱命中多篇笔记（同域去重时只发了一封），
  命中的岗位全部标状态。

```bash
python -m src.email reply --to hr@example.com --kind interview --note "周三下午两点"
python -m src.email replies            # 列出已记录的回复
```

回复类型：`interview` 面试邀约 / `reject` 已拒绝 / `info` 补充信息 / `auto` 自动回复。

## 依赖方向

```
src/email/__main__.py  →  src/email/guard.py, src/email/sender.py, src/config.py
src/email/sender.py    →  src/config.py（load_email_config / output_base_dir）, 标准库 smtplib
src/email/guard.py     →  只依赖标准库（datetime），不做 I/O
src/config.py          →  src/email/guard.py（默认值）, src/utils/secrets_store.py
src/utils/secrets_store.py →  只依赖标准库
```

`src/email/` 不得在模块顶层 import `server.*`；写 tracer 时在函数内延迟 import。
`compose.py` 仍然只拼字符串，不许出现 `smtplib`。

## 关键文件

| 文件 | 作用 |
|---|---|
| `src/email/guard.py` | `check_send` 纯逻辑闸门与默认值（10 封 / 60 秒） |
| `src/email/sender.py` | `send_mail`、`record_sent`、`load_history`、`sent_log_path` |
| `src/email/compose.py` | 草稿生成（P3，只读本模块的输入） |
| `src/config.py`（`load_email_config`） | SMTP 三层解析的唯一入口 |
| `src/utils/secrets_store.py` | `smtp` 段的 DPAPI 存取 |
| `src/email/__main__.py` | `python -m src.email check/send/config` 自测入口 |
| `src/email/routing.py` | 岗位 → 草稿：挑简历、`.md` → 同名 `.pdf`、字段翻译 |
| `server/app.py` | `/api/email/preview`、`/api/email/send`、`/api/email/status` 与 `email-send` 事件 |

## P5：HTTP 层与后台批量发送

`GET /api/email/preview?file=&job_id=&platform=` 三个参数齐了才生成**真实**草稿
（`routing.draft_for_job`），返回 `{ok, draft, warnings, sample: false}`；缺任何一个
退回原来的示例草稿（扁平 dict + `sample: true`），前端没选岗位时也能渲染字段。

`POST /api/email/send` 只做校验和排队，立刻返回 `task_id`。真正的发送在
`_run_email_batch` 后台线程里：每封先 `draft_for_job`，再 `check_send`，通过了才
`send_mail` + `record_sent`（失败也记，闸门靠历史判断重复与限额）。单封外面包
`try/except`，异常记 `internal_error` 并继续下一封。

**后台线程是不变量，不是实现细节**：`min_interval` 默认 60 秒，10 封信要 10 分钟，
HTTP 请求撑不住；线程在两次真实发送之间 `sleep(gap + 0.5)`，否则 `guard` 的
`too_soon` 会把除第一封以外的全部拒掉。`dry_run` 只过闸门——不 `send_mail`、
不 `record_sent`、不 sleep。

每封结束往 `_email_events` 队列投一条
`{type: "email-send", task_id, index, total, job_id, ok, reason}`，`ws_endpoint`
每轮和采集事件一起转发。`/api/email/status` 只回进度数字和结果列表，不回线程对象。
批量发送同一时刻只允许一个（有 `running` 的任务就拒新请求）。

`mailbox_url` 由 `load_email_config()` 从选中层的 `user` 域名推出（qq / 163 / 126 /
gmail），前端发完信跳过去；不认识的域名给空串，不猜。

## 已知陷阱

- **主邮箱信誉是全局的**。一次群发被判定 spam，之后所有正常邮件都受影响，所以闸门宁可
  拒发也不放行：`history` 行缺 `ok` 键按「发过」处理。
- **历史按 `ok` 和 `category` 分开用**。`record_sent` 的失败行照样写进 JSONL 用于排查。
  `check_send` 只把 `ok` 为真的行算作「发过」（不占每日额度、也不占去重），但
  `category == "recipient"` 的失败行会让同一地址永久拒发；旧记录没有 `category`
  键，按临时失败处理，避免升级后误拉黑。
- **坏行跳过**。`load_history` 遇到坏 JSON / 非 dict 行跳过，跳过数 > 0 时留一条 tracer；
  读文件失败不能拖垮发送流程。
- **时区**。历史里的 `at` 带时区时先转本地墙钟再比较，否则与 naive 的 `now` 比较会抛
  `TypeError`。
- **附件必须存在**。缺文件时直接拒发，不能静默发一封没有简历的信；视频 / 非 PDF
  同样在连 SMTP 之前就拦下。

## 测试方式

全部 mock，不发真邮件：

```bash
python -m unittest tests.test_email_guard tests.test_email_sender tests.test_email_config tests.test_email_cli -v
python -m unittest tests.test_email_routing tests.test_email_send_api -v
```

手动步骤（不真发）：

```bash
# 看生效配置（密码只显示已配置/未配置）
python -m src.email config show

# 把凭据写进加密存储；环境变量层优先级更高时会提示这次不生效
python -m src.email config set --host smtp.example.com --port 465 --user me@example.com --password 授权码

# 只过闸门，不发送；ok 退出 0，拒绝退出 2
python -m src.email check --draft output/email_draft.json

# 过闸门 + 交互确认后发送；--yes 跳过确认
python -m src.email send --draft output/email_draft.json
```
