"""运行参数按平台存：旧单段迁移、平台间隔离、GET 默认平台。

用临时 config.yaml，不碰真实配置。
"""
import os
import tempfile
import unittest
from unittest import mock

import yaml

from src import config


class TestStartParamsPerPlatform(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "config.yaml")
        patcher = mock.patch("src.config.CONFIG_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, cfg):
        with open(self.path, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)

    def read(self):
        with open(self.path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def test_legacy_single_segment_migrates_under_last_used_platform(self):
        self.write({"start_params": {"count": 28, "site": "xhs", "browser_type": "edge",
                                     "query": "Agent开发", "speed": "fast"},
                    "ai": {"model": "auto/x"}})
        got = config.load_start_params("xhs")
        self.assertEqual(got["count"], 28)
        self.assertEqual(got["query"], "Agent开发")
        self.assertEqual(got["browser_type"], "edge")
        self.assertEqual(got["site"], "xhs")

        after = self.read()
        # 迁移成按平台分段，值一个不少
        self.assertIn("xhs", after["start_params"])
        self.assertEqual(after["start_params"]["xhs"]["count"], 28)
        self.assertEqual(after["start_params"]["xhs"]["query"], "Agent开发")
        # 其他段不受影响
        self.assertEqual(after["ai"], {"model": "auto/x"})

    def test_migration_runs_once_and_other_platform_reads_defaults(self):
        self.write({"start_params": {"count": 28, "site": "xhs"}})
        config.load_start_params("xhs")
        boss = config.load_start_params("boss")
        self.assertEqual(boss["count"], 20, "boss 没数据应回默认")
        self.assertEqual(boss["site"], "boss")
        # 第二次读不会再生出新的平台段
        self.assertEqual(sorted(self.read()["start_params"]), ["xhs"])

    def test_saving_one_platform_does_not_touch_another(self):
        self.write({"start_params": {"boss": {"count": 50, "query": "后端"},
                                     "xhs": {"count": 30, "query": "招聘"}}})
        ok = config.save_start_params({"count": 88, "query": "改过", "site": "boss"}, "boss")
        self.assertTrue(ok)
        after = self.read()["start_params"]
        self.assertEqual(after["boss"]["count"], 88)
        self.assertEqual(after["boss"]["query"], "改过")
        self.assertEqual(after["xhs"], {"count": 30, "query": "招聘"})

    def test_legacy_values_survive_writing_other_platform(self):
        self.write({"start_params": {"count": 28, "site": "xhs", "query": "Agent开发"}})
        config.save_start_params({"count": 10}, "boss")
        after = self.read()["start_params"]
        # 旧数据迁到 xhs 并保留，boss 是新写的
        self.assertEqual(after["xhs"]["count"], 28)
        self.assertEqual(after["xhs"]["query"], "Agent开发")
        self.assertEqual(after["boss"]["count"], 10)

    def test_get_defaults_to_default_platform(self):
        got = config.load_start_params()
        self.assertEqual(got["site"], config.DEFAULT_PLATFORM)
        self.assertEqual(got["count"], 20)

    def test_save_filters_unknown_keys(self):
        config.save_start_params({"count": 5, "evil": "x", "platform": "boss"}, "boss")
        saved = self.read()["start_params"]["boss"]
        self.assertNotIn("evil", saved)
        self.assertNotIn("platform", saved)


if __name__ == "__main__":
    unittest.main()
