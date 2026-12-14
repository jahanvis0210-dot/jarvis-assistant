"""SQLite-backed productivity skills: notes, reminders, alarms, time, and date."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional

from jarvis.skills import ActionResult, extract_after_prefix
from jarvis.storage import JarvisStorage


def parse_alarm_time(command: str, now: Optional[datetime] = None) -> Optional[datetime]:
    """Parse relative ('in 5 minutes') or clock ('7:30 pm', '19:30') alarm expressions."""
    ref = now or datetime.now()
    lowered = command.lower().strip()

    rel_match = re.search(r"\bin\s+(\d+)\s*(minute|minutes|min|mins|hour|hours|hr|hrs)\b", lowered)
    if rel_match:
        amount = int(rel_match.group(1))
        unit = rel_match.group(2)
        delta = timedelta(hours=amount) if unit.startswith(("hour", "hr")) else timedelta(minutes=amount)
        return (ref + delta).replace(second=0, microsecond=0)

    clock_match = re.search(r"\b(\d{1,2})(?::|\s+)(\d{2})?\s*(am|pm)?\b", lowered)
    if clock_match:
        hour = int(clock_match.group(1))
        minute = int(clock_match.group(2) or 0)
        ampm = clock_match.group(3)
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            candidate = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate <= ref:
                candidate += timedelta(days=1)
            return candidate
    return None


class ProductivitySkills:
    """Persistent notes, reminders, alarms, and local clock skills."""

    def __init__(self, storage: JarvisStorage) -> None:
        self.storage = storage

    def handlers(self) -> dict[str, callable]:
        return {
            "get_time": self.get_time,
            "get_date": self.get_date,
            "take_note": self.take_note,
            "read_notes": self.read_notes,
            "add_reminder": self.add_reminder,
            "list_reminders": self.list_reminders,
            "set_alarm": self.set_alarm,
            "list_alarms": self.list_alarms,
        }

    def get_time(self, _command: str) -> ActionResult:
        now = datetime.now().strftime("%I:%M %p").lstrip("0")
        return ActionResult("Read Local Clock", f"The current local time is {now}.")

    def get_date(self, _command: str) -> ActionResult:
        today = datetime.now().strftime("%A, %B %d, %Y")
        return ActionResult("Read Local Calendar", f"Today is {today}.")

    def take_note(self, command: str) -> ActionResult:
        body = extract_after_prefix(
            command,
            (
                "take a note",
                "make a quick note",
                "save a note",
                "add to my notes",
                "note down this",
                "remember that",
            ),
        )
        if not body:
            return ActionResult(
                "Note Prompt",
                "Please include the note text, e.g., 'take a note finish ML lab'.",
                executed=False,
            )
        note_id = self.storage.add_note(body)
        return ActionResult(f"Saved Note #{note_id} (SQLite)", f"Saved note: '{body}'.")

    def read_notes(self, _command: str) -> ActionResult:
        notes = self.storage.list_notes(limit=5)
        if not notes:
            return ActionResult("Read SQLite Notes", "You have no saved notes yet.")
        formatted = " | ".join(f"#{n.id}: {n.content}" for n in notes)
        return ActionResult(f"Read {len(notes)} Note(s)", f"Latest notes: {formatted}")

    def add_reminder(self, command: str) -> ActionResult:
        body = extract_after_prefix(
            command,
            (
                "add a reminder to",
                "add a reminder",
                "set a reminder to",
                "set a reminder",
                "create reminder",
                "save reminder to",
                "save reminder",
                "remind me to",
                "remind me",
            ),
        )
        if not body:
            return ActionResult(
                "Reminder Prompt",
                "Please tell me what to remind you about, e.g., 'remind me to submit DBMS lab'.",
                executed=False,
            )
        rem_id = self.storage.add_reminder(body)
        return ActionResult(f"Saved Reminder #{rem_id} (SQLite)", f"Reminder added: '{body}'.")

    def list_reminders(self, _command: str) -> ActionResult:
        reminders = self.storage.list_reminders(limit=5)
        if not reminders:
            return ActionResult("Read SQLite Reminders", "You have no pending reminders.")
        formatted = " | ".join(f"#{r.id}: {r.title}" for r in reminders)
        return ActionResult(f"List {len(reminders)} Reminder(s)", f"Pending reminders: {formatted}")

    def set_alarm(self, command: str) -> ActionResult:
        trigger_dt = parse_alarm_time(command)
        if trigger_dt is None:
            return ActionResult(
                "Alarm Time Parse",
                "Please specify a time, e.g., 'set alarm in 5 minutes' or 'set alarm for 7:30 pm'.",
                executed=False,
            )
        trigger_str = trigger_dt.strftime("%Y-%m-%d %H:%M")
        alarm_id = self.storage.add_alarm(label=command.strip(), trigger_at=trigger_str)
        friendly = trigger_dt.strftime("%I:%M %p").lstrip("0")
        return ActionResult(
            f"Set Alarm #{alarm_id} ({trigger_str})",
            f"Alarm set for {friendly}.",
        )

    def list_alarms(self, _command: str) -> ActionResult:
        alarms = self.storage.list_alarms(limit=5)
        if not alarms:
            return ActionResult("Read SQLite Alarms", "No active alarms are set.")
        formatted = " | ".join(f"#{a.id} at {a.trigger_at}" for a in alarms)
        return ActionResult(f"List {len(alarms)} Alarm(s)", f"Active alarms: {formatted}")
