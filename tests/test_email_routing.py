"""岗位 → 邮件草稿路由：PDF 同名替换、字段翻译、简历关键词路由。不联网。"""
import os
import tempfile
import unittest

from src.email.routing import draft_for_job, note_from_job, pdf_for_entry


def _write(path: str, content: str = "") -> str:
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


class TestPdfForEntry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def test_md_with_sibling_pdf_returns_pdf(self):
        md = _write(os.path.join(self.dir, "resume.md"), "# 简历")
        pdf = _write(os.path.join(self.dir, "resume.pdf"), "%PDF-1.4")
        self.assertEqual(pdf_for_entry({"path": md}), pdf)

    def test_md_without_sibling_pdf_returns_empty(self):
        md = _write(os.path.join(self.dir, "resume.md"), "# 简历")
        self.assertEqual(pdf_for_entry({"path": md}), "")

    def test_txt_with_sibling_pdf_returns_pdf(self):
        """上传 PDF 自动抽出来的 .txt 也要能换出附件，否则草稿生成不了。"""
        txt = _write(os.path.join(self.dir, "resume.txt"), "张三 简历")
        pdf = _write(os.path.join(self.dir, "resume.pdf"), "%PDF-1.4")
        self.assertEqual(pdf_for_entry({"path": txt}), pdf)

    def test_txt_without_sibling_pdf_returns_empty(self):
        txt = _write(os.path.join(self.dir, "resume.txt"), "张三 简历")
        self.assertEqual(pdf_for_entry({"path": txt}), "")

    def test_existing_pdf_returns_itself(self):
        pdf = _write(os.path.join(self.dir, "resume.pdf"), "%PDF-1.4")
        self.assertEqual(pdf_for_entry({"path": pdf}), pdf)

    def test_nonexistent_pdf_returns_empty(self):
        missing = os.path.join(self.dir, "nope.pdf")
        self.assertEqual(pdf_for_entry({"path": missing}), "")

    def test_missing_path_returns_empty(self):
        self.assertEqual(pdf_for_entry({}), "")
        self.assertEqual(pdf_for_entry({"path": "  "}), "")


class TestNoteFromJob(unittest.TestCase):
    def test_fields_are_translated(self):
        job = {
            "title": "后端工程师",
            "jd": "Python FastAPI 微服务",
            "company": "甲公司",
            "author": "招聘小助手",
            "base": "上海",
            "contacts": {"email": "hr1@a.com"},
            "encrypt_job_id": "enc-1",
        }
        note = note_from_job(job)
        self.assertEqual(note["to"], "hr1@a.com")
        self.assertEqual(note["title"], "后端工程师")
        self.assertEqual(note["text"], "Python FastAPI 微服务")
        self.assertEqual(note["company"], "甲公司")
        self.assertEqual(note["meta"]["base"], "上海")
        self.assertEqual(note["job_id"], "enc-1")

    def test_company_falls_back_to_author(self):
        job = {"title": "前端", "author": "招聘小助手", "contacts": {"email": "hr@a.com"}}
        self.assertEqual(note_from_job(job)["company"], "招聘小助手")

    def test_missing_contacts_and_fields_are_empty(self):
        note = note_from_job({"title": "前端"})
        self.assertEqual(note["to"], "")
        self.assertEqual(note["company"], "")
        self.assertEqual(note["meta"]["base"], "")

    def test_non_dict_contacts_do_not_crash(self):
        note = note_from_job({"title": "前端", "contacts": "hr@a.com"})
        self.assertEqual(note["to"], "")


def _email_cfg():
    return {"sender_name": "测试", "github": ""}


