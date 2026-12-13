import asyncio
import datetime
import re
import sqlite3
import logging
from typing import Optional
from pathlib import Path
try:
    from plyer import notification
except ImportError:
    notification = None

try:
    from livekit.agents import function_tool, RunContext
except ImportError:
    def function_tool():
        def decorator(func):
            return func
        return decorator
    class RunContext:
        pass

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "friday_memory.db"

def _init_reminders_table():
    with sqlite3.connect(str(DB_PATH)) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message TEXT NOT NULL,
                remind_timestamp REAL NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

_init_reminders_table()

_SCHEDULED_REMINDER_IDS: set[int] = set()

_WORD_NUMS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45
}


def parse_time(command: str) -> Optional[datetime.datetime]:
    cmd = (command or "").lower().strip()
    for w, n in _WORD_NUMS.items():
        cmd = re.sub(rf"\b{re.escape(w)}\b", str(n), cmd)

    now = datetime.datetime.now()

    if "half an hour" in cmd or "half hour" in cmd:
        return now + datetime.timedelta(minutes=30)

    match = re.search(r"in (\d+)\s*sec(?:ond)?s?", cmd)
    if match:
        return now + datetime.timedelta(seconds=int(match.group(1)))

    match = re.search(r"in (\d+)\s*min(?:ute)?s?", cmd)
    if match:
        return now + datetime.timedelta(minutes=int(match.group(1)))

    match = re.search(r"in (\d+)\s*hour?s?", cmd)
    if match:
        return now + datetime.timedelta(hours=int(match.group(1)))

    tomorrow = "tomorrow" in cmd
    base_dt = now + datetime.timedelta(days=1) if tomorrow else now

    if re.search(r"\bnoon\b", cmd):
        target = base_dt.replace(hour=12, minute=0, second=0, microsecond=0)
        return target + datetime.timedelta(days=1) if (not tomorrow and target < now) else target

    if re.search(r"\bmidnight\b", cmd):
        return (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    match = re.search(r"(?:at\s+)?(\d{1,2}):(\d{2})\s*(am|pm)?\b", cmd)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        ampm = match.group(3)
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        target = base_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if not tomorrow and target < now:
            target += datetime.timedelta(days=1)
        return target

    match = re.search(r"(?:at\s+)?(\d{1,2})\s*(am|pm)\b", cmd)
    if match:
        hour = int(match.group(1))
        ampm = match.group(2)
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        if not (0 <= hour <= 23):
            return None
        target = base_dt.replace(hour=hour, minute=0, second=0, microsecond=0)
        if not tomorrow and target < now:
            target += datetime.timedelta(days=1)
        return target

    return None

async def _trigger_notification(reminder_id: int, message: str, delay_seconds: float):
    if delay_seconds > 0:
        await asyncio.sleep(delay_seconds)

    try:
        if notification is not None:
            await asyncio.to_thread(
                notification.notify,
                title="FRIDAY Reminder ⏰",
                message=message,
                timeout=10
            )
        else:
            log.warning(f"Plyer notification module unavailable. Reminder logged: {message}")

        try:
            from core.ui_bridge import broadcast_state, broadcast_transcript
            from core.state_machine import state_machine
            broadcast_transcript("assistant", f"⏰ Reminder: {message}")
            if not state_machine.is_silent:
                broadcast_state("speaking", text=f"Reminder: {message}")
                await asyncio.sleep(3.5)
                if not state_machine.is_silent:
                    broadcast_state("breathing", text="")
        except Exception:
            pass

        log.info(f"🔔 Reminder triggered: {message}")
        def _mark_done():
            with sqlite3.connect(str(DB_PATH)) as conn:
                conn.execute("UPDATE reminders SET status = 'completed' WHERE id = ?", (reminder_id,))
                conn.commit()
        await asyncio.to_thread(_mark_done)
    except Exception as e:
        log.error(f"Failed to show reminder notification: {e}")
    finally:
        _SCHEDULED_REMINDER_IDS.discard(reminder_id)

@function_tool()
async def set_reminder(context: RunContext, command: str) -> str:
    """
    Set a reminder with natural language time.
    Examples:
      - "Remind me to call Spidy in 10 minutes"
      - "Set a reminder at 5 pm to review code"
    """
    remind_time = parse_time(command)
    if not remind_time:
        return "❌ Could not understand the time for the reminder. Try 'in 15 minutes', 'in 30 seconds', or 'tomorrow at 5 pm'."

    clean_cmd = re.sub(r"\bin \d+\s*(?:sec(?:ond)?s?|min(?:ute)?s?|hours?)\b", "", command, flags=re.IGNORECASE)
    clean_cmd = re.sub(r"\bin half an? hour\b", "", clean_cmd, flags=re.IGNORECASE)
    clean_cmd = re.sub(r"\b(?:tomorrow\s+)?(?:at\s+)?\d{1,2}:\d{2}\s*(?:am|pm)?\b", "", clean_cmd, flags=re.IGNORECASE)
    clean_cmd = re.sub(r"\b(?:tomorrow\s+)?(?:at\s+)?\d{1,2}\s*(?:am|pm)\b", "", clean_cmd, flags=re.IGNORECASE)
    parts = re.split(r"\bto\b", clean_cmd, maxsplit=1, flags=re.IGNORECASE)
    message = (parts[1].strip() if len(parts) > 1 and parts[1].strip() else clean_cmd.strip()) or "Reminder"

    delay = (remind_time - datetime.datetime.now()).total_seconds()

    def _insert_db():
        with sqlite3.connect(str(DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO reminders (message, remind_timestamp, status) VALUES (?, ?, 'pending')",
                (message, remind_time.timestamp())
            )
            rid = cursor.lastrowid
            conn.commit()
            return rid

    reminder_id = await asyncio.to_thread(_insert_db)
    _SCHEDULED_REMINDER_IDS.add(reminder_id)
    asyncio.create_task(_trigger_notification(reminder_id, message, delay))

    time_str = remind_time.strftime("%I:%M %p")
    return f"⏰ Reminder set for {time_str}: '{message}'"

def resume_pending_reminders():
    """Recovers any unscheduled pending reminders from SQLite idempotently."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    try:
        now_ts = datetime.datetime.now().timestamp()
        with sqlite3.connect(str(DB_PATH)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT id, message, remind_timestamp FROM reminders WHERE status = 'pending'").fetchall()
            for r in rows:
                rid = int(r["id"])
                if rid in _SCHEDULED_REMINDER_IDS:
                    continue
                _SCHEDULED_REMINDER_IDS.add(rid)
                delay = max(0.0, r["remind_timestamp"] - now_ts)
                loop.create_task(_trigger_notification(rid, r["message"], delay))
                log.info(f"⏰ Rescheduled pending reminder #{rid}: '{r['message']}' in {delay:.1f}s")
    except Exception as e:
        log.warning(f"Could not recover pending reminders: {e}")

