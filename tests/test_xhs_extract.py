"""小红书正文抽取（src/xhs/extract.py）的纯函数测试。"""
import unittest

from src.xhs.extract import extract_note

SAMPLE1 = """如果你不想只隔着需求文档写代码，而是希望直接进入业务现场，看看自己做的系统怎样改变真实工作，可以看看这个岗位。
我们正在寻找 FDE 技术伙伴（Agent 应用方向）。
你会把运营与客户的需求转成 Agent 工作流、数据中台和任务看板，负责从设计、开发到部署上线和持续迭代。
这个岗位既需要 Agent 工程实践，也需要扎实的后端、必要的前端能力，以及和客户直接沟通的产品意识。
如果你做过真实上线的 Agent 应用，也愿意对交付结果负责，欢迎来聊。
📍Base：杭州 / 余杭
📮 hi@panoverse.com
#杭州招聘 #FDE #Agent开发"""

SAMPLE2 = """招 AI 全栈工程师（社媒运营agent）｜广州
工作地点：广州天河｜全职
薪资 25-40K，五险一金
简历发我私信"""

SAMPLE3 = """深圳宝安招AI应用开发工程师
包就业，培训三个月上手，欢迎咨询"""


class TestExtractNote(unittest.TestCase):
    def test_sample1_email_and_base(self):
        result = extract_note(SAMPLE1)
        self.assertEqual(result["emails"], ["hi@panoverse.com"])
        self.assertEqual(result["email"], "hi@panoverse.com")
        self.assertEqual(result["base"], "杭州 / 余杭")

    def test_sample2_base_and_salary(self):
        result = extract_note(SAMPLE2)
        self.assertEqual(result["email"], "")
        self.assertEqual(result["emails"], [])
        self.assertEqual(result["base"], "广州天河")
        self.assertEqual(result["salary"], "25-40K")

    def test_sample3_agency(self):
        result = extract_note(SAMPLE3)
        self.assertTrue(result["is_agency"])
        self.assertIn("包就业", result["agency_hits"])

    def test_benign_training_is_not_agency(self):
        result = extract_note("提供内部培训体系")
        self.assertFalse(result["is_agency"])
        self.assertEqual(result["agency_hits"], [])

    def test_empty_and_emoji_only_inputs(self):
        for text in ("", "📍📮"):
            result = extract_note(text)
            self.assertEqual(result["emails"], [])
            self.assertEqual(result["email"], "")
            self.assertEqual(result["base"], "")
            self.assertEqual(result["company"], "")
            self.assertEqual(result["salary"], "")
            self.assertFalse(result["is_agency"])
            self.assertEqual(result["agency_hits"], [])

    def test_emails_are_lowercased_and_deduped(self):
        self.assertEqual(extract_note("Hi@X.com 和 hi@x.com")["emails"], ["hi@x.com"])

    def test_common_email_forms(self):
        self.assertEqual(extract_note("邮箱：a@b.com")["email"], "a@b.com")
        self.assertEqual(extract_note("mailto:c@d.com")["email"], "c@d.com")
        self.assertEqual(extract_note("简历发至 e@f.com")["email"], "e@f.com")

    def test_company_label_is_explicit(self):
        result = extract_note("公司：杭州某某科技有限公司")
        self.assertEqual(result["company"], "杭州某某科技有限公司")

    def test_title_is_never_used_for_company(self):
        self.assertEqual(extract_note("招人", "某某科技有限公司")["company"], "")

    def test_first_line_company_keeps_legal_suffix(self):
        result = extract_note("深圳某某科技有限公司\n招前端")
        self.assertEqual(result["company"], "深圳某某科技有限公司")

    def test_salary_does_not_match_experience_years(self):
        self.assertEqual(extract_note("3-5年经验")["salary"], "")


if __name__ == "__main__":
    unittest.main()
