"""跑全量测试（绕开两个已知陷阱，LESSONS 第 6、7 条）。

1. `unittest discover` 在中文路径下会报 `Start directory is not importable`，
   所以这里自己 glob `tests/test_*.py` 再按模块名加载。
2. `tests/test_update_api.py` 里有个换包重启的用例会用 `os._exit(0)` 把测试进程
   直接干掉（退出码还是 0，看起来像「跑完了」）。它单独放进子进程跑。

用法：

    .venv\\Scripts\\python.exe scripts/run_tests.py            # 全量
    .venv\\Scripts\\python.exe scripts/run_tests.py -v         # 带用例名
    .venv\\Scripts\\python.exe scripts/run_tests.py tests.test_paths  # 只跑指定模块

退出码：有失败为 1，全绿为 0。
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 脚本的 sys.path[0] 是 scripts/，不加这一行 `tests.test_*` 全都 import 不到
# （表现为每个模块一条 `_FailedTest`，看起来像「跑完了但只有 62 个用例」）。
sys.path.insert(0, ROOT)

# 会自杀的模块：只能放子进程跑
SELF_KILLING = {"tests.test_update_api"}


def all_modules() -> list[str]:
    names = []
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        names.append("tests." + os.path.basename(path)[:-3])
    return names


def run_in_process(modules: list[str], verbosity: int) -> tuple[int, bool]:
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    missing = []
    for name in modules:
        try:
            suite.addTests(loader.loadTestsFromName(name))
        except Exception as exc:  # noqa: BLE001 - 加载失败要报出来，不能静默跳过
            missing.append(f"{name}: {exc}")
    if missing:
        print("加载失败：")
        for line in missing:
            print("  " + line)
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return result.testsRun, result.wasSuccessful() and not missing


def run_in_subprocess(module: str) -> bool:
    print(f"\n[单独子进程] {module}")
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", module],
        cwd=ROOT,
    )
    return proc.returncode == 0


def main(argv: list[str]) -> int:
    verbosity = 2 if "-v" in argv else 1
    picked = [a for a in argv if not a.startswith("-")]

    if picked:
        modules = picked
    else:
        modules = all_modules()

    in_process = [m for m in modules if m not in SELF_KILLING]
    subprocess_only = [m for m in modules if m in SELF_KILLING]

    total, ok = run_in_process(in_process, verbosity)
    for module in subprocess_only:
        ok = run_in_subprocess(module) and ok

    print(f"\n合计 {total} 个用例（不含子进程模块），{'全绿' if ok else '有失败'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
