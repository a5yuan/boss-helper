"""平台 + 浏览器 的运行路径生成；打包模式的数据目录与首次迁移。"""
import os
import sys
import tempfile
import unittest
from unittest import mock

from src import app_paths, config
from src.config import PROJECT_DIR, get_config


class TestPlatformPaths(unittest.TestCase):
    def test_boss_keeps_legacy_profile_and_port(self):
        cfg = get_config("edge", platform="boss")
        self.assertEqual(cfg["profile_dir"],
                         os.path.join(PROJECT_DIR, "profiles", "edge_profile"))
        self.assertEqual(cfg["port_file"],
                         os.path.join(PROJECT_DIR, ".cdp_port_boss_edge"))
        self.assertIn(os.path.join(PROJECT_DIR, ".cdp_port_edge"),
                      cfg["port_files"])
        self.assertEqual(cfg["output_dir"],
                         os.path.join(PROJECT_DIR, "output", "boss"))
        self.assertEqual(cfg["tracking_file"],
                         os.path.join(PROJECT_DIR, "output", "boss", "tracking.json"))
        self.assertEqual(cfg["legacy_tracking_file"],
                         os.path.join(PROJECT_DIR, "output", "tracking.json"))
        self.assertTrue(cfg["allow_port_scan"])

    def test_secondary_platform_is_isolated(self):
        cfg = get_config("chrome", platform="fake")
        self.assertEqual(cfg["profile_dir"],
                         os.path.join(PROJECT_DIR, "profiles", "fake", "chrome"))
        self.assertEqual(cfg["port_file"],
                         os.path.join(PROJECT_DIR, ".cdp_port_fake_chrome"))
        self.assertEqual(cfg["port_files"], [cfg["port_file"]])
        self.assertEqual(cfg["output_dir"],
                         os.path.join(PROJECT_DIR, "output", "fake"))
        self.assertEqual(cfg["tracking_file"],
                         os.path.join(PROJECT_DIR, "output", "fake", "tracking.json"))
        self.assertIsNone(cfg["legacy_tracking_file"])
        self.assertFalse(cfg["allow_port_scan"])

    def test_default_platform_is_boss(self):
        cfg = get_config("chrome")
        self.assertEqual(cfg["platform"], "boss")
        self.assertEqual(cfg["output_dir"],
                         os.path.join(PROJECT_DIR, "output", "boss"))


class TestFrozenPaths(unittest.TestCase):
    """打包模式：配置 / 输出 / profile / 城市缓存全部搬出 exe 目录。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.appdata = self.tmp.name
        patcher = mock.patch.dict(os.environ, {"APPDATA": self.appdata})
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(sys, "frozen", True, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_app_paths_point_under_appdata(self):
        root = os.path.join(self.appdata, "boss-helper")
        self.assertEqual(app_paths.config_path(),
                         os.path.join(root, "config.yaml"))
        self.assertEqual(app_paths.default_output_dir(),
                         os.path.join(root, "output"))
        self.assertEqual(app_paths.profiles_root(),
                         os.path.join(root, "profiles"))
        self.assertEqual(app_paths.city_cache_path(),
                         os.path.join(root, "data", "city_map.json"))
        self.assertEqual(app_paths.runtime_file(".cdp_port_boss_chrome"),
                         os.path.join(root, ".cdp_port_boss_chrome"))

    def test_load_config_resolves_everything_outside_exe(self):
        root = os.path.join(self.appdata, "boss-helper")
        with mock.patch("src.config._read_yaml", return_value={}), \
                mock.patch("src.config._find_chrome", return_value="C:/chrome.exe"):
            cfg = config.load_config("chrome", platform="boss")
        self.assertEqual(cfg["output_dir"], os.path.join(root, "output", "boss"))
        self.assertEqual(cfg["tracking_file"],
                         os.path.join(root, "output", "boss", "tracking.json"))
        self.assertEqual(cfg["profile_dir"],
                         os.path.join(root, "profiles", "chrome_profile"))
        self.assertEqual(cfg["port_file"],
                         os.path.join(root, ".cdp_port_boss_chrome"))
        self.assertEqual(cfg["port_files"][-1],
                         os.path.join(root, ".cdp_port_chrome"))


class TestLegacyMigration(unittest.TestCase):
    """打包模式首次启动：拷 config.yaml / output，profile 只提示不拷。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe = os.path.join(self.tmp.name, "exe")
        self.appdata = os.path.join(self.tmp.name, "roaming")
        os.makedirs(self.exe)
        os.makedirs(self.appdata)
        self.target = os.path.join(self.appdata, "boss-helper")
        for patcher in (
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "executable",
                              os.path.join(self.exe, "BOSS直聘助手.exe")),
            mock.patch.dict(os.environ, {"APPDATA": self.appdata}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _write(self, path: str, text: str = "x"):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_copies_config_and_output_but_not_profiles(self):
        self._write(os.path.join(self.exe, "config.yaml"), "old: 1\n")
        self._write(os.path.join(self.exe, "output", "boss", "jobs.json"), "[]")
        os.makedirs(os.path.join(self.exe, "profiles", "chrome_profile"))

        actions = app_paths.migrate_legacy_data()

        with open(os.path.join(self.target, "config.yaml"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "old: 1\n")
        self.assertTrue(os.path.isfile(
            os.path.join(self.target, "output", "boss", "jobs.json")))
        self.assertFalse(os.path.exists(
            os.path.join(self.target, "profiles", "chrome_profile")),
            "profile 太大，不能阻塞启动去拷")
        self.assertTrue(any("重新登录" in a for a in actions))

    def test_existing_target_is_not_overwritten(self):
        self._write(os.path.join(self.exe, "config.yaml"), "old: 1\n")
        self._write(os.path.join(self.target, "config.yaml"), "new: 1\n")

        actions = app_paths.migrate_legacy_data()

        with open(os.path.join(self.target, "config.yaml"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "new: 1\n", "已有新数据时不能拿旧文件覆盖")
        self.assertFalse(any("已迁移旧配置" in a for a in actions))

    def test_second_run_does_not_recopy(self):
        self._write(os.path.join(self.exe, "config.yaml"), "old: 1\n")
        app_paths.migrate_legacy_data()
        actions = app_paths.migrate_legacy_data()
        self.assertFalse(any("已迁移旧配置" in a for a in actions))

    def test_source_mode_is_noop(self):
        with mock.patch.object(sys, "frozen", False):
            self.assertEqual(app_paths.migrate_legacy_data(), [])


if __name__ == "__main__":
    unittest.main()
