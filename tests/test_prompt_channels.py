"""渠道化提示词：chat 渲染字节不变，email 走独立模板与指纹。

chat 的 user prompt 已经是历史计划缓存键的一部分，改一个字都会让旧计划
失效；email 是小红书笔记的新渠道（ADR-0009），不能借到 chat 的缓存条目。
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from src.ai import prompts
from src.ai.resume import resume_digest
from src.ai.screen import _brief, analyze_job, channel_for_job, channel_for_platform

# 渠道化之前 src/ai/prompts.py 里的 DEFAULT_USER 原文，逐字复制。
# 不要从改后的 DEFAULT_USER 构造期望值——那样模板被改了测试也发现不了。
EXPECTED_CHAT_USER = """## 求职者简历
{resume}

## 岗位
- 标题：{title}
- 公司：{company}（{stage}{scale}{industry}）
- 薪资：{salary}
- 经验 / 学历：{experience} / {degree}
- 地点：{location}
- 技能标签：{skills}
- 福利：{welfare}
- 公司介绍：{intro}
- 岗位描述：
{jd}

## 输出要求
严格输出这个 JSON 结构：
{{"score": 0, "verdict": "apply", "reasons": [], "gaps": [], "greeting": ""}}

- score：0-100 的匹配度整数
- verdict：apply（值得投）/ maybe（可以聊）/ skip（不投）
  * 硬性排除：JD 明确要求线下 / 现场面试或到岗面谈，或岗位本身就是实习（标题或岗位类型写明实习生 / 实习岗 / 暑期实习 / 日常实习）时，一律 skip，reasons 第一条写清命中点
  * 以下不算排除，不得因此 skip：线上面试 / 视频面试 / 远程面试 / 可线下面试；实习证明 / 实习期薪资 / 实习经历；带实习生 / 实习生导师 / 非实习 / 社招
- reasons：2-3 条，每条一句，必须引用 JD 里的具体要求，说明为什么匹配
- gaps：1-2 条主要不匹配点，没有就给空数组
- greeting：给 BOSS 直聘的第一条招呼语，80-120 字，严格不超过 140 字。要求：
  * 用「角色 + 技术栈」说明身份，例如「做 Agent 与 RAG 工程」，不写姓名
  * 严禁出现真实姓名（含「X先生」「X女士」这类姓氏称呼）、手机号、邮箱、微信号、住址等任何联系方式
  * 严禁使用「我是XXX」「我叫XXX」「您好，我是…」这类自我介绍句式
  * 说清我做过什么可对应的事、想聊什么
  * 至少提到 JD 里的 1 个具体要求，并给出简历里能对应的事实
  * 不堆形容词、不喊口号、不复述岗位标题
  * 直接进入技术内容，不要客套，结尾不要反问问句堆叠
