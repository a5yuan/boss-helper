"""平台 + 浏览器 的运行路径生成；打包模式的数据目录与首次迁移。"""
import os
import sys
import tempfile
import unittest
from unittest import mock

from src import app_paths, config
from src.config import PROJECT_DIR, get_config


def _clear_boss_overrides(case: unittest.TestCase) -> None:
    """这些用例断言的是「没有隔离变量时」的默认路径。

    AGENTS.md 要求跑验证时设置 ``BOSS_DATA_DIR`` / ``BOSS_APPDATA_DIR``；
    若直接继承进来，默认路径会变成隔离目录。用 patch.dict 复制一份环境，
    用例内删掉两个覆盖，结束后原样还原，不污染同一进程里的其他测试。
    """
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    case.addCleanup(patcher.stop)
    for name in ("BOSS_DATA_DIR", "BOSS_APPDATA_DIR"):
        os.environ.pop(name, None)


class TestPlatformPaths(unittest.TestCase):
    def setUp(self):
        _clear_boss_overrides(self)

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

    def test_relative_profile_dir_resolves_against_data_root(self):
        """配置里写相对 profile_dir 时必须解析成绝对路径再交给浏览器。

        回归用例：原样把 ``profiles/xhs_profile`` 传给 Edge，浏览器不认相对的
        ``--user-data-dir``，退回默认 profile；用户自己的 Edge 正开着时就直接
        「在现有会话中打开」并退出，调试端口起不来，采集报「Edge 启动失败」。
        """
        cfg = {"xhs": {"profile_dir": "profiles/xhs_profile"}}
        with mock.patch("src.config._read_yaml", return_value=cfg),                 mock.patch("src.config._find_edge", return_value="C:/edge.exe"):
            conf = config.load_config("edge", platform="xhs")

        self.assertTrue(os.path.isabs(conf["profile_dir"]))
        self.assertEqual(os.path.normpath(conf["profile_dir"]),
                         os.path.normpath(os.path.join(PROJECT_DIR, "profiles", "xhs_profile")))

    def test_absolute_profile_dir_is_left_alone(self):
        cfg = {"xhs": {"profile_dir": "C:/自定义/profile"}}
        with mock.patch("src.config._read_yaml", return_value=cfg),                 mock.patch("src.config._find_edge", return_value="C:/edge.exe"):
            conf = config.load_config("edge", platform="xhs")
        self.assertEqual(conf["profile_dir"], "C:/自定义/profile")

    def test_default_platform_is_boss(self):
        cfg = get_config("chrome")
        self.assertEqual(cfg["platform"], "boss")
        self.assertEqual(cfg["output_dir"],
                         os.path.join(PROJECT_DIR, "output", "boss"))


class TestFrozenPaths(unittest.TestCase):
    """打包模式：配置 / 输出 / profile / 城市缓存全部搬出 exe 目录。"""

    def setUp(self):
        _clear_boss_overrides(self)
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
        root = os.path.join(self.appdata, "yunsun")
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
        root = os.path.join(self.appdata, "yunsun")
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
        _clear_boss_overrides(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.exe = os.path.join(self.tmp.name, "exe")
        self.appdata = os.path.join(self.tmp.name, "roaming")
        os.makedirs(self.exe)
        os.makedirs(self.appdata)
        self.target = os.path.join(self.appdata, "yunsun")
        for patcher in (
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "executable",
                              os.path.join(self.exe, "云隼.exe")),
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


class TestLegacyAppDirMigration(unittest.TestCase):
    """改名 BOSS-Helper → 云隼：旧 ``%APPDATA%`` 目录要拷进新目录，且旧目录不能动。"""

    def setUp(self):
        _clear_boss_overrides(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.roaming = os.path.join(self.tmp.name, "roaming")
        os.makedirs(self.roaming)
        self.legacy = os.path.join(self.roaming, "boss-helper")
        self.target = os.path.join(self.roaming, "yunsun")
        patcher = mock.patch.dict(os.environ, {"APPDATA": self.roaming})
        patcher.start()
        self.addCleanup(patcher.stop)
        # 默认关闭是为了让测试不碰真实 %APPDATA%；这里显式打开
        patcher = mock.patch.object(app_paths, "APP_DIR_MIGRATION_ENABLED", True)
        patcher.start()
        self.addCleanup(patcher.stop)
        app_paths._legacy_fallback = None
        self.addCleanup(setattr, app_paths, "_legacy_fallback", None)

    def _write(self, path, text="x"):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_copies_legacy_dir_and_keeps_original(self):
        self._write(os.path.join(self.legacy, "secrets.dat"), "cipher")
        self._write(os.path.join(self.legacy, "config.yaml"), "a: 1\n")

        actions = app_paths.migrate_legacy_app_dir()

        self.assertTrue(os.path.isfile(os.path.join(self.target, "secrets.dat")))
        self.assertTrue(os.path.isfile(os.path.join(self.target, app_paths.LEGACY_MARKER)))
        self.assertTrue(os.path.isdir(self.legacy), "旧目录永不删除")
        self.assertTrue(any("已搬迁" in a for a in actions))

    def test_existing_new_dir_is_not_touched(self):
        self._write(os.path.join(self.legacy, "config.yaml"), "old: 1\n")
        self._write(os.path.join(self.target, "config.yaml"), "new: 1\n")

        actions = app_paths.migrate_legacy_app_dir()

        with open(os.path.join(self.target, "config.yaml"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "new: 1\n")
        self.assertEqual(actions, [])

    def test_no_legacy_dir_returns_empty(self):
        self.assertEqual(app_paths.migrate_legacy_app_dir(), [])

    def test_failure_falls_back_to_legacy_dir(self):
        self._write(os.path.join(self.legacy, "secrets.dat"), "cipher")
        with mock.patch.object(app_paths.shutil, "copytree",
                               side_effect=OSError("磁盘满")):
            actions = app_paths.migrate_legacy_app_dir()

        self.assertTrue(any("继续使用旧目录" in a for a in actions))
        self.assertEqual(os.path.abspath(app_paths.app_data_dir()),
                         os.path.abspath(self.legacy),
                         "搬不动时程序必须还能用旧数据跑")
        self.assertFalse(os.path.exists(self.target), "半成品要清掉")

    def test_disabled_by_default_does_not_touch_real_appdata(self):
        self._write(os.path.join(self.legacy, "secrets.dat"), "cipher")
        with mock.patch.object(app_paths, "APP_DIR_MIGRATION_ENABLED", False):
            self.assertEqual(app_paths.migrate_legacy_app_dir(), [])
        self.assertFalse(os.path.exists(self.target))


if __name__ == "__main__":
    unittest.main()
