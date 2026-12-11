"""config.yaml 解析失败时，保存函数必须拒绝覆盖 —— 否则会静默丢段。

事故背景（2026-12-11）：真实 config.yaml 的 ai/email/xhs 三段被整体冲掉，
只剩 start_params，导致「采集后自动筛选→生成招呼语→填充」整条链不再执行
（``auto_after_collect`` 从 fill 变回默认 off）。

机制：读取时 ``_read_yaml()`` 遇到解析失败会返回 ``{}``（读失败不该把程序拖垮）。
但保存函数把 ``{}`` 当底稿、只填自己那段再写回，就会把别的段一起抹掉。
护栏：读失败且文件其实有内容时，写回前直接放弃，宁可不保存也不丢配置。
"""
import os
import tempfile
import unittest
from unittest import mock

import yaml

from src import config


class TestRefuseOverwriteOnParseError(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "config.yaml")
        patcher = mock.patch("src.config.CONFIG_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_raw(self, text: str):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def write_cfg(self, cfg):
        with open(self.path, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)

    def read_raw(self):
        with open(self.path, "r", encoding="utf-8") as f:
            return f.read()

    def test_broken_yaml_refuses_start_params_save(self):
        """文件是坏 YAML（非空）时，save_start_params 不写、原内容不动。"""
        broken = "start_params: [this is: not valid\nai: {also broken\n"
        self.write_raw(broken)
        before = self.read_raw()
        ok = config.save_start_params({"count": 5, "query": "x"}, "boss")
        self.assertFalse(ok, "解析失败时应拒绝写入")
        self.assertEqual(self.read_raw(), before, "文件应保持原样，不能被覆盖")

    def test_broken_yaml_refuses_config_save(self):
        self.write_raw("a: [unclosed\n")
        before = self.read_raw()
        ok = config.save_config(browser_type="chrome", browser_path="C:/x.exe")
        self.assertFalse(ok)
        self.assertEqual(self.read_raw(), before)

    def test_broken_yaml_refuses_ai_resumes_save(self):
        self.write_raw("ai: [broken\n")
        before = self.read_raw()
        ok = config.save_ai_resumes([{"path": "C:/r.md", "label": "A"}], "A")
        self.assertFalse(ok)
        self.assertEqual(self.read_raw(), before)

    def test_broken_yaml_refuses_email_save(self):
        self.write_raw("email: [broken\n")
        before = self.read_raw()
        with self.assertRaises(RuntimeError):
            config.save_email_settings({"sender_name": "张三"})
        self.assertEqual(self.read_raw(), before)

    def test_empty_file_is_not_treated_as_parse_error(self):
        """空文件（0 字节）是「还没初始化」，不是解析失败 —— 允许写入。"""
        open(self.path, "w").close()
        ok = config.save_start_params({"count": 8, "query": "ok"}, "boss")
        self.assertTrue(ok, "空文件应允许正常写入")
        with open(self.path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        self.assertEqual(data.get("start_params", {}).get("boss", {}).get("count"), 8)

    def test_normal_save_preserves_other_sections(self):
        """正常文件保存 start_params 时，ai/email 段必须原样保留。"""
        self.write_cfg({
            "start_params": {"boss": {"count": 20}},
            "ai": {"model": "auto/deepseek-v4.1-flash", "auto_after_collect": "fill"},
            "email": {"sender_name": "张三"},
            "xhs": {"profile_dir": "profiles/xhs_profile"},
        })
        ok = config.save_start_params({"count": 5, "query": "改过"}, "boss")
        self.assertTrue(ok)
        with open(self.path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        self.assertIn("ai", data, "ai 段不能被冲掉")
        self.assertIn("email", data, "email 段不能被冲掉")
        self.assertIn("xhs", data, "xhs 段不能被冲掉")
        self.assertEqual(data["ai"]["auto_after_collect"], "fill")
        self.assertEqual(data["start_params"]["boss"]["count"], 5)


class TestAtomicWrite(unittest.TestCase):
    """写盘走临时文件 + os.replace：读的人不会看到半截文件。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "config.yaml")
        patcher = mock.patch("src.config.CONFIG_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_tmp_file_left_behind(self):
        config.save_start_params({"count": 3}, "boss")
        self.assertFalse(os.path.exists(self.path + ".tmp"), "临时文件写完后应被 rename 掉")

    def test_save_produces_valid_yaml(self):
        config.save_start_params({"count": 3, "query": "验证"}, "boss")
        with open(self.path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        self.assertIsInstance(data, dict)
        self.assertEqual(data["start_params"]["boss"]["query"], "验证")


if __name__ == "__main__":
    unittest.main()
