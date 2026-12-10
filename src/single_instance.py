"""单实例锁：同一用户会话里只允许跑一个 BOSS 助手。

Windows 用命名 mutex，进程正常退出或崩溃后由内核释放；其他平台回退到
临时目录下的文件锁。第二个实例拿不到锁时，把已有窗口叫到前台，然后自己退出。
"""
from __future__ import annotations

import ctypes
import os
import tempfile
from ctypes import wintypes

MUTEX_NAME = "Local\\YunSun-SingleInstance"
# 旧名保留一版：改名瞬间新旧两个版本可能同时存活，靠旧标题仍能互相识别
WINDOW_TITLE_HINTS = ("云隼", "BOSS 直聘助手", "BOSS直聘助手")
ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    """持有一把进程级锁；对象存活期间锁不释放。"""

    def __init__(self, name: str = MUTEX_NAME):
        self._name = name
        self._handle = None
        self._lock_file = None

    def acquire(self) -> bool:
        """拿到锁返回 True；已有实例在跑返回 False。"""
        if os.name == "nt":
            result = self._acquire_windows()
            if result is not None:
                return result
            # 命名 mutex 都创建不出来（极少见），退回文件锁
        return self._acquire_file()

    def _acquire_windows(self) -> bool | None:
        """True=拿到，False=已有实例，None=mutex 机制不可用（交给文件锁）。"""
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        handle = kernel32.CreateMutexW(None, False, self._name)
        if not handle:
            return None
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        # 句柄必须一直活着，否则 mutex 在对象被回收时就释放了
        self._handle = handle
        return True

    def _acquire_file(self) -> bool:
        path = os.path.join(tempfile.gettempdir(), "yunsun-single-instance.lock")
        try:
            lock_file = open(path, "a+", encoding="utf-8")
        except OSError:
            return False

        try:
            if os.name == "nt":
                import msvcrt

                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock_file.close()
            return False

        self._lock_file = lock_file
        try:
            lock_file.seek(0)
            lock_file.truncate()
            lock_file.write(str(os.getpid()))
            lock_file.flush()
        except OSError:
            pass
        return True


def focus_existing_window(title_hints: tuple[str, ...] = WINDOW_TITLE_HINTS) -> bool:
    """按窗口标题找到已有实例的窗口，恢复显示并置前。找不到返回 False。"""
    if os.name != "nt":
        return False

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.FlashWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]

    found: list[int] = []

    @enum_proc
    def _enum(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if any(hint in title for hint in title_hints):
            found.append(hwnd)
            return False  # 找到了，停止枚举
        return True

    user32.EnumWindows(_enum, 0)
    if not found:
        return False

    hwnd = found[0]
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE：隐藏/最小化都能恢复
    _force_foreground(user32, hwnd)
    return True


def _force_foreground(user32, hwnd: int) -> None:
    """把窗口抢到前台。

    后台进程直接 SetForegroundWindow 常被系统的前台锁静默忽略。依次尝试
    AttachThreadInput、模拟 ALT 键解锁，最后用 Alt-Tab 同款的
    SwitchToThisWindow 兜底。
    """
    VK_MENU = 0x12
    KEYEVENTF_KEYUP = 0x0002

    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD,
                                   ctypes.c_size_t]
    user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def _attach_and_set() -> None:
        foreground = user32.GetForegroundWindow()
        if foreground and foreground != hwnd:
            foreground_thread = user32.GetWindowThreadProcessId(foreground, None)
            current_thread = kernel32.GetCurrentThreadId()
            if foreground_thread and foreground_thread != current_thread:
                user32.AttachThreadInput(current_thread, foreground_thread, True)
                try:
                    user32.SetForegroundWindow(hwnd)
                    user32.BringWindowToTop(hwnd)
                finally:
                    user32.AttachThreadInput(current_thread, foreground_thread, False)
                return
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)

    _attach_and_set()

    if user32.GetForegroundWindow() != hwnd:
        # 敲一下 ALT 解开前台锁，再抢一次
        user32.keybd_event(VK_MENU, 0, 0, 0)
        try:
            _attach_and_set()
        finally:
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)

    if user32.GetForegroundWindow() != hwnd:
        user32.SwitchToThisWindow(hwnd, True)

    # 抢前台失败时至少让任务栏闪一下，用户能注意到
    user32.FlashWindow(hwnd, True)
