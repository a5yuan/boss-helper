# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the YunSun desktop app.

打包模式: onedir（文件夹，含 .exe + 依赖）
输出目录: build/yunsun/

使用方式:
    pyinstaller boss.spec
    或: python build_exe.py
"""
import os
import sys
import shutil
from pathlib import Path

block_cipher = None

# ============================================================================
# 版本号（与 src/__version__.py 保持一致）
# 改完记得：同步更新 src/_version.py + git tag v{VERSION}
# ============================================================================
APP_NAME = "云隼"
APP_EXE_NAME = "云隼"
VERSION = "0.3.0"
COMPANY = "YunSun"
COPYRIGHT = "Internal Use Only"
DESCRIPTION = "BOSS 直聘岗位信息整理与助手工具"

# ============================================================================
# Windows 版本资源（让右键属性→详细信息能看到版本/作者/公司）
# ============================================================================
try:
    try:
        from PyInstaller.utils.win32.versioninfo import (
            VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct,
            VarFileInfo, VarStruct,
        )
    except ImportError:
        from PyInstaller.utils.win32.version_info import (
            VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct,
            VarFileInfo, VarStruct,
        )
    # 结构必须是：一个 StringFileInfo 里包多个 StringTable（按语言），
    # 外加 VarFileInfo(Translation) 告诉 Windows 读哪个语言块。
    # 之前写成两个并列的 StringFileInfo + 没有 VarFileInfo → 资源畸形，
    # 右键属性读不到版本号（字符串在文件里，但 shell 解析不出）。
    VERSION_RESOURCE = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=(0, 3, 0, 0),     # 文件版本 0.2.3.0
            prodvers=(0, 3, 0, 0),     # 产品版本 0.2.3.0
            mask=0x3F,                 # 标准权限位
            flags=0x0,
            OS=0x40004,                # Win32 NT
            fileType=0x1,              # APP
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo([
                StringTable(
                    "080404b0",  # 简体中文 + Unicode (lang 0x0804, codepage 0x04b0)
                    [
                        StringStruct("CompanyName", COMPANY),
                        StringStruct("FileDescription", DESCRIPTION),
                        StringStruct("FileVersion", VERSION),
                        StringStruct("InternalName", APP_EXE_NAME),
                        StringStruct("LegalCopyright", COPYRIGHT),
                        StringStruct("OriginalFilename", APP_EXE_NAME + ".exe"),
                        StringStruct("ProductName", APP_NAME),
                        StringStruct("ProductVersion", VERSION),
                    ],
                ),
                StringTable(
                    "040904b0",  # 英文 + Unicode (lang 0x0409, codepage 0x04b0)
                    [
                        StringStruct("CompanyName", COMPANY),
                        StringStruct("FileDescription", "YunSun Desktop Tool"),
                        StringStruct("FileVersion", VERSION),
                        StringStruct("InternalName", APP_EXE_NAME),
                        StringStruct("LegalCopyright", COPYRIGHT),
                        StringStruct("OriginalFilename", APP_EXE_NAME + ".exe"),
                        StringStruct("ProductName", APP_NAME),
                        StringStruct("ProductVersion", VERSION),
                    ],
                ),
            ]),
            VarFileInfo([VarStruct("Translation", [0x0804, 0xb0, 0x0409, 0xb0])]),
        ],
    )
except Exception as _e:
    print(f"[WARN] 无法注入 Windows 版本资源（{_e}），右键属性将看不到版本号")
    VERSION_RESOURCE = None

# ============================================================================
# 路径常量
# ============================================================================
# __spec__ 由 PyInstaller 在执行 spec 文件时自动注入
PROJECT_ROOT = Path(__spec__.origin).parent.resolve()
SERVER_STATIC = PROJECT_ROOT / "server" / "static"
SRC_DIR = PROJECT_ROOT / "src"
SERVER_DIR = PROJECT_ROOT / "server"
BUILD_DIR = PROJECT_ROOT / "build"
DIST_DIR = PROJECT_ROOT / "dist"

# 确保 server/static 已有构建产物（前端必须先 npm run build）
if not SERVER_STATIC.exists():
    print("[WARN] server/static 不存在，前端可能未构建，跳过静态资源打包")
    STATIC_FILES = []
else:
    STATIC_FILES = [(str(SERVER_STATIC), "server/static")]

# ============================================================================
# PyInstaller 分析器
# ============================================================================
a = Analysis(
    [str(PROJECT_ROOT / "run_gui.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[
        # 静态资源
        *STATIC_FILES,
        # 城市映射缓存（读不到会回退内置 COMMON_CITIES，不致命但带上）
        (str(PROJECT_ROOT / "data"), "data"),
        # src/ 业务代码
        (str(SRC_DIR), "src"),
        # server/ 代码
        (str(SERVER_DIR), "server"),
        # 托盘图标：onedir 下进 _internal/，正好对上 tray._find_icon_path() 的 _MEIPASS 查找
        (str(PROJECT_ROOT / "yunsun.ico"), "."),
    ],
    hiddenimports=[
        # FastAPI 全家桶
        "fastapi",
        "uvicorn",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "starlette",
        "starlette.applications",
        "starlette.routing",
        "starlette.middleware",
        "starlette.middleware.cors",
        "starlette.staticfiles",
        "starlette.responses",
        "pydantic",
        # 业务模块
        "src.config",
        "src.collector",
        "src.core",
        "src.core.cities",
        "src.utils",
        "src.utils.salary",
        "server.app",
        "server.session",
        # WebSocket
        "websocket",
        "websocket._abnf",
        # YAML
        "yaml",
        "yaml.parser",
        "yaml.scanner",
        # 系统托盘（pystray 动态导入后端，PyInstaller 静态分析抓不到）
        "pystray",
        "pystray._win32",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        # 自动更新用的 HTTP / 哈希
        "hashlib",
        "zipfile",
        # 其他常用
        "json",
        "glob",
        "urllib.request",
        "urllib.error",
    ],
    hookspath=[],
    hooksconfig={},
    keys=[],
    debug=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# ============================================================================
# 打包集合
# ============================================================================
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # GUI 模式：启动报错通过日志文件查看（见 run_gui.py 顶部重定向）
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='yunsun.ico',             # 可替换为 .ico 文件路径
    version=VERSION_RESOURCE,  # Windows 资源：右键属性→详细信息能看到版本/作者/公司
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_EXE_NAME,
)
