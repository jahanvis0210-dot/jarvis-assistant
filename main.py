"""Entrypoint for the Jarvis Offline Desktop AI Assistant."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import os
import sys
from pathlib import Path

from jarvis.config import AppConfig
from jarvis.ui import JarvisApp


def _ensure_streams(log_dir: Path) -> None:
    """Prevent NoneType stream errors when launched via pythonw.exe without a console."""
    if sys.stdout is None or sys.stderr is None:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = open(log_dir / "jarvis_runtime.log", "a", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def _focus_existing_window() -> bool:
    """If Jarvis is already running, restore and focus it; return True if found."""
    if os.name != "nt":
        return False
    user32 = ctypes.windll.user32
    found_hwnd = 0
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd: int, _lparam: int) -> bool:
        nonlocal found_hwnd
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value.startswith("JARVIS — "):
            found_hwnd = hwnd
            return False
        return True

    user32.EnumWindows(enum_proc_type(callback), 0)
    if found_hwnd:
        if user32.IsIconic(found_hwnd):
            user32.ShowWindow(found_hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(found_hwnd)
        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch Jarvis Offline Desktop AI Assistant.")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start minimized in the background with hands-free wake word active.",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent
    _ensure_streams(project_root / "logs")

    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        mutex = kernel32.CreateMutexW(None, False, "Local\\JarvisAssistantAppMutex")
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            if not args.minimized:
                _focus_existing_window()
            return
    else:
        mutex = None

    try:
        config = AppConfig(project_root=project_root)
        app = JarvisApp(config, start_minimized=args.minimized)
        app.mainloop()
    finally:
        if mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
