"""Comprehensive test suite for Jarvis Offline Desktop AI Assistant."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from jarvis.assistant import JarvisAssistant
from jarvis.config import AppConfig
from jarvis.skills.productivity import parse_alarm_time

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _make_isolated_config(tmp_path: Path) -> AppConfig:
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "intents.json").write_text(
        (PROJECT_ROOT / "data" / "intents.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return AppConfig(project_root=tmp_path)


def test_nlp_tiers_and_confirmation_flow(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)

    # High confidence (>= 0.65)
    t_high = assistant.process_command("check my battery", source="Text")
    assert t_high.status == "EXECUTED"
    assert t_high.prediction.intent_tag == "system_info"
    assert t_high.prediction.confidence >= 0.65

    # Medium confidence (0.40 - 0.649) -> confirm -> cancel
    t_mid = assistant.process_command("maybe calc", source="Text")
    assert t_mid.status == "PENDING_CONFIRMATION"
    assert t_mid.requires_confirmation is True

    t_cancel = assistant.process_command("no", source="Text")
    assert t_cancel.status == "CANCELLED"

    # Low confidence (< 0.40, non-question) -> UNKNOWN + SQLite log
    t_low = assistant.process_command("order me a pepperoni pizza", source="Text")
    assert t_low.status == "UNKNOWN"
    unknowns = assistant.storage.recent_unknowns()
    assert len(unknowns) == 1
    assert unknowns[0].command_text == "order me a pepperoni pizza"


def test_sqlite_notes_reminders_and_alarms(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)

    t_note = assistant.process_command("take a note revise data structures", source="Text")
    assert t_note.status == "EXECUTED"
    assert "revise data structures" in assistant.storage.list_notes()[0].content

    t_rem = assistant.process_command("remind me to submit python lab", source="Text")
    assert t_rem.status == "EXECUTED"
    assert "submit python lab" in assistant.storage.list_reminders()[0].title

    # Alarm parsing & due trigger
    ref = datetime(2026, 12, 7, 21, 0)
    parsed = parse_alarm_time("set alarm in 15 minutes", now=ref)
    assert parsed == datetime(2026, 12, 7, 21, 15)

    t_alarm = assistant.process_command("set alarm in 1 minute", source="Text")
    assert t_alarm.status == "EXECUTED"
    assert len(assistant.storage.list_alarms()) == 1


def test_os_media_and_clipboard_skills(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)

    assert assistant.process_command("volume up").status == "EXECUTED"
    assert assistant.process_command("brightness down").status == "EXECUTED"
    assert assistant.process_command("take a screenshot").status == "EXECUTED"
    assert assistant.process_command("pause music").status == "EXECUTED"
    assert assistant.process_command("open Google").status == "EXECUTED"
    assert assistant.process_command("open chrome").status == "EXECUTED"
    assert assistant.process_command("open youtube").status == "EXECUTED"
    assert assistant.process_command("open settings").status == "EXECUTED"
    assert assistant.process_command("open file explorer").status == "EXECUTED"

    with patch("jarvis.skills.media_utils.pyperclip.paste", return_value="hello jarvis clipboard"):
        res = assistant.process_command("save clipboard")
        assert res.status == "EXECUTED"
        assert len(assistant.storage.list_clipboard()) == 1


def test_local_ollama_question_routing(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)

    with patch.object(
        assistant.llm,
        "ask",
        return_value=(True, "llama3.2:1b", "TF-IDF weights terms by frequency and rarity."),
    ) as mock_ask:
        turn = assistant.process_command("explain tf idf and cosine similarity", source="Text")
        assert turn.status == "LLM_ANSWERED"
        assert "TF-IDF" in turn.action_result.response_text
        mock_ask.assert_called_once()


def test_ui_smoke_render(tmp_path: Path) -> None:
    from jarvis.ui import JarvisApp

    cfg = _make_isolated_config(tmp_path)
    app = JarvisApp(cfg)
    app.speaker.enabled = False
    app._running = False  # prevent background timer rescheduling during test
    try:
        turn = app.assistant.process_command("what time is it", source="Text")
        app._render_turn(turn)
        assert "get_time" in app.val_intent.cget("text")

        # Landing page remains unchanged while Commands & Actions page receives the card
        assert app.welcome_card.winfo_exists() == 1
        assert app._session_cmd_count == 1
        assert "Commands & Actions (1)" in app.nav_buttons["commands"].cget("text")
        app._switch_nav("commands")
        assert app._active_nav == "commands"

        # Verify navigation views, interactive reminders, and NLP drawer toggle
        rid = app.assistant.storage.add_reminder("Verify UI card")
        app._refresh_memory_views()
        app._switch_nav("memory")
        assert app._active_nav == "memory"
        app._complete_reminder(rid)
        assert len(app.assistant.storage.list_reminders()) == 0

        # Drawer starts hidden for a clean landing page and can be toggled on
        assert app._drawer_visible is False
        app.drawer_switch.select()
        app._toggle_drawer()
        assert app._drawer_visible is True
        app.update_idletasks()
    finally:
        app._on_close()


def test_audio_normalization_and_backend_detection() -> None:
    import numpy as np
    from jarvis.voice_io import OfflineVoiceListener, normalize_audio

    # Quiet speech sample should be boosted toward 0.75 peak without clipping
    quiet = np.array([0.0, 0.02, -0.02, 0.01], dtype=np.float32)
    boosted = normalize_audio(quiet)
    assert float(np.max(np.abs(boosted))) > 0.10
    assert float(np.max(np.abs(boosted))) <= 1.0

    listener = OfflineVoiceListener(PROJECT_ROOT / "models", whisper_model_size="base.en")
    assert listener.available_backend() == "faster-whisper"


def test_create_jarvis_shortcut(tmp_path: Path) -> None:
    from create_shortcut import (
        create_autostart_shortcut,
        create_hotkey_startup_shortcut,
        create_jarvis_shortcut,
    )
    from hotkey_launcher import launch_or_focus_jarvis

    lnk_path = create_jarvis_shortcut(PROJECT_ROOT, output_dir=tmp_path, hotkey="")
    assert lnk_path.exists()
    assert lnk_path.name == "Jarvis AI.lnk"

    autostart_lnk = create_autostart_shortcut(PROJECT_ROOT, output_dir=tmp_path)
    assert autostart_lnk.exists()
    assert autostart_lnk.name == "Jarvis Assistant.lnk"

    startup_lnk = create_hotkey_startup_shortcut(PROJECT_ROOT, output_dir=tmp_path)
    assert startup_lnk.exists()
    assert startup_lnk.name == "Jarvis Hotkey Listener.lnk"

    with patch("hotkey_launcher._find_jarvis_hwnd", return_value=0), patch(
        "hotkey_launcher.subprocess.Popen"
    ) as mock_popen:
        result = launch_or_focus_jarvis(PROJECT_ROOT)
        assert result == "launched"
        mock_popen.assert_called_once()


def test_show_and_minimize_window_commands(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)

    show_turn = assistant.process_command("Jarvis show dashboard", source="Voice")
    assert show_turn.status == "EXECUTED"
    assert show_turn.prediction.intent_tag == "show_window"

    min_turn = assistant.process_command("Jarvis minimize jarvis", source="Voice")
    assert min_turn.status == "EXECUTED"
    assert min_turn.prediction.intent_tag == "minimize_window"


def test_wake_prefix_universal_open_excel_and_web_qa(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)

    # 1. "Jarvis, take ss" -> strips wake prefix & takes screenshot
    ss_turn = assistant.process_command("Jarvis, take ss", source="HandsFree:faster-whisper")
    assert ss_turn.status == "EXECUTED"
    assert "Screenshot" in ss_turn.action_result.action_name

    # 2. "Open Excel." (with Whisper trailing period) -> resolves via StartApps
    os_skill = assistant.registry._handlers["open_app"].__self__
    with patch.object(
        os_skill,
        "_get_windows_start_apps",
        return_value=[("Excel", "Microsoft.Office.EXCEL.EXE.15")],
    ), patch.object(os_skill, "_find_app_paths_registry", return_value=None):
        excel_turn = assistant.process_command("Open Excel.", source="Voice")
        assert excel_turn.status == "EXECUTED"
        assert "Excel" in excel_turn.action_result.response_text

    # 3. Universal website fallback ("open leetcode")
    site_turn = assistant.process_command("open leetcode", source="Voice")
    assert site_turn.status == "EXECUTED"
    assert "LeetCode" in site_turn.action_result.response_text

    # 4. General question ("Here's Jarvis, what do you mean by democracy?") -> strips wake mishearing,
    # extracts topic 'democracy', and returns concise solution + Chrome Google
    from jarvis.llm_fallback import _extract_topic

    assert _extract_topic("what do you mean by democracy?") == "democracy"

    with patch.object(
        assistant.llm, "check_status", return_value=type("S", (), {"available": False, "model_name": ""})()
    ), patch.object(
        assistant.llm,
        "_web_summary_answer",
        return_value=(True, "Democracy is a system of government in which power is vested in the people."),
    ):
        qa_turn = assistant.process_command("Here's Jarvis, what do you mean by democracy?", source="Voice")
        assert qa_turn.status == "LLM_ANSWERED"
        assert qa_turn.action_result.response_text.startswith("Democracy is a system")

    # 5. Whisper 'Hey Jarvis' mishearing before command ("Here's our list, open Instagram.")
    ig_turn = assistant.process_command("Here's our list, open Instagram.", source="HandsFree:faster-whisper")
    assert ig_turn.status == "EXECUTED"
    assert "Instagram" in ig_turn.action_result.response_text

    # 6. Math & how-to questions ("what is 25 times 48", "how to reverse a list in python")
    math_turn = assistant.process_command("what is 25 times 48", source="Voice")
    assert math_turn.status == "LLM_ANSWERED"
    assert math_turn.action_result.response_text == "1200"

    with patch.object(
        assistant.llm, "check_status", return_value=type("S", (), {"available": False, "model_name": ""})()
    ), patch.object(
        assistant.llm,
        "_web_summary_answer",
        return_value=(True, "Use my_list.reverse() in-place or my_list[::-1] to create a reversed copy."),
    ):
        howto_turn = assistant.process_command("how to reverse a list in python", source="Voice")
        assert howto_turn.status == "LLM_ANSWERED"
        assert "reverse()" in howto_turn.action_result.response_text


def test_open_all_laptop_apps_and_folders(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)
    os_skill = assistant.registry._handlers["open_app"].__self__

    fake_apps = [
        ("LM Studio", "ai.elementlabs.lmstudio"),
        ("Microsoft Teams", "MSTeams_8wekyb3d8bbwe!MSTeams"),
        ("Excel", "Microsoft.Office.EXCEL.EXE.15"),
        ("Microsoft Office Excel 2007", "{7C5A}\\EXCEL.EXE"),
        ("Uninstall Zoom Workplace", "Microsoft.AutoGenerated.123"),
        ("Zoom Workplace", "zoom.us.Zoom Video Meetings"),
        ("Visual Studio Code", "Microsoft.VisualStudioCode"),
        ("Antigravity", "electron.app.Antigravity"),
    ]
    with patch.object(os_skill, "_get_windows_start_apps", return_value=fake_apps), patch.object(
        os_skill, "_find_app_paths_registry", return_value=None
    ):
        for cmd, expected in [
            ("open llm studio", "LM Studio"),
            ("open team", "Microsoft Teams"),
            ("open excel", "Excel"),
            ("open zoom", "Zoom Workplace"),
            ("open antigravity", "Antigravity"),
            ("open notepad", "Notepad"),
            ("open vs code", "Visual Studio Code"),
            ("open documents", "Documents"),
            ("open folders", "File Explorer"),
        ]:
            t = assistant.process_command(cmd, source="Voice")
            assert t.status == "EXECUTED", f"Failed on {cmd!r}: {t.action_result}"
            assert expected.lower() in t.action_result.response_text.lower() or expected.lower() in t.action_result.action_name.lower()
            assert "uninstall" not in t.action_result.response_text.lower()


def test_open_file_from_downloads_folder(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)
    os_skill = assistant.registry._handlers["open_file"].__self__

    dl_dir = tmp_path / "Downloads"
    dl_dir.mkdir(parents=True)
    f1 = dl_dir / "DBMS_Unit1_Notes.pdf"
    f2 = dl_dir / "Resume_Final.pdf"
    f1.write_text("dbms", encoding="utf-8")
    f2.write_text("resume", encoding="utf-8")

    with patch.object(
        os_skill,
        "_standard_folders",
        return_value={"downloads": dl_dir, "documents": tmp_path, "desktop": tmp_path},
    ):
        t1 = assistant.process_command("open Resume_Final.pdf from downloads", source="Voice")
        assert t1.status == "EXECUTED"
        assert "Resume_Final.pdf" in t1.action_result.response_text

        t2 = assistant.process_command("open dbms unit1 notes from downloads folder", source="Voice")
        assert t2.status == "EXECUTED"
        assert "DBMS_Unit1_Notes.pdf" in t2.action_result.response_text

        t3 = assistant.process_command("open latest file from downloads", source="Voice")
        assert t3.status == "EXECUTED"
        assert "Opening" in t3.action_result.response_text

        # Plain folder command still opens the Downloads folder itself
        t4 = assistant.process_command("open downloads folder", source="Voice")
        assert t4.status == "EXECUTED"
        assert "Open Folder (Downloads)" in t4.action_result.action_name


def test_open_specific_youtube_video_and_channel(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)
    os_skill = assistant.registry._handlers["search_youtube"].__self__

    with patch.object(
        os_skill,
        "_resolve_youtube_direct_url",
        return_value=("https://www.youtube.com/@ApnaCollegeOfficial", "channel"),
    ) as mock_yt:
        ch_turn = assistant.process_command("open apna college on youtube", source="Voice")
        assert ch_turn.status == "EXECUTED"
        assert "apna college" in ch_turn.action_result.response_text.lower()
        assert "channel" in ch_turn.action_result.action_name.lower()
        mock_yt.assert_called_once()
        _, kwargs = mock_yt.call_args
        assert kwargs.get("prefer_channel") is True

    with patch.object(
        os_skill,
        "_resolve_youtube_direct_url",
        return_value=("https://www.youtube.com/watch?v=jfKfPfyJRdk", "video"),
    ) as mock_vid:
        vid_turn = assistant.process_command("play lofi beats on youtube", source="Voice")
        assert vid_turn.status == "EXECUTED"
        assert "video" in vid_turn.action_result.action_name.lower()
        mock_vid.assert_called_once()
        _, kwargs = mock_vid.call_args
        assert kwargs.get("prefer_channel") is False


def test_play_particular_singer_on_spotify(tmp_path: Path) -> None:
    cfg = _make_isolated_config(tmp_path)
    assistant = JarvisAssistant(cfg, dry_run=True)
    os_skill = assistant.registry._handlers["play_spotify"].__self__

    with patch.object(
        os_skill,
        "_resolve_spotify_target",
        return_value=(
            "spotify:artist:4YRxDV8wJFPHPTeXepOstw",
            "https://open.spotify.com/artist/4YRxDV8wJFPHPTeXepOstw",
            "artist",
        ),
    ) as mock_sp:
        turn = assistant.process_command("play Arijit Singh on Spotify", source="Voice")
        assert turn.status == "EXECUTED"
        assert "Arijit Singh" in turn.action_result.response_text
        assert "Spotify Artist" in turn.action_result.action_name
        mock_sp.assert_called_once_with("Arijit Singh")

        # Plain "open spotify" still opens Spotify app without triggering artist search
        plain = assistant.process_command("open spotify", source="Voice")
        assert plain.status == "EXECUTED"
        assert "Spotify" in plain.action_result.response_text




