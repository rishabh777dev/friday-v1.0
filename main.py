import asyncio
import subprocess
import sys
from multiprocessing import Process, Queue
from pathlib import Path

def run_script(script_path, args=None):
    """Helper to run a Python script."""
    cmd = [sys.executable, str(script_path)]
    if args:
        cmd.extend(args)
    try:
        # Use subprocess.run for simplicity, but for long-running processes,
        # Popen might be better if you need to manage them.
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        print(f"Error running {script_path}: {e}")
    except FileNotFoundError:
        print(f"Error: Script not found at {script_path}")

def launch_agent():
    """Launches the LiveKit agent."""
    agent_path = Path(__file__).parent / "core" / "agent.py"
    print("🚀 Launching FRIDAY Agent...")
    # LiveKit agents CLI requires a command: 'dev' for development mode
    run_script(agent_path, args=["dev"])

def launch_ui():
    """Launches the PyQt6 UI."""
    ui_path = Path(__file__).parent / "gui.py"
    print("🎨 Launching FRIDAY Interface...")
    run_script(ui_path)

if __name__ == "__main__":
    print("Starting FRIDAY...")

    # Using multiprocessing to run both in parallel
    agent_process = Process(target=launch_agent)
    ui_process = Process(target=launch_ui)

    agent_process.start()
    ui_process.start()

    # Wait for both processes to complete
    # In a real app, you might have a more sophisticated way
    # to manage the lifecycle of these processes.
    agent_process.join()
    ui_process.join()

    print("FRIDAY has shut down.")
