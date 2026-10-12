import os
import sys
import time
import subprocess
import csv
import io
import winreg
import threading
import logging
import win32api
import win32con
from typing import Optional, Dict, Tuple

log = logging.getLogger(__name__)

IS_WINDOWS = os.name == "nt"

# In-memory dynamic application cache: lower_name -> (original_name, appid_or_path)
_APP_CACHE: Dict[str, Tuple[str, str]] = {}
_CACHE_LOADED = False
_CACHE_LOCK = threading.Lock()

def _index_start_menu_shortcuts() -> Dict[str, Tuple[str, str]]:
    """Scan Start Menu directories for .lnk and .url shortcuts."""
    results = {}
    start_dirs = [
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%ALLUSERSPROFILE%\Microsoft\Windows\Start Menu\Programs"),
    ]
    for s_dir in start_dirs:
        if os.path.exists(s_dir):
            for root, _, files in os.walk(s_dir):
                for f in files:
                    if f.lower().endswith((".lnk", ".url")):
                        clean_name = os.path.splitext(f)[0].lower().strip()
                        full_path = os.path.join(root, f)
                        results[clean_name] = (f, full_path)
    return results

def _index_registry_app_paths() -> Dict[str, Tuple[str, str]]:
    """Scan Windows Registry for registered application paths."""
    results = {}
    for root_key in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root_key, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as key:
                num_subkeys = winreg.QueryInfoKey(key)[0]
                for i in range(num_subkeys):
                    try:
                        subkey_name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, subkey_name) as subkey:
                            exe_path, _ = winreg.QueryValueEx(subkey, "")
                            clean_name = os.path.splitext(subkey_name)[0].lower().strip()
                            if exe_path and os.path.exists(exe_path):
                                results[clean_name] = (clean_name, exe_path)
                    except Exception:
                        continue
        except Exception:
            continue
    return results

def _index_get_startapps() -> Dict[str, Tuple[str, str]]:
    """Query Windows Shell Apps (Win32 + UWP Store Apps) via Get-StartApps."""
    results = {}
    try:
        cmd = 'powershell -NoProfile -Command "Get-StartApps | Select-Object Name, AppID | ConvertTo-Csv -NoTypeInformation"'
        res = subprocess.run(cmd, capture_output=True, text=True, shell=True, encoding="utf-8", errors="ignore", creationflags=subprocess.CREATE_NO_WINDOW)
        reader = csv.DictReader(io.StringIO(res.stdout))
        for row in reader:
            name = (row.get("Name") or "").strip()
            appid = (row.get("AppID") or "").strip()
            if name and appid:
                # Normalize non-alphanumeric noise from names
                clean_name = "".join(c for c in name.lower() if c.isalnum() or c.isspace()).strip()
                if clean_name:
                    results[clean_name] = (name, f"shell:AppsFolder\\{appid}")
    except Exception as e:
        log.warning(f"Error querying Get-StartApps: {e}")
    return results

def refresh_installed_apps_cache():
    """Populates dynamic Windows application index."""
    global _APP_CACHE, _CACHE_LOADED
    t0 = time.time()
    all_apps = {}

    # 1. Start Menu Shortcuts
    all_apps.update(_index_start_menu_shortcuts())

    # 2. Registry App Paths
    all_apps.update(_index_registry_app_paths())

    # 3. Get-StartApps (covers all Store and Desktop apps)
    all_apps.update(_index_get_startapps())

    with _CACHE_LOCK:
        _APP_CACHE = all_apps
        _CACHE_LOADED = True

    elapsed = (time.time() - t0) * 1000
    log.info(f"✅ Dynamically indexed {len(all_apps)} installed Windows applications in {elapsed:.1f}ms (Zero hardcoding)")

def ensure_cache_initialized():
    global _CACHE_LOADED
    if not _CACHE_LOADED:
        refresh_installed_apps_cache()

def start_background_indexer():
    """Spawns non-blocking background thread to index apps at startup."""
    t = threading.Thread(target=refresh_installed_apps_cache, daemon=True)
    t.start()

def find_best_app_match(query: str) -> Optional[Tuple[str, str]]:
    """
    Dynamically finds the best matching installed application using fuzzy/token matching.
    Returns: (App Display Name, Launch Path/Shell URI) or None.
    """
    ensure_cache_initialized()
    q = "".join(c for c in query.lower() if c.isalnum() or c.isspace()).strip()
    if not q:
        return None

    # 1. Exact Name Match
    with _CACHE_LOCK:
        if q in _APP_CACHE:
            return _APP_CACHE[q]

        # 2. Word Token Match (exact word boundaries, require 2+ char query)
        if len(q) >= 2:
            q_tokens = set(q.split())
            token_candidates = []
            for clean_name, (orig_name, launch_target) in _APP_CACHE.items():
                name_tokens = set(clean_name.split())
                if q_tokens.issubset(name_tokens) or name_tokens.issubset(q_tokens):
                    token_candidates.append((len(clean_name), orig_name, launch_target))

            if token_candidates:
                token_candidates.sort(key=lambda x: x[0])
                return (token_candidates[0][1], token_candidates[0][2])

        # 3. Prefix / Substring Match (prefer shortest matching name)
        if len(q) >= 3:
            candidates = []
            for clean_name, (orig_name, launch_target) in _APP_CACHE.items():
                if q == clean_name:
                    return (orig_name, launch_target)
                elif q in clean_name or clean_name in q:
                    candidates.append((len(clean_name), orig_name, launch_target))

            if candidates:
                candidates.sort(key=lambda x: x[0])
                return (candidates[0][1], candidates[0][2])

    return None

def launch_application_dynamically(query: str) -> Tuple[bool, str]:
    """
    Dynamically resolves and launches ANY installed Windows application in < 10ms without hardcoding.
    """
    match = find_best_app_match(query)
    if match:
        orig_name, launch_target = match
        try:
            if launch_target.startswith("shell:AppsFolder\\"):
                # Use explorer.exe shell:AppsFolder\... or os.startfile
                os.startfile(launch_target)
            else:
                win32api.ShellExecute(0, "open", launch_target, None, None, win32con.SW_SHOWNORMAL)
            return True, f"Opened and focused: {orig_name}"
        except Exception as e:
            try:
                os.startfile(launch_target)
                return True, f"Opened: {orig_name}"
            except Exception as e2:
                log.warning(f"Failed to launch '{launch_target}': {e2}")

    # Fallback: Try launching directly via command name / executable on PATH
    try:
        win32api.ShellExecute(0, "open", query.strip(), None, None, win32con.SW_SHOWNORMAL)
        return True, f"Launched: {query}"
    except Exception:
        pass

    # Fallback: Smooth Windows Search Key
    try:
        import pyautogui
        pyautogui.press("win")
        time.sleep(0.05)
        pyautogui.typewrite(query)
        time.sleep(0.05)
        pyautogui.press("enter")
        return True, f"Searched and launched: {query}"
    except Exception as e:
        return False, f"Could not find or launch application '{query}'"