class TestDraftForJob(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def _job(self, title="后端工程师"):
        return {
            "title": title,
            "jd": "Python FastAPI",
            "company": "甲公司",
            "base": "上海",
            "contacts": {"email": "hr1@a.com"},
            "encrypt_job_id": "j1",
        }

    def test_md_without_pdf_is_not_sendable(self):
        md = _write(os.path.join(self.dir, "resume.md"), "# 简历")
        ai_cfg = {"resumes": [{"label": "默认", "path": md}], "default_resume": "默认"}
        draft = draft_for_job(self._job(), ai_cfg, _email_cfg())
        self.assertFalse(draft["ok"])
        self.assertEqual(draft["attachments"], [])
        self.assertTrue(draft["warnings"])
        self.assertEqual(draft["pdf"], "")
        self.assertTrue(draft["error"])

    def test_real_pdf_is_attached(self):
        pdf = _write(os.path.join(self.dir, "resume.pdf"), "%PDF-1.4")
        ai_cfg = {"resumes": [{"label": "默认", "path": pdf}], "default_resume": "默认"}
        draft = draft_for_job(self._job(), ai_cfg, _email_cfg())
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertEqual(draft["attachments"], [pdf])
        self.assertEqual(draft["pdf"], pdf)
        self.assertEqual(draft["resume_label"], "默认")
        self.assertEqual(draft["to"], "hr1@a.com")
        self.assertEqual(draft["meta"]["base"], "上海")

    def test_keyword_routing_picks_frontend_resume(self):
        front_pdf = _write(os.path.join(self.dir, "front.pdf"), "%PDF-1.4")
        back_pdf = _write(os.path.join(self.dir, "back.pdf"), "%PDF-1.4")
        ai_cfg = {
            "resumes": [
                {"label": "前端", "path": front_pdf, "keywords": ["前端", "React"]},
                {"label": "后端", "path": back_pdf, "keywords": ["后端", "FastAPI"]},
            ],
            "default_resume": "后端",
        }
        draft = draft_for_job(self._job("前端工程师"), ai_cfg, _email_cfg())
        self.assertEqual(draft["resume_label"], "前端")
        self.assertEqual(draft["attachments"], [front_pdf])

    def test_falls_back_to_default_resume_pdf(self):
        """选中的简历没有 PDF 时，用默认简历的 PDF。"""
        md = _write(os.path.join(self.dir, "front.md"), "# 简历")
        default_pdf = _write(os.path.join(self.dir, "back.pdf"), "%PDF-1.4")
        ai_cfg = {
            "resumes": [
                {"label": "前端", "path": md, "keywords": ["前端"]},
                {"label": "后端", "path": default_pdf, "keywords": ["后端"]},
            ],
            "default_resume": "后端",
        }
        draft = draft_for_job(self._job("前端工程师"), ai_cfg, _email_cfg())
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertEqual(draft["attachments"], [default_pdf])

    def test_falls_back_to_ai_resume_path(self):
        md = _write(os.path.join(self.dir, "front.md"), "# 简历")
        global_pdf = _write(os.path.join(self.dir, "global.pdf"), "%PDF-1.4")
        ai_cfg = {
            "resumes": [{"label": "前端", "path": md, "keywords": ["前端"]}],
            "default_resume": "前端",
            "resume_path": global_pdf,
        }
        draft = draft_for_job(self._job("前端工程师"), ai_cfg, _email_cfg())
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertEqual(draft["attachments"], [global_pdf])

    def test_malformed_inputs_do_not_raise(self):
        draft = draft_for_job(None, None, None)
        self.assertFalse(draft["ok"])
        self.assertEqual(draft["attachments"], [])
        self.assertIsInstance(draft["warnings"], list)
        self.assertEqual(draft["resume_label"], "")
        self.assertEqual(draft["pdf"], "")

    def test_empty_resumes_is_not_sendable(self):
        draft = draft_for_job(self._job(), {"resumes": []}, _email_cfg())
        self.assertFalse(draft["ok"])
        self.assertEqual(draft["attachments"], [])
        self.assertTrue(draft["warnings"])


if __name__ == "__main__":
    unittest.main()
