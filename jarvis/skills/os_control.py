"""Safe OS control skills: volume, brightness, screenshots, apps, folders, and system diagnostics."""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import winreg
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, quote_plus

import psutil
import requests

from jarvis.config import AppConfig
from jarvis.skills import (
    ActionResult,
    extract_after_prefix,
    find_chrome_executable,
    open_url_in_chrome,
    send_windows_vk,
)

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

KNOWN_WEBSITES = {
    "youtube": ("YouTube", "https://www.youtube.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "github": ("GitHub", "https://github.com"),
    "wikipedia": ("Wikipedia", "https://www.wikipedia.org"),
    "stackoverflow": ("Stack Overflow", "https://stackoverflow.com"),
    "stack overflow": ("Stack Overflow", "https://stackoverflow.com"),
    "maps": ("Google Maps", "https://maps.google.com"),
    "google maps": ("Google Maps", "https://maps.google.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "google": ("Google", "https://www.google.com"),
    "leetcode": ("LeetCode", "https://leetcode.com"),
    "coursera": ("Coursera", "https://www.coursera.org"),
    "amazon": ("Amazon", "https://www.amazon.in"),
    "flipkart": ("Flipkart", "https://www.flipkart.com"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "canva": ("Canva", "https://www.canva.com"),
    "notion": ("Notion", "https://www.notion.so"),
    "whatsapp web": ("WhatsApp Web", "https://web.whatsapp.com"),
    "drive": ("Google Drive", "https://drive.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
}

APP_ALIASES = {
    "llm studio": "lm studio",
    "l m studio": "lm studio",
    "lmstudio": "lm studio",
    "team": "microsoft teams",
    "teams": "microsoft teams",
    "ms teams": "microsoft teams",
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "power point": "powerpoint",
    "ppt": "powerpoint",
    "adobe": "adobe reader",
    "pdf reader": "adobe reader",
    "calc": "calculator",
    "cmd": "command prompt",
    "wt": "terminal",
    "folders": "file explorer",
    "my files": "file explorer",
    "this pc": "file explorer",
    "snip": "snipping tool",
    "snipping": "snipping tool",
    "jupyter": "jupyter notebook",
    "anaconda": "anaconda navigator",
    "firefox": "mozilla firefox",
    "edge": "microsoft edge",
    "chrome": "google chrome",
    "win rar": "winrar",
    "zoom": "zoom workplace",
    "music player": "media player",
}

EXCLUDED_APP_KEYWORDS = (
    "uninstall ",
    "setup wizard",
    "release notes",
    "faqs",
    "what is new",
    "digital certificate",
    "language settings",
)


class OSControlSkills:
    """Safe desktop automation skills with zero shell=True execution."""

    def __init__(self, config: AppConfig, dry_run: bool = False) -> None:
        self.config = config
        self.dry_run = dry_run
        self._start_apps_cache: list[tuple[str, str]] | None = None

    def handlers(self) -> dict[str, callable]:
        return {
            "greeting": self.greeting,
            "system_info": self.system_info,
            "volume_up": self.volume_up,
            "volume_down": self.volume_down,
            "volume_mute": self.volume_mute,
            "brightness_up": self.brightness_up,
            "brightness_down": self.brightness_down,
            "take_screenshot": self.take_screenshot,
            "open_browser": self.open_browser,
            "open_website": self.open_website,
            "open_app": self.open_app,
            "open_vscode": self.open_vscode,
            "open_notepad": self.open_notepad,
            "open_calculator": self.open_calculator,
            "open_folder": self.open_folder,
            "open_file": self.open_file,
            "play_spotify": self.play_spotify,
            "search_google": self.search_google,
            "search_youtube": self.search_youtube,
            "show_window": self.show_window,
            "minimize_window": self.minimize_window,
        }

    def _launch(self, executable: str) -> None:
        if not self.dry_run:
            subprocess.Popen([executable], shell=False)

    def _open_path(self, target: Path) -> None:
        if self.dry_run:
            return
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(target)], shell=False)

    def _open_url(self, url: str) -> None:
        if not self.dry_run:
            open_url_in_chrome(url)

    def greeting(self, _command: str) -> ActionResult:
        return ActionResult(
            action_name="Greeting",
            response_text="Hello! Jarvis is online and running 100% locally on your PC.",
        )

    def system_info(self, _command: str) -> ActionResult:
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        battery = psutil.sensors_battery()
        if battery is not None:
            plug = "plugged in" if battery.power_plugged else "on battery"
            bat_text = f"Battery is at {round(battery.percent)}% ({plug})."
        else:
            bat_text = "No battery sensor detected."
        return ActionResult(
            action_name="psutil System Diagnostics",
            response_text=(
                f"CPU usage is {cpu:.0f}%, RAM usage is {mem.percent:.0f}% "
                f"({mem.used / (1024**3):.1f} of {mem.total / (1024**3):.1f} GB). {bat_text}"
            ),
        )

    def volume_up(self, _command: str) -> ActionResult:
        if not self.dry_run and os.name == "nt":
            send_windows_vk(VK_VOLUME_UP, repeat=3)
        return ActionResult("Increase System Volume", "Increased system volume.")

    def volume_down(self, _command: str) -> ActionResult:
        if not self.dry_run and os.name == "nt":
            send_windows_vk(VK_VOLUME_DOWN, repeat=3)
        return ActionResult("Decrease System Volume", "Decreased system volume.")

    def volume_mute(self, _command: str) -> ActionResult:
        if not self.dry_run and os.name == "nt":
            send_windows_vk(VK_VOLUME_MUTE, repeat=1)
        return ActionResult("Toggle System Mute", "Toggled audio mute.")

    def _adjust_brightness(self, delta: int) -> ActionResult:
        if self.dry_run:
            direction = "up" if delta > 0 else "down"
            return ActionResult(f"Adjust Brightness ({direction})", f"Adjusted brightness {direction}.")
        try:
            import screen_brightness_control as sbc

            current_list = sbc.get_brightness()
            current = current_list[0] if isinstance(current_list, list) and current_list else int(current_list)
            target = max(10, min(100, int(current) + delta))
            sbc.set_brightness(target)
            return ActionResult(
                action_name=f"Set Brightness ({target}%)",
                response_text=f"Screen brightness set to {target}%.",
            )
        except Exception as exc:
            return ActionResult(
                action_name="Brightness Control",
                response_text=f"Could not adjust display brightness on this monitor ({exc}).",
                executed=False,
            )

    def brightness_up(self, _command: str) -> ActionResult:
        return self._adjust_brightness(+15)

    def brightness_down(self, _command: str) -> ActionResult:
        return self._adjust_brightness(-15)

    def take_screenshot(self, _command: str) -> ActionResult:
        out_dir = self.config.screenshots_dir
        filename = f"jarvis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        out_path = out_dir / filename
        if not self.dry_run:
            from PIL import ImageGrab

            out_dir.mkdir(parents=True, exist_ok=True)
            img = ImageGrab.grab()
            img.save(out_path)
        return ActionResult(
            action_name=f"Saved Screenshot ({filename})",
            response_text=f"Screenshot saved to {out_path}.",
        )

    def open_browser(self, command: str) -> ActionResult:
        lowered = command.lower()
        chrome = find_chrome_executable()
        wants_google_page = "google" in lowered and "chrome" not in lowered
        if chrome:
            if not self.dry_run:
                args = [chrome, "https://www.google.com"] if wants_google_page else [chrome]
                subprocess.Popen(args, shell=False)
            label = "Google in Chrome" if wants_google_page else "Google Chrome"
            return ActionResult(f"Launch {label}", f"Opening {label}.")
        self._open_url("https://www.google.com")
        return ActionResult("Launch Default Browser", "Opening Google in your default web browser.")

    def open_website(self, command: str) -> ActionResult:
        lowered = command.lower().strip(" .!?,")
        # If user asks for a specific video/channel/topic on YouTube (not just "open youtube"), resolve it directly
        if "youtube" in lowered and not re.fullmatch(r"(?:open|launch|start|go to)?\s*youtube", lowered):
            return self.search_youtube(command)

        for key, (name, url) in KNOWN_WEBSITES.items():
            if key in lowered:
                self._open_url(url)
                return ActionResult(f"Open {name}", f"Opening {name}.")

        target = extract_after_prefix(command, ("open website", "open site", "open", "launch", "go to"))
        clean_target = target.strip().lower().strip(" .!?,")
        if re.match(r"^[a-z0-9-]+\.(com|org|in|io|ai|net|edu|dev|co)$", clean_target):
            self._open_url(f"https://{clean_target}")
            return ActionResult(f"Open {clean_target}", f"Opening {clean_target}.")
        if clean_target:
            self._open_url(f"https://www.google.com/search?q={quote_plus(clean_target)}")
            return ActionResult(f"Web Search: {clean_target}", f"Opening {clean_target} on Google.")

        self._open_url("https://www.google.com")
        return ActionResult("Open Web Browser", "Opening Google.")

    def _find_app_paths_registry(self, app_query: str) -> str | None:
        """Check Windows App Paths registry for executables like excel.exe or winword.exe."""
        if os.name != "nt":
            return None
        exe_candidates = [f"{app_query}.exe", app_query]
        alias_map = {
            "word": "winword.exe",
            "powerpoint": "powerpnt.exe",
            "adobe reader": "acrord32.exe",
            "chrome": "chrome.exe",
            "edge": "msedge.exe",
            "vs code": "code.exe",
        }
        if app_query in alias_map:
            exe_candidates.insert(0, alias_map[app_query])

        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for exe_name in exe_candidates:
                subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, "")
                        cleaned = str(val).strip().strip('"')
                        if cleaned and Path(cleaned).exists():
                            return cleaned
                except OSError:
                    continue
        return None

    def _get_windows_start_apps(self) -> list[tuple[str, str]]:
        """Load installed Start Menu / Store / Office apps via PowerShell Get-StartApps with disk cache."""
        if self._start_apps_cache is not None:
            return self._start_apps_cache
        if os.name != "nt":
            self._start_apps_cache = []
            return []

        cache_file = self.config.data_dir / "apps_cache.json"
        if not self.dry_run or cache_file.exists():
            pass
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
                capture_output=True,
                text=True,
                timeout=20,
                shell=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                raw = json.loads(proc.stdout)
                items = raw if isinstance(raw, list) else [raw]
                parsed = [
                    (str(item.get("Name", "")), str(item.get("AppID", "")))
                    for item in items
                    if item.get("Name") and item.get("AppID")
                ]
                self._start_apps_cache = parsed
                try:
                    cache_file.parent.mkdir(parents=True, exist_ok=True)
                    cache_file.write_text(json.dumps(parsed), encoding="utf-8")
                except OSError:
                    pass
                return self._start_apps_cache
        except Exception:
            pass

        if cache_file.exists():
            try:
                loaded = json.loads(cache_file.read_text(encoding="utf-8"))
                self._start_apps_cache = [(str(n), str(aid)) for n, aid in loaded]
                return self._start_apps_cache
            except Exception:
                pass

        self._start_apps_cache = []
        return []

    def _match_start_app(self, app_query: str) -> tuple[str, str] | None:
        """Rank installed StartApps cleanly while filtering out uninstallers/help links."""
        apps = [
            (n, aid)
            for n, aid in self._get_windows_start_apps()
            if not any(bad in n.lower() for bad in EXCLUDED_APP_KEYWORDS)
            and not n.lower().endswith(" help")
        ]
        if not apps:
            return None

        exact = next(((n, aid) for n, aid in apps if n.lower() == app_query), None)
        if exact:
            return exact

        word_pat = re.compile(rf"\b{re.escape(app_query)}\b", re.IGNORECASE)
        word_hits = [(n, aid) for n, aid in apps if word_pat.search(n)]
        if word_hits:
            return min(word_hits, key=lambda item: (0 if item[0].lower().startswith(app_query) else 1, len(item[0])))

        sub_hits = [(n, aid) for n, aid in apps if app_query in n.lower()]
        if sub_hits:
            return min(sub_hits, key=lambda item: len(item[0]))

        name_map = {n.lower(): (n, aid) for n, aid in apps}
        close = difflib.get_close_matches(app_query, list(name_map.keys()), n=1, cutoff=0.70)
        if close:
            return name_map[close[0]]
        return None

    def _looks_like_file_request(self, lowered: str) -> bool:
        """Detect requests targeting a file (e.g. 'open X from downloads' or 'open report.pdf')."""
        if re.search(r"\b[a-z0-9_-]+\.[a-z0-9]{2,5}\b", lowered):
            return True
        if re.search(r"\b(?:latest|last|newest|recent)\s+(?:file|download|pdf|doc)\b", lowered):
            return True
        if re.search(
            r"\b(?:open|launch|show)\s+(?!my\s+)(?!the\s+)(?!folder\b).+?\s+(?:from|in)\s+(?:my\s+)?(downloads?|documents?|desktop|pictures?|music|videos?)\b",
            lowered,
        ):
            return True
        if re.search(r"\bopen\s+(?:the\s+|my\s+)?file\b", lowered):
            return True
        return False

    def _find_matching_file(self, file_query: str, folder_hint: str | None = None) -> Path | None:
        """Search Downloads (or hinted safe folder) for a matching or latest file."""
        std = self._standard_folders()
        if folder_hint and folder_hint in std:
            roots = [std[folder_hint]]
        else:
            roots = [std["downloads"], std["documents"], std["desktop"]]

        candidates: list[Path] = []
        for root in roots:
            if not root.is_dir():
                continue
            try:
                for entry in root.iterdir():
                    if entry.is_file() and not entry.name.startswith(".") and entry.name.lower() != "desktop.ini":
                        candidates.append(entry)
                    elif entry.is_dir() and not entry.name.startswith("."):
                        try:
                            for sub in entry.iterdir():
                                if sub.is_file() and not sub.name.startswith("."):
                                    candidates.append(sub)
                        except OSError:
                            continue
            except OSError:
                continue

        if not candidates:
            return None

        clean_q = re.sub(r"[_\-.]+", " ", file_query.lower()).strip()
        if clean_q in {"latest", "last", "newest", "recent", "latest file", "recent download", "file"}:
            return max(candidates, key=lambda p: p.stat().st_mtime)

        # Exact filename or stem match
        raw_q = file_query.strip().lower()
        exact = [p for p in candidates if p.name.lower() == raw_q or p.stem.lower() == raw_q]
        if exact:
            return max(exact, key=lambda p: p.stat().st_mtime)

        # Normalized token match (handles 'resume pdf' -> 'resume.pdf', 'dbms notes' -> 'DBMS_Unit1_Notes.pdf')
        q_tokens = [t for t in clean_q.split() if t]
        norm_map = {
            p: re.sub(r"[_\-.]+", " ", p.name.lower()).strip()
            for p in candidates
        }
        all_tok = [p for p, norm in norm_map.items() if all(tok in norm for tok in q_tokens)]
        if all_tok:
            return max(all_tok, key=lambda p: (p.stem.lower().startswith(q_tokens[0]), p.stat().st_mtime))

        sub_hits = [p for p, norm in norm_map.items() if clean_q in norm]
        if sub_hits:
            return max(sub_hits, key=lambda p: p.stat().st_mtime)

        # Fuzzy match against stems and names
        stem_to_paths: dict[str, list[Path]] = {}
        for p in candidates:
            key = re.sub(r"[_\-.]+", " ", p.stem.lower()).strip()
            stem_to_paths.setdefault(key, []).append(p)
        close = difflib.get_close_matches(clean_q, list(stem_to_paths.keys()), n=1, cutoff=0.60)
        if close:
            return max(stem_to_paths[close[0]], key=lambda p: p.stat().st_mtime)
        return None

    def open_file(self, command: str) -> ActionResult:
        """Locate and open a specific file from Downloads (or Documents/Desktop)."""
        lowered = command.lower().strip(" .!?,")
        folder_hint = None
        hint_match = re.search(
            r"\b(?:from|in)\s+(?:my\s+)?(downloads?|documents?|desktop|pictures?|music|videos?)(?:\s+folder)?\b",
            lowered,
        )
        if hint_match:
            raw_hint = hint_match.group(1)
            folder_hint = {
                "download": "downloads",
                "downloads": "downloads",
                "document": "documents",
                "documents": "documents",
                "desktop": "desktop",
                "picture": "pictures",
                "pictures": "pictures",
                "music": "music",
                "video": "videos",
                "videos": "videos",
            }.get(raw_hint)
            stripped = lowered[: hint_match.start()].strip()
        else:
            stripped = lowered

        file_query = extract_after_prefix(
            stripped,
            ("open the file", "open file", "launch file", "show file", "open my", "open the", "open", "launch", "show"),
        )
        if not file_query and ("recent download" in lowered or "latest" in lowered or "newest" in lowered):
            file_query = "latest"
            folder_hint = folder_hint or "downloads"

        if not file_query:
            return ActionResult("File Lookup", "Please name the file to open, e.g., 'open resume.pdf from downloads'.", executed=False)

        matched = self._find_matching_file(file_query, folder_hint=folder_hint)
        if matched is None:
            where = folder_hint or "Downloads/Documents/Desktop"
            return ActionResult(
                "File Not Found",
                f"Could not find a file matching '{file_query}' in {where}.",
                executed=False,
            )

        self._open_path(matched)
        return ActionResult(
            f"Open File ({matched.name})",
            f"Opening {matched.name} from {matched.parent.name}.",
        )

    def open_app(self, command: str) -> ActionResult:
        lowered = command.lower().strip(" .!?,")

        # 0a. Specific file request check BEFORE folder check (e.g. 'open resume.pdf from downloads')
        if self._looks_like_file_request(lowered):
            return self.open_file(command)

        # 0b. Folder check if user asked for a folder/library (documents, downloads, Office Work, etc.)
        if re.search(r"\b(folders?|documents?|downloads?|desktop|pictures?|videos?|music)\b", lowered):
            return self.open_folder(command)

        raw_query = extract_after_prefix(
            command,
            ("open app", "open application", "open my", "open the", "open", "launch", "start", "run"),
        ).lower()
        app_query = APP_ALIASES.get(raw_query, raw_query)

        # 0b. Specific YouTube video/channel request (e.g. "open X channel on youtube", "play Y on youtube")
        if "youtube" in lowered and not re.fullmatch(r"(?:open|launch|start|go to)?\s*youtube", lowered):
            return self.search_youtube(command)

        # 0c. Specific Spotify singer/artist request (e.g. "play Arijit Singh on spotify")
        if "spotify" in lowered and not re.fullmatch(r"(?:open|launch|start|go to)?\s*spotify", lowered):
            return self.play_spotify(command)

        # 0d. Known website check
        for site_key in KNOWN_WEBSITES:
            if re.search(rf"\b{re.escape(site_key)}\b", app_query or lowered):
                return self.open_website(command)

        # 1. Windows protocol URIs & built-in safe executables
        protocol_apps = {
            "settings": ("Windows Settings", "ms-settings:"),
            "whatsapp": ("WhatsApp", "whatsapp:"),
            "spotify": ("Spotify", "spotify:"),
        }
        for key, (name, uri) in protocol_apps.items():
            if key in app_query or key in lowered:
                if not self.dry_run and os.name == "nt":
                    os.startfile(uri)  # type: ignore[attr-defined]
                return ActionResult(f"Launch {name}", f"Opening {name}.")

        builtin_exes = {
            "file explorer": ("File Explorer", "explorer.exe"),
            "explorer": ("File Explorer", "explorer.exe"),
            "task manager": ("Task Manager", "taskmgr.exe"),
            "control panel": ("Control Panel", "control.exe"),
            "powershell": ("PowerShell", "powershell.exe"),
            "command prompt": ("Command Prompt", "cmd.exe"),
            "terminal": ("Windows Terminal", "wt.exe" if shutil.which("wt") else "powershell.exe"),
            "paint": ("Paint", "mspaint.exe"),
            "edge": ("Microsoft Edge", "msedge.exe"),
            "calculator": ("Calculator", "calc.exe"),
            "notepad": ("Notepad", "notepad.exe"),
        }
        for key, (name, exe) in builtin_exes.items():
            if key in app_query or key in lowered:
                resolved = shutil.which(exe) or exe
                if key == "edge" and not shutil.which(exe):
                    edge_std = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
                    if edge_std.exists():
                        resolved = str(edge_std)
                self._launch(resolved)
                return ActionResult(f"Launch {name}", f"Opening {name}.")

        if not app_query:
            return ActionResult("App Lookup", "Please name the app, folder, or website to open.", executed=False)

        # 2. Windows StartApps (shell:AppsFolder) — finds LM Studio, Excel, Teams, VS Code, Zoom, etc.
        matched_app = self._match_start_app(app_query)
        if matched_app:
            app_name, app_id = matched_app
            if not self.dry_run:
                subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], shell=False)
            return ActionResult(f"Launch {app_name}", f"Opening {app_name}.")

        # 3. Windows App Paths registry (handles Office / desktop .exe)
        reg_exe = self._find_app_paths_registry(app_query)
        if reg_exe:
            self._launch(reg_exe)
            return ActionResult(f"Launch {app_query.title()}", f"Opening {app_query.title()}.")

        # 4. Windows Start Menu & Desktop .lnk shortcuts
        search_dirs = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path.home() / "OneDrive" / "Desktop",
            Path.home() / "Desktop",
            Path(r"C:\Users\Public\Desktop"),
        ]
        for sdir in search_dirs:
            if not sdir.is_dir():
                continue
            for lnk in sdir.rglob("*.lnk"):
                stem = lnk.stem.lower()
                if any(bad in stem for bad in EXCLUDED_APP_KEYWORDS):
                    continue
                if app_query in stem:
                    self._open_path(lnk)
                    return ActionResult(f"Launch {lnk.stem}", f"Opening {lnk.stem}.")

        # 5. User Desktop/Documents subfolder match (e.g. "open Office Work", "open jarvis-demo")
        matched_folder = self._find_matching_user_folder(app_query)
        if matched_folder is not None:
            fname, fpath = matched_folder
            self._open_path(fpath)
            return ActionResult(f"Open Folder ({fname})", f"Opening your {fname} folder.")

        # 6. Website domain fallback if user asked to open a web service not installed locally
        if re.match(r"^[a-z0-9-]+$", app_query):
            self._open_url(f"https://www.{app_query}.com")
            return ActionResult(f"Open {app_query}.com", f"App not installed locally; opening {app_query}.com.")

        return ActionResult(
            "App Lookup",
            f"Could not find an installed app, folder, or website matching '{app_query}'.",
            executed=False,
        )

    def open_vscode(self, _command: str) -> ActionResult:
        candidates = [
            shutil.which("code"),
            str(Path.home() / "AppData/Local/Programs/Microsoft VS Code/Code.exe"),
            r"C:\Program Files\Microsoft VS Code\Code.exe",
        ]
        code_bin = next((p for p in candidates if p and Path(p).exists()), None)
        if code_bin:
            self._launch(code_bin)
            return ActionResult("Launch Visual Studio Code", "Opening Visual Studio Code.")
        return self.open_app("open visual studio code")

    def open_notepad(self, _command: str) -> ActionResult:
        self._launch("notepad.exe")
        return ActionResult("Launch Notepad", "Opening Notepad.")

    def open_calculator(self, _command: str) -> ActionResult:
        self._launch("calc.exe")
        return ActionResult("Launch Calculator", "Opening Calculator.")

    def _standard_folders(self) -> dict[str, Path]:
        home = Path.home()
        return {
            "downloads": home / "Downloads",
            "documents": home / "OneDrive" / "Documents" if (home / "OneDrive" / "Documents").is_dir() else home / "Documents",
            "desktop": home / "OneDrive" / "Desktop" if (home / "OneDrive" / "Desktop").is_dir() else home / "Desktop",
            "pictures": home / "Pictures",
            "music": home / "Music",
            "videos": home / "Videos",
            "onedrive": home / "OneDrive",
            "project": self.config.project_root,
        }

    def _find_matching_user_folder(self, query: str) -> tuple[str, Path] | None:
        """Find a standard library folder or level-1 subfolder in Desktop/Documents/Downloads/Home."""
        clean = query.strip().lower()
        clean = re.sub(r"\b(folder|directory|dir)\b", "", clean).strip()
        if not clean:
            return None

        std = self._standard_folders()
        for key, path in std.items():
            if clean == key or key in clean.split():
                return (key.title(), path if path.exists() else Path.home())

        home = Path.home()
        roots = [
            home / "OneDrive" / "Desktop",
            home / "Desktop",
            home / "OneDrive" / "Documents",
            home / "Documents",
            home / "Downloads",
            home,
        ]
        seen: set[Path] = set()
        candidates: list[Path] = []
        for root in roots:
            if not root.is_dir() or root in seen:
                continue
            seen.add(root)
            try:
                for child in root.iterdir():
                    if child.is_dir() and not child.name.startswith("."):
                        candidates.append(child)
            except OSError:
                continue

        exact = next((p for p in candidates if p.name.lower() == clean), None)
        if exact:
            return (exact.name, exact)
        partial = next((p for p in candidates if clean in p.name.lower()), None)
        if partial:
            return (partial.name, partial)
        return None

    def open_folder(self, command: str) -> ActionResult:
        lowered = command.lower().strip(" .!?,")
        if re.fullmatch(r"(?:open|show|launch)?\s*(?:my\s+)?folders?", lowered):
            self._launch("explorer.exe")
            return ActionResult("Launch File Explorer", "Opening File Explorer.")

        query = extract_after_prefix(command, ("open", "show", "launch")) or lowered
        matched = self._find_matching_user_folder(query)
        if matched is not None:
            name, target = matched
            self._open_path(target)
            return ActionResult(f"Open Folder ({name})", f"Opening your {name} folder.")

        target = self._standard_folders()["downloads"]
        self._open_path(target)
        return ActionResult("Open Folder (Downloads)", "Opening your Downloads folder.")

    def search_google(self, command: str) -> ActionResult:
        query = extract_after_prefix(
            command,
            (
                "search on google for",
                "search google for",
                "search the web for",
                "look up on google",
                "google search",
                "search google",
                "google",
            ),
        )
        query = re.sub(r"\s+on\s+google$", "", query, flags=re.IGNORECASE).strip()
        if query:
            self._open_url(f"https://www.google.com/search?q={quote_plus(query)}")
            return ActionResult(f"Google Search: '{query}'", f"Searching Google for '{query}'.")
        self._open_url("https://www.google.com")
        return ActionResult("Open Google", "Opening Google.")

    def _resolve_youtube_direct_url(self, query: str, prefer_channel: bool = False) -> tuple[str, str]:
        """Resolve a direct YouTube channel homepage or video URL, falling back to search results."""
        search_url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
        if self.dry_run:
            return search_url, "search"

        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

        # 1. Channel homepage resolution using YouTube's Channels-only search filter (sp=EgIQAg==)
        if prefer_channel:
            channel_search_url = f"{search_url}&sp=EgIQAg%3D%3D"
            try:
                resp = requests.get(channel_search_url, headers=headers, timeout=4.0)
                if resp.status_code == 200:
                    html = resp.text
                    handle = re.search(r'"channelRenderer":\{.*?"canonicalBaseUrl":"(/@[^"]+)"', html)
                    if handle:
                        return f"https://www.youtube.com{handle.group(1)}", "channel"
                    handle_any = re.search(r'"canonicalBaseUrl":"(/@[^"]+)"', html)
                    if handle_any:
                        return f"https://www.youtube.com{handle_any.group(1)}", "channel"
                    chan = re.search(r'"channelRenderer":\{.*?"channelId":"(UC[a-zA-Z0-9_-]{22})"', html)
                    if chan:
                        return f"https://www.youtube.com/channel/{chan.group(1)}", "channel"
            except Exception:
                pass

            try:
                from ddgs import DDGS

                for item in DDGS().text(f"site:youtube.com {query}", max_results=4) or []:
                    href = str(item.get("href", ""))
                    if "youtube.com/@" in href or "youtube.com/c/" in href or "youtube.com/channel/" in href:
                        return href.split("?")[0], "channel"
            except Exception:
                pass

            return channel_search_url, "search"

        # 2. Specific video / song resolution
        try:
            resp = requests.get(search_url, headers=headers, timeout=4.0)
            if resp.status_code == 200:
                vid = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', resp.text)
                if vid:
                    return f"https://www.youtube.com/watch?v={vid.group(1)}", "video"
        except Exception:
            pass

        try:
            from ddgs import DDGS

            for item in DDGS().text(f"site:youtube.com/watch {query}", max_results=4) or []:
                href = str(item.get("href", ""))
                if "youtube.com/watch?v=" in href:
                    return href, "video"
        except Exception:
            pass

        return search_url, "search"

    def search_youtube(self, command: str) -> ActionResult:
        lowered = command.lower().strip(" .!?,")
        is_explicit_video = bool(
            re.search(r"\b(play|video|song|music|beats|lofi|tutorial|course|lecture|trailer|episode|listen)\b", lowered)
        )
        is_explicit_channel = bool(re.search(r"\bchannel\b", lowered))
        is_search_only = bool(re.search(r"\bsearch\b", lowered)) and not is_explicit_channel
        prefer_channel = is_explicit_channel or (not is_explicit_video and not is_search_only)

        query = extract_after_prefix(
            command,
            (
                "search on youtube for",
                "search youtube for",
                "open youtube and search",
                "open youtube and play",
                "youtube search",
                "open youtube for",
                "search youtube",
                "play on youtube",
                "open on youtube",
                "open",
                "play",
                "search",
                "launch",
            ),
        )
        query = re.sub(r"\s+(?:on|in)\s+youtube$", "", query, flags=re.IGNORECASE).strip()
        query = re.sub(r"^youtube\s+(?:channel|video)\s+", "", query, flags=re.IGNORECASE).strip()
        query = re.sub(r"\s+(?:youtube\s+)?(?:channel|video)$", "", query, flags=re.IGNORECASE).strip()

        if query:
            if is_search_only:
                url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
                kind = "search"
            else:
                url, kind = self._resolve_youtube_direct_url(query, prefer_channel=prefer_channel)
            self._open_url(url)
            if kind == "channel":
                return ActionResult(f"YouTube Channel: '{query}'", f"Opening {query}'s YouTube channel.")
            if kind == "video":
                return ActionResult(f"YouTube Video: '{query}'", f"Playing '{query}' on YouTube.")
            return ActionResult(f"YouTube Search: '{query}'", f"Searching YouTube for '{query}'.")

        self._open_url("https://www.youtube.com")
        return ActionResult("Open YouTube", "Opening YouTube.")

    def _resolve_spotify_target(self, query: str) -> tuple[str, str, str]:
        """Resolve a singer/artist to (spotify_uri, web_url, kind) via Wikidata P1902 & ddgs."""
        fallback_uri = f"spotify:search:{quote(query)}"
        fallback_web = f"https://open.spotify.com/search/{quote(query)}"
        if self.dry_run:
            return fallback_uri, fallback_web, "search"

        headers = {"User-Agent": "JarvisDesktopAssistant/1.0"}
        # 1. Wikidata P1902 gives verified official Spotify Artist IDs
        try:
            search_json = requests.get(
                "https://www.wikidata.org/w/api.php",
                params={"action": "wbsearchentities", "search": query, "language": "en", "format": "json", "limit": 3},
                headers=headers,
                timeout=4.0,
            ).json()
            ids = [x["id"] for x in search_json.get("search", []) if x.get("id")]
            if ids:
                entities = requests.get(
                    "https://www.wikidata.org/w/api.php",
                    params={"action": "wbgetentities", "ids": "|".join(ids), "props": "claims", "format": "json"},
                    headers=headers,
                    timeout=4.0,
                ).json().get("entities", {})
                for eid in ids:
                    claims = entities.get(eid, {}).get("claims", {}).get("P1902", [])
                    if claims:
                        artist_id = claims[0]["mainsnak"]["datavalue"]["value"]
                        return (
                            f"spotify:artist:{artist_id}",
                            f"https://open.spotify.com/artist/{artist_id}",
                            "artist",
                        )
        except Exception:
            pass

        # 2. Fallback via ddgs for indie artists / songs
        try:
            from ddgs import DDGS

            for item in DDGS().text(f"open.spotify.com artist {query}", max_results=5) or []:
                href = str(item.get("href", ""))
                m = re.search(r"open\.spotify\.com/(artist|track|album|playlist)/([a-zA-Z0-9]+)", href)
                if m:
                    kind, sid = m.group(1), m.group(2)
                    return f"spotify:{kind}:{sid}", f"https://open.spotify.com/{kind}/{sid}", kind
        except Exception:
            pass

        return fallback_uri, fallback_web, "search"

    def play_spotify(self, command: str) -> ActionResult:
        """Open a particular singer/artist (or song) in the Spotify app."""
        query = extract_after_prefix(
            command,
            (
                "search spotify for",
                "listen to",
                "play on spotify",
                "open on spotify",
                "play songs by",
                "play music by",
                "play",
                "open",
                "launch",
                "search",
            ),
        )
        query = re.sub(r"\s+(?:on|in)\s+spotify$", "", query, flags=re.IGNORECASE).strip()
        query = re.sub(r"^(?:singer|artist)\s+", "", query, flags=re.IGNORECASE).strip()

        if not query:
            if not self.dry_run and os.name == "nt":
                os.startfile("spotify:")  # type: ignore[attr-defined]
            return ActionResult("Launch Spotify", "Opening Spotify.")

        spotify_uri, web_url, kind = self._resolve_spotify_target(query)
        if not self.dry_run:
            spotify_exe = Path(os.environ.get("APPDATA", "")) / "Spotify" / "Spotify.exe"
            if os.name == "nt" and (spotify_exe.exists() or any(n.lower() == "spotify" for n, _ in self._get_windows_start_apps())):
                os.startfile(spotify_uri)  # type: ignore[attr-defined]
            else:
                self._open_url(web_url)

        label = "Artist" if kind == "artist" else ("Track" if kind == "track" else "Search")
        return ActionResult(
            f"Spotify {label}: '{query}'",
            f"Opening {query} on Spotify.",
        )

    def show_window(self, _command: str) -> ActionResult:
        return ActionResult("Show Jarvis Dashboard", "Showing Jarvis dashboard.")

    def minimize_window(self, _command: str) -> ActionResult:
        return ActionResult("Minimize Jarvis Dashboard", "Minimizing to background. Say 'Jarvis' anytime.")
