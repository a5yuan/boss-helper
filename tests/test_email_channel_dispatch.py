"""采集结束后的自动阶段要按投递渠道分流。

邮件平台（小红书）的「投递」是发邮件，不是站内点沟通。掉进 BOSS 的 dispatch
必然抛异常，于是采集明明成功、状态里却挂一条「填充失败」——采集结果没坏，
但用户看到的是红色错误，还会以为邮件已经发出去了。
"""
import json
import os
import tempfile
import unittest
from unittest import mock


class _Ctrl:
    """够用的 controller 替身：只收日志与状态。"""

    def __init__(self):
        self.entries = []
        self.failed_stage = None

    def log(self, msg="", level="info", end="\n"):
        self.entries.append((msg, level))

    def messages(self):
        return [m for m, _ in self.entries]

    def levels(self):
        return [lv for _, lv in self.entries]


def _plan(channel: str) -> dict:
    return {
        "channel": channel,
        "items": [{"encrypt_job_id": "E1", "status": "planned", "dispatch": "todo",
                   "title": "后端", "greeting": "你好"}],
    }


class TestAutoFillByChannel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.jobs = os.path.join(self.tmp.name, "jobs_2026-01-01_x.json")
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump([{"encrypt_job_id": "E1", "title": "后端"}], f, ensure_ascii=False)
        self.ctrl = _Ctrl()
        p = mock.patch("src.config.load_ai_config",
                       return_value={"auto_after_collect": "fill",
                                     "base_url": "http://llm.invalid/v1", "model": "m"})
        p.start()
        self.addCleanup(p.stop)

    def _run(self, channel: str):
        from server.session import ai_after_collect

        runtime = mock.Mock()
        with mock.patch("src.ai.pipeline.build_plan", return_value=_plan(channel)), \
                mock.patch("src.ai.dispatch.dispatch",
                           return_value={"ok": 1, "failed": 0, "skipped": 0, "outcomes": []}) as dispatch, \
                mock.patch("src.ai.pipeline.apply_outcomes"), \
                mock.patch("src.ai.pipeline.save_plan"), \
                mock.patch("server.session.get_runtime", return_value=runtime), \
                mock.patch("server.session.tracer"):
            ai_after_collect(self.ctrl, self.jobs, "edge", "xhs")
        return dispatch

    def test_email_channel_does_not_touch_chat_dispatch(self):
        dispatch = self._run("email")
        dispatch.assert_not_called()
        self.assertIn("[AI] 邮件通道：1 条待发送，去复核页确认后一键发送",
                      self.ctrl.messages())
        self.assertNotIn("error", self.ctrl.levels(), "邮件通道不是错误")
        self.assertIsNone(self.ctrl.failed_stage, "不该留「填充失败」给前端")

    def test_chat_channel_still_dispatches(self):
        """回归护栏：站内沟通平台（BOSS / 智联）的自动填充不能被顺手关掉。"""
        dispatch = self._run("chat")
        dispatch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
