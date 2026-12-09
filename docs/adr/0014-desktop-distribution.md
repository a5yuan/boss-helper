# 桌面端分发：留在 pywebview，补壳不换栈

## 背景

2026-12-09 用户问「为什么不直接上 Tauri」，并提出要把项目做成**对外推广的桌面应用**。
此前 `boss.spec` / `build_exe.py` 已经存在，但版本号还写着 `0.1.0`、从未产出过 `dist/`。

需要一次把「分发形态」定清楚：打包方式、更新机制、数据位置、桌面行为、风险告知。

## 决策

### 1. 技术栈不动：继续用 pywebview，不上 Tauri

**理由（对比三条路）**：

| | pywebview（现状） | Tauri 路 A（Rust 重写后端） | Tauri 路 B（Tauri 壳 + Python sidecar） |
|---|---|---|---|
| 后端 | Python 现成 | 13698 行重写 | Python 不变 |
| 包体 | Python 运行时 | Rust + 依赖 | **Python + Rust 双运行时** |
| 内存 | 一个 Python 进程 | 一个 Rust 进程 | **两进程** |
| 换来的好处 | — | 空（业务还是那些活） | 空 |
| 工作量 | 已基本完成 | 数月 | 数周且更臃肿 |

关键事实：**pywebview 在 Windows 上用 WebView2，Tauri 也用 WebView2 —— 同一个渲染内核。**
Tauri「包体小」的前提是不捆 Chromium，而 pywebview 本来就不捆（Win10/11 自带 WebView2）。
Tauri「省内存」的前提是业务逻辑能用 Rust 写，而本项目业务是重 Python（CDP 浏览器自动化、
AI 管线、SMTP、PDF 抽字），全在 Python。上 Tauri 等于把 13698 行的成熟度作废。

**结论**：需要的不是换架构，是在现有地基上补「桌面软件该有的壳」。

### 2. 打包形态：onedir（文件夹）

`dist/BOSS直聘助手/`（`.exe` + `_internal/`），38MB，启动秒开。
否决 onefile：每次启动解压到临时目录，冷启动 10-20 秒，杀软更易误报。

### 3. 分发：GitHub Releases 发 zip（解压即用）

不做安装向导、不买代码签名证书（早期用户量少，先验证有人要）。
代价：SmartScreen 会警告「未知发布者」，用户需点「仍要运行」。

### 4. 数据位置：全搬 `%APPDATA%\boss-helper\`

配置 / 采集结果 / 浏览器 profile 全部搬离 exe 目录。
理由：一键自动更新是「下载新包替换整个文件夹」，数据若在 exe 目录会被冲掉。

**已实施**：`src/app_paths.py` 是唯一路径入口。打包模式下 `config.yaml` /
`output/` / `profiles/` / 城市缓存都落 `%APPDATA%\boss-helper\`；源码模式仍用
项目目录。首次启动若 `%APPDATA%` 下没有数据，自动把旧 exe 目录的
`config.yaml` 与 `output/` 复制过去；profile 体积大可到数 GB，不自动拷，
只记日志提示用户重新登录。

### 5. 更新：一键自动更新 + SHA256 校验

启动查 GitHub Releases 最新 tag → 有新版本则提示 → 下载 → **核对发布时算的 SHA256** → 起 updater 换包 → 重启。

为什么必须加哈希：**一键自动更新 = 应用自己下载 exe 换掉自己。没签名时无法验证「这个包是不是你发的」。**
哈希不能防别人伪造 release，但能防下载途中被篡改 / 断包。零成本。

### 6. 桌面行为

- **关窗口 = 缩到托盘**（采集继续跑）；托盘右键「打开 / 退出」；真退出才停任务。
- **单实例**：再双击 exe 时把已有窗口叫到前面，不开第二个（避免 8848 端口冲突、两窗口抢同一份数据）。

### 7. 首次体验：引导 + AI 可选

已有的 `OnboardingTour.vue` + `AiConfigBar.vue` 就是目标形态：
没配 AI 照样能采集（只采集不筛选），不强制填 key。**不需要重做。**

### 8. 风险告知：界面 + README 双处

自动化操作可能违反平台用户协议、账号有被封风险、使用者自行承担。
首次启动和仓库首页都要明示（`LEGAL.md` 已有内容，但藏太深，要上浮到界面）。

## 本轮已实施

- `boss.spec` 版本号 `0.1.0` → `0.2.2`（同步 `filevers` / `prodvers`）
- `data/` 目录进 `datas`（`city_map.json` 之前没打进去）
- 装 PyInstaller，**首次成功产出 `dist/BOSS直聘助手/`**（38MB）

## 验收（真 exe 跑，不是源码跑）

从 `dist/` 干净环境启动 `BOSS直聘助手.exe`：

- `startup.log` 显示 `frozen=True`、`v0.2.2`、prod 模式后端 8848
- 8848 监听、`/api/status` 返回 idle、WebView2 窗口打开（Edge 158 内核）
- 真窗口截图：完整界面、标签栏、配置面板、岗位列表全在
- `/api/platforms` 正常、`/api/ai/config` 返回 `source: none`（无 key 不崩）、`/api/cities` 读到城市
- 自动生成 `config.yaml`（`start_params.boss` 段）和 `output/boss/`

## 待办（按依赖顺序）

1. **单实例锁** —— 简单，防端口冲突
2. **托盘 + 关窗最小化** —— pywebview 窗口生命周期
3. **自动更新模块**（`src/update.py` + 前端提示 + SHA256）
4. **免责声明上浮到界面**

## 相关

- `docs/release.md`（版本号来源、发布流程）
- `run_gui.py`（pywebview 窗口 + uvicorn 子线程）
- `boss.spec` / `build_exe.py`
- ADR-0013（多平台并行）
