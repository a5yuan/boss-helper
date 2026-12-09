"""给桌面窗口（pywebview / WebView2）截图、点按钮、读文本。

**为什么需要这个**：界面问题在无头浏览器里常常复现不出来 —— 无头 Chrome 和
WebView2 是两个东西（缓存策略、渲染、字体都不同）。有一次「新加的 tab 没出现」
就是 WebView2 缓存了旧 index.html，无头浏览器怎么测都是好的。

**为什么不注入鼠标**：试过 `SetCursorPos` + `mouse_event`，光标确实移到了按钮上、
窗口也抢到了前台，但 WebView2 收不到事件，按钮毫无反应。UI Automation 也没走通。

**正解**：让 WebView2 开调试端口，用 CDP 驱动 —— 和驱动 Chrome 完全一样。

用法：

    # 1) 带调试端口启动应用（关掉已有实例）
    set WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9333
    .venv\\Scripts\\python.exe run_gui.py

    # 2) 截图
    python scripts/desktop_shot.py shot out.png

    # 3) 点按钮 + 截图
    python scripts/desktop_shot.py click "邮件" --shot out.png

    # 4) 读页面文本（排查用）
    python scripts/desktop_shot.py text

    # 5) 执行任意 JS
    python scripts/desktop_shot.py eval "document.title"

注意：`click` 按**可见元素的文字**找，`v-show` 隐藏的按钮不算 ——
否则会点到坐标为 (0,0) 的隐藏元素上，表现为「点了没反应」。
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.request

DEFAULT_PORT = 9333


def _targets(port: int) -> list[dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _click_expression(text: str) -> str:
    """按文字找可见按钮的 JS。

    ``offsetParent`` 那个判断不能去掉：设置弹窗各 tab 用 ``v-show`` 隐藏，
    隐藏按钮的 ``getBoundingClientRect`` 全是 0，点上去等于点了空白处 ——
    表现为「点了没反应」或者弹窗莫名其妙关掉。
    """
    return ("(() => {"
            "  const b = Array.from(document.querySelectorAll('button,a'))"
            f"    .find(x => x.textContent.trim() === {json.dumps(text)} && x.offsetParent);"
            "  if (!b) return false; b.click(); return true;"
            "})()")


class Session:
    def __init__(self, port: int = DEFAULT_PORT):
        import websocket  # 延迟导入：只读文档的人不需要装

        pages = [t for t in _targets(port) if t.get("type") == "page"]
        if not pages:
            raise SystemExit("找不到页面目标，应用起了吗？端口对不对？")
        self._port = port
        self._ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=30)
        self._id = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        self._ws.send(json.dumps({"id": self._id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self._ws.recv())
            if msg.get("id") == self._id:
                return msg

    def js(self, expression: str):
        result = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        return result["result"]["result"].get("value")

    def reconnect(self) -> "Session":
        """断线重连。

        点「投递统计」「复核队列」这类按钮会跳转到新页面，页面一换旧的 CDP 会话就废了，
        后续 evaluate 直接超时。重连之后再操作就行。
        """
        self.close()
        fresh = Session(self._port)
        return fresh

    def screenshot(self, path: str) -> str:
        raw = self.call("Page.captureScreenshot", {"format": "png"})["result"]["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(raw))
        return path

    def click_text(self, text: str, wait: float = 1.5) -> bool:
        """点第一个**可见**的、文字完全等于 text 的按钮。"""
        found = self.js(_click_expression(text))
        time.sleep(wait)
        return bool(found)

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="驱动桌面窗口（CDP）")
    parser.add_argument("action", choices=["shot", "click", "text", "eval"])
    parser.add_argument("value", nargs="?", default="", help="click 的按钮文字 / eval 的表达式 / shot 的输出路径")
    parser.add_argument("--shot", default="", help="click 之后顺便截图")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    session = Session(args.port)
    try:
        if args.action == "shot":
            print("SAVED", session.screenshot(args.value or "work/desktop.png"))
        elif args.action == "click":
            ok = session.click_text(args.value)
            print("CLICKED" if ok else "NO_ELEMENT")
            if args.shot:
                # 点了会跳页的按钮之后会话会断，重连一次再截图 —— 否则
                # 报的是一句 websocket timeout，跟界面半点关系没有。
                try:
                    print("SAVED", session.screenshot(args.shot))
                except Exception:
                    session = session.reconnect()
                    print("SAVED", session.screenshot(args.shot))
            return 0 if ok else 2
        elif args.action == "text":
            print(session.js("document.body.innerText") or "")
        else:
            print(session.js(args.value))
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
