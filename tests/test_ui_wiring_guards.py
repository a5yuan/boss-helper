"""五页改版的静态护栏：四条预期在 pending-merge 前是红的。

这些不是「实现细节洁癖」，每条都对应一个已经复现的用户可见 bug：
文件切换跳平台、切平台不重载、邮件事件造任务、引导把控制条藏掉。
修复在 Echo / Charlie 的分支上；本分支不改 webui/src，也不许把断言改绿。
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULT_TABLE = os.path.join(ROOT, "webui", "src", "components", "ResultTable.vue")
ENGINE = os.path.join(ROOT, "webui", "src", "stores", "engine.ts")
TOUR = os.path.join(ROOT, "webui", "src", "components", "OnboardingTour.vue")
APP = os.path.join(ROOT, "webui", "src", "App.vue")


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _function_body(source, signature):
    """从 ``function name(...) {`` / ``name(...) {`` 取到配对右花括号。"""
    match = re.search(re.escape(signature) + r"\s*\{", source)
    if not match:
        return ""
    start = match.end()
    depth = 1
    for i in range(start, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start:i]
    return ""


class TestResultTableWiring(unittest.TestCase):
    def test_on_file_change_keeps_current_platform(self):
        """切文件只能换 date，不能把文件名当 platform 传给 loadResults。"""
        body = _function_body(
            _read(RESULT_TABLE), "function onFileChange(v: string)"
        )
        self.assertTrue(body, "找不到 ResultTable.onFileChange")
        self.assertIn("engine.params.site", body)
        self.assertRegex(
            body,
            r"loadResults\(\s*engine\.params\.site\s*,",
            "第一个参数必须是当前平台，日期只能放第二个参数",
        )

    def test_result_table_watches_platform(self):
        """顶部平台标签切换后，岗位页必须自己重载，不能停在旧数据/空表。"""
        source = _read(RESULT_TABLE)
        self.assertRegex(
            source,
            r"watch\s*\(\s*\(\s*\)\s*=>\s*engine\.params\.site",
            "缺少 engine.params.site 的 watch",
        )


class TestEmailEventWiring(unittest.TestCase):
    def test_handle_event_short_circuits_email_send(self):
        """email-send 是独立发送任务，不能 ensureTask 成采集任务。"""
        body = _function_body(_read(ENGINE), "handleEvent(ev: any)")
        self.assertTrue(body, "找不到 engine.handleEvent")
        email_at = body.find("email-send")
        self.assertNotEqual(email_at, -1, "handleEvent 没有显式处理 email-send")
        ensure_at = body.find("ensureTask(")
        if ensure_at != -1:
            self.assertLess(
                email_at,
                ensure_at,
                "email-send 必须在 ensureTask 之前返回，否则会凭空多一个任务",
            )


class TestOnboardingWiring(unittest.TestCase):
    def test_control_bar_step_stays_on_operation_page(self):
        """控制条在操作页；引导停在这一步时必须把页面切到 operation。"""
        tour = _read(TOUR)
        app = _read(APP)
        target_at = tour.find('target: "#control-bar-main"')
        self.assertNotEqual(target_at, -1, "找不到控制条引导步骤")
        steps_at = tour.find("const steps:")
        step_index = tour[steps_at:target_at].count("target:")

        block = re.search(
            r"currentStep\.value\s*===\s*" + str(step_index)
            + r"[\s\S]{0,300}?emit\(\s*\"update:tab\"\s*,\s*\"([^\"]+)\"",
            tour,
        )
        self.assertIsNotNone(
            block, f"第 {step_index} 步没有把页面切到控制条所在的 operation"
        )
        emitted = block.group(1)

        mapping = re.search(
            r"setPage\(\s*t\s*===\s*\"results\"\s*\?\s*\"([^\"]+)\"\s*:\s*\"([^\"]+)\"",
            app,
        )
        self.assertIsNotNone(mapping, "找不到 App.onTourTab 的 tab 映射")
        mapped = mapping.group(1) if emitted == "results" else mapping.group(2)
        self.assertEqual(
            mapped,
            "operation",
            f"引导第 {step_index} 步发出 {emitted!r}，实际会停在 {mapped!r} 页",
        )


if __name__ == "__main__":
    unittest.main()
