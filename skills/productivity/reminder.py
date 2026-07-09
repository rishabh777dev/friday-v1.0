import asyncio
import datetime
import re
import threading
from plyer import notification

try:
    from livekit.agents import function_tool
except ImportError:
    def function_tool(func): 
        return func

# ----------------------
# Helper functions
# ----------------------
def parse_time(command: str) -> datetime.datetime | None:
    """
    Parse natural language time from command.
    Supports:
    - "in 10 minutes"
    - "in 2 hours"
    - "at 5 pm"
    - "at 18:30"
    """
    command = command.lower()

    now = datetime.datetime.now()

    # Case: in X minutes
    match = re.search(r"in (\d+) minute", command)
    if match:
        minutes = int(match.group(1))
        return now + datetime.timedelta(minutes=minutes)

    # Case: in X hours
    match = re.search(r"in (\d+) hour", command)
    if match:
        hours = int(match.group(1))
        return now + datetime.timedelta(hours=hours)

    # Case: at HH:MM (24h)
    match = re.search(r"at (\d{1,2}):(\d{2})", command)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        return now.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # Case: at X pm/am
    match = re.search(r"at (\d{1,2})\s*(am|pm)", command)
    if match:
        hour = int(match.group(1))
        ampm = match.group(2)
        if ampm == "pm" and hour != 12:
            hour += 12
        if ampm == "am" and hour == 12:
            hour = 0
        return now.replace(hour=hour, minute=0, second=0, microsecond=0)

    return None


async def schedule_reminder(message: str, remind_time: datetime.datetime):
    delay = (remind_time - datetime.datetime.now()).total_seconds()
    if delay <= 0:
        delay = 1  # in case user said past time
    await asyncio.sleep(delay)

    # Desktop notification
    notification.notify(
        title="Reminder ⏰",
        message=message,
        timeout=10
    )
    print(f"[Reminder] {message}")


# ----------------------
# Function tool
# ----------------------
@function_tool()
async def set_reminder(command: str) -> str:
    """
    Creates a reminder.
    Example prompts:
    - "Remind me to drink water in 10 minutes"
    - "Set a reminder at 5 pm to call mom"
    """

    remind_time = parse_time(command)
    if not remind_time:
        return "❌ Could not understand the time for the reminder."

    # Extract message
    parts = command.split("to", 1)
    if len(parts) > 1:
        message = parts[1].strip()
    else:
        message = "This is your reminder!"

    # Run reminder in background
    threading.Thread(
        target=lambda: asyncio.run(schedule_reminder(message, remind_time)),
        daemon=True
    ).start()

    return f"✅ Reminder set for {remind_time.strftime('%I:%M %p')} with message: {message}"
