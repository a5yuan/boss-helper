"""AI 调用错误分类与降级。

三件事各自成立才算修好：

1. `client._post` 按状态码把失败拆成「重试也没用」（401/403）和「重试可能好」
   （429/5xx/连接失败），并且真按 `max_retries` 退避重试；
2. `pipeline.build_plan` 没配置时抛 `AIConfigMissing`，文案指向「设置」而不是 config.yaml；
3. `session.ai_after_collect` 三种异常都不碰 jobs_*.json，只有 AuthError 记 error 日志。

全部离线：mock 掉 requests，不联网。
"""
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from src.ai.client import AuthError, LLMClient, LLMError, RateLimitError
from src.ai.pipeline import AI_CONFIG_MISSING, AIConfigMissing, PlanError, build_plan
from src.ai.screen import screen_jobs


def _resp(status, text="", payload=None):
    r = mock.Mock()
    r.status_code = status
    r.text = text
    r.json.return_value = payload if payload is not None else {}
    return r


def _ok(content="ok"):
    return _resp(200, payload={"choices": [{"message": {"content": content}}]})


class _ClientCase(unittest.TestCase):
    """公共准备：不让测试真的睡退避，并把 ai_call 事件收到内存里。"""

    def setUp(self):
        # 退避只数次数，不真等
        p = mock.patch("src.ai.client.time.sleep")
        self.sleep = p.start()
        self.addCleanup(p.stop)
        # 事件写盘没意义，这里只关心「每次失败都记了一条 ok=False」
        self.calls = []
        p = mock.patch("src.storage.events.record",
                       lambda *a, **kw: self.calls.append(dict(kw)))
        p.start()
        self.addCleanup(p.stop)

    def client(self, max_retries=2):
        return LLMClient("http://llm.invalid/v1", api_key="k",
                         model="deepseek-chat", max_retries=max_retries)


class TestAuthErrorNotRetried(_ClientCase):
    def test_401_raises_auth_error_without_any_retry(self):
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(401, '{"error":"invalid api key"}')) as post:
            with self.assertRaises(AuthError):
                self.client()._post({"model": "deepseek-chat"})
        self.assertEqual(post.call_count, 1, "401 重试还是 401，一次都不该重发")
        self.assertEqual(self.sleep.call_count, 0, "401 不该退避等待")
        self.assertEqual(len(self.calls), 1)
        self.assertIs(self.calls[0]["ok"], False)

    def test_403_raises_auth_error_without_any_retry(self):
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(403, "forbidden")) as post:
            with self.assertRaises(AuthError):
                self.client()._post({"model": "deepseek-chat"})
        self.assertEqual(post.call_count, 1)
        self.assertEqual(self.sleep.call_count, 0)

    def test_auth_error_message_points_at_key_and_request_target(self):
        with mock.patch("src.ai.client.requests.post", return_value=_resp(401, "nope")):
            with self.assertRaises(AuthError) as ctx:
                self.client()._post({"model": "deepseek-chat"})
        msg = str(ctx.exception)
        self.assertIn("密钥", msg)
        self.assertIn("HTTP 401", msg)

    def test_auth_error_is_still_llm_error(self):
        """兼容：旧代码只 catch LLMError 的地方不会漏。"""
        self.assertTrue(issubclass(AuthError, LLMError))

    def test_json_mode_does_not_repost_after_auth_error(self):
        """json_mode 的回退只该对 4xx「请求体」问题生效，不该二次鉴权。"""
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(401, "nope")) as post:
            with self.assertRaises(AuthError):
                self.client().chat_json([{"role": "user", "content": "hi"}])
        self.assertEqual(post.call_count, 1)


