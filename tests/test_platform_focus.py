"""切前台按平台走：多平台并行时不能抢错窗口。

判据：
- ``bring_to_front`` 传给 ``focus_chrome_window`` 的 hints 随平台变化；
- 平台从显式参数或 ``config["platform"]`` 取，取不到时退回 BOSS；
- 找不到匹配窗口时返回 False 且不调用任何「抢窗口」动作（不乱抢）。
"""
import sys
import unittest
from unittest import mock

from src.core.browser import BrowserManager
from src.utils import window


class TestHintsFollowPlatform(unittest.TestCase):
    def _call(self, platform, config=None):
        bm = BrowserManager(config=config or {})
        bm.send_cdp = mock.Mock()
        with mock.patch("src.utils.window.focus_chrome_window",
                        return_value=True) as focus:
            bm.bring_to_front(platform)
        return focus.call_args.args[0]

    def test_explicit_platform_selects_its_hints(self):
        self.assertEqual(self._call("boss"), ("BOSS直聘", "zhipin", "BOSS"))
        self.assertEqual(self._call("xhs"), ("小红书", "xiaohongshu", "RED"))
        self.assertEqual(self._call("zhaopin"), ("智联", "zhaopin"))

    def test_config_platform_used_when_arg_missing(self):
        """适配器调用不带参，平台从 BrowserManager 的 config 里取。"""
        self.assertEqual(
            self._call(None, {"platform": "xhs"}),
            ("小红书", "xiaohongshu", "RED"),
        )

    def test_unknown_or_missing_platform_falls_back_to_boss(self):
        self.assertEqual(self._call(None), ("BOSS直聘", "zhipin", "BOSS"))
        self.assertEqual(self._call("mystery"), ("BOSS直聘", "zhipin", "BOSS"))


@unittest.skipUnless(sys.platform == "win32", "Win32 窗口枚举只在 Windows 上跑")
class TestNoRandomGrab(unittest.TestCase):
    """没有匹配窗口时不能抢任何一个：抢错窗口会让坐标点击落到别的平台。"""

    def _fake_user32(self, titles):
        user32 = mock.Mock()
        user32.IsWindowVisible.return_value = True
        user32.IsIconic.return_value = False
        windows = {100 + i: t for i, t in enumerate(titles)}
        state = {"cb": None}

        def enum_windows(cb, lparam):
            state["cb"] = cb
            for hwnd in windows:
                if not cb(hwnd, lparam):
                    break
            return True

        user32.EnumWindows.side_effect = enum_windows
        user32.GetWindowTextLengthW.side_effect = lambda hwnd: len(windows[hwnd])
        user32.GetWindowTextW.side_effect = (
            lambda hwnd, buf, n: setattr(buf, "value", windows[hwnd]))
        return user32

    def test_no_matching_window_returns_false_and_does_not_focus(self):
        user32 = self._fake_user32(["BOSS直聘 - Google Chrome", "微信"])
        with mock.patch.object(window, "_user32", user32):
            ok = window.focus_chrome_window(window.window_hints("xhs"))
        self.assertFalse(ok)
        user32.SetForegroundWindow.assert_not_called()
        user32.ShowWindow.assert_not_called()

    def test_matching_window_is_focused(self):
        user32 = self._fake_user32(["BOSS直聘 - Google Chrome", "小红书 - Google Chrome"])
        with mock.patch.object(window, "_user32", user32):
            ok = window.focus_chrome_window(window.window_hints("xhs"))
        self.assertTrue(ok)
        user32.SetForegroundWindow.assert_called_once_with(101)
        # 非最小化窗口不调 SW_RESTORE，否则最大化窗口会缩回去
        user32.ShowWindow.assert_not_called()


if __name__ == "__main__":
    unittest.main()
