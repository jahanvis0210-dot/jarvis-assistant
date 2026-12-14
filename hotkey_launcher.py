"""Lightweight Windows global hotkey listener (Ctrl+Alt+J) to launch or focus Jarvis."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import subprocess
import sys
from pathlib import Path

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
VK_J = ord("J")
HOTKEY_ID = 1
CREATE_NO_WINDOW = 0x08000000
SW_RESTORE = 9


def _find_jarvis_hwnd() -> int:
    """Return HWND of an open Jarvis window, or 0 if not running."""
    user32 = ctypes.windll.user32
    found_hwnd = 0

    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd: int, _lparam: int) -> bool:
        nonlocal found_hwnd
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value.startswith("JARVIS — Offline Desktop"):
            found_hwnd = hwnd
            return False
        return True

    user32.EnumWindows(enum_proc_type(callback), 0)
    return found_hwnd


def launch_or_focus_jarvis(project_root: Path) -> str:
    """Focus existing Jarvis window if open, otherwise launch main.py cleanly with no console."""
    hwnd = _find_jarvis_hwnd()
    if hwnd:
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return "focused"

    python_exe = project_root / ".venv" / "Scripts" / "python.exe"
    main_py = project_root / "main.py"
    subprocess.Popen(
        [str(python_exe), str(main_py)],
        cwd=str(project_root),
        creationflags=CREATE_NO_WINDOW,
        shell=False,
    )
    return "launched"


def run_hotkey_loop(project_root: Path) -> None:
    """Register Ctrl+Alt+J system-wide and listen for WM_HOTKEY events."""
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32

    # Ensure only one background hotkey listener runs at a time
    mutex = kernel32.CreateMutexW(None, False, "Local\\JarvisHotkeyLauncherMutex")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return

    registered = user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_J)
    if not registered:
        # Fallback without MOD_NOREPEAT on older configurations
        registered = user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_ALT, VK_J)
    if not registered:
        print("Could not register Ctrl+Alt+J (already claimed by another app).", file=sys.stderr)
        return

    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                launch_or_focus_jarvis(project_root)
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        user32.UnregisterHotKey(None, HOTKEY_ID)
        if mutex:
            kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    run_hotkey_loop(Path(__file__).resolve().parent)
