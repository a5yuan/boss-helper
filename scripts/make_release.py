"""把 ``dist/云隼`` 打成发布 zip，并生成 ``sha256.txt``。

用法：

    python scripts/make_release.py
    python scripts/make_release.py --dist dist --out release

产物：

    release/云隼-v0.2.2.zip
    release/sha256.txt      # "<hash>  <zip 文件名>"，和 sha256sum 输出一致

上传 GitHub Release 时**两个文件都要放 assets**：``src.update.check_latest``
优先读 assets 里的 ``sha256.txt``（方案 a，见 docs/release.md）。
zip 里保留顶层目录 ``云隼/``，用户解压即得 exe 与 ``_internal/``。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src._version import __version__  # noqa: E402

PACKAGE_DIR = "云隼"


def _zip_dir(source_dir: str, zip_path: str) -> None:
    """整个目录压进 zip，保留顶层目录名。"""
    parent = os.path.dirname(os.path.abspath(source_dir))
    for current, _dirs, files in os.walk(source_dir):
        for filename in sorted(files):
            full = os.path.join(current, filename)
            arcname = os.path.relpath(full, parent)
            with zipfile.ZipFile(zip_path, "a", zipfile.ZIP_DEFLATED,
                                 compresslevel=9) as zf:
                zf.write(full, arcname)


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成自动更新用的发布产物")
    parser.add_argument("--dist", default=os.path.join(ROOT, "dist"),
                        help="PyInstaller 产物所在目录（默认 dist/）")
    parser.add_argument("--out", default=os.path.join(ROOT, "release"),
                        help="zip 与 sha256.txt 的输出目录（默认 release/）")
    args = parser.parse_args(argv)

    source = os.path.join(args.dist, PACKAGE_DIR)
    exe = os.path.join(source, f"{PACKAGE_DIR}.exe")
    if not os.path.isdir(source) or not os.path.isfile(exe):
        print(f"[-] 找不到打包产物：{exe}")
        print("    先运行 python build_exe.py")
        return 1

    os.makedirs(args.out, exist_ok=True)
    zip_name = f"YunSun-v{__version__}.zip"  # asset 名用 ASCII：中文会被 GitHub 过滤
    zip_path = os.path.join(args.out, zip_name)
    if os.path.exists(zip_path):
        os.remove(zip_path)
    _zip_dir(source, zip_path)

    digest = _sha256(zip_path)
    sha_path = os.path.join(args.out, "sha256.txt")
    with open(sha_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(f"{digest}  {zip_name}\n")

    size_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f"[+] {zip_path} ({size_mb:.1f} MB)")
    print(f"[+] {sha_path}")
    print(f"    {digest}  {zip_name}")
    print()
    print("下一步：把 zip 和 sha256.txt 一起上传到 GitHub Release 的 assets：")
    print(f'  gh release create v{__version__} "{zip_path}" "{sha_path}" --notes-file <说明.md>')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
