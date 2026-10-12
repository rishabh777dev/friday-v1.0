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

def parse_time(command: str) -> Optional[datetime.datetime]:
    command = command.lower()
    now = datetime.datetime.now()

    # Case: in X minutes
    match = re.search(r"in (\d+)\s*minute", command)
    if match:
        return now + datetime.timedelta(minutes=int(match.group(1)))

    # Case: in X hours
    match = re.search(r"in (\d+)\s*hour", command)
    if match:
        return now + datetime.timedelta(hours=int(match.group(1)))

    # Case: at HH:MM (24h or with am/pm)
    match = re.search(r"at (\d{1,2}):(\d{2})\s*(am|pm)?", command)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        ampm = match.group(3)
        if ampm == "pm" and hour != 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target < now:
            target += datetime.timedelta(days=1)
        return target

    # Case: at X pm/am
    match = re.search(r"at (\d{1,2})\s*(am|pm)", command)
    if match:
        hour = int(match.group(1))
        ampm = match.group(2)
        if ampm == "pm" and hour != 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if target < now:
            target += datetime.timedelta(days=1)
        return target

    return None

async def _trigger_notification(reminder_id: int, message: str, delay_seconds: float):
    if delay_seconds > 0:
        await asyncio.sleep(delay_seconds)

    try:
        if notification is not None:
            notification.notify(
                title="FRIDAY Reminder ⏰",
                message=message,
                timeout=10
            )
        else:
            log.warning(f"Plyer notification module unavailable. Reminder logged: {message}")
        
        try:
            from core.ui_bridge import broadcast_state
            broadcast_state("speaking", text=f"Reminder: {message}")
        except Exception:
            pass

        log.info(f"🔔 Reminder triggered: {message}")
        with sqlite3.connect(str(DB_PATH)) as conn:
            conn.execute("UPDATE reminders SET status = 'completed' WHERE id = ?", (reminder_id,))
            conn.commit()
    except Exception as e:
        log.error(f"Failed to show reminder notification: {e}")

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
        return "❌ Could not understand the time for the reminder. Try 'in 15 minutes' or 'at 5 pm'."

    # Extract message
    clean_cmd = re.sub(r"in \d+\s*minutes?", "", command, flags=re.IGNORECASE)
    clean_cmd = re.sub(r"in \d+\s*hours?", "", clean_cmd, flags=re.IGNORECASE)
    clean_cmd = re.sub(r"at \d{1,2}:\d{2}\s*(am|pm)?", "", clean_cmd, flags=re.IGNORECASE)
    clean_cmd = re.sub(r"at \d{1,2}\s*(am|pm)", "", clean_cmd, flags=re.IGNORECASE)
    parts = clean_cmd.split("to", 1)
    message = parts[1].strip() if len(parts) > 1 else clean_cmd.strip()

    delay = (remind_time - datetime.datetime.now()).total_seconds()
    
    # Save to SQLite
    with sqlite3.connect(str(DB_PATH)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO reminders (message, remind_timestamp, status) VALUES (?, ?, 'pending')",
            (message, remind_time.timestamp())
        )
        reminder_id = cursor.lastrowid
        conn.commit()

    # Schedule non-blocking background task
    asyncio.create_task(_trigger_notification(reminder_id, message, delay))

    time_str = remind_time.strftime("%I:%M %p")
    return f"⏰ Reminder set for {time_str}: '{message}'"
