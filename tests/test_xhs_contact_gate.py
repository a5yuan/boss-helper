"""没有投递邮箱的笔记不再进计划（ADR-0012 · 2026-12-10 修订）。

原决策是「只分档不排除」，理由是那批真招聘里 54% 没邮箱。用户 2026-12-10 拍板
改成硬排除：没有地址的进不了发送队列，混在复核列表里只会误点。

两道闸共用同一条判据（`contact_tier`），这里测的是 AI 阶段那道 —— 它兜的是
存量文件（采集层已经拦了新采的）。
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from src.ai.pipeline import build_plan

JD = ("岗位职责：负责 Agent 平台开发，搭建评测与工具链\n"
      "任职要求：3 年以上后端经验，熟悉 Python\n"
      "薪资：25-40K")

WITH_MAIL = "招聘 Agent 开发工程师\n" + JD + "\n简历发至 hr@foo.com"
DM_ONLY = "招聘 Agent 开发工程师\n" + JD + "\n感兴趣私信我"
NO_CONTACT = "招聘 Agent 开发工程师\n" + JD


class TestContactGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.resume = os.path.join(self.tmp.name, "resume.md")
        with open(self.resume, "w", encoding="utf-8") as f:
            f.write("# 吴金远 · Agent 开发工程师\n\n"
                    "## 经历\n"
                    "- 3 年后端与 Agent 平台开发，负责工具链、评测与知识库\n"
                    "- 主导 RAG 检索链路重构，召回率提升 18%\n"
                    "- 熟悉 Python / FastAPI / Vue，带过 4 人小组\n\n"
                    "## 期望\n"
                    "Agent 应用开发 / 平台工程，上海或远程\n")
        self.jobs = os.path.join(self.tmp.name, "jobs_2026-01-01_测试.json")
        self.cfg = {"base_url": "http://llm.invalid/v1", "model": "m",
                    "min_score": 60, "concurrency": 1, "resumes": [],
                    "auto_after_collect": "screen", "daily_limit": 0,
                    "fill_gap_min": 5, "fill_gap_max": 10, "fill_settle": 3,
                    "max_inactive_days": 3, "temperature": 0.3, "timeout": 90}

    def _write(self, jobs):
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False)

    def _run(self, jobs):
        self._write(jobs)
        screened = [{"verdict": "apply", "score": 88, "greeting": "你好",
                     "reasons": [], "gaps": []}]
        with mock.patch("src.config.load_ai_config", return_value=self.cfg), \
                mock.patch("src.ai.pipeline.load_ai_config", return_value=self.cfg), \
                mock.patch("src.ai.pipeline.screen_jobs", return_value=screened) as call, \
                mock.patch("src.ai.client.LLMClient.from_config", return_value=mock.Mock()):
            plan = build_plan(self.jobs, resume_path=self.resume)
        return plan, call

    def test_only_jobs_with_mail_reach_the_model(self):
        plan, call = self._run([
            {"encrypt_job_id": "E1", "title": "招聘 Agent 开发工程师",
             "jd": WITH_MAIL, "platform": "xhs"},
            {"encrypt_job_id": "D1", "title": "招聘 Agent 开发工程师",
             "jd": DM_ONLY, "platform": "xhs"},
            {"encrypt_job_id": "N1", "title": "招聘 Agent 开发工程师",
             "jd": NO_CONTACT, "platform": "xhs"},
        ])
        # 只有带邮箱那条进了模型，其余两条在闸门就被拦下（不烧调用）
        self.assertEqual(call.call_count, 1)
        self.assertEqual(len(call.call_args[0][1]), 1)

        by_id = {it["encrypt_job_id"]: it for it in plan["items"]}
        self.assertEqual(by_id["E1"]["status"], "planned")
        for jid, tier_hint in (("D1", "私信"), ("N1", "联系方式")):
            self.assertEqual(by_id[jid]["status"], "skip")
            self.assertEqual(by_id[jid]["excluded_by"], "contact_gate")
            self.assertIn(tier_hint, by_id[jid]["skip_reason"])

    def test_stored_tier_wins_over_regex(self):
        """存量记录里已经写了 contact_tier 时以它为准，不重新猜正文。"""
        plan, _ = self._run([
            {"encrypt_job_id": "D2", "title": "招聘 Agent 开发工程师",
             "jd": WITH_MAIL, "platform": "xhs", "contact_tier": "dm"},
        ])
        item = plan["items"][0]
        self.assertEqual(item["status"], "skip")
        self.assertEqual(item["excluded_by"], "contact_gate")

    def test_plan_summary_counts_excluded(self):
        plan, _ = self._run([
            {"encrypt_job_id": "D3", "title": "招聘 Agent 开发工程师",
             "jd": DM_ONLY, "platform": "xhs"},
        ])
        self.assertEqual(plan["summary"]["planned"], 0)
        self.assertEqual(plan["summary"]["skipped"], 1)


if __name__ == "__main__":
    unittest.main()
