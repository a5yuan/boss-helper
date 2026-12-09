"""邮件草稿生成（P3）的验收测试：纯逻辑，不联网、不写文件。

覆盖验收用例 a-i：正常草稿、收件人校验、视频空/非空成对、附件筛选、
模板覆盖、个性化钩子、只读预览接口，以及复核页「只预览不发送」的源码约束。
"""
import os
import unittest
from unittest import mock

from src.email.compose import build_draft

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW_PAGE = os.path.join(ROOT, "server", "review.html")
APP_PY = os.path.join(ROOT, "server", "app.py")
COMPOSE_PY = os.path.join(ROOT, "src", "email", "compose.py")
RESUME = "C:/docs/示例用户_简历.pdf"
GITHUB = "https://github.com/example-user"


def _note(**overrides) -> dict:
    base = {
        "id": "note-001",
        "to": "hr@example.com",
        "title": "AI 应用后端工程师",
        "company": "某 AI 创业公司",
        "text": "我们在做 Agent 与 RAG 应用，要求熟悉 Python、FastAPI，有向量检索和后端经验。",
        "links": {"github": GITHUB},
        "attachments": [],
        "meta": {"base": "上海"},
    }
    base.update(overrides)
    return base


class TestBuildDraft(unittest.TestCase):
    def test_normal_note(self):
        """a. 正常笔记：主题带岗位名，正文带简历文件名与 GitHub 链接。"""
        draft = build_draft(_note(), RESUME, {"sender_name": "示例用户"})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertIn("AI 应用后端工程师", draft["subject"])
        self.assertIn("示例用户_简历.pdf", draft["body"])
        self.assertIn(GITHUB, draft["body"])
        self.assertEqual(draft["attachments"], [RESUME])
        self.assertEqual(draft["to"], "hr@example.com")

    def test_ai_opening_replaces_keyword_dump(self):
        """AI 写的开场段要进正文；没有它才退回关键词摘要。"""
        opening = "做 Agent 与 RAG 工程，主力栈 NestJS + LangChain，钢业知识库项目落地过 Tool Calling。"
        draft = build_draft(_note(opening=opening), RESUME, {"sender_name": "张三"})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertIn(opening, draft["body"])
        # 模板里那句关键词堆砌不该同时出现
        self.assertNotIn("这些方向我有对应经验", draft["body"])

    def test_signature_is_sender_name_not_placeholder(self):
        """落款用配置的姓名；没配置就留空，不写「求职者」这种占位。"""
        with_name = build_draft(_note(), RESUME, {"sender_name": "张三"})
        self.assertTrue(with_name["body"].rstrip().endswith("张三"))
        without = build_draft(_note(), RESUME, {})
        self.assertNotIn("求职者", without["body"])

    def test_subject_strips_emoji_and_exclamation(self):
        """笔记标题里的 emoji 和感叹号不能进邮件主题。"""
        draft = build_draft(_note(title="🚀Join us! PYRA正在招人！"), RESUME,
                            {"sender_name": "张三"})
        self.assertNotIn("🚀", draft["subject"])
        self.assertNotIn("!", draft["subject"])
        self.assertIn("PYRA", draft["subject"])

    def test_no_triple_blank_line_without_links(self):
        """GitHub/视频都为空时，正文不能留下连续空行。"""
        draft = build_draft(_note(links={}), RESUME, {"sender_name": "张三"})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertNotIn("\n\n\n", draft["body"])

    def test_demo_video_and_showcase_image_from_cfg(self):
        """配置里的固定演示视频与展示图：视频进附件，图进内嵌，正文加一句说明。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            video = os.path.join(tmp, "demo.mp4")
            image = os.path.join(tmp, "show.png")
            with open(video, "wb") as f:
                f.write(b"PNG-sample-bytes")
            draft = build_draft(_note(), RESUME, {
                "sender_name": "张三", "demo_video": video, "showcase_image": image,
            })
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertTrue(any(v.endswith("demo.mp4") for v in draft["attachments"]))
        self.assertTrue(any(i.endswith("show.png") for i in draft["inline_images"]))
        self.assertIn("效果图", draft["body"])
        self.assertIn("演示视频", draft["body"])

    def test_oversized_video_dropped_with_warning(self):
        """超过上限的视频不进附件，只在 warnings 里说明。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            video = os.path.join(tmp, "huge.mp4")
            with open(video, "wb") as f:
                f.truncate(26 * 1024 * 1024)   # 上限已从 10MB 提到 25MB
            draft = build_draft(_note(), RESUME, {"sender_name": "x", "demo_video": video})
        self.assertFalse(any(v.endswith("huge.mp4") for v in draft["attachments"]))
        self.assertTrue(any("上限" in w for w in draft["warnings"]))

    def test_recipient_missing_or_invalid(self):
        """b. 收件人为空或格式不对：ok=False，错误里要有「收件邮箱」。"""
        for bad in ("", "   ", "not-an-email", "a@b", "a b@example.com"):
            with self.subTest(to=bad):
                draft = build_draft(_note(to=bad), RESUME, {})
                self.assertFalse(draft["ok"])
                self.assertIn("收件邮箱", draft["error"])

    def test_empty_video_leaves_no_video_wording(self):
        """c. 视频为空：正文任何地方都不出现「视频」/「video」。"""
        draft = build_draft(_note(links={"github": GITHUB}), RESUME, {})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertNotIn("视频", draft["body"])
        self.assertNotIn("video", draft["body"].lower())

    def test_nonempty_video_adds_video_reference(self):
        """c. 与上一条成对：视频非空时「视频」与链接里的 video 都要出现。"""
        video = "https://example.com/video/demo-agent"
        draft = build_draft(_note(links={"github": GITHUB, "video": video}), RESUME, {})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertIn("视频", draft["body"])
        self.assertIn("video", draft["body"].lower())
        self.assertIn(video, draft["body"])

    def test_video_attachment_is_dropped_with_warning(self):
        """d. 附件里有 .mp4 和 .pdf：只留一个 PDF，警告里说明视频被忽略。"""
        note = _note(attachments=["C:/clips/demo.mp4", "C:/docs/another.pdf"])
        draft = build_draft(note, RESUME, {})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertEqual(len(draft["attachments"]), 1)
        self.assertTrue(draft["attachments"][0].lower().endswith(".pdf"))
        self.assertTrue(any("视频" in w for w in draft["warnings"]))

    def test_body_template_override(self):
        """e. cfg 的 body_template 真的改变了正文。"""
        cfg = {"body_template": "自定义开头\n岗位：{title}\n{links}\n{sender}"}
        draft = build_draft(_note(), RESUME, cfg)
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertIn("自定义开头", draft["body"])
        self.assertIn("AI 应用后端工程师", draft["body"])

    def test_only_one_pdf_kept(self):
        """f. resume_path 之外再加一个 PDF：只保留第一个。"""
        note = _note(attachments=["C:/docs/另一份.pdf"])
        draft = build_draft(note, RESUME, {})
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertEqual(draft["attachments"], [RESUME])
        self.assertTrue(any("多余的" in w for w in draft["warnings"]))

    def test_personalize_hook_applied(self):
        """g. cfg 的 personalize 钩子作用在最终正文上。"""
        cfg = {"personalize": lambda text: "【个性化】" + text}
        draft = build_draft(_note(), RESUME, cfg)
        self.assertTrue(draft["ok"], draft.get("error"))
        self.assertTrue(draft["body"].startswith("【个性化】"))

    def test_no_pdf_fails_without_raising(self):
        """resume_path 为空且笔记附件里没有 PDF 时返回错误，而不是抛异常。"""
        note = _note(attachments=["C:/clips/demo.mp4"])
        draft = build_draft(note, "", {})
        self.assertFalse(draft["ok"])
        self.assertIn("PDF", draft["error"])
        self.assertNotIn("Traceback", draft["error"])

    def test_bad_template_returns_error_without_traceback(self):
        """未知占位符 / 花括号不成对都翻译成一句人话。"""
        for template in ("{unknown_placeholder}", "花括号 { 不成对"):
            with self.subTest(template=template):
                draft = build_draft(_note(), RESUME, {"body_template": template})
                self.assertFalse(draft["ok"])
                self.assertIn("模板渲染失败", draft["error"])
                self.assertNotIn("Traceback", draft["error"])


