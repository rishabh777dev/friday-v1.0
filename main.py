import os
import sys
import subprocess
import threading
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

CYAN = "\033[96m"
GREEN = "\033[92m"
MAGENTA = "\033[95m"
YELLOW = "\033[93m"
BOLD = "\033[1m"
RESET = "\033[0m"

def run_script(script_path, args=None):
    cmd = [sys.executable, str(script_path)]
    if args:
        cmd.extend(args)
    subprocess.run(cmd)

def launch_full_system(pipeline: str = "livekit"):
    """Launches the Floating Dynamic Island UI and runs the Voice Engine in the foreground."""
    print(f"\n{GREEN}{BOLD}🚀 Starting FRIDAY Full System (Voice Engine + Official Thinking Orb Desktop UI)...{RESET}\n")
    
    agent_script = (Path(__file__).parent / "core" / "agent.py") if pipeline == "livekit" else (Path(__file__).parent / "pipelines" / "google_adk" / "agent.py")
    electron_pkg = Path(__file__).parent / "electron_app" / "package.json"

    # 1. Launch Electron desktop app using official thinking-orbs npm package
    if electron_pkg.exists():
        ui_proc = subprocess.Popen(["npm", "start", "--prefix", "electron_app"], shell=True)
    else:
        ui_script = Path(__file__).parent / "run_ui.py"
        ui_proc = subprocess.Popen([sys.executable, str(ui_script)])

    try:
        # 2. Run Voice Agent: in Full UI mode, use 'dev' (worker) mode so Electron UI handles
        # the WebRTC microphone and speaker cleanly without dual-capture audio cracking.
        mode = "dev"
        args = [mode] if pipeline == "livekit" else []
        run_script(agent_script, args)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(ui_proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            try:
                ui_proc.terminate()
            except Exception:
                pass

def launch_livekit_pipeline(mode: str = "console"):
    """Launches the LiveKit WebRTC Voice Pipeline (core/agent.py)."""
    agent_path = Path(__file__).parent / "core" / "agent.py"
    print(f"\n{CYAN}{BOLD}🚀 Launching FRIDAY with LiveKit WebRTC Engine ({mode} mode)...{RESET}\n")
    run_script(agent_path, [mode])

def launch_google_adk_pipeline():
    """Launches the Google ADK Native Voice Pipeline (pipelines/google_adk/agent.py)."""
    adk_path = Path(__file__).parent / "pipelines" / "google_adk" / "agent.py"
    print(f"\n{GREEN}{BOLD}🚀 Launching FRIDAY with Google ADK Native Voice Engine...{RESET}\n")
    run_script(adk_path)

def launch_ui_only():
    """Launches only the Dynamic Island UI using official Electron app."""
    electron_pkg = Path(__file__).parent / "electron_app" / "package.json"
    print(f"\n{MAGENTA}{BOLD}🎨 Launching Official Thinking Orb Dynamic Island under camera...{RESET}\n")
    if electron_pkg.exists():
        subprocess.run(["npm", "start", "--prefix", "electron_app"], shell=True)
    else:
        ui_path = Path(__file__).parent / "run_ui.py"
        run_script(ui_path)

def print_banner():
    print(f"""
{CYAN}{BOLD}=======================================================
           ✨ FRIDAY v2.0 AI COMPANION ✨
======================================================={RESET}
Choose your launch mode:

  {GREEN}{BOLD}[1] Full System (Voice Agent + Floating Thinking Orb UI){RESET}
  {CYAN}{BOLD}[2] LiveKit Voice Agent Only{RESET} (Terminal Console)
  {MAGENTA}{BOLD}[3] Google ADK Voice Agent Only{RESET}
  {YELLOW}[4] Floating Thinking Orb UI Only{RESET}
  [5] Exit
""")

if __name__ == "__main__":
    args = [a.lower() for a in sys.argv[1:]]

    if "ui" in args or "--ui" in args or "-ui" in args:
        launch_ui_only()
    elif "adk" in args or "--adk" in args or "-adk" in args:
        launch_google_adk_pipeline()
    elif "livekit" in args or "--livekit" in args or "-livekit" in args or "console" in args:
        mode = "console" if "console" in args else "dev"
        launch_livekit_pipeline(mode)
    elif "full" in args or "--full" in args or "-full" in args:
        launch_full_system("livekit")
    else:
        # Interactive selector
        print_banner()
        try:
            choice = input(f"{BOLD}Select Option [1-5] (Default: 1): {RESET}").strip()
            if choice == "2":
                launch_livekit_pipeline("console")
            elif choice == "3":
                launch_google_adk_pipeline()
            elif choice == "4":
                launch_ui_only()
            elif choice == "5":
                print("Exiting.")
                sys.exit(0)
            else:
                launch_full_system("livekit")
        except KeyboardInterrupt:
            print("\nExiting.")
            sys.exit(0)