class TestRateLimitRetried(_ClientCase):
    def test_429_retried_max_retries_then_rate_limit_error(self):
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(429, "slow down")) as post:
            with self.assertRaises(RateLimitError):
                self.client(max_retries=3)._post({"model": "deepseek-chat"})
        self.assertEqual(post.call_count, 4, "首次 + 3 次重试")
        self.assertEqual(self.sleep.call_count, 3)
        self.assertEqual(len(self.calls), 4, "每次失败都记一条事件")

    def test_500_retried_then_rate_limit_error(self):
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(500, "boom")) as post:
            with self.assertRaises(RateLimitError):
                self.client(max_retries=2)._post({"model": "deepseek-chat"})
        self.assertEqual(post.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_connection_failure_retried_then_rate_limit_error(self):
        boom = client_requests_error()
        with mock.patch("src.ai.client.requests.post", side_effect=boom) as post:
            with self.assertRaises(RateLimitError):
                self.client(max_retries=2)._post({"model": "deepseek-chat"})
        self.assertEqual(post.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_backoff_grows_per_attempt(self):
        with mock.patch("src.ai.client.requests.post", return_value=_resp(503, "down")):
            with self.assertRaises(RateLimitError):
                self.client(max_retries=2)._post({"model": "deepseek-chat"})
        self.assertEqual(self.sleep.call_args_list,
                         [mock.call(1.5), mock.call(3.0)])

    def test_recovers_when_429_clears(self):
        with mock.patch("src.ai.client.requests.post",
                        side_effect=[_resp(429, "slow"), _ok("你好")]) as post:
            out = self.client()._post({"model": "deepseek-chat"})
        self.assertEqual(out, "你好")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(self.sleep.call_count, 1)

    def test_rate_limit_error_is_still_llm_error(self):
        self.assertTrue(issubclass(RateLimitError, LLMError))

    def test_rate_limit_message_says_retried(self):
        with mock.patch("src.ai.client.requests.post", return_value=_resp(429, "slow")):
            with self.assertRaises(RateLimitError) as ctx:
                self.client(max_retries=2)._post({"model": "deepseek-chat"})
        self.assertIn("重试 2 次", str(ctx.exception))


def client_requests_error():
    import requests
    return requests.ConnectionError("连不上")


class TestRequestErrors(_ClientCase):
    def test_400_carries_model_and_base_url(self):
        """模型名写错的典型症状，报错里必须点名模型和地址，否则用户只能猜。"""
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(400, '{"error":"model not found"}')) as post:
            with self.assertRaises(LLMError) as ctx:
                self.client()._post({"model": "deepseek-chat"})
        msg = str(ctx.exception)
        self.assertIn("deepseek-chat", msg)
        self.assertIn("http://llm.invalid/v1", msg)
        self.assertNotIsInstance(ctx.exception, (AuthError, RateLimitError))
        self.assertEqual(post.call_count, 1, "400 是请求本身的问题，不重试")
        self.assertEqual(self.sleep.call_count, 0)

    def test_404_is_plain_llm_error(self):
        with mock.patch("src.ai.client.requests.post",
                        return_value=_resp(404, "not found")) as post:
            with self.assertRaises(LLMError) as ctx:
                self.client()._post({"model": "deepseek-chat"})
        self.assertNotIsInstance(ctx.exception, (AuthError, RateLimitError))
        self.assertEqual(post.call_count, 1)


class TestAIConfigMissing(unittest.TestCase):
    """配置缺失是「还没填」，不是「调用失败」。"""

    def _cfg(self, **over):
        base = {"base_url": "", "model": "", "api_key": "", "timeout": 30,
                "temperature": 0.3, "concurrency": 1, "min_score": 60,
                "resumes": [], "default_resume": "", "resume_path": ""}
        base.update(over)
        return base

    def test_build_plan_raises_ai_config_missing(self):
        with mock.patch("src.ai.pipeline.load_ai_config", return_value=self._cfg()):
            with self.assertRaises(AIConfigMissing):
                build_plan("output/jobs_2026-01-01_x.json")

    def test_ai_config_missing_is_plan_error(self):
        self.assertTrue(issubclass(AIConfigMissing, PlanError))

    def test_message_mentions_settings_and_env_not_config_yaml(self):
        msg = str(AIConfigMissing(AI_CONFIG_MISSING))
        self.assertIn("请在设置里填写", msg)
        self.assertIn("BOSS_AI_BASE_URL", msg)
        self.assertIn("BOSS_AI_API_KEY", msg)
        self.assertNotIn("config.yaml", msg)

    def test_only_model_missing_also_raises(self):
        cfg = self._cfg(base_url="https://api.deepseek.com/v1")
        with mock.patch("src.ai.pipeline.load_ai_config", return_value=cfg):
            with self.assertRaises(AIConfigMissing):
                build_plan("output/jobs_2026-01-01_x.json")


class TestScreenPropagatesFatalErrors(unittest.TestCase):
    """一条岗位失败不算失败；密钥错 / 服务挂了必须往上抛，否则 session 永远看不到。"""

    def _jobs(self):
        return [{"encrypt_job_id": f"E{i}", "title": f"岗{i}", "jd": "写 Python 服务"}
                for i in range(3)]

    def _resume_for(self, _job):
        return "默认", "简历正文"

    def test_auth_error_aborts_screening(self):
        class _Client:
            def chat_json(self, *a, **kw):
                raise AuthError("HTTP 401: 密钥无效")

        with self.assertRaises(AuthError):
            screen_jobs(_Client(), self._jobs(), self._resume_for, concurrency=2)

    def test_rate_limit_error_aborts_screening(self):
        class _Client:
            def chat_json(self, *a, **kw):
                raise RateLimitError("模型服务暂时不可用")

        with self.assertRaises(RateLimitError):
            screen_jobs(_Client(), self._jobs(), self._resume_for, concurrency=2)

    def test_ordinary_error_still_skips_one_job(self):
        class _Client:
            def chat_json(self, *a, **kw):
                raise LLMError("HTTP 400: 模型名错了")

        results = screen_jobs(_Client(), self._jobs()[:2], self._resume_for, concurrency=1)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r["verdict"] == "skip" for r in results))
        self.assertIn("模型调用失败", results[0]["reasons"][0])


