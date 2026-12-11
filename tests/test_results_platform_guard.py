"""/api/results 的平台护栏（LESSONS 第 10 条）。

背景：前端曾把**文件名**当平台名传进来（`loadResults("2026-12-10")`），
`load_config` 会对 `output/<platform>` 执行 `os.makedirs`，于是
`output/2026-12-10/` 这种垃圾目录就留在磁盘上，`../../` 还能逃出输出根。

护栏的判据是「**先校验，后取配置**」：
- 未知平台 → 400，且 `get_config` 一次都不能被调用（否则目录已经建出来了）；
- 目录穿越 → 400；
- 已知平台 → 正常返回，且 platform 原样透传。
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from fastapi import HTTPException

from server import app as server_app


class TestResultsPlatformGuard(unittest.TestCase):
    def setUp(self):
        # 适配器名有缓存；平台目录的发现依赖真实包，跑一次即可
        server_app._adapter_names_cache = None

    def tearDown(self):
        server_app._adapter_names_cache = None

    def test_unknown_platform_is_400_and_creates_nothing(self):
        """文件名主干 / 空串这种值必须被挡在 get_config 之前。"""
        for bad in ["jobs_2026-12-11_10-30", "2026-12-10", "  ", "not-a-platform"]:
            with self.subTest(bad=bad):
                with mock.patch.object(server_app, "get_config") as cfg:
                    with self.assertRaises(HTTPException) as ctx:
                        server_app.api_results(platform=bad)
                self.assertEqual(ctx.exception.status_code, 400)
                cfg.assert_not_called()  # 没取配置 = 没机会 os.makedirs

    def test_path_traversal_is_400(self):
        for bad in ["../../etc", "..\\..\\windows", "boss/../../x"]:
            with self.subTest(bad=bad):
                with mock.patch.object(server_app, "get_config") as cfg:
                    with self.assertRaises(HTTPException) as ctx:
                        server_app.api_results(platform=bad)
                self.assertEqual(ctx.exception.status_code, 400)
                cfg.assert_not_called()

    def test_known_platform_passes_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "jobs_2026-12-11_10-00-00.json"), "w", encoding="utf-8") as f:
                json.dump([{"title": "假岗位"}], f, ensure_ascii=False)

            with mock.patch.object(server_app, "get_config",
                                   return_value={"output_dir": tmp}) as cfg:
                result = server_app.api_results(platform="boss")

            cfg.assert_called_once_with("chrome", platform="boss")
            self.assertEqual(len(result["jobs"]), 1)
            self.assertEqual(result["file"], "jobs_2026-12-11_10-00-00.json")

    def test_unknown_platform_message_lists_choices(self):
        """错误信息要能直接告诉调用方有哪些平台可选。"""
        with mock.patch.object(server_app, "get_config"):
            with self.assertRaises(HTTPException) as ctx:
                server_app.api_results(platform="nope")
        self.assertIn("boss", ctx.exception.detail)


if __name__ == "__main__":
    unittest.main()
