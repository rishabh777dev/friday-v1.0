import http.client
import os
import sys
import subprocess
import time
import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent


def _resolve_python_exe() -> str:
    """Prefers the workspace .venv interpreter so bare `python main.py` never misses deps."""
    cur_norm = os.path.normcase(os.path.abspath(sys.executable))
    candidates = [
        PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",
        PROJECT_ROOT / ".venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return cur_norm


def _wait_for_port(port: int, proc: subprocess.Popen, timeout: float = 18.0) -> bool:
    """Waits until localhost:`port`/healthz responds or `proc` exits."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        conn = None
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.4)
            conn.request("GET", "/healthz")
            resp = conn.getresponse()
            resp.read()
            if resp.status == 200:
                return True
        except Exception:
            time.sleep(0.25)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return proc.poll() is None


def _kill_process_tree(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            proc.terminate()
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass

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
    cmd = [_resolve_python_exe(), str(script_path)]
    if args:
        cmd.extend(args)
    subprocess.run(cmd)

def launch_full_system(pipeline: str = "livekit"):
    """Launches the Voice Engine first so LiveKit/bridge are ready before opening the Dynamic Island HUD."""
    print(f"\n{GREEN}{BOLD}🚀 Starting FRIDAY Full System (Voice Engine + Official Thinking Orb Desktop UI)...{RESET}\n")

    python_exe = _resolve_python_exe()
    agent_script = (PROJECT_ROOT / "core" / "agent.py") if pipeline == "livekit" else (PROJECT_ROOT / "pipelines" / "google_adk" / "agent.py")
    electron_pkg = PROJECT_ROOT / "electron_app" / "package.json"

    # 1. Start Voice Agent first so LiveKit worker + ws://127.0.0.1:8765 warm up immediately
    mode = "dev"
    agent_cmd = [python_exe, str(agent_script), mode] if pipeline == "livekit" else [python_exe, str(agent_script)]
    agent_proc = subprocess.Popen(agent_cmd)
    ui_proc = None

    try:
        bridge_ready = _wait_for_port(8765, agent_proc, timeout=18.0)
        if agent_proc.poll() is not None:
            print(f"{YELLOW}⚠️ Voice agent exited early (code={agent_proc.returncode}). Check environment dependencies.{RESET}")
            return

        if not bridge_ready:
            print(f"{YELLOW}⚠️ Voice bridge on ws://127.0.0.1:8765 is still initializing; launching UI anyway...{RESET}")

        # 2. Launch Electron desktop HUD once bridge is listening (or warming)
        if electron_pkg.exists():
            ui_proc = subprocess.Popen(["npm", "start", "--prefix", str(PROJECT_ROOT / "electron_app")], shell=True)
        else:
            ui_script = PROJECT_ROOT / "run_ui.py"
            ui_proc = subprocess.Popen([python_exe, str(ui_script)])

        # 3. Supervise both processes so quitting either cleanly shuts down the whole system
        while True:
            if agent_proc.poll() is not None:
                break
            if ui_proc is not None and ui_proc.poll() is not None:
                break
            time.sleep(0.4)
    except KeyboardInterrupt:
        pass
    finally:
        _kill_process_tree(ui_proc)
        _kill_process_tree(agent_proc)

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
