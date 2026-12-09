# 词汇表

项目里反复出现、但容易被理解成别的东西的词。**改代码前先对一遍这里的定义。**

## 邮件通道

### 发件邮箱（`email.user`）

真正登录 SMTP 的那个账号，也是收件人看到的 `From`。

不是「简历上的联系邮箱」。求职信里通常希望对方回这个邮箱，
所以它同时承担两个角色，**不单独设置回信地址**。

### 授权码（`email.password`）

服务商在开启 SMTP 服务后生成的一串专用密码，**不是登录密码**。

- QQ 邮箱：设置 → 账户 → 开启 POP3/SMTP → 生成授权码
- 163：设置 → POP3/SMTP/IMAP → 开启 → 设置客户端授权密码

填成登录密码的表现是保存时 `auth_failed`。这是唯一一个「填错就完全不可用」的字段。

### SMTP 服务器（`email.host` / `email.port`）

发信要连的那台服务器。按发件邮箱的域名自动推导，认不出才手填。

注意 **端口决定连接方式**：465 走 `SMTP_SSL`，587 走 `STARTTLS`。
填错端口的表现是超时，不是认证失败 —— 别把它误判成凭据错。

### 配置三层（`env` / `secrets` / `file`）

凭据的三层来源，**整层取一，不跨层拼**：

| 层 | 位置 | 优先级 |
|---|---|---|
| `env` | 环境变量 `BOSS_SMTP_*` | 最高 |
| `secrets` | `%APPDATA%\boss-helper\secrets.dat`（DPAPI 加密） | 中 |
| `file` | `config.yaml` 的 `email` 段 | 最低 |

「整层取一」的意思是：env 那层只要存在，`secrets` 和 `file` 整段都不看。
所以界面上改了密码、但机器上设了 `BOSS_SMTP_PASSWORD` 时，改动不生效。

### 闸门（gate）

发送前那六条规则的合称：`no_recipient` / `duplicate_recipient` /
`duplicate_domain_today` / `recipient_hard_failed` / `daily_limit` / `too_soon`。

**闸门不是校验，是风控。** 它拒绝的理由里，只有 `no_recipient` 是真的「填错了」，
其余都是「现在不该发」。

### 演示视频（`email.demo_video`）

作品演示的录屏，作为**附件**随信发。上限 25MB。

「附件」意味着收件人要下载才能看 —— 这是它的缺点，也是它和展示截图的根本区别。

### 展示截图（`email.showcase_image`）

作品效果的静态截图，**内嵌在正文里**（`cid`），不进附件列表。

选它是为了让收件人**不点任何东西**就看到效果。纯文本客户端读不到图，
所以正文里必须有一句文字说明它是什么。

### 附件目录（`%APPDATA%\boss-helper\attachments\`）

用户选中的演示视频 / 展示截图**复制**到这里，`config.yaml` 只记复制后的路径。

不记原始路径的原因：用户挪走文件后，下次发信会静默少附件。

### 发送记录（`output/email_sent.jsonl`）

只追加的发送事件流，成功和失败都写。闸门的去重与限额都读它。

### 回复记录（`output/email_replies.jsonl`）

只追加的回复事件流。和发送记录分开，因为一个岗位可能「发过一次、回了很多次」。

当前状态（回没回、回的是什么）存在 `tracking.json`，这里只存历史。

## 平台与采集

### 适配器契约（`PlatformAdapter`）

一个招聘站点的页面操作全集。**平台之间的差异要落成契约里的声明**
（`supports_city` / `requires_keyword_search` 这类），不要在 UI 里写
`if platform == 'xhs'`。

### 能力声明（capabilities）

`/api/platforms` 下发的布尔字段，前端据此决定显示哪些筛选项。

漏声明一个能力，界面上就会出现一个「填了也不生效」的假选项 —— 比缺功能更糟。

### 浮层路由（小红书）

小红书的笔记在**同一标签页内**打开，URL 变成 `/explore/<id>`，列表卡片从 DOM 消失。
读完必须 `_restore_list()` 回到列表，否则后续采集找不到任何卡片。

## 交付

### 复核队列

发送前的人为确认环节。AI 判 `apply` **不等于**发信。

### 已投

岗位状态的一种（`applied`）。邮件发送成功后自动写入，不需要人再按 A。
