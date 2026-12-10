"""平台目录与按平台读取结果的接口。"""
import json
import os
import tempfile
import unittest
from unittest import mock

from server import app as server_app


def _write_jobs(directory: str, name: str, titles: list[str]) -> None:
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, name), "w", encoding="utf-8") as f:
        json.dump([{"title": t} for t in titles], f, ensure_ascii=False)


class TestPlatformCatalog(unittest.TestCase):
    def setUp(self):
        server_app._platform_cache = None

    def tearDown(self):
        server_app._platform_cache = None

    def test_catalog_discovers_registered_adapters(self):
        platforms = server_app.platform_catalog()
        names = [p["name"] for p in platforms]
        # 默认平台排第一，其余按名字排序
        self.assertEqual(names[0], "boss")
        self.assertIn("zhaopin", names)
        self.assertEqual(names[1:], sorted(names[1:]))

        display = {p["name"]: p["display_name"] for p in platforms}
        self.assertEqual(display["boss"], "BOSS 直聘")
        self.assertEqual(display["zhaopin"], "智联招聘")

    def test_catalog_carries_delivery_channel(self):
        """投递渠道随平台下发（ADR-0009）：小红书发邮件，其余走站内沟通。

        复核页据此把「AI 批量填」换成「一键发送邮件」——把渠道判在服务端，
        前端就不用自己维护一份平台名单。
        """
        channels = {p["name"]: p["delivery_channel"]
                    for p in server_app.platform_catalog()}
        self.assertEqual(channels["xhs"], "email")
        self.assertEqual(channels["boss"], "chat")
        self.assertEqual(channels["zhaopin"], "chat")

    def test_hidden_adapter_is_not_user_selectable(self):
        """fake 只给测试用，不该出现在用户能选的平台列表里。"""
        names = [p["name"] for p in server_app.platform_catalog()]
        self.assertNotIn("fake", names)
        # 但适配器本身仍然可用（测试要能实例化）
        from src.adapters.registry import create_adapter
        self.assertEqual(create_adapter("fake").display_name, "假平台")

    def test_catalog_skips_modules_without_adapter(self):
        names = [p["name"] for p in server_app.platform_catalog()]
        self.assertNotIn("base", names)
        self.assertNotIn("registry", names)

    def test_api_platforms_shape(self):
        result = server_app.api_platforms()
        self.assertTrue(result["ok"])
        self.assertTrue(all({"name", "display_name"} <= set(p) for p in result["platforms"]))

    def test_capability_flags_shipped_with_platforms(self):
        """能力声明必须随平台下发，前端靠它决定显示哪些筛选框。"""
        result = server_app.api_platforms()
        caps = {"supports_city", "supports_salary", "supports_job_nature",
                "supports_degree", "supports_experience", "requires_keyword_search"}
        for p in result["platforms"]:
            self.assertTrue(caps <= set(p), f"{p['name']} 缺能力字段")

    def test_xhs_declares_no_structured_filters(self):
        """小红书只有关键词检索：城市/薪资/工作性质/学历/经验都不该出现在界面上。"""
        result = server_app.api_platforms()
        xhs = next(p for p in result["platforms"] if p["name"] == "xhs")
        self.assertFalse(xhs["supports_city"])
        self.assertFalse(xhs["supports_salary"])
        self.assertFalse(xhs["supports_job_nature"])
        self.assertFalse(xhs["supports_degree"])
        self.assertFalse(xhs["supports_experience"])
        # 关掉关键词搜索会让它停在首页干等 2 分钟，必须强制开
        self.assertTrue(xhs["requires_keyword_search"])

    def test_suggested_queries_shipped_for_xhs(self):
        """推荐检索词要随平台下发（ADR-0012）。

        小红书的检索词直接决定来的是招聘方还是求职者：「Agent开发」28 条里只有
        1 条真招聘，「Agent 招聘」30 条里 28 条是真招聘。这组词是实测结论，
        不能让用户自己猜。
        """
        result = server_app.api_platforms()
        xhs = next(p for p in result["platforms"] if p["name"] == "xhs")
        self.assertIn("suggested_queries", xhs)
        self.assertGreater(len(xhs["suggested_queries"]), 0)
        # 每个词都要带「招聘/内推」这类招聘侧措辞，否则搜回来的还是求职帖
        for q in xhs["suggested_queries"]:
            self.assertTrue(
                any(k in q for k in ("招聘", "内推")),
                f"推荐词「{q}」没有招聘侧措辞，搜回来会是求职者叙事",
            )

    def test_platforms_without_suggestions_get_empty_list(self):
        """没有推荐词的平台下发空数组，前端据此不渲染标签行（不是 undefined）。"""
        result = server_app.api_platforms()
        for p in result["platforms"]:
            self.assertIsInstance(p["suggested_queries"], list)

    def test_boss_keeps_full_filters_and_optional_keyword(self):
        """BOSS 有手动路线，关键词搜索不能被强制开，筛选项一个都不能少。"""
        result = server_app.api_platforms()
        boss = next(p for p in result["platforms"] if p["name"] == "boss")
        self.assertTrue(boss["supports_city"])
        self.assertTrue(boss["supports_salary"])
        self.assertTrue(boss["supports_job_nature"])
        self.assertTrue(boss["supports_degree"])
        self.assertTrue(boss["supports_experience"])
        self.assertFalse(boss["requires_keyword_search"])


