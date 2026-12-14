"""Skill registry and shared text-extraction helpers for Jarvis actions."""

from __future__ import annotations

import re
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict


def find_chrome_executable() -> str | None:
    """Locate Google Chrome executable on Windows if installed."""
    candidates = [
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        str(Path.home() / "AppData/Local/Google/Chrome/Application/chrome.exe"),
    ]
    return next((p for p in candidates if p and Path(p).exists()), None)


def open_url_in_chrome(url: str) -> bool:
    """Open URL directly in Google Chrome when available, else default browser."""
    chrome = find_chrome_executable()
    if chrome:
        subprocess.Popen([chrome, url], shell=False)
        return True
    webbrowser.open(url)
    return False


@dataclass(frozen=True)
class ActionResult:
    """Standardized output returned by every skill handler."""

    action_name: str
    response_text: str
    executed: bool = True


def extract_after_prefix(command: str, prefixes: tuple[str, ...]) -> str:
    """Strip common command lead-ins and trailing punctuation to extract payload."""
    cleaned = command.strip().rstrip(".!?,;:")
    lowered = cleaned.lower()
    for prefix in sorted(prefixes, key=len, reverse=True):
        pattern = rf"^(?:hey\s+jarvis|ok\s+jarvis|jarvis)?\s*,?\s*{re.escape(prefix)}\b[\s:,-]*"
        updated = re.sub(pattern, "", lowered, count=1, flags=re.IGNORECASE).strip()
        if updated != lowered:
            diff = len(cleaned) - len(updated)
            return (cleaned[diff:] if diff >= 0 else updated).strip(" .!?,;:")
    return ""


def send_windows_vk(vk_code: int, repeat: int = 1) -> None:
    """Trigger a Windows virtual-key press/release cleanly via user32.keybd_event."""
    import ctypes

    keyeventf_keyup = 0x0002
    for _ in range(repeat):
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, keyeventf_keyup, 0)


class SkillRegistry:
    """Maps allowlisted intent tags to modular skill handler callables."""

    def __init__(self) -> None:
        self._handlers: Dict[str, Callable[[str], ActionResult]] = {}

    def register(self, intent_tag: str, handler: Callable[[str], ActionResult]) -> None:
        self._handlers[intent_tag] = handler

    def register_many(self, mapping: Dict[str, Callable[[str], ActionResult]]) -> None:
        self._handlers.update(mapping)

    def execute(self, intent_tag: str, command_text: str) -> ActionResult:
        handler = self._handlers.get(intent_tag)
        if handler is None:
            return ActionResult(
                action_name="No Skill Mapped",
                response_text=f"No safe skill is registered for intent '{intent_tag}'.",
                executed=False,
            )
        return handler(command_text)
