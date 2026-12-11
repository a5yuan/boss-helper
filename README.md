<p align="left">
  <img src="assets/brand/icon-tile-128.png" width="96" alt="云隼 logo" />
</p>

# 云隼

[English](README_EN.md) | 简体中文

> 一个专为 zhipin.com 设计的**浏览器辅助工具**。
> 直接从你浏览器**当前渲染的页面**中读取岗位信息。
> **对 zhipin.com 发送 0 个主动 HTTP 请求。**

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

![云隼 主界面：左侧导航 + 运行配置 + 实时日志](docs/screenshots/app-main.png)

---

## 快速开始

> **不想自己装？** 把下面这句话整段复制，发给你电脑上的 AI 助手（豆包 / Claude / ChatGPT 等），它会带你装好：
>
> ```
> 帮我安装这个 Windows 软件：https://github.com/a5yuan/yunsun/releases/latest
> 下载 Release 里的 zip，解压后双击「云隼.exe」就能用。如果缺依赖，按 README 的「快速开始」装。
> ```

### 桌面 GUI 模式

**最省事的方式**：双击项目根目录的 `启动.bat`（无黑窗，端口已占用时会提示）。

出问题需要看日志时，双击 `启动-调试.bat`，控制台会保留输出。

手动启动：


```powershell
# 1. 克隆代码仓库
git clone https://github.com/a5yuan/yunsun.git
cd yunsun

# 2. 建虚拟环境（可选但强烈建议）
python -m venv .venv
.venv\Scripts\activate

# 3. 安装 Python 依赖
pip install -r requirements.txt

# 4. 构建前端（必须有 Node.js；产物不进仓库）
cd webui
npm install
cd ..

# 5. 启动（会自动构建一次前端，然后开窗口）
python run_gui.py --build
```

> **第一次跑必须带 `--build`**，或者先手动 `cd webui && npm install && npm run build`。
> 前端产物（`server/static/`）不在仓库里，缺了它窗口会打开但**一片空白**，且不会报错。
> 之后日常启动双击 `启动.bat` 即可。

### 纯命令行 CLI 模式

```powershell
python main.py --new -b chrome -n 20
```

---

## 使用边界与风险（请先读）

这个工具能做的事和不能做的事，先说清楚，避免误用：

| 它做什么 | 它不做什么 |
|---|---|
| 读取你浏览器里**已经渲染出来**的岗位卡片 | 不向 zhipin.com 发任何 HTTP 请求 |
| 用你自己的模型 API 给岗位打分、写招呼语 | 不自动发送任何消息 |
| 把招呼语填进聊天输入框，**留给你自己按发送** | 不绕过验证码、不做账号多开、不改前端脚本 |
| 按你设定的间隔逐条操作，节奏由你控制 | 不做无人值守的批量投递 |

**这是个人求职辅助工具**：仅供本人找工作使用，**不用于商业代投**，也不要把本工具用于群发骚扰、虚假简历或任何以欺骗招聘方为目的的场景。

**风险由使用者承担**：工具会自动操作招聘平台（BOSS直聘 / 小红书 / 智联等），这类操作**可能违反平台的用户协议，账号有被限制或封禁的风险**。请控制操作频率、只用自己真实登录的账号、遵守平台服务条款与你所在地的法律。作者不对账号受限、数据丢失或任何间接损失负责（见 [LEGAL.md](LEGAL.md)）。

---

## 核心亮点

云隼 是一个轻量级工具，支持 **桌面可视化窗口 (pywebview)** 与 **命令行 (CLI)** 两种模式。

它通过 Chrome DevTools Protocol (CDP) 连接到你现有的 Chrome/Edge 浏览器，并读取页面上已经渲染好的岗位数据卡片——**整个过程不会向服务器发送任何直接请求**。

**与传统工具的本质区别：** 
传统工具通常通过自动化接口请求来批量获取数据；而本工具是基于你真实的物理浏览（你手动搜索、登录），工具只负责通过本地内存阅读你正在浏览的页面。一切由你主导，工具只是你的助手。

---

## 设计原则

| 原则 | 含义说明 |
|---|---|
| **0 目标请求** | 仅读取本地已经渲染完成的页面状态 |
| **复用用户鉴权** | 依托真实的浏览器会话，需要用户在自己的浏览器中正常登录 |
| **人类主导** | 由用户手动执行关键的搜索和导航，工具仅负责繁琐的提取与读取 |
| **原生内核保护** | 保持浏览器的纯净状态，不进行任何侵入式的底层注入 |
| **纯粹的技术探索** | 专注于协议与自动化的学习研究，保持极简架构，绝无冗余 |

---

## 配置自己的模型（可选）

AI 环节（岗位筛选、招呼语生成）用的是**你自己的**模型服务商，仓库里不带任何共享密钥。

**不配也能用**：采集、存 `jobs_*.json` 一切照常，只是不筛选、不生成招呼语。这种情况下主界面顶部会挂一条「未配置 AI 模型，本次只采集不筛选」，点「去配置」直接进设置，配好保存后提示条自己消失。

任何 OpenAI 兼容服务都能用（DeepSeek / 通义 / OpenAI / 本地 Ollama / 本地代理）。

### 三种配法

1. **界面（推荐）**：主界面右上角齿轮 → 设置 → 选服务商 → 贴 API Key → 填模型名 → 测试连接 → 保存。密钥用 Windows DPAPI 加密后写到 `%APPDATA%\yunsun\secrets.dat`，不落项目目录。
2. **环境变量**：`BOSS_AI_BASE_URL` / `BOSS_AI_API_KEY` / `BOSS_AI_MODEL`。适合临时换服务商、CI，或用命令行跑 `python main.py` 的场景。
3. **配置文件**：`config.yaml` 的 `ai` 段（`base_url` / `api_key` / `model`）。**明文**，别把它连 key 一起截图、发压缩包或共享屏幕。

