"""简历与提示词的后端：prompts.py 纯逻辑 + 六个接口 + 计划缓存键。

全部离线：提示词写到临时目录（``prompts.PROMPTS_DIR``）、``config.yaml``
换成临时文件、模型调用换成脚本化的假 client。不联网、不碰真实配置。
"""
import hashlib
import json
import os
import tempfile
import unittest
from unittest import mock

import yaml

from server import app as server_app
from src.ai import prompts
from src.ai.pipeline import build_plan, usable_resumes
from src.ai.resume import ResumeError, load_resume
from src.config import save_ai_resumes

# 默认提示词的指纹。改一个字就会让这个常量对不上——这是故意的：
# 默认值等于筛选标准，悄悄改掉比编译不过更危险。
DEFAULT_SYSTEM_SHA = "e06201004026e7cc6911c072f586e5ba1228694fed37a9baee70ba45d454d72a"
DEFAULT_USER_SHA = "4de7e2c9d389f1074e731abfc00b6edde9678e63d01ed71cc4ea7a8c407862a4"

_RESUME_TEXT = ("# 吴某某\n\n八年后端，做过 RAG 检索与 Agent 编排，"
                "熟悉 Python / FastAPI / 向量库，负责过知识库问答的量产落地。")


class _TempPrompts(unittest.TestCase):
    """把 prompts 目录指到临时目录，退出时还原（含 mtime 缓存）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(prompts, "PROMPTS_DIR", self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        prompts._cache.clear()

    def write(self, part, text):
        name = prompts.SYSTEM_FILE if part == "system" else prompts.USER_FILE
        with open(os.path.join(self.tmp.name, name), "w", encoding="utf-8") as f:
            f.write(text)

    def exists(self, part):
        name = prompts.SYSTEM_FILE if part == "system" else prompts.USER_FILE
        return os.path.exists(os.path.join(self.tmp.name, name))


class TestDefaultPromptsAreFrozen(_TempPrompts):
    """默认提示词一个字都不许悄悄改。"""

    def test_system_default_hash_unchanged(self):
        self.assertEqual(hashlib.sha256(prompts.DEFAULT_SYSTEM.encode("utf-8")).hexdigest(),
                         DEFAULT_SYSTEM_SHA)

    def test_user_default_hash_unchanged(self):
        self.assertEqual(hashlib.sha256(prompts.DEFAULT_USER.encode("utf-8")).hexdigest(),
                         DEFAULT_USER_SHA)

    def test_load_returns_defaults_when_no_files(self):
        self.assertEqual(prompts.load_prompts(),
                         (prompts.DEFAULT_SYSTEM, prompts.DEFAULT_USER))

    def test_screen_module_has_no_constant_copy(self):
        """副本迟早会走岔：screen.py 不许再留一份。"""
        from src.ai import screen
        self.assertFalse(hasattr(screen, "SYSTEM_PROMPT"))
        self.assertFalse(hasattr(screen, "USER_TMPL"))


class TestLoadPrompts(_TempPrompts):
    def test_override_replaces_only_that_half(self):
        self.write("user", prompts.DEFAULT_USER + "\n补充：只看远程岗位")
        system, user = prompts.load_prompts()
        self.assertEqual(system, prompts.DEFAULT_SYSTEM)
        self.assertTrue(user.endswith("补充：只看远程岗位"))

    def test_empty_file_falls_back_to_default(self):
        self.write("system", "   \n\n")
        self.assertEqual(prompts.load_prompts()[0], prompts.DEFAULT_SYSTEM)
        self.assertFalse(prompts.is_custom("system"))

    def test_mtime_cache_avoids_rereading_unchanged_file(self):
        self.write("user", "定制模板 {resume} score verdict greeting")
        prompts.load_prompts()
        with mock.patch("builtins.open", side_effect=AssertionError("文件没变不该重读")):
            self.assertEqual(prompts.load_prompts()[1],
                             "定制模板 {resume} score verdict greeting")

    def test_edit_on_disk_is_picked_up_without_restart(self):
        self.write("user", "第一版 {resume} score verdict greeting")
        self.assertIn("第一版", prompts.load_prompts()[1])
        self.write("user", "第二版内容 {resume} score verdict greeting")
        self.assertIn("第二版内容", prompts.load_prompts()[1])

    def test_is_custom_rejects_unknown_part(self):
        with self.assertRaises(ValueError):
            prompts.is_custom("both")


class TestFingerprint(_TempPrompts):
    def test_fingerprint_is_default_based_and_stable(self):
        first = prompts.prompt_fingerprint()
        self.assertEqual(first, prompts.prompt_fingerprint())
        self.assertEqual(len(first), 12)

    def test_user_change_changes_fingerprint(self):
        """只改 user 也必须生效——用户改的通常正是判定规则。"""
        before = prompts.prompt_fingerprint()
        self.write("user", prompts.DEFAULT_USER.replace("0-100", "0-99"))
        self.assertNotEqual(prompts.prompt_fingerprint(), before)

    def test_system_change_changes_fingerprint(self):
        before = prompts.prompt_fingerprint()
        self.write("system", prompts.DEFAULT_SYSTEM + "多一句")
        self.assertNotEqual(prompts.prompt_fingerprint(), before)


class TestValidateUserTemplate(_TempPrompts):
    def test_default_template_is_valid(self):
        self.assertEqual(prompts.validate_user_template(prompts.DEFAULT_USER), [])

    def test_placeholder_names_ignore_json_braces(self):
        """JSON 示例里的 {{ }} 不是占位符，正则数花括号会误判。"""
        self.assertEqual(prompts.template_fields(prompts.DEFAULT_USER),
                         list(prompts.TEMPLATE_FIELDS))

    def test_missing_resume_is_named(self):
        errors = prompts.validate_user_template(prompts.DEFAULT_USER.replace("{resume}", ""))
        self.assertTrue(any("缺少占位符 {resume}" in e for e in errors), errors)

    def test_unknown_field_is_named_with_keyerror_reason(self):
        errors = prompts.validate_user_template(prompts.DEFAULT_USER + "\n{company_logo}")
        self.assertTrue(any("company_logo" in e and "KeyError" in e for e in errors), errors)

    def test_missing_output_field_is_rejected(self):
        text = prompts.DEFAULT_USER.replace("verdict", "结论")
        errors = prompts.validate_user_template(text)
        self.assertTrue(any("verdict" in e for e in errors), errors)

    def test_unbalanced_braces_are_rejected(self):
        errors = prompts.validate_user_template(prompts.DEFAULT_USER + "\n{unclosed")
        self.assertTrue(any("花括号" in e for e in errors), errors)

    def test_positional_placeholder_is_rejected(self):
        errors = prompts.validate_user_template(prompts.DEFAULT_USER + "\n{}")
        self.assertTrue(any("具名占位符" in e for e in errors), errors)

    def test_empty_template_is_rejected(self):
        self.assertTrue(prompts.validate_user_template("   "))


class TestSaveAndReset(_TempPrompts):
    def test_invalid_user_template_writes_nothing(self):
        result = prompts.save_prompts(user="没有占位符的模板")
        self.assertFalse(result["ok"])
        self.assertFalse(self.exists("user"))
        self.assertEqual(prompts.load_prompts()[1], prompts.DEFAULT_USER)

    def test_valid_save_then_load(self):
        result = prompts.save_prompts(user=prompts.DEFAULT_USER + "\n补充：优先远程")
        self.assertTrue(result["ok"], result)
        self.assertTrue(prompts.is_custom("user"))
        self.assertFalse(prompts.is_custom("system"))
        self.assertIn("优先远程", prompts.load_prompts()[1])

    def test_one_sided_save_keeps_the_other_side(self):
        prompts.save_prompts(system="系统提示词改过")
        prompts.save_prompts(user=prompts.DEFAULT_USER + "\n补充")
        self.assertEqual(prompts.load_prompts()[0], "系统提示词改过")

    def test_empty_system_is_rejected(self):
        result = prompts.save_prompts(system="  ")
        self.assertFalse(result["ok"])
        self.assertFalse(self.exists("system"))

    def test_reset_one_part_keeps_the_other(self):
        prompts.save_prompts(system="系统提示词改过")
        prompts.save_prompts(user=prompts.DEFAULT_USER + "\n补充")
        result = prompts.reset_prompts("user")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["removed"], ["user"])
        self.assertFalse(self.exists("user"))
        self.assertTrue(self.exists("system"))
        self.assertFalse(prompts.is_custom("user"))

    def test_reset_all_returns_to_defaults(self):
        prompts.save_prompts(system="系统提示词改过")
        prompts.save_prompts(user=prompts.DEFAULT_USER + "\n补充")
        prompts.reset_prompts("all")
        self.assertEqual(prompts.load_prompts(),
                         (prompts.DEFAULT_SYSTEM, prompts.DEFAULT_USER))
        self.assertEqual(prompts.prompt_fingerprint(),
                         hashlib.sha256((prompts.DEFAULT_SYSTEM + "\x00" + prompts.DEFAULT_USER)
                                        .encode("utf-8")).hexdigest()[:12])

    def test_reset_when_nothing_saved_still_ok(self):
        result = prompts.reset_prompts("all")
        self.assertTrue(result["ok"])
        self.assertEqual(result["removed"], [])

    def test_reset_unknown_part_is_refused(self):
        result = prompts.reset_prompts("everything")
        self.assertFalse(result["ok"])


def _body_json(resp):
    return json.loads(resp.body.decode("utf-8"))


class TestPromptsApi(_TempPrompts):
    def test_get_returns_effective_text_and_defaults(self):
        data = server_app.api_ai_prompts()
        self.assertEqual(data["system"], prompts.DEFAULT_SYSTEM)
        self.assertEqual(data["user"], prompts.DEFAULT_USER)
        self.assertEqual(data["defaults"], {"system": prompts.DEFAULT_SYSTEM,
                                            "user": prompts.DEFAULT_USER})
        self.assertFalse(data["is_custom_user"])
        self.assertIn("resume", data["placeholders"])

    def test_put_then_get_shows_custom(self):
        body = server_app.AiPromptsBody(user=prompts.DEFAULT_USER.replace("0-100", "0-98"))
        self.assertEqual(server_app.api_ai_prompts_save(body)["ok"], True)
        data = server_app.api_ai_prompts()
        self.assertIn("0-98", data["user"])
        self.assertTrue(data["is_custom_user"])
        self.assertFalse(data["is_custom_system"])

    def test_put_missing_resume_is_400_with_named_error(self):
        body = server_app.AiPromptsBody(user=prompts.DEFAULT_USER.replace("{resume}", ""))
        resp = server_app.api_ai_prompts_save(body)
        self.assertEqual(resp.status_code, 400)
        errors = _body_json(resp)["errors"]
        self.assertTrue(any("resume" in e for e in errors), errors)

    def test_put_unknown_placeholder_is_400_with_named_error(self):
        body = server_app.AiPromptsBody(user=prompts.DEFAULT_USER + "\n{foo}")
        resp = server_app.api_ai_prompts_save(body)
        self.assertEqual(resp.status_code, 400)
        errors = json.loads(resp.body.decode("utf-8"))["errors"]
        self.assertTrue(any("foo" in e for e in errors), errors)

    def test_put_without_any_field_is_400(self):
        resp = server_app.api_ai_prompts_save(server_app.AiPromptsBody())
        self.assertEqual(resp.status_code, 400)

    def test_reset_returns_defaults_and_flips_flag(self):
        server_app.api_ai_prompts_save(
            server_app.AiPromptsBody(user=prompts.DEFAULT_USER + "\n补充"))
        data = server_app.api_ai_prompts_reset(server_app.AiPromptsResetBody(part="user"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["removed"], ["user"])
        self.assertFalse(data["is_custom_user"])
        self.assertEqual(data["user"], prompts.DEFAULT_USER)

    def test_reset_rejects_unknown_part(self):
        resp = server_app.api_ai_prompts_reset(server_app.AiPromptsResetBody(part="x"))
        self.assertEqual(resp.status_code, 400)


class _TempConfig(unittest.TestCase):
    """把 CONFIG_PATH 指到临时 config.yaml。"""

    BEFORE = {
        "start_params": {"count": 50, "site": "boss", "speed": "slow"},
        "apply": {"enabled": False, "send_message": False, "daily_limit": 3},
        "humanize": {"min_ms": 800, "max_ms": 2500},
        "ai": {"model": "auto/x", "concurrency": 4, "min_score": 60,
               "resumes": [], "default_resume": ""},
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "config.yaml")
        with open(self.path, "w", encoding="utf-8") as f:
            yaml.safe_dump(self.BEFORE, f, allow_unicode=True, sort_keys=False)
        patcher = mock.patch("src.config.CONFIG_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self):
        with open(self.path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def resume_file(self, name="resume.md"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(_RESUME_TEXT)
        return path


class TestResumesApi(_TempConfig):
    def test_get_marks_existing_and_missing_paths(self):
        good = self.resume_file()
        cfg = {"resumes": [{"label": "好的", "path": good, "keywords": ["后端"]},
                           {"label": "没了", "path": os.path.join(self.tmp.name, "gone.md")}],
               "default_resume": "好的"}
        with mock.patch.object(server_app, "_ai_config_snapshot", lambda: cfg):
            data = server_app.api_ai_resumes()
        flags = {row["label"]: row["exists"] for row in data["resumes"]}
        self.assertEqual(flags, {"好的": True, "没了": False})
        self.assertEqual(data["default_resume"], "好的")
        self.assertTrue(data["resumes"][0]["is_default"])
        self.assertFalse(data["resumes"][1]["is_default"])

    def test_default_falls_back_to_first_when_configured_label_missing(self):
        good = self.resume_file()
        cfg = {"resumes": [{"label": "唯一", "path": good}], "default_resume": "已删除的方向"}
        with mock.patch.object(server_app, "_ai_config_snapshot", lambda: cfg):
            data = server_app.api_ai_resumes()
        self.assertEqual(data["default_resume"], "唯一")
        self.assertTrue(data["resumes"][0]["is_default"])

    def test_put_writes_config_and_keeps_other_sections(self):
        good = self.resume_file()
        body = server_app.AiResumesBody(
            resumes=[server_app.ResumeEntry(path=good, label="后端", keywords=["python", " "])],
            default_resume="后端")
        data = server_app.api_ai_resumes_save(body)
        self.assertTrue(data["ok"], data)
        after = self.read()
        self.assertEqual(after["start_params"], self.BEFORE["start_params"])
        self.assertEqual(after["apply"], self.BEFORE["apply"])
        self.assertEqual(after["humanize"], self.BEFORE["humanize"])
        self.assertEqual(after["ai"]["resumes"],
                         [{"label": "后端", "path": good, "keywords": ["python"]}])
        self.assertEqual(after["ai"]["default_resume"], "后端")
        self.assertEqual(after["ai"]["model"], "auto/x", "ai 段其他键不许被整段重写掉")

    def test_put_allows_missing_path_but_flags_it(self):
        missing = os.path.join(self.tmp.name, "not-yet.md")
        data = server_app.api_ai_resumes_save(server_app.AiResumesBody(
            resumes=[server_app.ResumeEntry(path=missing, label="待放文件")]))
        self.assertTrue(data["ok"])
        self.assertFalse(data["resumes"][0]["exists"])
        self.assertEqual(self.read()["ai"]["resumes"][0]["path"], missing)

    def test_put_rejects_duplicate_labels(self):
        good = self.resume_file()
        resp = server_app.api_ai_resumes_save(server_app.AiResumesBody(
            resumes=[server_app.ResumeEntry(path=good, label="同名"),
                     server_app.ResumeEntry(path=good, label="同名")]))
        self.assertEqual(resp.status_code, 400)
        self.assertIn("重复", json.loads(resp.body.decode("utf-8"))["errors"][0])

    def test_put_rejects_entry_without_path(self):
        resp = server_app.api_ai_resumes_save(server_app.AiResumesBody(
            resumes=[server_app.ResumeEntry(path="", label="空路径")]))
        self.assertEqual(resp.status_code, 400)

    def test_label_defaults_to_file_name(self):
        good = self.resume_file("我的简历.md")
        data = server_app.api_ai_resumes_save(server_app.AiResumesBody(
            resumes=[server_app.ResumeEntry(path=good, label="")]))
        self.assertEqual(data["resumes"][0]["label"], "我的简历.md")


class TestSaveAiResumesHelper(_TempConfig):
    def test_helper_only_touches_two_keys(self):
        good = self.resume_file()
        self.assertTrue(save_ai_resumes([{"path": good, "label": "A", "keywords": []}], "A"))
        ai = self.read()["ai"]
        self.assertEqual(sorted(ai), ["concurrency", "default_resume", "min_score", "model",
                                     "resumes"])

    def test_helper_falls_back_to_first_label(self):
        good = self.resume_file()
        save_ai_resumes([{"path": good, "label": "A", "keywords": []}], "不存在的标签")
        self.assertEqual(self.read()["ai"]["default_resume"], "A")


class TestResumePathFailure(_TempConfig):
    def test_missing_file_says_path_is_stale_not_empty(self):
        with self.assertRaises(ResumeError) as ctx:
            load_resume(os.path.join(self.tmp.name, "gone.md"))
        msg = str(ctx.exception)
        self.assertIn("路径失效", msg)
        self.assertIn("重新选择简历文件", msg)

    def test_usable_resumes_skips_missing_and_logs(self):
        good = self.resume_file()
        logs = []
        cfg = {"resumes": [{"label": "在", "path": good},
                           {"label": "没了", "path": os.path.join(self.tmp.name, "gone.md")}]}
        kept = usable_resumes(cfg, logs.append)
        self.assertEqual([e["label"] for e in kept], ["在"])
        self.assertTrue(any("没了" in line and "路径失效" in line for line in logs), logs)

    def test_all_paths_missing_raises(self):
        cfg = {"resumes": [{"label": "A", "path": os.path.join(self.tmp.name, "a.md")}]}
        with self.assertRaises(ResumeError) as ctx:
            usable_resumes(cfg)
        self.assertIn("全部失效", str(ctx.exception))


class _FakeClient:
    """记账用的假 client：每次 chat_json 都记一条，返回固定 JSON。"""

    calls = []

    def __init__(self, *args, **kwargs):
        pass

    @classmethod
    def from_config(cls, *args, **kwargs):
        return cls()

    def chat_json(self, messages, max_tokens=900):
        _FakeClient.calls.append(messages)
        return {"score": 80, "verdict": "apply", "reasons": ["对口"], "gaps": [],
                "greeting": "做 Agent 与 RAG 工程，看过你们的检索链路，想聊聊。"}


class TestPlanCacheKey(_TempConfig):
    """四者全等才复用：采集文件 + 简历指纹 + 提示词指纹 + 模型。"""

    def setUp(self):
        super().setUp()
        self.tmp_prompts = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_prompts.cleanup)
        p = mock.patch.object(prompts, "PROMPTS_DIR", self.tmp_prompts.name)
        p.start()
        self.addCleanup(p.stop)
        prompts._cache.clear()

        self.resume = self.resume_file()
        self.cfg = {"base_url": "http://llm.invalid/v1", "model": "auto/x", "api_key": "k",
                    "timeout": 30, "temperature": 0.3, "concurrency": 1, "min_score": 60,
                    "resumes": [{"label": "默认", "path": self.resume}],
                    "default_resume": "默认", "resume_path": ""}
        for patcher in (mock.patch("src.ai.pipeline.load_ai_config", lambda: dict(self.cfg)),
                        mock.patch("src.ai.pipeline.LLMClient", _FakeClient),
                        mock.patch("src.storage.events.record", lambda *a, **kw: None)):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.jobs = os.path.join(self.tmp.name, "jobs_2026-12-01_RAG_杭州.json")
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump([{"encrypt_job_id": "E1", "title": "RAG 工程师",
                        "jd": "做检索增强，Python + 向量库"}], f, ensure_ascii=False)
        _FakeClient.calls = []

    def plan(self):
        path = os.path.join(self.tmp.name, "ai_plan_2026-12-01_RAG_杭州.json")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_plan_records_prompt_hash_and_model(self):
        plan = build_plan(self.jobs)
        self.assertEqual(plan["prompt_hash"], prompts.prompt_fingerprint())
        self.assertEqual(plan["model"], "auto/x")
        self.assertEqual(len(_FakeClient.calls), 1)

    def test_second_run_reuses_plan_when_nothing_changed(self):
        build_plan(self.jobs)
        log = []
        build_plan(self.jobs, on_event=log.append)
        self.assertEqual(len(_FakeClient.calls), 1, "四者全等时不该重新调模型")
        self.assertTrue(any("读到旧计划" in line for line in log), log)

    def test_changing_one_word_of_prompt_rebuilds_plan(self):
        build_plan(self.jobs)
        first = self.plan()["prompt_hash"]
        with open(os.path.join(self.tmp_prompts.name, prompts.USER_FILE), "w",
                  encoding="utf-8") as f:
            f.write(prompts.DEFAULT_USER.replace("0-100", "0-99"))
        log = []
        build_plan(self.jobs, on_event=log.append)
        self.assertEqual(len(_FakeClient.calls), 2, "提示词变了必须重新调模型")
        self.assertNotEqual(self.plan()["prompt_hash"], first)
        self.assertTrue(any("提示词" in line for line in log), log)

    def test_changing_model_rebuilds_plan(self):
        build_plan(self.jobs)
        self.cfg["model"] = "auto/cheap"
        build_plan(self.jobs)
        self.assertEqual(len(_FakeClient.calls), 2, "换模型后不该沿用旧结论")
        self.assertEqual(self.plan()["model"], "auto/cheap")

    def test_old_plan_without_prompt_hash_is_not_reused(self):
        build_plan(self.jobs)
        path = os.path.join(self.tmp.name, "ai_plan_2026-12-01_RAG_杭州.json")
        with open(path, "r", encoding="utf-8") as f:
            plan = json.load(f)
        plan.pop("prompt_hash", None)   # 本轮之前生成的计划
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False)
        build_plan(self.jobs)
        self.assertEqual(len(_FakeClient.calls), 2, "没有 prompt_hash 的旧计划一律重算")

    def test_missing_resume_is_skipped_instead_of_screened_empty(self):
        self.cfg["resumes"] = [{"label": "默认", "path": os.path.join(self.tmp.name, "gone.md")}]
        with self.assertRaises(ResumeError):
            build_plan(self.jobs)
        self.assertEqual(len(_FakeClient.calls), 0, "不能拿空简历去筛")


class TestPickResumeOutput(unittest.TestCase):
    """子进程输出的解析：真实文件对话框那部分靠手动验证，这里锁格式。"""

    def test_utf8_path(self):
        raw = "PICKED\tD:/简历/吴某某.md".encode("utf-8")
        self.assertEqual(server_app.parse_pick_resume_output(raw), "D:/简历/吴某某.md")

    def test_gbk_output_still_decodes(self):
        """中文 Windows 的控制台代码页是 GBK，编码没兜住会变成不存在的路径。"""
        raw = "PICKED\tD:/简历/吴某某.md".encode("gbk")
        self.assertEqual(server_app.parse_pick_resume_output(raw), "D:/简历/吴某某.md")

    def test_cancel_is_empty(self):
        self.assertEqual(server_app.parse_pick_resume_output(b""), "")
        self.assertEqual(server_app.parse_pick_resume_output("警告：x\n".encode("utf-8")), "")

    def test_noise_lines_are_ignored(self):
        raw = "noise\nPICKED\tC:/a b/c.md\n".encode("utf-8")
        self.assertEqual(server_app.parse_pick_resume_output(raw), "C:/a b/c.md")


if __name__ == "__main__":
    unittest.main()