class TestEmailPreviewEndpoint(unittest.TestCase):
    def _preview(self, ai_cfg=None, email_cfg=None) -> dict:
        """固定 config 读取结果，避免本机 config.yaml 影响断言。"""
        from server import app as server_app

        with mock.patch.object(server_app, "load_ai_config", return_value=ai_cfg or {}), \
                mock.patch.object(server_app, "load_email_config",
                                  return_value=email_cfg or {}):
            return server_app.api_email_preview()

    def test_preview_returns_sample_draft(self):
        """h. 没有配置时返回示例草稿，用占位符而不是作者个人信息。"""
        result = self._preview()
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIs(result["sample"], True)
        self.assertIs(result["send_available"], False)
        self.assertTrue(result["subject"].strip())
        self.assertTrue(result["body"].strip())
        self.assertEqual(result["attachments"], ["C:/path/to/resume.pdf"])
        self.assertIn("示例用户", result["body"])

    def test_preview_prefers_configured_resume_and_signature(self):
        """h. 有配置时优先用 default_resume 的 PDF、email 段的署名与 GitHub。"""
        result = self._preview(
            ai_cfg={
                "resumes": [
                    {"label": "前端", "path": "D:/path/to/frontend.pdf"},
                    {"label": "后端", "path": "D:/path/to/backend.pdf"},
                ],
                "default_resume": "后端",
                "resume_path": "D:/path/to/fallback.pdf",
            },
            email_cfg={"sender_name": "配置用户", "github": "https://github.com/configured"},
        )
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["attachments"], ["D:/path/to/backend.pdf"])
        self.assertIn("配置用户", result["body"])
        self.assertIn("https://github.com/configured", result["body"])

    def test_preview_skips_non_pdf_resume(self):
        """配置里只有 md 简历时不能当附件，回落到占位 PDF。"""
        result = self._preview(ai_cfg={
            "resumes": [{"label": "默认", "path": "D:/path/to/cv.md"}],
            "default_resume": "默认",
        })
        self.assertEqual(result["attachments"], ["C:/path/to/resume.pdf"])


