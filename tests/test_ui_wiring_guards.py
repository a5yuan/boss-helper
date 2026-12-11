"""五页改版的静态护栏。

这些不是「实现细节洁癖」，每条都对应一个已经复现的用户可见 bug：
文件切换跳平台、切平台不重载、邮件事件造任务、引导把控制条藏掉。
引导这条按「步骤声明页面 → syncPage 映射 → App 映射」三段行为断言，
不绑定某一行 currentStep 的写法。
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


def _object_at(source, index):
    """取 ``index`` 所在的那层对象字面量（含字符串里的花括号也安全）。"""
    start = source.rfind("{", 0, index)
    if start == -1:
        return ""
    depth = 0
    quote = ""
    escaped = False
    for i in range(start, len(source)):
        ch = source[i]
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
            continue
        if ch in ('"', "'", "`"):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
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
        """控制条在操作页；步骤声明、syncPage、App 映射三段必须一致。"""
        tour = _read(TOUR)
        app = _read(APP)

        # 1) 行为源：控制条那一步自己声明了它属于哪一页。
        target_at = tour.find('target: "#control-bar-main"')
        self.assertNotEqual(target_at, -1, "找不到控制条引导步骤")
        step = _object_at(tour, target_at)
        self.assertIn('target: "#control-bar-main"', step)
        page = re.search(r"\bpage:\s*\"([^\"]+)\"", step)
        self.assertIsNotNone(
            page,
            "控制条步骤缺少 page 声明：syncPage 不知道它属于操作页",
        )
        self.assertEqual(
            page.group(1),
            "operation",
            "控制条在操作页，步骤声明却不在 operation",
        )

        # 2) syncPage 是唯一出口：jobs 步发 results，其余发 logs。
        sync_body = _function_body(
            tour, "function syncPage(stepIndex: number)"
        )
        self.assertTrue(sync_body, "找不到 OnboardingTour.syncPage")
        emit = re.search(
            r"emit\(\s*\"update:tab\"\s*,\s*([\s\S]*?)\)\s*;", sync_body
        )
        self.assertIsNotNone(emit, "syncPage 没有 emit update:tab")
        mapping = re.search(
            r"step\.page\s*===\s*\"jobs\"\s*\?\s*\"([^\"]+)\"\s*:\s*\"([^\"]+)\"",
            emit.group(1),
        )
        self.assertIsNotNone(mapping, "syncPage 没有按 step.page 选择 tab")
        self.assertEqual(mapping.group(1), "results")
        self.assertEqual(mapping.group(2), "logs")

        # 3) App 把旧 tab 事件落到真实页面：results→jobs，logs→operation。
        mapping = re.search(
            r"setPage\(\s*t\s*===\s*\"results\"\s*\?\s*\"([^\"]+)\"\s*:\s*\"([^\"]+)\"",
            app,
        )
        self.assertIsNotNone(mapping, "找不到 App.onTourTab 的 tab 映射")
        self.assertEqual(
            mapping.group(1),
            "jobs",
            "results 是旧“结果”tab 事件，落到岗位页",
        )
        self.assertEqual(
            mapping.group(2),
            "operation",
            "其余（logs）是旧“日志”tab 事件，落到控制条所在的操作页",
        )


if __name__ == "__main__":
    unittest.main()