class _Ctrl:
    """够用的 controller 替身：只收日志。"""

    def __init__(self):
        self.entries = []

    def log(self, msg="", level="info", end="\n"):
        self.entries.append((msg, level))

    def messages(self):
        return [m for m, _ in self.entries]

    def levels(self):
        return [lv for _, lv in self.entries]


class TestAiAfterCollectDegrade(unittest.TestCase):
    """三种失败都不许动 jobs_*.json —— 采集结果比筛选结果值钱。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.jobs = os.path.join(self.tmp.name, "jobs_2026-01-01_x.json")
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump([{"encrypt_job_id": "E1", "title": "后端", "jd": "写 Python"}],
                      f, ensure_ascii=False)
        self.before = self._read()
        self.ctrl = _Ctrl()
        p = mock.patch("src.config.load_ai_config",
                       return_value={"auto_after_collect": "screen",
                                     "base_url": "http://llm.invalid/v1", "model": "m"})
        p.start()
        self.addCleanup(p.stop)

    def _read(self):
        with open(self.jobs, "r", encoding="utf-8") as f:
            return f.read()

    def _run(self, exc):
        from server.session import ai_after_collect
        with mock.patch("src.ai.pipeline.build_plan", side_effect=exc), \
                mock.patch("server.session.tracer") as tracer:
            ai_after_collect(self.ctrl, self.jobs, "chrome", "boss")
        return tracer

    def test_config_missing_degrades_silently(self):
        self._run(AIConfigMissing(AI_CONFIG_MISSING))
        self.assertIn("[AI] 未配置模型，本次只采集不筛选", self.ctrl.messages())
        self.assertNotIn("error", self.ctrl.levels(), "未配置不是错误")
        self.assertEqual(self._read(), self.before)

    def test_auth_error_aborts_with_error_log(self):
        tracer = self._run(AuthError("HTTP 401: 密钥无效"))
        self.assertIn("[AI] 密钥无效或无权访问，筛选已中止（采集结果已保留）",
                      self.ctrl.messages())
        idx = self.ctrl.messages().index("[AI] 密钥无效或无权访问，筛选已中止（采集结果已保留）")
        self.assertEqual(self.ctrl.levels()[idx], "error")
        tracer.entry.assert_called_once()
        self.assertIn("鉴权", tracer.entry.call_args[0][1])
        self.assertEqual(self._read(), self.before)

    def test_rate_limit_degrades_after_client_retry(self):
        self._run(RateLimitError("模型服务暂时不可用（已重试 2 次）"))
        self.assertIn("[AI] 模型服务暂时不可用，本次只采集不筛选", self.ctrl.messages())
        idx = self.ctrl.messages().index("[AI] 模型服务暂时不可用，本次只采集不筛选")
        self.assertNotEqual(self.ctrl.levels()[idx], "error", "降级不是错误")
        self.assertEqual(self._read(), self.before)

    def test_unexpected_error_keeps_old_behaviour(self):
        self._run(RuntimeError("别的问题"))
        self.assertIn("[AI] 筛选失败: 别的问题", self.ctrl.messages())
        self.assertEqual(self._read(), self.before)

    def test_no_plan_file_written_on_degrade(self):
        """降级不该留下半份计划。"""
        self._run(AIConfigMissing(AI_CONFIG_MISSING))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["jobs_2026-01-01_x.json"])


class TestCliConfigMissingHint(unittest.TestCase):
    """CLI 只吐一句中文，不许 traceback。"""

    def _args(self):
        return mock.Mock(file="output/jobs_x.json", limit=None, min_score=None,
                         force=False, resume=None)

    def test_screen_prints_chinese_hint_and_exits_1(self):
        from src.ai import __main__ as cli
        buf = io.StringIO()
        with mock.patch.object(cli, "build_plan",
                               side_effect=AIConfigMissing(AI_CONFIG_MISSING)), \
                mock.patch("sys.stdout", buf):
            rc = cli.cmd_screen(self._args())
        out = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("未配置 AI：请在设置里填写 Base URL 和模型", out)
        self.assertNotIn("Traceback", out)
        self.assertNotIn("config.yaml", out)

    def test_main_turns_it_into_clean_exit_code(self):
        import sys

        from src.ai import __main__ as cli
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", ["src.ai", "screen", "--file", "jobs.json"]), \
                mock.patch.object(cli, "build_plan",
                                  side_effect=AIConfigMissing(AI_CONFIG_MISSING)), \
                mock.patch("sys.stdout", buf):
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("请在设置里填写", buf.getvalue())
        self.assertNotIn("Traceback", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