后两种都允许只填 `base_url`、不填 key——本地 Ollama 这类服务本来就不需要密钥。

### 优先级

同时配了多层时按下面的顺序取，**命中哪一层就整层用它的三项**（`base_url` / `api_key` / `model`），不会把 A 家的地址和 B 家的 key 拼在一起：

| 优先级 | 位置 | 说明 |
|---|---|---|
| 1（最高） | 环境变量 `BOSS_AI_BASE_URL` / `BOSS_AI_API_KEY` / `BOSS_AI_MODEL` | 设了任意一个就算这一层存在；此时设置弹窗里的密钥框只读 |
| 2 | 加密存储 `%APPDATA%\yunsun\secrets.dat` | 设置弹窗保存的那一层，DPAPI 加密，绑定当前机器 + 当前 Windows 账户 |
| 3（最低） | `config.yaml` 的 `ai` 段 | 明文；来源是这里时设置弹窗会提示「来自 config.yaml（明文）」并提供「迁移到加密存储」 |

`GET /api/ai/config` 返回的 `source` 字段就是「这次实际用了哪一层」：`env` / `secrets` / `file` / `none`。设置弹窗里的来源徽标读的就是它。

### 隐私

筛选时会把**简历摘要**和**岗位描述**发送给你自己配置的那个模型服务商。第一次保存配置前要勾一句隐私确认，不勾存不了。除此之外工具不向目标网站或被配置的服务商以外的任何地方发请求。

### 换机器 / 换 Windows 账户

`secrets.dat` 是 DPAPI 加密的，绑当前机器 + 当前账户。把它拷到别的机器、或换个 Windows 账户打开都会解不开——这时按「未配置」处理（不报错、不崩），去设置里重填一次就好。`config.yaml` 里那份明文不受影响。

---

## 开发

```powershell
# 装依赖（含 lint）
pip install -e .
pip install -r requirements-dev.txt

# 静态检查（规则集见 pyproject.toml 的 [tool.ruff]，只开 E9/F/I）
ruff check src server tests main.py run_gui.py

# 测试（标准库 unittest，不需要 pytest）
python -m unittest discover -s tests
```

前端在 `webui/`：`npm ci && npm run build`（`build` 里带 `vue-tsc --noEmit` 类型检查）。
JS 探针单独跑：`node --test tests/js/*.test.mjs`。

CI 在 `.github/workflows/ci.yml`：ruff、前端构建、`unittest`（Windows + Ubuntu 各跑一遍）、JS 探针。

---

## 工作原理

```text
┌─────────────────────────────────────────────────────┐
│  你的真实浏览器 (Chrome / Edge)                        │
│  ┌─────────────────────────────────────────────┐   │
│  │  https://www.zhipin.com/web/geek/jobs       │   │
│  │  (你已登录。你搜索了岗位。你在看页面)           │   │
│  └─────────────────────────────────────────────┘   │
└──────────────────┬──────────────────────────────────┘
                   │  Chrome DevTools Protocol (CDP)
                   │  ← 本地 WebSocket 通信
┌──────────────────▼──────────────────────────────────┐
│  云隼 (CLI 或 pywebview)                     │
│   • BossAdapter     → 平台页面操作（列表/详情/聊天）│
│   • OutputWriter    → 导出数据到 jobs_*.json        │
└─────────────────────────────────────────────────────┘
```

**所有数据交换均发生在本地 WebSocket 通道上。**

---

## 目录结构

```
yunsun/
├── main.py                  # CLI 命令行入口
├── run_gui.py               # 桌面 GUI 启动器
├── server/                  # FastAPI 本地后端服务
│   ├── app.py
│   ├── session.py
│   └── tracer.py
├── webui/                   # Vue 3 + Vite 现代前端界面
├── src/
│   ├── collector.py         # 核心分析轮询调度
│   ├── config.py            # 配置加载
│   ├── adapters/            # 平台适配器（boss.py = 页面操作）
│   ├── core/
│   │   └── browser.py       # CDP 浏览器控制类
│   └── utils/               # 工具类 (点击辅助等)
├── docs/                    # 文档目录
├── CHANGELOG.md             # 更新日志
├── LEGAL.md                 # 法律合规与免责声明
└── LICENSE                  # 开源协议
```

---

## 已知局限性

1. **薪资乱码问题**：由于平台使用了特殊的 CSS 字体渲染技术，读取到的薪资文本可能偶尔乱码，请以浏览器中人眼看到的真实数据为准。
2. **必须先登录**：启动前请在浏览器中保持登录状态。
3. **频率限制**：使用工具辅助浏览仍可能触发平台的前端频率限制，请控制使用节奏，后果自负。

---

## 法律合规声明 (Compliance)

**极其重要：使用本软件前请务必阅读 [LEGAL.md](LEGAL.md) 的完整法律免责声明。**

简而言之：本工具通过 CDP 读取浏览器中已显示的数据。用户需自行确保使用场景符合平台用户协议及当地法律法规。

---

## 贡献指南

欢迎提交 PR 和 Issue！参与贡献前请阅读我们的 [Code of Conduct](CODE_OF_CONDUCT.md)。

---

## 开源协议

本项目采用 MIT 协议。详见 [LICENSE](LICENSE) 文件。
