"""桌面截图工具的纯逻辑部分（不连 WebView2）。"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _module():
    spec = importlib.util.spec_from_file_location(
        "desktop_shot", os.path.join(ROOT, "scripts", "desktop_shot.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestClickExpression(unittest.TestCase):
    def test_requires_visible_element(self):
        """必须带 offsetParent 判断。

        v-show 隐藏的按钮 getBoundingClientRect 全是 0，点上去等于点空白 ——
        表现为「点了没反应」或者弹窗莫名关掉（踩过一次，排查了很久）。
        """
        expr = _module()._click_expression("保存")
        self.assertIn("offsetParent", expr)

    def test_quotes_text_safely(self):
        """文字里的引号要转义，否则拼出来的 JS 语法就断了。

        用 ASCII 举例：中文会被 json.dumps 转成 unicode 转义，看不到引号。
        """
        expr = _module()._click_expression('he said "save"')
        self.assertIn('\\"save\\"', expr)

    def test_matches_exact_text(self):
        expr = _module()._click_expression("邮件")
        self.assertIn("=== ", expr, "用精确匹配，避免命中「保存提示词」这类子串")

    def test_clicks_found_element(self):
        self.assertIn(".click()", _module()._click_expression("x"))

    def test_returns_boolean(self):
        expr = _module()._click_expression("x")
        self.assertIn("return false", expr)
        self.assertIn("return true", expr)


class TestModuleSurface(unittest.TestCase):
    def test_default_port_is_not_public(self):
        self.assertEqual(_module().DEFAULT_PORT, 9333)

    def test_usage_does_not_require_websocket_at_import(self):
        """只读文档的人不该因为没装 websocket 就 import 失败。"""
        module = _module()
        self.assertTrue(callable(module.main))


if __name__ == "__main__":
    unittest.main()
