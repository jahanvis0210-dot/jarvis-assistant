"""Create a Windows shortcut (Ctrl+Alt+J) to launch Jarvis without a console window."""

from __future__ import annotations

import argparse
from pathlib import Path

import win32com.client


def _resolve_desktop_dir(shell) -> Path:
    """Resolve the real Windows Desktop folder, supporting OneDrive redirection."""
    special = str(shell.SpecialFolders("Desktop") or "").strip()
    if special:
        return Path(special)
    for candidate in (Path.home() / "OneDrive" / "Desktop", Path.home() / "Desktop"):
        if candidate.is_dir():
            return candidate
    raise RuntimeError("Could not locate the Windows Desktop directory.")


def _resolve_startup_dir(shell) -> Path:
    """Resolve the user's Windows Startup folder."""
    special = str(shell.SpecialFolders("Startup") or "").strip()
    if special:
        return Path(special)
    return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def create_jarvis_shortcut(
    project_root: Path,
    output_dir: Path | None = None,
    hotkey: str = "CTRL+ALT+J",
    shortcut_name: str = "Jarvis AI.lnk",
) -> Path:
    """Create a .lnk Windows shortcut targeting venv pythonw.exe main.py."""
    shell = win32com.client.Dispatch("WScript.Shell")
    target_dir = Path(output_dir) if output_dir is not None else _resolve_desktop_dir(shell)
    target_dir.mkdir(parents=True, exist_ok=True)

    pythonw = project_root / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        raise FileNotFoundError(f"pythonw.exe not found at {pythonw}")

    main_script = project_root / "main.py"
    shortcut_path = target_dir / shortcut_name

    shortcut = shell.CreateShortCut(str(shortcut_path))
    shortcut.TargetPath = str(pythonw)
    shortcut.Arguments = f'"{main_script}"'
    shortcut.WorkingDirectory = str(project_root)
    shortcut.Description = "JARVIS — Offline Desktop AI Assistant"
    shortcut.Hotkey = hotkey
    shortcut.Save()
    return shortcut_path


def create_hotkey_startup_shortcut(
    project_root: Path,
    output_dir: Path | None = None,
) -> Path:
    """Install a Windows Startup shortcut so Ctrl+Alt+J works after every login."""
    shell = win32com.client.Dispatch("WScript.Shell")
    target_dir = Path(output_dir) if output_dir is not None else _resolve_startup_dir(shell)
    target_dir.mkdir(parents=True, exist_ok=True)

    pythonw = project_root / ".venv" / "Scripts" / "pythonw.exe"
    launcher = project_root / "hotkey_launcher.py"
    shortcut_path = target_dir / "Jarvis Hotkey Listener.lnk"

    shortcut = shell.CreateShortCut(str(shortcut_path))
    shortcut.TargetPath = str(pythonw)
    shortcut.Arguments = f'"{launcher}"'
    shortcut.WorkingDirectory = str(project_root)
    shortcut.Description = "Global Ctrl+Alt+J hotkey listener for Jarvis AI"
    shortcut.Save()
    return shortcut_path


def create_autostart_shortcut(
    project_root: Path,
    output_dir: Path | None = None,
) -> Path:
    """Install a Windows Startup shortcut launching Jarvis minimized with hands-free mode."""
    shell = win32com.client.Dispatch("WScript.Shell")
    target_dir = Path(output_dir) if output_dir is not None else _resolve_startup_dir(shell)
    target_dir.mkdir(parents=True, exist_ok=True)

    pythonw = project_root / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        raise FileNotFoundError(f"pythonw.exe not found at {pythonw}")

    main_script = project_root / "main.py"
    shortcut_path = target_dir / "Jarvis Assistant.lnk"

    shortcut = shell.CreateShortCut(str(shortcut_path))
    shortcut.TargetPath = str(pythonw)
    shortcut.Arguments = f'"{main_script}" --minimized'
    shortcut.WorkingDirectory = str(project_root)
    shortcut.Description = "Auto-start Jarvis Offline AI Assistant minimized on Windows login"
    shortcut.WindowStyle = 7  # Minimized
    shortcut.Save()
    return shortcut_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create Windows shortcuts / auto-start for Jarvis.")
    parser.add_argument("--hotkey", default="", help="Optional shortcut key combo")
    parser.add_argument("--output-dir", type=Path, default=None, help="Optional folder for the .lnk file")
    parser.add_argument(
        "--install-autostart",
        action="store_true",
        help="Auto-start Jarvis minimized at Windows login (no shortcut key needed)",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent
    if args.install_autostart:
        startup_lnk = create_autostart_shortcut(project_root)
        print(f"Installed Windows Auto-Start: {startup_lnk}")
    else:
        created = create_jarvis_shortcut(project_root, output_dir=args.output_dir, hotkey=args.hotkey)
        print(f"Created shortcut: {created}")


if __name__ == "__main__":
    main()