- 简历中的真实姓名、手机号、邮箱、微信号、住址只用于你判断匹配度，禁止出现在 greeting 里。"""

RESUME = ("示例用户\n手机 13800138000\n邮箱 wuyj@example.com\n微信号 wjy_agent\n"
          "四年 Python 后端，做过 RAG 检索链路与 Agent 编排。")

BOSS_JOB = {
    "title": "Agent 开发工程师",
    "company": "测试公司",
    "company_stage": "B轮",
    "company_scale": "100-499人",
    "industry": "人工智能",
    "salary": "25-40K",
    "experience": "3-5年",
    "degree": "本科",
    "location": "杭州",
    "skills": ["Python", "RAG"],
    "welfare": ["五险一金", "弹性工作"],
    "company_intro": "做企业级 Agent 平台",
    "jd": "负责 Agent 与 RAG 应用开发，要求熟悉 Python、FastAPI，有检索增强经验。",
}

# 与 XhsAdapter._detail_payload 同形状：platform=xhs，薪资是采集占位符，
# 经验 / 学历 / 公司规模等字段为空。
XHS_JOB = {
    "platform": "xhs",
    "source": "xhs-note",
    "title": "找 AI 应用后端",
    "company": "某作者",
    "salary": "面议",
    "experience": "",
    "degree": "",
    "location": "",
    "skills": [],
    "welfare": [],
    "company_intro": "",
    "jd": "我们在做 Agent 与 RAG 应用，要求熟悉 Python、FastAPI，有向量检索和后端经验。",
}

CANNED = {
    "score": 82,
    "verdict": "maybe",
    "reasons": ["要求 Python 后端"],
    "gaps": [],
    "greeting": "做 Agent 与 RAG 工程，想聊聊你们的召回方案。",
}


class _FakeClient:
    def __init__(self, payload=None):
        self.payload = dict(payload or CANNED)
        self.calls = []

    def chat_json(self, messages, max_tokens=900):
        self.calls.append((messages, max_tokens))
        return dict(self.payload)


class _TempPrompts(unittest.TestCase):
    """把 prompts 目录指到临时目录，退出时还原（含 mtime 缓存）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(prompts, "PROMPTS_DIR", self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        prompts._cache.clear()


def _user_of(client):
    return client.calls[0][0][1]["content"]


class TestChatChannelIsByteIdentical(_TempPrompts):
    def test_rendered_chat_prompt_matches_pre_change_template(self):
        client = _FakeClient()
        analyze_job(client, BOSS_JOB, RESUME)
        expected = EXPECTED_CHAT_USER.format(
            resume=resume_digest(RESUME), **_brief(BOSS_JOB))
        self.assertEqual(_user_of(client), expected)

    def test_explicit_chat_channel_uses_same_prompt(self):
        client = _FakeClient()
        analyze_job(client, BOSS_JOB, RESUME, channel="chat")
        self.assertEqual(_user_of(client),
                         EXPECTED_CHAT_USER.format(
                             resume=resume_digest(RESUME), **_brief(BOSS_JOB)))


class TestEmailChannel(_TempPrompts):
    def test_xhs_job_renders_email_template_with_placeholders(self):
        client = _FakeClient()
        analyze_job(client, XHS_JOB, RESUME)
        user = _user_of(client)
        self.assertIn("小红书笔记", user)
        self.assertIn("薪资：未提供", user)
        self.assertIn("经验与学历：未提供 / 未提供", user)
        self.assertIn("作者或公司：某作者", user)
        self.assertIn("邮件正文", user)
        self.assertNotIn("BOSS 直聘", user)
        self.assertNotIn("面议", user)

    def test_email_default_never_mentions_boss(self):
        self.assertNotIn("BOSS 直聘", prompts.DEFAULT_USER_EMAIL)

    def test_email_default_is_a_valid_user_template(self):
        self.assertEqual(prompts.validate_user_template(prompts.DEFAULT_USER_EMAIL), [])

    def test_email_override_file_only_affects_email(self):
        with open(os.path.join(self.tmp.name, prompts.EMAIL_USER_FILE), "w",
                  encoding="utf-8") as f:
            f.write("邮件定制 {resume} score verdict greeting")
        self.assertIn("邮件定制", prompts.load_prompts("email")[1])
        self.assertEqual(prompts.load_prompts("chat")[1], prompts.DEFAULT_USER)

    def test_email_brief_marks_placeholder_salary_as_missing(self):
        brief = _brief(XHS_JOB)
        self.assertEqual(brief["salary"], "未提供")
        self.assertEqual(brief["experience"], "未提供")
        self.assertEqual(brief["degree"], "未提供")
        self.assertEqual(brief["company"], "某作者")


class TestChannelDerivation(unittest.TestCase):
    def test_platform(self):
        self.assertEqual(channel_for_platform("xhs"), "email")
        self.assertEqual(channel_for_platform("XHS"), "email")
        self.assertEqual(channel_for_platform("boss"), "chat")
        self.assertEqual(channel_for_platform(None), "chat")
        self.assertEqual(channel_for_platform(""), "chat")

    def test_job(self):
        self.assertEqual(channel_for_job({"platform": "xhs"}), "email")
        self.assertEqual(channel_for_job({"source": "xhs-note"}), "email")
        self.assertEqual(channel_for_job({"platform": "zhaopin"}), "chat")
        self.assertEqual(channel_for_job({}), "chat")
        self.assertEqual(channel_for_job({"platform": None, "source": None}), "chat")


class TestFingerprintPerChannel(_TempPrompts):
    def test_chat_and_email_fingerprints_never_collide(self):
        self.assertNotEqual(prompts.prompt_fingerprint("chat"),
                            prompts.prompt_fingerprint("email"))

    def test_no_channel_is_chat(self):
        self.assertEqual(prompts.load_prompts(), prompts.load_prompts("chat"))
        self.assertEqual(prompts.prompt_fingerprint(), prompts.prompt_fingerprint("chat"))

    def test_no_channel_matches_explicit_chat_on_chat_job(self):
        implicit = _FakeClient()
        explicit = _FakeClient()
        analyze_job(implicit, BOSS_JOB, RESUME)
        analyze_job(explicit, BOSS_JOB, RESUME, channel="chat")
        self.assertEqual(_user_of(implicit), _user_of(explicit))

    def test_unknown_channel_is_rejected(self):
        with self.assertRaises(ValueError):
            prompts.load_prompts("sms")
        with self.assertRaises(ValueError):
            prompts.prompt_fingerprint("sms")


class _PipelineFakeClient:
    calls = []

    def __init__(self, *args, **kwargs):
        pass

    @classmethod
    def from_config(cls, *args, **kwargs):
        return cls()

    def chat_json(self, messages, max_tokens=900):
        _PipelineFakeClient.calls.append(messages)
        return {"score": 80, "verdict": "apply", "reasons": ["对口"], "gaps": [],
                "greeting": "做 Agent 与 RAG 工程，想聊聊。"}


class TestPipelineRecordsChannel(_TempPrompts):
    def setUp(self):
        super().setUp()
        from src.ai.pipeline import build_plan

        self.build_plan = build_plan
        self.resume = os.path.join(self.tmp.name, "resume.md")
        with open(self.resume, "w", encoding="utf-8") as f:
            f.write("# 吴某某\n\n八年后端，做过 RAG 检索与 Agent 编排，"
                    "熟悉 Python / FastAPI / 向量库，负责过知识库问答的量产落地。")
        self.jobs = os.path.join(self.tmp.name, "jobs_2026-12-08_xhs.json")
        with open(self.jobs, "w", encoding="utf-8") as f:
            # 夹具必须是招聘帖形态：pipeline 的招聘帖闸门（ADR-0012）会先判一次，
            # 非招聘帖根本走不到模型，calls 为空 —— 那是闸门生效，不是渠道错了。
            json.dump([{"encrypt_job_id": "n1", "title": "招后端工程师",
                        "jd": "岗位职责：做 Agent 与 RAG。简历发至 hr@foo.com"}],
                      f, ensure_ascii=False)
        cfg = {"base_url": "http://llm.invalid/v1", "model": "auto/x", "api_key": "k",
               "timeout": 30, "temperature": 0.3, "concurrency": 1, "min_score": 60,
               "resumes": [], "default_resume": "", "resume_path": ""}
        _PipelineFakeClient.calls = []
        for target, kwargs in (
            ("src.ai.pipeline.load_ai_config", {"return_value": dict(cfg)}),
            ("src.ai.pipeline.LLMClient", {"new": _PipelineFakeClient}),
            ("src.ai.pipeline.platform_of_output_file", {"return_value": "xhs"}),
            ("src.storage.events.record", {"return_value": None}),
        ):
            patcher = mock.patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_plan_records_email_channel_and_email_fingerprint(self):
        plan = self.build_plan(self.jobs, resume_path=self.resume)
        self.assertEqual(plan["channel"], "email")
        self.assertEqual(plan["prompt_hash"], prompts.prompt_fingerprint("email"))
        self.assertNotEqual(plan["prompt_hash"], prompts.prompt_fingerprint("chat"))
        self.assertIn("小红书笔记", _PipelineFakeClient.calls[0][1]["content"])

    def test_moved_file_falls_back_to_job_platform(self):
        """文件挪出 output/xhs 后路径推不出平台，仍按岗位自带 platform 走 email。"""
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump([{"encrypt_job_id": "n1", "title": "找后端",
                        "platform": "xhs", "jd": "做 Agent 与 RAG"}],
                      f, ensure_ascii=False)
        with mock.patch("src.ai.pipeline.platform_of_output_file", return_value=None):
            plan = self.build_plan(self.jobs, resume_path=self.resume)
        self.assertEqual(plan["channel"], "email")
        self.assertEqual(plan["prompt_hash"], prompts.prompt_fingerprint("email"))


class TestRecruitGateInPipeline(_TempPrompts):
    """存量文件里的求职者叙事要在 AI 阶段再拦一次（ADR-0012 第二道闸）。"""

    def setUp(self):
        super().setUp()
        from src.ai.pipeline import build_plan

        self.build_plan = build_plan
        self.resume = os.path.join(self.tmp.name, "resume.md")
        with open(self.resume, "w", encoding="utf-8") as f:
            f.write("# 吴某某\n\n八年后端，做过 RAG 检索与 Agent 编排，熟悉 Python / FastAPI，"
                    "负责过知识库问答的量产落地，也写过 Tool Calling 循环。")
        cfg = {"base_url": "http://llm.invalid/v1", "model": "auto/x", "api_key": "k",
               "timeout": 30, "temperature": 0.3, "concurrency": 1, "min_score": 60,
               "resumes": [], "default_resume": "", "resume_path": ""}
        _PipelineFakeClient.calls = []
        for target, kwargs in (
            ("src.ai.pipeline.load_ai_config", {"return_value": dict(cfg)}),
            ("src.ai.pipeline.LLMClient", {"new": _PipelineFakeClient}),
            ("src.ai.pipeline.platform_of_output_file", {"return_value": "xhs"}),
            ("src.storage.events.record", {"return_value": None}),
        ):
            patcher = mock.patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _write_jobs(self, jobs):
        path = os.path.join(self.tmp.name, "jobs_2026-12-09_Agent.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False)
        return path

    def test_seeker_note_is_skipped_without_calling_model(self):
        path = self._write_jobs([{
            "encrypt_job_id": "n1",
            "title": "Agent开发入职第一天😭幻想直接打碎",
            "jd": "8:50 坐到工位，mentor 扔来一份飞书文档：搭一个客服 Agent。",
        }])
        plan = self.build_plan(path, resume_path=self.resume)
        item = plan["items"][0]
        self.assertEqual(item["status"], "skip")
        self.assertIn("非招聘帖", item["skip_reason"])
        self.assertEqual(item["excluded_by"], "recruit_gate")
        # 关键：没有调模型。省一次调用，也避免模型把吐槽帖判成 apply。
        self.assertEqual(_PipelineFakeClient.calls, [])

    def test_recruiting_note_still_goes_to_model(self):
        path = self._write_jobs([{
            "encrypt_job_id": "n1",
            "title": "招 Agent 工程师",
            "jd": "岗位职责：负责 Agent 平台开发。简历发至 hr@foo.com",
        }])
        plan = self.build_plan(path, resume_path=self.resume)
        self.assertEqual(len(_PipelineFakeClient.calls), 1)
        self.assertEqual(plan["items"][0]["status"], "planned")


if __name__ == "__main__":
    unittest.main()