class TestNoPersonalDataInSources(unittest.TestCase):
    def test_no_local_user_paths(self):
        """公开仓库的源码与页面里不能出现本机用户目录。"""
        for path in (APP_PY, REVIEW_PAGE, COMPOSE_PY):
            with open(path, "r", encoding="utf-8") as f:
                text = f.read().replace("\\", "/")
            for marker in ("C:/Users/", "/Users/", "/home/"):
                self.assertNotIn(marker, text, path)


class TestReviewPageEmailPreview(unittest.TestCase):
    def setUp(self):
        with open(REVIEW_PAGE, "r", encoding="utf-8") as f:
            self.src = f.read()

    def test_has_preview_button_and_notice(self):
        """i. 复核页有「邮件预览」入口，并写明尚未实现发送。"""
        self.assertIn("邮件预览", self.src)
        self.assertIn("未实现", self.src)
        self.assertIn("示例数据", self.src)

    def test_send_button_disabled_and_p4_only(self):
        """发送按钮存在但被禁用，标题写明 P4 才实现 SMTP。"""
        self.assertRegex(self.src, r'id="email-send"[^>]*\bdisabled\b')
        self.assertRegex(self.src, r'id="email-send"[^>]*title="[^"]*P4[^"]*SMTP')

    def test_no_smtplib_anywhere(self):
        """compose 只拼字符串：server/ 与 src/email/compose.py 都搜不到 smtplib。

        P4 的发送实现只允许待在 ``src/email/sender.py``，不回头污染这两处。
        """
        targets = []
        for folder in (os.path.join(ROOT, "server"),):
            for dirpath, _dirnames, filenames in os.walk(folder):
                for name in filenames:
                    if name.endswith((".py", ".html")):
                        targets.append(os.path.join(dirpath, name))
        targets.append(os.path.join(ROOT, "src", "email", "compose.py"))
        self.assertTrue(targets)
        for path in targets:
            with open(path, "r", encoding="utf-8") as f:
                self.assertNotIn("smtplib", f.read(), path)


if __name__ == "__main__":
    unittest.main()
