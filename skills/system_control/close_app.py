from livekit.agents import function_tool, RunContext
import psutil
import os

@function_tool()
async def close_app(context: RunContext, app_name: str) -> str:
    """
    Closes an application by name.
    Examples:
      - "close spotify"
      - "close notepad"
      - "close chrome"
    """
    try:
        app_name = app_name.strip().lower()
        closed = False

        for process in psutil.process_iter(["pid", "name"]):
            try:
                pname = process.info["name"].lower()
                if app_name in pname:  # partial match
                    os.kill(process.info["pid"], 9)  # force kill
                    closed = True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if closed:
            return f"Closed {app_name}."
        else:
            return f"No running process found for {app_name}."
    except Exception as e:
        return f"Failed to close {app_name}: {e}"
