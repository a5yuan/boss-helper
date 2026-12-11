"""ui_smoke.py 的纯逻辑：不连 CDP，不启浏览器。"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _module():
    name = "ui_smoke_under_test"
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(ROOT, "scripts", "ui_smoke.py")
    )
    module = importlib.util.module_from_spec(spec)
    # dataclass 需要模块已登记，否则 Python 3.13 会找不到 cls.__module__
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _ctx(module, data_dir=None):
    ctx = module.SmokeContext(
        base="http://127.0.0.1:8873",
        data_dir=Path(data_dir or tempfile.gettempdir()),
    )
    ctx.labels = {"boss": "BOSS 直聘", "xhs": "小红书", "zhaopin": "智联招聘"}
    ctx.boss_files = [
        "jobs_2026-12-11_10-00-00.json",
        "jobs_2026-12-11_09-00-00.json",
    ]
    ctx.xhs_files = [
        "jobs_2026-12-11_10-00-00.json",
        "jobs_2026-12-11_09-00-00.json",
    ]
    ctx.boss_count = 3
    ctx.xhs_count = 2
    ctx.job_id = "xhs-job-1"
    return ctx


class TestCheckTable(unittest.TestCase):
    def test_covers_all_six_areas(self):
        module = _module()
        names = [c.name for c in module.build_checks(_ctx(module))]
        self.assertEqual(len(names), len(set(names)))
        for required in (
            "page-operation",
            "page-jobs",
            "page-review",
            "page-stats",
            "page-settings",
            "platform-autoload-xhs",
            "file-switch-keeps-platform",
            "onboarding-control-bar-visible",
            "email-send-no-task",
            "empty-platform-state",
        ):
            self.assertIn(required, names)

    def test_each_row_is_name_expression_assertion(self):
        module = _module()
        for check in module.build_checks(_ctx(module)):
            self.assertIsInstance(check.name, str)
            self.assertTrue(check.expression.strip())
            self.assertTrue(callable(check.assertion))
            if check.action is not None:
                self.assertTrue(callable(check.action))

    def test_nav_checks_have_screenshots(self):
        module = _module()
        shots = {
            c.name: c.shot
            for c in module.build_checks(_ctx(module))
            if c.name.startswith("page-")
        }
        self.assertTrue(all(shots.values()))
        self.assertEqual(len(set(shots.values())), len(shots))

    def test_click_nav_avoids_unicode_attribute_selector(self):
        module = _module()
        expr = module.click_nav_js('岗位"x')
        self.assertIn("getAttribute('title')", expr)
        self.assertIn(r'\"x', expr)
        self.assertNotIn('[title="', expr)

    def test_visibility_expression_handles_missing_node(self):
        """``null?.offsetParent !== null`` 会假阳性，必须显式 ``!!el``。"""
        module = _module()
        expr = module.visible_js("#missing")
        self.assertIn("!!el", expr)

    def test_engine_reads_store_getters_not_raw_state(self):
        module = _module()
        self.assertIn("_s.get('engine')", module.ENGINE)
        self.assertNotIn("state.value.engine", module.ENGINE)


class TestAssertions(unittest.TestCase):
    def test_platform_switch_requires_fresh_xhs_data(self):
        module = _module()
        check = next(
            c for c in module.build_checks(_ctx(module))
            if c.name == "platform-autoload-xhs"
        )
        good = {
            "site": "xhs",
            "count": 2,
            "file": "jobs_2026-12-11_10-00-00.json",
            "header": "云隼\n小红书",
            "baseline": {"header": "云隼\nBOSS 直聘", "bossActive": True},
            "xhsTab": True,
        }
        self.assertTrue(check.assertion(good))
        self.assertFalse(check.assertion({**good, "count": 0, "file": None}))

    def test_file_switch_rejects_date_as_platform(self):
        module = _module()
        ctx = _ctx(module)
        ctx.before_dirs = {"boss", "xhs"}
        ctx.after_dirs = {"boss", "xhs"}
        check = next(
            c for c in module.build_checks(ctx)
            if c.name == "file-switch-keeps-platform"
        )
        good = {
            "site": "xhs",
            "file": "jobs_2026-12-11_09-00-00.json",
            "urls": ["/api/results?platform=xhs&date=2026-12-11_09-00-00"],
        }
        self.assertTrue(check.assertion(good))
        bad = {
            "site": "xhs",
            "file": "jobs_2026-12-11_10-00-00.json",
            "urls": ["/api/results?platform=2026-12-11_09-00-00"],
        }
        self.assertFalse(check.assertion(bad))
        ctx.after_dirs = {"boss", "xhs", "2026-12-11_09-00-00"}
        self.assertFalse(check.assertion(good))

    def test_email_send_requires_success_and_stable_task_count(self):
        module = _module()
        ctx = _ctx(module)
        check = next(
            c for c in module.build_checks(ctx)
            if c.name == "email-send-no-task"
        )
        ctx.email_response = {"ok": True}
        self.assertTrue(check.assertion({"before": 0, "after": 0}))
        self.assertFalse(check.assertion({"before": 0, "after": 1}))
        ctx.email_response = {"ok": False, "error": "boom"}
        self.assertFalse(check.assertion({"before": 0, "after": 0}))


class TestRunnerLogic(unittest.TestCase):
    def test_summary_and_exit_code(self):
        module = _module()
        self.assertEqual(module.summarize([("a", True), ("b", False)]), (1, 1, 1))
        self.assertEqual(module.summarize([("a", True)]), (1, 0, 0))

    def test_wait_for_polls_until_predicate(self):
        module = _module()

        class Fake:
            def __init__(self):
                self.values = [0, 0, 1]
                self.calls = 0

            def js(self, _expr):
                value = self.values[min(self.calls, len(self.values) - 1)]
                self.calls += 1
                return value

        fake = Fake()
        self.assertEqual(module.wait_for(fake, "x", timeout=0.5),
                         1)
        self.assertEqual(fake.calls, 3)

    def test_wait_for_timeout_returns_last_value(self):
        module = _module()

        class AlwaysZero:
            def js(self, _expr):
                return 0

        self.assertEqual(
            module.wait_for(AlwaysZero(), "x", timeout=0.03, interval=0.01), 0
        )


class TestArgsAndFixtures(unittest.TestCase):
    def test_defaults(self):
        module = _module()
        args = module.parse_args([])
        self.assertEqual(args.port, 9343)
        self.assertEqual(args.shots, "work/ui-smoke")
        self.assertEqual(args.base, "http://127.0.0.1:8873")

    def test_load_fixtures_requires_two_files_per_platform(self):
        module = _module()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for platform in ("boss", "xhs"):
                d = root / "output" / platform
                d.mkdir(parents=True)
                for date, count in (("10-00-00", 3 if platform == "boss" else 2),
                                    ("09-00-00", 1)):
                    jobs = [
                        {"encrypt_job_id": f"{platform}-{i}"}
                        for i in range(count)
                    ]
                    (d / f"jobs_2026-12-11_{date}.json").write_text(
                        json.dumps(jobs), encoding="utf-8"
                    )
            boss, xhs, boss_n, xhs_n, job_id = module.load_fixtures(root)
            self.assertEqual(len(boss), 2)
            self.assertEqual(len(xhs), 2)
            self.assertEqual(boss_n, 3)
            self.assertEqual(xhs_n, 2)
            self.assertEqual(job_id, "xhs-0")

    def test_load_fixtures_refuses_thin_data(self):
        module = _module()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                module.load_fixtures(Path(tmp))


if __name__ == "__main__":
    unittest.main()
