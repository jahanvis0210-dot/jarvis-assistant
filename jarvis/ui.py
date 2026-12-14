"""Executive Split Studio Desktop UI for Jarvis AI Assistant."""

from __future__ import annotations

import threading

import customtkinter as ctk
import psutil
import pyperclip

from jarvis.assistant import JarvisAssistant, TurnResult
from jarvis.config import AppConfig
from jarvis.voice_io import AlwaysOnWakeListener, OfflineSpeaker, OfflineVoiceListener

COLOR_BG = "#090d16"
COLOR_SIDEBAR = "#0c1220"
COLOR_CARD = "#111827"
COLOR_PANEL = "#0f172a"
COLOR_BORDER = "#243247"
COLOR_PRIMARY = "#2563eb"
COLOR_ACCENT = "#38bdf8"
COLOR_GREEN = "#22c55e"
COLOR_TEAL = "#14b8a6"
COLOR_AMBER = "#f59e0b"
COLOR_RED = "#ef4444"
COLOR_TEXT = "#f8fafc"
COLOR_MUTED = "#94a3b8"


class JarvisApp(ctk.CTk):
    """Concept 01 Executive Split Studio: Sidebar + Vitals + Chat Feed + Collapsible NLP Drawer."""

    def __init__(self, config: AppConfig, start_minimized: bool = False) -> None:
        super().__init__()
        self.config = config
        self.assistant = JarvisAssistant(config)
        self.speaker = OfflineSpeaker()
        self.listener = OfflineVoiceListener(
            config.models_dir, whisper_model_size=config.whisper_model_size
        )
        self.wake_listener = AlwaysOnWakeListener(
            self.listener,
            self.speaker,
            on_command=self._on_wake_command,
            on_status=self._on_wake_status,
        )
        self._is_listening = False
        self._stop_listen_event: threading.Event | None = None
        self._running = True
        self._active_nav = "workspace"
        self._drawer_visible = False
        self._session_cmd_count = 0

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("JARVIS — AI Desktop Assistant")
        self.geometry("1120x660")
        self.minsize(960, 600)
        self.configure(fg_color=COLOR_BG)

        self._build_layout()
        self._refresh_memory_views()
        self._refresh_architecture_view()
        self._probe_ollama_async()
        self._refresh_vitals()
        threading.Thread(target=self.listener.preload, daemon=True).start()
        os_skill = self.assistant.registry._handlers.get("open_app")
        if os_skill is not None and hasattr(os_skill, "__self__"):
            threading.Thread(target=os_skill.__self__._get_windows_start_apps, daemon=True).start()
        if self.wake_listener.is_supported():
            self.wake_switch.select()
            self.wake_listener.start()
        self.after(5000, self._check_due_alarms)
        if start_minimized:
            self.after(150, self.iconify)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure(2, weight=0)
        self.grid_rowconfigure(0, weight=1)

        # ZONE 1: Left Navigation & System Vitals Sidebar
        self.sidebar = ctk.CTkFrame(
            self, width=230, fg_color=COLOR_SIDEBAR, corner_radius=0, border_width=1, border_color=COLOR_BORDER
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(2, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        # Brand Header
        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, padx=14, pady=(16, 12), sticky="ew")
        badge = ctk.CTkLabel(
            brand,
            text="J",
            width=36,
            height=36,
            corner_radius=10,
            fg_color=COLOR_PRIMARY,
            text_color=COLOR_TEXT,
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        badge.pack(side="left", padx=(0, 10))
        brand_txt = ctk.CTkFrame(brand, fg_color="transparent")
        brand_txt.pack(side="left", fill="x")
        ctk.CTkLabel(
            brand_txt, text="JARVIS AI", font=ctk.CTkFont(size=15, weight="bold"), text_color=COLOR_TEXT
        ).pack(anchor="w")
        self.wake_status_lbl = ctk.CTkLabel(
            brand_txt,
            text="● Ready",
            font=ctk.CTkFont(size=11),
            text_color=COLOR_GREEN if self.wake_listener.is_supported() else COLOR_MUTED,
        )
        self.wake_status_lbl.pack(anchor="w")

        # Navigation Buttons
        nav_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav_frame.grid(row=1, column=0, padx=12, pady=4, sticky="ew")
        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_specs = [
            ("workspace", "Assistant Home"),
            ("commands", "Commands & Actions"),
            ("memory", "Notes & Reminders"),
            ("history", "Alarms & History"),
            ("architecture", "NLP Architecture"),
        ]
        for key, label in nav_specs:
            btn = ctk.CTkButton(
                nav_frame,
                text=label,
                anchor="w",
                height=34,
                corner_radius=8,
                font=ctk.CTkFont(size=12, weight="bold" if key == "workspace" else "normal"),
                fg_color=COLOR_CARD if key == "workspace" else "transparent",
                hover_color="#1e293b",
                border_width=1 if key == "workspace" else 0,
                border_color=COLOR_BORDER,
                text_color=COLOR_TEXT if key == "workspace" else COLOR_MUTED,
                command=lambda k=key: self._switch_nav(k),
            )
            btn.pack(fill="x", pady=2)
            self.nav_buttons[key] = btn

        # Toggles (Siri Mode, Voice Reply, NLP Drawer)
        toggles_card = ctk.CTkFrame(
            self.sidebar, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        toggles_card.grid(row=2, column=0, padx=12, pady=10, sticky="sew")

        self.wake_switch = ctk.CTkSwitch(
            toggles_card,
            text="Siri Mode ('Jarvis')",
            command=self._toggle_wake_mode,
            font=ctk.CTkFont(size=11),
        )
        self.wake_switch.pack(anchor="w", padx=12, pady=(10, 6))

        self.tts_switch = ctk.CTkSwitch(
            toggles_card,
            text="Voice Reply",
            command=self._toggle_tts,
            font=ctk.CTkFont(size=11),
        )
        self.tts_switch.select()
        self.tts_switch.pack(anchor="w", padx=12, pady=4)

        self.drawer_switch = ctk.CTkSwitch(
            toggles_card,
            text="NLP Drawer",
            command=self._toggle_drawer,
            font=ctk.CTkFont(size=11),
        )
        self.drawer_switch.pack(anchor="w", padx=12, pady=(4, 10))

        # System Vitals Card
        vitals_card = ctk.CTkFrame(
            self.sidebar, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        vitals_card.grid(row=3, column=0, padx=12, pady=(0, 14), sticky="ew")
        ctk.CTkLabel(
            vitals_card,
            text="SYSTEM VITALS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLOR_MUTED,
        ).pack(anchor="w", padx=12, pady=(10, 4))
        self.vitals_cpu = ctk.CTkLabel(vitals_card, text="CPU: --%", font=ctk.CTkFont(family="Consolas", size=11))
        self.vitals_cpu.pack(anchor="w", padx=12, pady=1)
        self.vitals_ram = ctk.CTkLabel(vitals_card, text="RAM: --", font=ctk.CTkFont(family="Consolas", size=11))
        self.vitals_ram.pack(anchor="w", padx=12, pady=1)
        self.vitals_bat = ctk.CTkLabel(
            vitals_card, text="Battery: --", font=ctk.CTkFont(family="Consolas", size=11), text_color=COLOR_GREEN
        )
        self.vitals_bat.pack(anchor="w", padx=12, pady=(1, 10))

        # ZONE 2: Center Main Workspace
        self.center = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=0)
        self.center.grid(row=0, column=1, sticky="nsew")
        self.center.grid_columnconfigure(0, weight=1)
        self.center.grid_rowconfigure(1, weight=1)

        # Center Top Bar
        topbar = ctk.CTkFrame(self.center, fg_color="transparent")
        topbar.grid(row=0, column=0, padx=16, pady=(12, 8), sticky="ew")
        topbar.grid_columnconfigure(0, weight=1)

        tb_left = ctk.CTkFrame(topbar, fg_color="transparent")
        tb_left.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            tb_left,
            text="JARVIS // AI Desktop Assistant",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=COLOR_ACCENT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            tb_left,
            text="Hands-Free Voice (faster-whisper) • Hybrid NLP • Online Chrome Q&A",
            font=ctk.CTkFont(size=11),
            text_color=COLOR_MUTED,
        ).pack(anchor="w")

        tb_right = ctk.CTkFrame(topbar, fg_color="transparent")
        tb_right.grid(row=0, column=1, sticky="e")

        backend = self.listener.available_backend()
        stt_text = f"STT: {backend}" if backend != "none" else "STT: Setup Needed"
        self.stt_badge = ctk.CTkLabel(
            tb_right,
            text=stt_text,
            fg_color="#14532d" if backend != "none" else "#78350f",
            corner_radius=8,
            padx=9,
            pady=3,
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.stt_badge.pack(side="left", padx=(0, 6))

        self.ollama_badge = ctk.CTkLabel(
            tb_right,
            text="Online Q&A: Ready",
            fg_color="#0f766e",
            corner_radius=8,
            padx=9,
            pady=3,
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        self.ollama_badge.pack(side="left")

        # Center Stacked Pages
        self.pages_container = ctk.CTkFrame(self.center, fg_color="transparent")
        self.pages_container.grid(row=1, column=0, padx=14, pady=(0, 12), sticky="nsew")
        self.pages_container.grid_columnconfigure(0, weight=1)
        self.pages_container.grid_rowconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {}
        self._build_workspace_page()
        self._build_commands_page()
        self._build_memory_page()
        self._build_history_page()
        self._build_architecture_page()
        self._switch_nav("workspace")

        # ZONE 3: Right Collapsible NLP & Pinned Reminders Drawer (hidden by default)
        self.drawer = ctk.CTkFrame(
            self, width=265, fg_color=COLOR_SIDEBAR, corner_radius=0, border_width=1, border_color=COLOR_BORDER
        )
        self.drawer.grid_propagate(False)
        self.drawer.grid_columnconfigure(0, weight=1)

        self._build_drawer()

    def _build_workspace_page(self) -> None:
        page = ctk.CTkFrame(self.pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        self.pages["workspace"] = page

        # Conversational Chat Feed (clean empty landing page)
        self.chat_feed = ctk.CTkScrollableFrame(
            page, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        self.chat_feed.grid(row=0, column=0, sticky="nsew")
        self.chat_feed.grid_columnconfigure(0, weight=1)
        self._chat_row_idx = 0

        self.welcome_card = ctk.CTkFrame(self.chat_feed, fg_color="transparent")
        self.welcome_card.grid(row=0, column=0, padx=24, pady=120)
        ctk.CTkLabel(
            self.welcome_card,
            text="How can I help you?",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color=COLOR_TEXT,
        ).pack()
        ctk.CTkLabel(
            self.welcome_card,
            text="Say 'Hey Jarvis...' or type below",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
        ).pack(pady=(4, 0))

        # Inline Confirmation Banner (Hidden unless 40-64.9%)
        self.confirm_frame = ctk.CTkFrame(
            page, fg_color="#451a03", corner_radius=10, border_width=1, border_color=COLOR_AMBER
        )
        self.confirm_label = ctk.CTkLabel(
            self.confirm_frame,
            text="Did you mean ...?",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#fde68a",
        )
        self.confirm_label.pack(side="left", padx=12, pady=8)
        ctk.CTkButton(
            self.confirm_frame,
            text="Yes, Execute",
            width=96,
            height=26,
            fg_color=COLOR_GREEN,
            hover_color="#16a34a",
            text_color="#052e16",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._on_confirm_yes,
        ).pack(side="right", padx=(4, 10), pady=6)
        ctk.CTkButton(
            self.confirm_frame,
            text="Cancel",
            width=70,
            height=26,
            fg_color="#7f1d1d",
            hover_color="#991b1b",
            font=ctk.CTkFont(size=11),
            command=self._on_confirm_no,
        ).pack(side="right", padx=4, pady=6)

        # Input Bar
        input_bar = ctk.CTkFrame(page, fg_color="transparent")
        input_bar.grid(row=3, column=0, pady=(10, 0), sticky="ew")
        input_bar.grid_columnconfigure(1, weight=1)

        self.voice_btn = ctk.CTkButton(
            input_bar,
            text="Speak",
            width=110,
            height=40,
            corner_radius=10,
            fg_color=COLOR_PRIMARY,
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_voice_click,
        )
        self.voice_btn.grid(row=0, column=0, padx=(0, 8))

        self.cmd_entry = ctk.CTkEntry(
            input_bar,
            height=40,
            corner_radius=10,
            fg_color=COLOR_PANEL,
            border_color=COLOR_BORDER,
            placeholder_text="Ask any question or say 'Jarvis open Excel'...",
            font=ctk.CTkFont(size=12),
        )
        self.cmd_entry.grid(row=0, column=1, sticky="ew")
        self.cmd_entry.bind("<Return>", lambda _e: self._on_text_submit())

        self.send_btn = ctk.CTkButton(
            input_bar,
            text="Run",
            width=84,
            height=40,
            corner_radius=10,
            fg_color="#1e293b",
            hover_color="#334155",
            border_width=1,
            border_color=COLOR_BORDER,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_text_submit,
        )
        self.send_btn.grid(row=0, column=2, padx=(8, 0))

    def _build_commands_page(self) -> None:
        """Dedicated page displaying all executed commands, actions, and Jarvis responses."""
        page = ctk.CTkFrame(self.pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        self.pages["commands"] = page

        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.grid(row=0, column=0, pady=(0, 8), sticky="ew")
        ctk.CTkLabel(
            hdr,
            text="Commands & Actions",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=COLOR_TEXT,
        ).pack(side="left")
        ctk.CTkButton(
            hdr,
            text="Clear Feed",
            width=84,
            height=26,
            fg_color=COLOR_PANEL,
            hover_color="#334155",
            border_width=1,
            border_color=COLOR_BORDER,
            font=ctk.CTkFont(size=11),
            command=self._clear_commands_feed,
        ).pack(side="right")

        self.commands_feed = ctk.CTkScrollableFrame(
            page, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        self.commands_feed.grid(row=1, column=0, sticky="nsew")
        self.commands_feed.grid_columnconfigure(0, weight=1)

        self.commands_empty_lbl = ctk.CTkLabel(
            self.commands_feed,
            text="All voice and text commands along with their executed actions will appear here.",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
        )
        self.commands_empty_lbl.grid(row=0, column=0, padx=20, pady=40)

    def _build_memory_page(self) -> None:
        page = ctk.CTkFrame(self.pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        self.pages["memory"] = page

        add_bar = ctk.CTkFrame(page, fg_color=COLOR_PANEL, corner_radius=10, border_width=1, border_color=COLOR_BORDER)
        add_bar.grid(row=0, column=0, pady=(0, 8), sticky="ew")
        add_bar.grid_columnconfigure(0, weight=1)

        self.mem_entry = ctk.CTkEntry(
            add_bar,
            height=34,
            placeholder_text="Add a note or reminder directly...",
            fg_color=COLOR_CARD,
            border_color=COLOR_BORDER,
        )
        self.mem_entry.grid(row=0, column=0, padx=10, pady=8, sticky="ew")
        ctk.CTkButton(
            add_bar, text="+ Reminder", width=95, height=32, fg_color=COLOR_PRIMARY, command=self._ui_add_reminder
        ).grid(row=0, column=1, padx=(0, 6), pady=8)
        ctk.CTkButton(
            add_bar, text="+ Note", width=80, height=32, fg_color="#0f766e", command=self._ui_add_note
        ).grid(row=0, column=2, padx=(0, 10), pady=8)

        self.memory_scroll = ctk.CTkScrollableFrame(
            page, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        self.memory_scroll.grid(row=1, column=0, sticky="nsew")
        self.memory_scroll.grid_columnconfigure(0, weight=1)

    def _build_history_page(self) -> None:
        page = ctk.CTkFrame(self.pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        self.pages["history"] = page

        self.history_scroll = ctk.CTkScrollableFrame(
            page, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        self.history_scroll.grid(row=0, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)

    def _build_architecture_page(self) -> None:
        page = ctk.CTkFrame(self.pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        self.pages["architecture"] = page

        self.arch_box = ctk.CTkTextbox(
            page,
            fg_color=COLOR_PANEL,
            border_width=1,
            border_color=COLOR_BORDER,
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.arch_box.grid(row=0, column=0, sticky="nsew")
        self.arch_box.configure(state="disabled")

    def _build_drawer(self) -> None:
        ctk.CTkLabel(
            self.drawer,
            text="NLP CONFIDENCE",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLOR_MUTED,
        ).grid(row=0, column=0, padx=14, pady=(16, 6), sticky="w")

        nlp_card = ctk.CTkFrame(
            self.drawer, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        nlp_card.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="ew")
        nlp_card.grid_columnconfigure(0, weight=1)

        self.decision_badge = ctk.CTkLabel(
            nlp_card,
            text="READY",
            fg_color="#1e293b",
            corner_radius=6,
            padx=8,
            pady=2,
            font=ctk.CTkFont(size=10, weight="bold"),
        )
        self.decision_badge.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="w")

        self.val_intent = ctk.CTkLabel(
            nlp_card,
            text="—",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=COLOR_TEXT,
            anchor="w",
            wraplength=215,
        )
        self.val_intent.grid(row=1, column=0, padx=12, pady=2, sticky="ew")

        bar_row = ctk.CTkFrame(nlp_card, fg_color="transparent")
        bar_row.grid(row=2, column=0, padx=12, pady=4, sticky="ew")
        bar_row.grid_columnconfigure(0, weight=1)
        self.conf_bar = ctk.CTkProgressBar(bar_row, height=10, progress_color=COLOR_ACCENT)
        self.conf_bar.set(0.0)
        self.conf_bar.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.conf_pct_label = ctk.CTkLabel(
            bar_row, text="0%", font=ctk.CTkFont(family="Consolas", size=12, weight="bold")
        )
        self.conf_pct_label.grid(row=0, column=1)

        self.val_metrics = ctk.CTkLabel(
            nlp_card, text="LogReg: -- | Cosine: --", font=ctk.CTkFont(size=10), text_color=COLOR_MUTED, anchor="w"
        )
        self.val_metrics.grid(row=3, column=0, padx=12, pady=(0, 10), sticky="ew")

        # Top-3 Candidates
        ctk.CTkLabel(
            self.drawer,
            text="TOP-3 CANDIDATES",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLOR_MUTED,
        ).grid(row=2, column=0, padx=14, pady=(0, 6), sticky="w")

        cand_card = ctk.CTkFrame(
            self.drawer, fg_color=COLOR_PANEL, corner_radius=12, border_width=1, border_color=COLOR_BORDER
        )
        cand_card.grid(row=3, column=0, padx=12, pady=(0, 12), sticky="ew")
        cand_card.grid_columnconfigure(0, weight=1)

        self.candidate_widgets: list[tuple[ctk.CTkLabel, ctk.CTkProgressBar]] = []
        for idx in range(3):
            lbl = ctk.CTkLabel(
                cand_card, text=f"{idx + 1}. —", font=ctk.CTkFont(size=11), text_color=COLOR_MUTED, anchor="w"
            )
            lbl.grid(row=idx * 2, column=0, padx=12, pady=(8 if idx == 0 else 4, 1), sticky="ew")
            bar = ctk.CTkProgressBar(cand_card, height=6, progress_color="#475569")
            bar.set(0.0)
            bar.grid(row=idx * 2 + 1, column=0, padx=12, pady=(0, 8 if idx == 2 else 2), sticky="ew")
            self.candidate_widgets.append((lbl, bar))

        # Pinned Reminders Preview
        ctk.CTkLabel(
            self.drawer,
            text="PINNED REMINDERS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLOR_MUTED,
        ).grid(row=4, column=0, padx=14, pady=(0, 6), sticky="w")

        self.pinned_frame = ctk.CTkFrame(self.drawer, fg_color="transparent")
        self.pinned_frame.grid(row=5, column=0, padx=12, pady=(0, 12), sticky="nsew")
        self.pinned_frame.grid_columnconfigure(0, weight=1)

    def _switch_nav(self, key: str) -> None:
        self._active_nav = key
        for name, frame in self.pages.items():
            if name == key:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_forget()

        for name, btn in self.nav_buttons.items():
            active = name == key
            btn.configure(
                fg_color=COLOR_CARD if active else "transparent",
                border_width=1 if active else 0,
                text_color=COLOR_TEXT if active else COLOR_MUTED,
                font=ctk.CTkFont(size=12, weight="bold" if active else "normal"),
            )

    def _toggle_drawer(self) -> None:
        self._drawer_visible = bool(self.drawer_switch.get())
        if self._drawer_visible:
            self.drawer.grid(row=0, column=2, sticky="nsew")
        else:
            self.drawer.grid_forget()

    def _toggle_tts(self) -> None:
        self.speaker.enabled = bool(self.tts_switch.get())

    def _toggle_wake_mode(self) -> None:
        if self.wake_switch.get():
            if not self.wake_listener.start():
                self.wake_switch.deselect()
                self.wake_status_lbl.configure(text="● Wake model missing", text_color=COLOR_AMBER)
        else:
            self.wake_listener.stop()
            self.wake_status_lbl.configure(text="● Siri Mode Paused", text_color=COLOR_MUTED)

    def _on_wake_status(self, status: str) -> None:
        if not self._running:
            return
        mapping = {
            "listening": ("● Hey Jarvis Active", COLOR_GREEN, "Hey Jarvis: Active", "#14532d"),
            "triggered": ("● Heard 'Jarvis'...", COLOR_RED, "Heard 'Jarvis'...", "#b91c1c"),
            "transcribing": ("● Transcribing...", COLOR_AMBER, "Transcribing...", "#b45309"),
        }
        w_txt, w_col, b_txt, b_bg = mapping.get(status, (status[:24], COLOR_AMBER, status[:24], "#78350f"))
        self.after(0, lambda: (
            self.wake_status_lbl.configure(text=w_txt, text_color=w_col),
            self.stt_badge.configure(text=b_txt, fg_color=b_bg),
        ))

    def _on_wake_command(self, transcript: str, source: str) -> None:
        if self._running:
            self.after(0, lambda: self._submit_command(transcript, source=source))

    def _probe_ollama_async(self) -> None:
        def worker() -> None:
            status = self.assistant.llm.check_status()
            if self._running:
                self.after(
                    0,
                    lambda: self.ollama_badge.configure(
                        text=f"Ollama: {status.model_name}" if status.available else "Online Q&A: Ready",
                        fg_color="#14532d" if status.available else "#0f766e",
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_vitals(self) -> None:
        if not self._running:
            return
        try:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory()
            bat = psutil.sensors_battery()
            self.vitals_cpu.configure(text=f"CPU: {cpu:.0f}%")
            self.vitals_ram.configure(text=f"RAM: {mem.used / (1024**3):.1f}/{mem.total / (1024**3):.1f} GB")
            if bat is not None:
                plug = "AC" if bat.power_plugged else "Bat"
                self.vitals_bat.configure(text=f"Battery: {round(bat.percent)}% {plug}")
        except Exception:
            pass
        self.after(5000, self._refresh_vitals)

    def _check_due_alarms(self) -> None:
        if not self._running:
            return
        due = self.assistant.storage.pop_due_alarms()
        for alarm in due:
            msg = f"Alarm ringing ({alarm.trigger_at}): {alarm.label}"
            self._append_chat_exchange("Alarm", msg, "SQLite Alarm Trigger", "#9a3412")
            self.speaker.speak(msg)
        if due:
            self._refresh_memory_views()
        self.after(5000, self._check_due_alarms)

    def _on_text_submit(self) -> None:
        text = self.cmd_entry.get().strip()
        if not text:
            return
        self.cmd_entry.delete(0, "end")
        self._submit_command(text, source="Text")

    def _on_voice_click(self) -> None:
        if self._is_listening:
            if self._stop_listen_event is not None:
                self._stop_listen_event.set()
            return
        self._was_wake_active = self.wake_listener.is_running()
        if self._was_wake_active:
            self.wake_listener.stop()
        self._is_listening = True
        self._stop_listen_event = threading.Event()
        self.voice_btn.configure(text="Stop", fg_color=COLOR_RED)

        def on_stage(stage: str) -> None:
            if self._running and stage == "transcribing":
                self.after(
                    0,
                    lambda: self.voice_btn.configure(text="Wait...", fg_color=COLOR_AMBER, state="disabled"),
                )

        def worker() -> None:
            result = self.listener.listen_once(stop_event=self._stop_listen_event, on_stage=on_stage)
            if self._running:
                self.after(0, lambda: self._handle_voice_result(result))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_voice_result(self, result) -> None:
        self._is_listening = False
        self._stop_listen_event = None
        self.voice_btn.configure(text="Speak", fg_color=COLOR_PRIMARY, state="normal")
        if getattr(self, "_was_wake_active", False) and self.wake_switch.get():
            self.wake_listener.start()
        if result.success:
            self._submit_command(result.text, source=f"Voice:{result.backend}")
        else:
            self._append_chat_exchange("Voice Notice", result.error, "Microphone", "#78350f")

    def _submit_command(self, text: str, source: str) -> None:
        def worker() -> None:
            turn = self.assistant.process_command(text, source=source)
            if self._running:
                self.after(0, lambda: self._render_turn(turn))

        self.decision_badge.configure(text="PROCESSING...", fg_color="#1e40af")
        threading.Thread(target=worker, daemon=True).start()

    def _on_confirm_yes(self) -> None:
        self._render_turn(self.assistant.confirm_pending(source="UI"))

    def _on_confirm_no(self) -> None:
        self._render_turn(self.assistant.cancel_pending(source="UI"))

    def _copy_text(self, text: str, btn: ctk.CTkButton) -> None:
        try:
            pyperclip.copy(text)
            btn.configure(text="Copied!")
            self.after(1200, lambda: btn.configure(text="Copy") if self._running and btn.winfo_exists() else None)
        except Exception:
            pass

    def _clear_commands_feed(self) -> None:
        self._clear_frame(self.commands_feed)
        self._chat_row_idx = 0
        self._session_cmd_count = 0
        self.nav_buttons["commands"].configure(text="Commands & Actions")
        self.commands_empty_lbl = ctk.CTkLabel(
            self.commands_feed,
            text="All voice and text commands along with their executed actions will appear here.",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
        )
        self.commands_empty_lbl.grid(row=0, column=0, padx=20, pady=40)

    def _append_chat_exchange(self, user_text: str, reply_text: str, action_label: str, badge_bg: str) -> None:
        """Render command and executed action cards on the dedicated Commands & Actions page."""
        if self.commands_empty_lbl.winfo_exists():
            self.commands_empty_lbl.destroy()

        self._session_cmd_count += 1
        self.nav_buttons["commands"].configure(text=f"Commands & Actions ({self._session_cmd_count})")

        # User Bubble (Right aligned)
        if user_text:
            u_wrap = ctk.CTkFrame(self.commands_feed, fg_color="transparent")
            u_wrap.grid(row=self._chat_row_idx, column=0, padx=10, pady=(8, 4), sticky="ew")
            self._chat_row_idx += 1
            ctk.CTkLabel(
                u_wrap,
                text=user_text,
                fg_color=COLOR_PRIMARY,
                text_color=COLOR_TEXT,
                corner_radius=14,
                padx=14,
                pady=8,
                font=ctk.CTkFont(size=12),
                wraplength=420,
                justify="left",
            ).pack(side="right")

        # Assistant Solution Card (Left aligned)
        card = ctk.CTkFrame(
            self.commands_feed, fg_color=COLOR_CARD, corner_radius=14, border_width=1, border_color=COLOR_BORDER
        )
        card.grid(row=self._chat_row_idx, column=0, padx=10, pady=(2, 8), sticky="ew")
        card.grid_columnconfigure(0, weight=1)
        self._chat_row_idx += 1

        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.grid(row=0, column=0, padx=12, pady=(8, 2), sticky="ew")
        ctk.CTkLabel(
            hdr,
            text=action_label,
            fg_color=badge_bg,
            corner_radius=6,
            padx=8,
            pady=2,
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=COLOR_TEXT,
        ).pack(side="left")

        copy_btn = ctk.CTkButton(
            hdr,
            text="Copy",
            width=54,
            height=22,
            fg_color=COLOR_PANEL,
            hover_color="#334155",
            font=ctk.CTkFont(size=10),
        )
        copy_btn.configure(command=lambda t=reply_text, b=copy_btn: self._copy_text(t, b))
        copy_btn.pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            hdr,
            text="Speak",
            width=54,
            height=22,
            fg_color=COLOR_PANEL,
            hover_color="#334155",
            font=ctk.CTkFont(size=10),
            command=lambda t=reply_text: self.speaker.speak(t),
        ).pack(side="right")

        ctk.CTkLabel(
            card,
            text=reply_text,
            font=ctk.CTkFont(size=13),
            text_color=COLOR_TEXT,
            anchor="w",
            justify="left",
            wraplength=500,
        ).grid(row=1, column=0, padx=12, pady=(4, 10), sticky="ew")

        self.after(50, lambda: self.commands_feed._parent_canvas.yview_moveto(1.0))

    def _render_turn(self, turn: TurnResult) -> None:
        pred = turn.prediction
        conf = pred.confidence
        pct = conf * 100.0

        self.val_intent.configure(text=f"{pred.intent_tag} ({pred.intent_label})")
        self.conf_bar.set(conf)
        self.conf_pct_label.configure(text=f"{pct:.0f}%")
        self.val_metrics.configure(
            text=f"LogReg: {pred.lr_probability * 100:.0f}%  •  Cosine: {pred.cosine_similarity * 100:.0f}%"
        )

        if turn.status in {"EXECUTED", "CONFIRMED", "LLM_ANSWERED"}:
            color = COLOR_GREEN if turn.status != "LLM_ANSWERED" else COLOR_TEAL
            badge_bg = "#14532d" if turn.status != "LLM_ANSWERED" else "#134e4a"
            badge_text = (
                f"EXECUTED ({pct:.0f}%)"
                if turn.status == "EXECUTED"
                else ("ONLINE SOLUTION" if turn.status == "LLM_ANSWERED" else "CONFIRMED")
            )
            self.confirm_frame.grid_forget()
        elif turn.status == "PENDING_CONFIRMATION":
            color = COLOR_AMBER
            badge_bg = "#78350f"
            badge_text = f"CONFIRM ({pct:.0f}%)"
            self.confirm_label.configure(text=f"Did you mean '{pred.intent_label}'? ({pct:.0f}%)")
            self.confirm_frame.grid(row=2, column=0, pady=(8, 0), sticky="ew")
        elif turn.status == "CANCELLED":
            color = COLOR_MUTED
            badge_bg = "#334155"
            badge_text = "CANCELLED"
            self.confirm_frame.grid_forget()
        else:
            color = COLOR_RED
            badge_bg = "#7f1d1d"
            badge_text = f"UNKNOWN ({pct:.0f}%)"
            self.confirm_frame.grid_forget()

        self.conf_bar.configure(progress_color=color)
        self.decision_badge.configure(text=badge_text, fg_color=badge_bg)

        for idx, (lbl, bar) in enumerate(self.candidate_widgets):
            if idx < len(pred.top_candidates):
                cand = pred.top_candidates[idx]
                lbl.configure(
                    text=f"{idx + 1}. {cand.tag} — {cand.confidence * 100:.0f}%",
                    text_color=COLOR_TEXT if idx == 0 else COLOR_MUTED,
                )
                bar.set(cand.confidence)
                bar.configure(progress_color=color if idx == 0 else "#64748b")
            else:
                lbl.configure(text=f"{idx + 1}. —", text_color=COLOR_MUTED)
                bar.set(0.0)

        self._append_chat_exchange(
            turn.command_text, turn.action_result.response_text, turn.action_result.action_name, badge_bg
        )
        self._refresh_memory_views()
        self.speaker.speak(turn.action_result.response_text)

        if turn.status in {"EXECUTED", "CONFIRMED"}:
            if pred.intent_tag == "show_window":
                self.deiconify()
                self.lift()
                self.focus_force()
            elif pred.intent_tag == "minimize_window":
                self.iconify()

    def _load_initial_history(self) -> None:
        cmds = list(reversed(self.assistant.storage.recent_commands(limit=4)))
        for c in cmds:
            bg = "#134e4a" if c.status == "LLM_ANSWERED" else ("#14532d" if "EXECUTED" in c.status or "CONFIRMED" in c.status else "#334155")
            self._append_chat_exchange(c.command_text, c.response_text, c.action_name, bg)

    def _ui_add_reminder(self) -> None:
        txt = self.mem_entry.get().strip()
        if txt:
            self.assistant.storage.add_reminder(txt)
            self.mem_entry.delete(0, "end")
            self._refresh_memory_views()

    def _ui_add_note(self) -> None:
        txt = self.mem_entry.get().strip()
        if txt:
            self.assistant.storage.add_note(txt)
            self.mem_entry.delete(0, "end")
            self._refresh_memory_views()

    def _complete_reminder(self, rem_id: int) -> None:
        self.assistant.storage.complete_reminder(rem_id)
        self._refresh_memory_views()

    def _delete_reminder(self, rem_id: int) -> None:
        self.assistant.storage.delete_reminder(rem_id)
        self._refresh_memory_views()

    def _delete_note(self, note_id: int) -> None:
        self.assistant.storage.delete_note(note_id)
        self._refresh_memory_views()

    def _clear_frame(self, frame) -> None:
        for child in frame.winfo_children():
            child.destroy()

    def _refresh_memory_views(self) -> None:
        # 1. Right drawer pinned reminders
        self._clear_frame(self.pinned_frame)
        reminders = self.assistant.storage.list_reminders(limit=3)
        if not reminders:
            ctk.CTkLabel(
                self.pinned_frame, text="No active reminders", font=ctk.CTkFont(size=11), text_color=COLOR_MUTED
            ).grid(row=0, column=0, sticky="w")
        else:
            for idx, r in enumerate(reminders):
                row = ctk.CTkFrame(
                    self.pinned_frame, fg_color=COLOR_PANEL, corner_radius=8, border_width=1, border_color=COLOR_BORDER
                )
                row.grid(row=idx, column=0, pady=3, sticky="ew")
                row.grid_columnconfigure(0, weight=1)
                ctk.CTkLabel(
                    row, text=r.title, font=ctk.CTkFont(size=11), anchor="w", wraplength=170
                ).grid(row=0, column=0, padx=8, pady=6, sticky="w")
                ctk.CTkButton(
                    row,
                    text="✓",
                    width=26,
                    height=24,
                    fg_color="#14532d",
                    hover_color="#16a34a",
                    command=lambda rid=r.id: self._complete_reminder(rid),
                ).grid(row=0, column=1, padx=(0, 6), pady=4)

        # 2. Full Notes & Reminders page
        self._clear_frame(self.memory_scroll)
        r_idx = 0
        ctk.CTkLabel(
            self.memory_scroll, text="PENDING REMINDERS", font=ctk.CTkFont(size=11, weight="bold"), text_color=COLOR_ACCENT
        ).grid(row=r_idx, column=0, padx=10, pady=(8, 4), sticky="w")
        r_idx += 1

        all_rems = self.assistant.storage.list_reminders(limit=15)
        if not all_rems:
            ctk.CTkLabel(self.memory_scroll, text="No pending reminders.", text_color=COLOR_MUTED).grid(
                row=r_idx, column=0, padx=10, pady=4, sticky="w"
            )
            r_idx += 1
        for r in all_rems:
            card = ctk.CTkFrame(self.memory_scroll, fg_color=COLOR_CARD, corner_radius=8)
            card.grid(row=r_idx, column=0, padx=8, pady=3, sticky="ew")
            card.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(card, text=r.title, font=ctk.CTkFont(size=12), anchor="w").grid(
                row=0, column=0, padx=10, pady=8, sticky="w"
            )
            ctk.CTkButton(
                card, text="Done", width=55, height=24, fg_color="#14532d",
                command=lambda rid=r.id: self._complete_reminder(rid),
            ).grid(row=0, column=1, padx=4)
            ctk.CTkButton(
                card, text="Delete", width=60, height=24, fg_color="#7f1d1d",
                command=lambda rid=r.id: self._delete_reminder(rid),
            ).grid(row=0, column=2, padx=(0, 8))
            r_idx += 1

        ctk.CTkLabel(
            self.memory_scroll, text="SAVED NOTES", font=ctk.CTkFont(size=11, weight="bold"), text_color=COLOR_ACCENT
        ).grid(row=r_idx, column=0, padx=10, pady=(14, 4), sticky="w")
        r_idx += 1

        notes = self.assistant.storage.list_notes(limit=15)
        if not notes:
            ctk.CTkLabel(self.memory_scroll, text="No saved notes.", text_color=COLOR_MUTED).grid(
                row=r_idx, column=0, padx=10, pady=4, sticky="w"
            )
        for n in notes:
            card = ctk.CTkFrame(self.memory_scroll, fg_color=COLOR_CARD, corner_radius=8)
            card.grid(row=r_idx, column=0, padx=8, pady=3, sticky="ew")
            card.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(card, text=f"{n.content}  ({n.created_at})", font=ctk.CTkFont(size=12), anchor="w").grid(
                row=0, column=0, padx=10, pady=8, sticky="w"
            )
            ctk.CTkButton(
                card, text="Delete", width=60, height=24, fg_color="#7f1d1d",
                command=lambda nid=n.id: self._delete_note(nid),
            ).grid(row=0, column=1, padx=(0, 8))
            r_idx += 1

        # 3. Alarms & History page
        self._clear_frame(self.history_scroll)
        h_idx = 0
        alarms = self.assistant.storage.list_alarms(limit=10)
        if alarms:
            ctk.CTkLabel(
                self.history_scroll, text="ACTIVE ALARMS", font=ctk.CTkFont(size=11, weight="bold"), text_color=COLOR_AMBER
            ).grid(row=h_idx, column=0, padx=10, pady=(8, 4), sticky="w")
            h_idx += 1
            for a in alarms:
                acard = ctk.CTkFrame(self.history_scroll, fg_color=COLOR_CARD, corner_radius=8)
                acard.grid(row=h_idx, column=0, padx=8, pady=3, sticky="ew")
                ctk.CTkLabel(acard, text=f"⏰ {a.trigger_at} — {a.label}", font=ctk.CTkFont(size=12)).pack(
                    anchor="w", padx=10, pady=6
                )
                h_idx += 1

        ctk.CTkLabel(
            self.history_scroll, text="RECENT COMMANDS", font=ctk.CTkFont(size=11, weight="bold"), text_color=COLOR_ACCENT
        ).grid(row=h_idx, column=0, padx=10, pady=(10, 4), sticky="w")
        h_idx += 1
        for c in self.assistant.storage.recent_commands(limit=20):
            hcard = ctk.CTkFrame(self.history_scroll, fg_color=COLOR_CARD, corner_radius=8)
            hcard.grid(row=h_idx, column=0, padx=8, pady=3, sticky="ew")
            hcard.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(
                hcard,
                text=f"[{c.source}] \"{c.command_text}\"  →  {c.intent_tag} ({c.confidence * 100:.0f}%)",
                font=ctk.CTkFont(size=12),
                anchor="w",
            ).grid(row=0, column=0, padx=10, pady=6, sticky="w")
            ctk.CTkLabel(
                hcard, text=c.status, font=ctk.CTkFont(family="Consolas", size=10, weight="bold"), text_color=COLOR_MUTED
            ).grid(row=0, column=1, padx=10)
            h_idx += 1

    def _refresh_architecture_view(self) -> None:
        summary = self.assistant.classifier.get_model_summary()
        txt = (
            "JARVIS EXECUTIVE STUDIO — ARCHITECTURE\n"
            "======================================\n"
            f"NLP Vectorizer   : {summary['vectorizer']}\n"
            f"NLP Classifier   : {summary['classifier']}\n"
            f"Intent Classes   : {summary['num_intents']} ({summary['num_patterns']} phrases, {summary['vocab_size']} n-grams)\n"
            f"STT Engine       : faster-whisper ({self.config.whisper_model_size} CPU int8) + Vosk wake word\n"
            "TTS Engine       : pyttsx3 Windows SAPI5 (fresh engine per reply)\n"
            "Q&A Pipeline     : Math AST -> Local Ollama -> Wikipedia/DuckDuckGo/ddgs + Chrome Google\n"
            "Persistence      : SQLite (data/jarvis.db)\n\n"
            "THRESHOLDS: >= 65% Execute  |  40%-64.9% Confirm  |  < 40% Question/Unknown\n"
        )
        self.arch_box.configure(state="normal")
        self.arch_box.delete("1.0", "end")
        self.arch_box.insert("1.0", txt)
        self.arch_box.configure(state="disabled")

    def _on_close(self) -> None:
        self._running = False
        self.wake_listener.stop()
        self.speaker.shutdown()
        self.destroy()
