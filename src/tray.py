"""系统托盘（pystray）。

关窗口后的入口都在这里：双击/「打开窗口」把桌面窗口叫回来，
「退出」才真正结束进程。pystray 用独立线程跑，不和 pywebview 抢主线程循环。
"""
from __future__ import annotations

import os
import sys

APP_TITLE = "BOSS 直聘助手"


def _find_icon_path() -> str:
    """boss_helper.ico 在源码模式位于项目根；打包后若被复制到 _internal 也认。"""
    candidates = []
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
        candidates.append(os.path.join(base, "boss_helper.ico"))
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)),
                                       "boss_helper.ico"))
    else:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidates.append(os.path.join(project_root, "boss_helper.ico"))

    for path in candidates:
        if os.path.exists(path):
            return path
    return ""


def _load_icon_image():
    """优先用 boss_helper.ico；打包后图标只嵌在 exe 里时画一个同色系占位图。"""
    from PIL import Image, ImageDraw

    icon_path = _find_icon_path()
    if icon_path:
        return Image.open(icon_path)

    image = Image.new("RGBA", (64, 64), (37, 99, 235, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((6, 6, 58, 58), radius=12, fill=(37, 99, 235, 255))
    draw.text((20, 18), "B", fill=(255, 255, 255, 255))
    return image


class TrayIcon:
    def __init__(self, on_open, on_quit, title: str = APP_TITLE):
        self._on_open = on_open
        self._on_quit = on_quit
        self._title = title
        self._icon = None

    @property
    def started(self) -> bool:
        return self._icon is not None

    def start(self) -> bool:
        try:
            import pystray
        except Exception as exc:  # noqa: BLE001 - 没有托盘也要能继续用窗口
            print(f"[tray] pystray 不可用，跳过托盘: {exc}")
            return False

        try:
            menu = pystray.Menu(
                pystray.MenuItem("打开窗口", self._handle_open, default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出", self._handle_quit),
            )
            self._icon = pystray.Icon(
                "boss-helper", _load_icon_image(), self._title, menu
            )
            # run_detached：主线程归 pywebview，托盘循环自己起线程
            self._icon.run_detached()
        except Exception as exc:  # noqa: BLE001 - 托盘失败不应拖垮应用
            print(f"[tray] 托盘启动失败: {exc}")
            self._icon = None
            return False

        print("[tray] 托盘已启动")
        return True

    def notify(self, message: str) -> None:
        """气泡提示。失败静默（系统可能禁用了通知）。"""
        if self._icon is None:
            return
        try:
            self._icon.notify(message, self._title)
        except Exception:
            pass

    def stop(self) -> None:
        icon, self._icon = self._icon, None
        if icon is None:
            return
        try:
            icon.stop()
        except Exception:
            pass

    # pystray 菜单回调签名是 (icon, item)，这里不关心参数
    def _handle_open(self, *_args) -> None:
        try:
            self._on_open()
        except Exception as exc:  # noqa: BLE001 - 回调在 pystray 线程里，不能抛
            print(f"[tray] 打开窗口失败: {exc}")

    def _handle_quit(self, *_args) -> None:
        try:
            self._on_quit()
        except Exception as exc:  # noqa: BLE001 - 同上
            print(f"[tray] 退出失败: {exc}")
