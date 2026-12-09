# 怎么验证桌面端界面（而不是无头浏览器）

改完前端，**在无头 Chrome 里测通了不等于桌面端是对的**。两者差异足够大到藏住真 bug。

2026-12-09 的一次实测就撞上了：新加的「邮件」tab 在无头浏览器里一直存在，
而真实的桌面窗口里只有三个 tab —— 因为 WebView2 缓存了旧的 `index.html`。

## 结论先放这里

```bash
# 1) 带调试端口启动（先关掉已有实例）
set WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333
.venv\Scripts\python.exe run_gui.py

# 2) 截图 / 点按钮 / 读文本
python scripts/desktop_shot.py shot work/app.png
python scripts/desktop_shot.py click "邮件" --shot work/app-email.png
python scripts/desktop_shot.py text
```

`scripts/desktop_shot.py` 把这几步封好了，内部就是 CDP。

## 为什么不能只用无头浏览器

| 差异 | 后果 |
|---|---|
| **缓存**：WebView2 缓存 `index.html`，无头 Chrome 每次是新会话 | 重新构建后桌面端还是旧界面，无头测不出来 |
| 渲染引擎版本不同（Edge WebView2 vs 本机 Chrome） | 布局/字体差异，偶尔暴露 CSS 兼容问题 |
| 真实窗口尺寸、DPI 缩放 | 断点行为不同 |
| `pywebview` 的 `js_api` 只在真窗口里存在 | 选文件对话框这类功能无头完全测不到 |

**所以：功能逻辑用无头/单元测试验，界面用真窗口验。** 两者都要。

## 缓存那条坑（已修）

`run_gui.py` 现在会把构建哈希拼进窗口 URL：

```python
url = f"http://{HOST}:{backend_port}" + _asset_version()   # → ?v=D2qzgCIj
```

哈希变了就等于换了一个文档，`index.html` 会重新拉，里面的 asset 名也跟着变。
没有这一步，用户更新版本后会看到旧界面，还会怀疑是不是没装上。

## 试过但**不可行**的做法（别重复踩）

| 做法 | 结果 |
|---|---|
| `SetCursorPos` + `mouse_event` 注入点击 | 光标位置对、窗口也抢到前台了，**WebView2 收不到事件**，按钮毫无反应 |
| `SetForegroundWindow` 直接抢前台 | 后台进程会被前台锁定静默忽略（要先敲一下 ALT 解锁） |
| UI Automation 找按钮 Invoke | WebView2 的树能读到，但 PowerShell 读中文 `.ps1` 会按 ANSI 解码，名字匹配不上 |
| PowerShell `@"..."@` here-string | 脚本存成 LF 换行时一律报「缺少 using 指令」 |
| PowerShell `GetWindowRect` + `PrintWindow` 截窗口 | **进程不声明 DPI 感知时拿到虚拟化坐标**（150% 缩放返回 1280×820，实际 1920×1230），截出来只有左上角一块 |

如果哪天 CDP 端口走不通，还有一条兜底：`work/` 里曾经放过的
Python + ctypes + GDI + `PrintWindow(PW_RENDERFULLCONTENT)` + zlib 手写 PNG 的纯截图脚本
（零依赖、能截真窗口，但**只能看不能点**）。需要时照这个思路重写即可。

## 验收清单

跑完一次界面改动，至少确认：

- [ ] 真窗口里能看到新加的控件（不是只有无头能看见）
- [ ] 点开设置，tab 数量对、每个 tab 都有内容
- [ ] 关键按钮点一次，状态真的变了（比如保存后出现绿字）
- [ ] 需要外部服务的操作真连一次（SMTP 测连要真连，不要 mock 后就算过）
- [ ] 截图存进 `docs/screenshots/`，文件名带 `app-` 前缀区分于页面级截图

## 已知限制

- 调试端口只在本机可用（`127.0.0.1`），不要暴露到外网
- 开调试端口会让 WebView2 启动慢一点，只用于验证，别写进正式启动路径
- 打包成 exe 后 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` 同样有效，但用户机器上一般不需要