class TestResultsByPlatform(unittest.TestCase):
    def test_platform_picks_that_platform_output_dir(self):
        with tempfile.TemporaryDirectory() as root:
            _write_jobs(os.path.join(root, "boss"), "jobs_20260101.json", ["老板岗"])
            _write_jobs(os.path.join(root, "fake"), "jobs_20260102.json", ["假平台岗"])

            def fake_config(browser_type="chrome", platform=None):
                return {"output_dir": os.path.join(root, platform or "boss")}

            with mock.patch.object(server_app, "get_config", side_effect=fake_config):
                res = server_app.api_results(platform="fake")
                legacy = server_app.api_results()

        self.assertEqual([j["title"] for j in res["jobs"]], ["假平台岗"])
        self.assertEqual(res["file"], "jobs_20260102.json")
        self.assertEqual(res["files"], ["jobs_20260102.json"])
        # 不传 platform 时仍是默认平台
        self.assertEqual([j["title"] for j in legacy["jobs"]], ["老板岗"])

    def test_date_filter_with_platform(self):
        with tempfile.TemporaryDirectory() as root:
            _write_jobs(os.path.join(root, "fake"), "jobs_20260101.json", ["一"])
            _write_jobs(os.path.join(root, "fake"), "jobs_20260109.json", ["九"])

            def fake_config(browser_type="chrome", platform=None):
                return {"output_dir": os.path.join(root, platform or "boss")}

            with mock.patch.object(server_app, "get_config", side_effect=fake_config):
                res = server_app.api_results(date="20260101", platform="fake")

        self.assertEqual(res["file"], "jobs_20260101.json")
        self.assertEqual([j["title"] for j in res["jobs"]], ["一"])

    def test_output_dir_still_wins_without_platform(self):
        with tempfile.TemporaryDirectory() as root:
            _write_jobs(root, "jobs_1.json", ["旧调用"])

            def fake_config(browser_type="chrome", platform=None):
                raise AssertionError("不传 platform 且传 output_dir 时不该再解析平台")

            with mock.patch.object(server_app, "get_config", side_effect=fake_config):
                res = server_app.api_results(output_dir=root)

        self.assertEqual([j["title"] for j in res["jobs"]], ["旧调用"])


if __name__ == "__main__":
    unittest.main()


class TestAssetVersion(unittest.TestCase):
    """桌面窗口 URL 要带构建哈希，否则 WebView2 缓存 index.html，更新后还是旧界面。"""

    @staticmethod
    def _module():
        import importlib.util
        import os
        spec = importlib.util.spec_from_file_location(
            "run_gui_probe", os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "run_gui.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_returns_hash_from_index(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "index.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write('<script type="module" src="/assets/index-D2qzgCIj.js"></script>')
            self.assertEqual(self._module()._asset_version(path), "?v=D2qzgCIj")

    def test_missing_file_returns_empty(self):
        self.assertEqual(self._module()._asset_version("/nonexistent/index.html"), "")

    def test_index_without_hash_returns_empty(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "index.html")
            with open(path, "w", encoding="utf-8") as f:
                f.write("<html>没有 hash</html>")
            self.assertEqual(self._module()._asset_version(path), "")

    def test_real_index_has_hash(self):
        """本仓库有构建产物时，URL 必须带上它。"""
        module = self._module()
        value = module._asset_version()
        if value:
            self.assertTrue(value.startswith("?v="))
            self.assertGreater(len(value), 3)
