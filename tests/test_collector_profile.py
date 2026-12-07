"""阶段耗时表：跑完必须打出来，否则「时间花在哪」还是没人知道。

这条测试锁的是「诊断信息真的会被生产」——采集逻辑本身由 test_collector_stale
和 fake 平台那批用例覆盖，这里只保证汇总表不会因为后续改动被静默删掉。
"""
import tempfile
import unittest
from unittest import mock

from src.collector import run_collection


class FakeBrowser:
    def __init__(self, config=None):
        self.config = config
        self.port = 0
        self.ws = None
        self.url = "https://fake.example/jobs?q=python"

    def try_connect_existing(self):
        return True

    def launch(self, start_url=None):
        return True

    def close(self):
        pass

    def list_pages(self):
        return [{"type": "page", "url": self.url, "webSocketDebuggerUrl": "ws://fake"}]

    def connect_ws(self, ws_url):
        self.ws = ws_url
        return True

    def evaluate(self, expression, await_promise=False, timeout=30):
        if expression == "location.href":
            return self.url
        return None

    def get_value(self, result):
        return result

    def disconnect(self):
        pass

    def bring_to_front(self):
        pass

    def native_click(self, x, y):
        pass

    def send_cdp(self, method, params=None, timeout=30, stop_check=None):
        return {}


class RecordingController:
    def __init__(self):
        self.logs = []

    def log(self, msg="", level="info", end="\n"):
        self.logs.append(str(msg))

    def progress(self, done, total, stats=None):
        pass

    def status(self, state, detail=None):
        pass

    def wait_user(self, reason, kind="confirm"):
        raise AssertionError(f"不该等待人工输入: {reason}")

    def should_stop(self):
        return False

    def should_pause(self):
        return False


class TestStageProfile(unittest.TestCase):
    def test_profile_table_is_printed(self):
        from src.adapters import fake as fake_platform

        ctrl = RecordingController()
        _ = fake_platform  # 导入即注册适配器
        with tempfile.TemporaryDirectory() as out_dir, \
                mock.patch("src.collector.BrowserManager", FakeBrowser), \
                mock.patch("src.collector.get_config", return_value={"output_dir": out_dir}), \
                mock.patch("src.storage.events.get_config", return_value={"output_dir": out_dir}), \
                mock.patch("src.collector._interruptible_sleep"):
            run_collection(count=2, site="fake", query="python", keyword_search=True,
                           tag="prof", speed="fast", controller=ctrl,
                           salary_min=5, salary_max=20)

        joined = "\n".join(ctrl.logs)
        self.assertIn("阶段耗时", joined, "汇总表没打出来")
        self.assertIn("扫列表", joined)
        self.assertIn("读详情", joined)
        self.assertRegex(joined, r"卡片 \d+ 张")

    def test_profile_only_when_run_has_duration(self):
        """太短的运行（比如立刻停止）不该刷一堆 0.0s 的噪音。"""
        from src.adapters import fake as fake_platform

        ctrl = RecordingController()
        adapter_cls = fake_platform.FakePlatformAdapter
        with tempfile.TemporaryDirectory() as out_dir, \
                mock.patch("src.collector.BrowserManager", FakeBrowser), \
                mock.patch("src.collector.get_config", return_value={"output_dir": out_dir}), \
                mock.patch("src.storage.events.get_config", return_value={"output_dir": out_dir}), \
                mock.patch("src.collector._interruptible_sleep"), \
                mock.patch.object(adapter_cls, "list_jobs",
                                  side_effect=AssertionError("不该开始采集")):
            try:
                run_collection(count=2, site="fake", query="python", keyword_search=True,
                               tag="noop", speed="fast", controller=ctrl,
                               salary_min=5, salary_max=20)
            except AssertionError as exc:
                self.assertIn("不该开始采集", str(exc))

        self.assertNotIn("阶段耗时", "\n".join(ctrl.logs))


if __name__ == "__main__":
    unittest.main()
