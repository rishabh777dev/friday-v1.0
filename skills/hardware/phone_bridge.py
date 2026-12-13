import os
import re
import sys
import time
import shutil
import logging
import subprocess
from datetime import datetime
from typing import List, Dict, Tuple, Optional, Any
from pathlib import Path

log = logging.getLogger(__name__)

# Output directory for phone screenshots
SCREENSHOT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "phone_screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

# Common Android package dictionary
PACKAGE_MAP: Dict[str, str] = {
    "whatsapp": "com.whatsapp",
    "instagram": "com.instagram.android",
    "youtube": "com.google.android.youtube",
    "spotify": "com.spotify.music",
    "chrome": "com.android.chrome",
    "maps": "com.google.android.apps.maps",
    "google maps": "com.google.android.apps.maps",
    "settings": "com.android.settings",
    "camera": "com.google.android.GoogleCamera",
    "messages": "com.google.android.apps.messaging",
    "sms": "com.google.android.apps.messaging",
    "phone": "com.google.android.dialer",
    "dialer": "com.google.android.dialer",
    "telegram": "org.telegram.messenger",
    "twitter": "com.twitter.android",
    "x": "com.twitter.android",
    "gmail": "com.google.android.gm",
    "calculator": "com.google.android.calculator",
    "clock": "com.google.android.deskclock",
    "play store": "com.android.vending",
}

_cached_adb_path: Optional[str] = None

def _find_adb_executable() -> Optional[str]:
    """Auto-detects adb.exe from local SDK, environment, or system PATH."""
    global _cached_adb_path
    if _cached_adb_path and os.path.exists(_cached_adb_path):
        return _cached_adb_path

    # 1. Custom ENV override
    env_adb = os.environ.get("ADB_PATH")
    if env_adb and os.path.exists(env_adb):
        _cached_adb_path = env_adb
        return _cached_adb_path

    # 2. Standard Windows LocalAppData Android SDK location
    candidates = [
        os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"),
        r"C:\Users\risha\AppData\Local\Android\Sdk\platform-tools\adb.exe",
        os.path.expandvars(r"%USERPROFILE%\AppData\Local\Android\Sdk\platform-tools\adb.exe"),
        os.path.expandvars(r"%PROGRAMFILES%\Android\platform-tools\adb.exe"),
    ]
    for c in candidates:
        if os.path.exists(c):
            _cached_adb_path = c
            return _cached_adb_path

    # 3. System PATH check
    which_adb = shutil.which("adb") or shutil.which("adb.exe")
    if which_adb and os.path.exists(which_adb):
        _cached_adb_path = which_adb
        return _cached_adb_path

    return None

def _run_adb(args: List[str], timeout: float = 6.0) -> Tuple[int, str, str]:
    """
    Executes an ADB command without spawning a visible console window on Windows.
    Returns: (exit_code, stdout, stderr)
    """
    adb_bin = _find_adb_executable()
    if not adb_bin:
        return -1, "", "ADB executable not found on system. Please ensure Android SDK platform-tools is installed."

    cmd = [adb_bin] + args
    creation_flags = 0
    if os.name == "nt":
        creation_flags = subprocess.CREATE_NO_WINDOW

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=creation_flags,
            encoding="utf-8",
            errors="replace"
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        log.warning(f"ADB command timed out ({timeout}s): {' '.join(cmd)}")
        return -2, "", "ADB command timed out."
    except Exception as e:
        log.error(f"ADB execution error: {e}")
        return -3, "", str(e)

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "wireless_phone.json"
_last_reconnect_attempt: float = 0.0

def auto_reconnect_saved_wireless_phone() -> None:
    """Attempt to connect to the last known wireless phone host."""
    global _last_reconnect_attempt
    _last_reconnect_attempt = time.time()
    if not CONFIG_PATH.exists():
        return
    try:
        import json
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
            last_host = cfg.get("last_host")
            if last_host:
                log.debug(f"🔄 Auto-connecting to saved wireless phone at {last_host}...")
                _run_adb(["connect", last_host], timeout=4.0)
    except Exception as e:
        log.debug(f"Auto-reconnect wireless phone note: {e}")

def get_connected_devices() -> List[str]:
    """Returns list of active, authorized connected device serials."""
    global _last_reconnect_attempt
    code, stdout, _ = _run_adb(["devices"])
    devices = []
    if code == 0 and stdout:
        lines = stdout.splitlines()
        for line in lines[1:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])

    if not devices and (time.time() - _last_reconnect_attempt > 60.0):
        auto_reconnect_saved_wireless_phone()
        code, stdout, _ = _run_adb(["devices"])
        if code == 0 and stdout:
            for line in stdout.splitlines()[1:]:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device":
                    devices.append(parts[0])

    return devices

def _run_device_adb(args: List[str], timeout: float = 6.0) -> Tuple[int, str, str]:
    """Runs an ADB command explicitly targeted to the primary active device (-s serial)."""
    devices = get_connected_devices()
    if not devices:
        return -1, "", "No active Android device detected via ADB."
    return _run_adb(["-s", devices[0]] + args, timeout=timeout)

def is_phone_connected() -> bool:
    """Returns True if at least one Android device is connected and authorized."""
    return len(get_connected_devices()) > 0


def phone_pair_wireless(host_port: str, pairing_code: str) -> str:
    """
    Pairs with Android 11+ Wireless Debugging using the 6-digit Wi-Fi pairing code.
    Example: host_port='192.168.1.15:37123', pairing_code='123456'
    Zero cables required.
    """
    hp = host_port.strip()
    code = pairing_code.strip()
    if not hp or not code:
        return "Please provide both the phone's IP:Port and the 6-digit pairing code shown on your phone's Wireless Debugging screen."

    ret_code, stdout, stderr = _run_adb(["pair", hp, code], timeout=12.0)
    if "successfully paired" in stdout.lower() or ret_code == 0:
        return f"Successfully paired with your phone at {hp} wirelessly, Sir! Now you can connect to the port shown under 'IP address & Port'."
    return f"Pairing attempt result: {stdout or stderr}"

def connect_wireless(ip_or_host: str, port: int = 5555) -> str:
    """
    Connects to an Android phone over Wi-Fi (e.g. '192.168.1.15' or '192.168.1.15:41235').
    Saves host to config for seamless automatic reconnection on future boots.
    """
    clean_target = ip_or_host.strip()
    if not clean_target:
        # Check if we have a saved host
        if CONFIG_PATH.exists():
            try:
                import json
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    clean_target = cfg.get("last_host", "")
            except Exception:
                pass
        if not clean_target:
            return "Please provide your phone's local Wi-Fi IP address (and port if not 5555)."

    if ":" not in clean_target:
        clean_target = f"{clean_target}:{port}"
    
    code, stdout, stderr = _run_adb(["connect", clean_target], timeout=8.0)
    if "connected to" in stdout.lower() or "already connected" in stdout.lower():
        # Save host for automatic wireless reconnect on startup
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            import json
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump({"last_host": clean_target, "updated_at": datetime.now().isoformat()}, f)
        except Exception as e:
            log.debug(f"Could not save wireless phone config: {e}")
        return f"Successfully connected to phone wirelessly at {clean_target}, Sir. Zero cables required!"
    return f"Could not connect to {clean_target}. Result: {stdout or stderr}"

def phone_get_battery() -> str:
    """
    Queries battery percentage, charging state, health, and temperature via ADB.
    """
    if not is_phone_connected():
        return "Sir, no Android device is currently connected via ADB. Please connect via USB with USB Debugging enabled, or enable Wireless ADB."

    code, stdout, stderr = _run_device_adb(["shell", "dumpsys", "battery"])
    if code != 0 or not stdout:
        return f"Could not read battery metrics: {stderr or 'No output'}"

    # Parse dumpsys output
    battery_info: Dict[str, Any] = {}
    for line in stdout.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            battery_info[k.strip().lower()] = v.strip()

    level = battery_info.get("level", "Unknown")
    status_code = battery_info.get("status", "1")
    temp_raw = battery_info.get("temperature", "0")
    
    # Temperature is reported in tenths of a degree Celsius (e.g. 315 = 31.5°C)
    try:
        temp_c = float(temp_raw) / 10.0
        temp_str = f"{temp_c:.1f}°C"
    except Exception:
        temp_str = "normal"

    # Status decoding
    status_map = {
        "1": "Unknown",
        "2": "Charging",
        "3": "Discharging",
        "4": "Not charging",
        "5": "Full"
    }
    status_text = status_map.get(status_code, "Discharging")

    # Power source
    power_source = "Battery"
    if battery_info.get("ac powered") == "true":
        power_source = "AC Wall Adapter"
    elif battery_info.get("usb powered") == "true":
        power_source = "USB"
    elif battery_info.get("wireless powered") == "true":
        power_source = "Wireless Charger"

    if status_text == "Charging":
        return f"Phone battery is at {level}%, currently charging via {power_source} at {temp_str}."
    return f"Phone battery is at {level}%, {status_text.lower()} at {temp_str}."

def phone_get_notifications(limit: int = 5) -> str:
    """
    Extracts active notifications (WhatsApp, Messages, Calls) without touching the phone.
    """
    if not is_phone_connected():
        return "Sir, no Android phone is currently connected via ADB."

    code, stdout, _ = _run_device_adb(["shell", "dumpsys", "notification", "--noredact"], timeout=8.0)
    if code != 0 or not stdout:
        return "Unable to retrieve phone notifications at this moment."

    # Parse notification records
    notifications: List[Dict[str, str]] = []
    current_pkg = ""
    current_title = ""
    current_text = ""

    # Common noise notifications to filter out
    ignored_pkgs = {
        "android", "com.android.systemui", "com.google.android.googlequicksearchbox",
        "com.android.vending", "com.android.providers.downloads"
    }

    for line in stdout.splitlines():
        line_clean = line.strip()
        # Find notification record package
        pkg_match = re.search(r"pkg=([a-zA-Z0-9_.]+)", line_clean)
        if pkg_match:
            current_pkg = pkg_match.group(1)

        # Extract title and text
        if "android.title=" in line_clean:
            current_title = line_clean.split("android.title=")[-1].strip(")")
        elif "android.text=" in line_clean:
            current_text = line_clean.split("android.text=")[-1].strip(")")
            
            if current_pkg and current_pkg not in ignored_pkgs and (current_title or current_text):
                # Clean package name to human name
                app_name = current_pkg.split(".")[-1].capitalize()
                for friendly, pkg in PACKAGE_MAP.items():
                    if pkg == current_pkg:
                        app_name = friendly.capitalize()
                        break
                
                notifications.append({
                    "app": app_name,
                    "title": current_title,
                    "text": current_text
                })
                current_pkg = ""
                current_title = ""
                current_text = ""

    if not notifications:
        return "You have no active alerts on your phone, Sir. The notification shade is clear."

    # Deduplicate and prioritize communication apps
    seen = set()
    filtered: List[str] = []
    for n in notifications:
        key = (n["app"], n["title"], n["text"])
        if key in seen:
            continue
        seen.add(key)
        
        entry = f"{n['app']}: "
        if n["title"]:
            entry += f"'{n['title']}' "
        if n["text"] and n["text"] != n["title"]:
            entry += f"— {n['text']}"
        filtered.append(entry.strip())
        if len(filtered) >= limit:
            break

    return "Recent phone notifications:\n• " + "\n• ".join(filtered)

def phone_launch_app(app_name: str) -> str:
    """
    Launches an Android application by common name or package ID with sub-second dynamic resolution.
    """
    if not is_phone_connected():
        return "Sir, no Android phone is connected to launch applications on."

    clean_name = app_name.strip().lower()
    pkg = PACKAGE_MAP.get(clean_name, clean_name)

    # 1. Primary: Dynamic resolution of the real Launcher Activity via Android package manager
    code, stdout, _ = _run_device_adb(["shell", "cmd", "package", "resolve-activity", "--brief", pkg], timeout=4.0)
    resolved_component = ""
    if code == 0 and stdout:
        for line in stdout.splitlines():
            line_str = line.strip()
            if "/" in line_str and not line_str.startswith("priority="):
                resolved_component = line_str
                break

    if resolved_component:
        code2, stdout2, stderr2 = _run_device_adb(["shell", "am", "start", "-n", resolved_component], timeout=4.0)
        if "Error" not in stdout2 and "Error" not in stderr2:
            display_name = clean_name.capitalize()
            return f"Opened {display_name} on your phone, Sir."

    # 2. Secondary fallback: Generic Main launcher intent with package filter
    code3, stdout3, stderr3 = _run_device_adb([
        "shell", "am", "start",
        "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.LAUNCHER",
        "-p", pkg
    ], timeout=4.0)
    if code3 == 0 and "Error" not in stdout3 and "Error" not in stderr3:
        display_name = clean_name.capitalize()
        return f"Opened {display_name} on your phone, Sir."

    # 3. Tertiary fallback: monkey with fast 2s timeout
    code4, stdout4, _ = _run_device_adb(["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"], timeout=2.5)
    if code4 == 0 and "No activities found" not in stdout4:
        display_name = clean_name.capitalize()
        return f"Opened {display_name} on your phone, Sir."

    return f"Could not launch '{app_name}' on your phone. Please verify the app is installed."

def phone_send_sms(number: str, message: str) -> str:
    """
    Opens SMS composer on Android with pre-filled recipient and text.
    """
    if not is_phone_connected():
        return "Sir, no phone is connected to send SMS."

    clean_num = re.sub(r"[^\d+]", "", number)
    if not clean_num:
        return "Please provide a valid phone number."

    code, _, stderr = _run_device_adb([
        "shell", "am", "start", "-a", "android.intent.action.SENDTO",
        "-d", f"sms:{clean_num}",
        "--es", "sms_body", message
    ])
    if code == 0:
        return f"SMS composer opened for {clean_num} with message: '{message}'."
    return f"Failed to prepare SMS: {stderr}"

def phone_send_whatsapp(recipient: str, message: str) -> str:
    """
    Opens WhatsApp on Android with pre-filled message for a contact or phone number.
    - If recipient has digits/phone number: opens direct 1-on-1 chat with message typed in.
    - If recipient is a contact name: checks local memory database first; if found, opens direct chat;
      otherwise opens WhatsApp share-sheet with message ready to select the contact.
    """
    if not is_phone_connected():
        return "Sir, no phone is connected to send WhatsApp messages."

    clean_msg = (message or "").strip()
    clean_recip = (recipient or "").strip()

    # 1. Check if recipient contains digits (phone number)
    phone_digits = re.sub(r"[^\d+]", "", clean_recip)
    
    # 2. If no digits, check Stark Cortex Graph & memory database for contact
    if len(phone_digits) < 7 and clean_recip:
        try:
            from core.memory.memory_manager import memory_engine
            cand = memory_engine.resolve_contact_phone(clean_recip)
            if cand:
                candidate_digits = re.sub(r"[^\d+]", "", cand)
                if len(candidate_digits) >= 7:
                    phone_digits = candidate_digits
        except Exception as e:
            log.debug(f"Cortex contact lookup: {e}")

    # Normalize international code (e.g. 10 digits in India)
    if len(phone_digits) == 10 and not phone_digits.startswith("+"):
        phone_digits = "91" + phone_digits
    elif phone_digits.startswith("+"):
        phone_digits = phone_digits[1:]

    import urllib.parse
    encoded_msg = urllib.parse.quote(clean_msg) if clean_msg else ""

    if len(phone_digits) >= 7:
        url = f"https://api.whatsapp.com/send?phone={phone_digits}"
        if encoded_msg:
            url += f"&text={encoded_msg}"
        code, _, stderr = _run_device_adb([
            "shell", "am", "start",
            "-a", "android.intent.action.VIEW",
            "-d", f'"{url}"',
            "-p", "com.whatsapp"
        ])
        if code == 0:
            target_display = clean_recip if clean_recip else phone_digits
            msg_str = f" with message: '{clean_msg}'" if clean_msg else ""
            return f"Opened direct WhatsApp chat with {target_display}{msg_str}, ready to send, Sir."
        return f"Failed to open WhatsApp chat: {stderr}"
    else:
        if clean_msg:
            code, _, stderr = _run_device_adb([
                "shell", "am", "start",
                "-a", "android.intent.action.SEND",
                "-t", "text/plain",
                "--es", "android.intent.extra.TEXT", clean_msg,
                "-p", "com.whatsapp"
            ])
        else:
            code, _, stderr = _run_device_adb([
                "shell", "cmd", "package", "resolve-activity", "--brief", "com.whatsapp"
            ])
            code, _, stderr = _run_device_adb([
                "shell", "am", "start", "-n", "com.whatsapp/.Main"
            ])
        if code == 0:
            target_display = f" for {clean_recip}" if clean_recip else ""
            return f"WhatsApp opened with message '{clean_msg}' ready to send{target_display}, Sir."
        return f"Could not launch WhatsApp: {stderr}"


def phone_tap(x: int, y: int) -> str:
    """Simulates a screen tap on Android at coordinates (x, y)."""
    if not is_phone_connected():
        return "No phone connected to tap screen."
    code, _, stderr = _run_device_adb(["shell", "input", "tap", str(x), str(y)])
    if code == 0:
        return f"Tapped screen at ({x}, {y})."
    return f"Failed to tap: {stderr}"

def phone_tap_semantic(target: str) -> str:
    """
    Locates an interactive UI element on the connected Android device by text,
    accessibility content-description, or resource ID using uiautomator dump,
    and taps its center coordinates.
    """
    if not is_phone_connected():
        return "No phone connected to tap screen, Sir."
    
    clean_target = (target or "").strip().lower()
    if not clean_target:
        return "Please specify what element to tap on the phone, Sir."
        
    # Check if target is actually raw coordinates: "500, 300"
    m = re.match(r"^(\d+)[,\s]+(\d+)$", clean_target)
    if m:
        return phone_tap(int(m.group(1)), int(m.group(2)))

    # Dump view hierarchy from phone
    dump_path = "/sdcard/window_dump.xml"
    _run_device_adb(["shell", "uiautomator", "dump", dump_path], timeout=4.0)
    
    code, xml_data, _ = _run_device_adb(["shell", "cat", dump_path], timeout=4.0)
    if code != 0 or not xml_data:
        return f"Could not retrieve phone UI view hierarchy to find '{target}', Sir."
        
    # Parse nodes for text, content-desc, resource-id, and bounds
    node_pattern = re.compile(
        r'<node[^>]*?text="([^"]*)"[^>]*?resource-id="([^"]*)"[^>]*?class="([^"]*)"[^>]*?content-desc="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
        re.IGNORECASE
    )
    
    matches = []
    for match in node_pattern.finditer(xml_data):
        text_val, res_id, cls_name, desc_val, x1, y1, x2, y2 = match.groups()
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        width = x2 - x1
        height = y2 - y1
        if width <= 0 or height <= 0:
            continue
            
        cx = x1 + width // 2
        cy = y1 + height // 2
        
        text_lower = text_val.lower()
        desc_lower = desc_val.lower()
        id_lower = res_id.lower()
        
        score = 0
        if clean_target == text_lower or clean_target == desc_lower:
            score = 100
        elif clean_target in text_lower or clean_target in desc_lower:
            score = 75
        elif clean_target in id_lower:
            score = 50
            
        if score > 0:
            matches.append((score, cx, cy, text_val or desc_val or res_id))
            
    if matches:
        matches.sort(key=lambda item: item[0], reverse=True)
        _, cx, cy, matched_label = matches[0]
        code_tap, _, stderr = _run_device_adb(["shell", "input", "tap", str(cx), str(cy)])
        if code_tap == 0:
            return f"Tapped '{matched_label}' at ({cx}, {cy}) on your phone, Sir."
        return f"Found '{matched_label}' at ({cx}, {cy}) but tap failed: {stderr}"
        
    return f"Could not locate '{target}' on your phone screen, Sir. Please ensure the app is open."


def phone_type(text: str) -> str:
    """Types text on the Android phone's focused input field."""
    if not is_phone_connected():
        return "No phone connected to type text."
    # ADB input text requires spaces to be escaped as %s
    escaped = text.replace(" ", "%s").replace("&", "\\&").replace("<", "\\<").replace(">", "\\>")
    code, _, stderr = _run_device_adb(["shell", "input", "text", escaped])
    if code == 0:
        return f"Typed on phone: '{text}'."
    return f"Failed to type: {stderr}"

def phone_take_screenshot(filename: Optional[str] = None) -> str:
    """
    Captures Android screen, saves it to the phone's Photos gallery, and pulls a local copy to PC.
    """
    devices = get_connected_devices()
    if not devices:
        return "Sir, no Android phone is currently connected to take a screenshot."

    adb_bin = _find_adb_executable()
    if not adb_bin:
        return "ADB binary not found."

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    fname = filename or f"phone_{timestamp}.png"
    out_path = SCREENSHOT_DIR / fname

    # 1. Save directly into phone's Screenshots folder so it appears in the phone Gallery
    phone_remote_path = f"/sdcard/DCIM/Screenshots/Friday_{timestamp}.png"
    _run_device_adb(["shell", "screencap", "-p", phone_remote_path], timeout=5.0)
    # Trigger Media Scanner so Android Gallery notices the new screenshot immediately
    _run_device_adb(["shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", f"file://{phone_remote_path}"], timeout=3.0)

    # 2. Pull copy directly to PC
    try:
        creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with open(out_path, "wb") as f:
            proc = subprocess.run(
                [adb_bin, "-s", devices[0], "exec-out", "screencap", "-p"],
                stdout=f,
                stderr=subprocess.PIPE,
                timeout=8.0,
                creationflags=creation_flags
            )
        if proc.returncode == 0 and out_path.stat().st_size > 1000:
            try:
                os.startfile(str(out_path))
            except Exception:
                pass
            return f"Screenshot captured, saved to your phone's Gallery, and opened on your PC monitor, Sir."
        return f"Phone screenshot saved to device gallery at {phone_remote_path}."
    except Exception as e:
        return f"Screenshot captured on phone at {phone_remote_path} (PC pull note: {e})"

def phone_navigate(action: str) -> str:
    """
    Executes mobile OS navigation commands on Android.
    Supported actions:
    - 'home': Navigates to home screen (native Android intent, always works)
    - 'back': Presses Android back button
    - 'recents' / 'app_switch': Opens app switcher / recent tasks
    - 'clear_recents' / 'clear_background': Terminates cached background tasks
    - 'expand_notifications' / 'pull_notifications': Pulls down notification shade
    - 'collapse_notifications': Closes notification shade
    - 'expand_settings' / 'quick_settings': Pulls down quick toggles
    - 'lock': Turns off display / locks phone
    - 'wake': Wakes up display
    - 'volume_up' / 'volume_down' / 'mute': Hardware volume control
    - 'scroll_down' / 'scroll_up': Natural touch swipe gestures
    """
    if not is_phone_connected():
        return "Sir, no phone is connected to navigate."

    act = action.strip().lower()

    if act in ("home", "go_home", "main_screen"):
        code, stdout, stderr = _run_device_adb(["shell", "am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME"])
        if code == 0:
            return "Returned to your phone's Home screen, Sir."
        return f"Could not go home: {stderr}"

    elif act in ("clear_recents", "clear_recent", "clear_background", "kill_all"):
        _run_device_adb(["shell", "am", "kill-all"])
        return "Cleared background apps and cached processes on your phone, Sir."

    elif act in ("expand_notifications", "pull_notifications", "show_notifications", "pull_down_notifications"):
        code, _, stderr = _run_device_adb(["shell", "cmd", "statusbar", "expand-notifications"])
        if code == 0:
            return "Pulled down notification shade on your phone, Sir."
        return f"Could not expand notifications: {stderr}"

    elif act in ("collapse_notifications", "close_notifications", "hide_notifications"):
        _run_device_adb(["shell", "cmd", "statusbar", "collapse"])
        return "Closed notification shade, Sir."

    elif act in ("quick_settings", "expand_settings", "settings_shade"):
        code, _, stderr = _run_device_adb(["shell", "cmd", "statusbar", "expand-settings"])
        if code == 0:
            return "Opened Quick Settings on your phone, Sir."
        return f"Could not open Quick Settings: {stderr}"

    elif act in ("back", "go_back", "previous"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "keyevent", "4"])
        if code == 0:
            return "Went back on your phone, Sir."
        if "SecurityException" in stderr:
            return "Sir, going back via gesture requires enabling 'USB debugging (Security settings)' in your phone's Developer Options."
        return f"Could not go back: {stderr}"

    elif act in ("recents", "app_switch", "recent_apps", "multitask"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "keyevent", "187"])
        if code == 0:
            return "Opened recent apps on your phone, Sir."
        if "SecurityException" in stderr:
            return "Sir, opening recents requires enabling 'USB debugging (Security settings)' in Developer Options."
        return f"Could not open recents: {stderr}"

    elif act in ("lock", "sleep", "screen_off"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "keyevent", "26"])
        if code == 0:
            return "Locked your phone screen, Sir."
        if "SecurityException" in stderr:
            return "Locking screen requires 'USB debugging (Security settings)' in Developer Options."
        return f"Could not lock screen: {stderr}"

    elif act in ("wake", "wake_up", "screen_on"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "keyevent", "224"])
        if code == 0:
            return "Woke up phone display, Sir."
        return f"Could not wake phone: {stderr}"

    elif act in ("volume_up", "louder"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "keyevent", "24"])
        return "Increased phone volume, Sir." if code == 0 else f"Volume error: {stderr}"

    elif act in ("volume_down", "quieter"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "keyevent", "25"])
        return "Decreased phone volume, Sir." if code == 0 else f"Volume error: {stderr}"

    elif act in ("scroll_down", "page_down"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "swipe", "540", "1600", "540", "500", "250"])
        if code == 0:
            return "Scrolled down on your phone, Sir."
        if "SecurityException" in stderr:
            return "Touch scrolling requires 'USB debugging (Security settings)' in Developer Options."
        return f"Scroll error: {stderr}"

    elif act in ("scroll_up", "page_up"):
        code, stdout, stderr = _run_device_adb(["shell", "input", "swipe", "540", "500", "540", "1600", "250"])
        if code == 0:
            return "Scrolled up on your phone, Sir."
        if "SecurityException" in stderr:
            return "Touch scrolling requires 'USB debugging (Security settings)' in Developer Options."
    return f"Unknown phone navigation action '{action}'. Available: home, back, recents, clear_recents, expand_notifications, quick_settings, lock, wake, volume_up, volume_down, scroll_down, scroll_up."

def phone_status_summary() -> str:
    """Returns a 1-sentence executive summary of phone connection & battery status."""
    devices = get_connected_devices()
    if not devices:
        return "Android Phone: Offline (No ADB device detected)."
    
    device_name = devices[0]
    # Check model name
    _, model, _ = _run_adb(["-s", device_name, "shell", "getprop", "ro.product.model"])
    model_str = model or "Android Device"
    battery = phone_get_battery()
    return f"📱 {model_str} Connected. {battery}"

# ---------------------------------------------------------------------------
# INNOVATION SUITE: VISION, OTP, FIND MY PHONE, VIP SENTINEL, TELEPORTER, LOCKDOWN
# ---------------------------------------------------------------------------

def _copy_to_pc_clipboard(text: str) -> bool:
    """Safely copies text to the Windows PC clipboard."""
    try:
        import win32clipboard
        import win32con
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text.strip(), win32con.CF_UNICODETEXT)
        win32clipboard.CloseClipboard()
        return True
    except Exception as e:
        log.warning(f"Could not copy to PC clipboard: {e}")
        return False

def _get_pc_clipboard() -> str:
    """Safely gets text from the Windows PC clipboard."""
    try:
        import win32clipboard
        import win32con
        win32clipboard.OpenClipboard()
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        elif win32clipboard.IsClipboardFormatAvailable(win32con.CF_TEXT):
            data = win32clipboard.GetClipboardData(win32con.CF_TEXT)
        else:
            data = ""
        win32clipboard.CloseClipboard()
        return (data or "").strip()
    except Exception as e:
        log.warning(f"Could not read PC clipboard: {e}")
        return ""

def phone_read_screen(query: str = "") -> str:
    """
    Captures phone screen and uses Gemini Vision to inspect it, read text, or auto-extract OTPs.
    If an OTP or verification code is detected, it is automatically injected into the PC clipboard.
    """
    if not is_phone_connected():
        return "Sir, no phone is connected to inspect the screen."

    adb_bin = _find_adb_executable()
    devices = get_connected_devices()
    if not adb_bin or not devices:
        return "ADB device not available."

    # High-speed capture directly to local temp screenshot
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    temp_local_path = SCREENSHOT_DIR / f"temp_vision_{timestamp}.png"

    # Capture via ADB screencap
    code, stdout, stderr = _run_device_adb(["shell", "screencap", "-p", "/sdcard/temp_screen.png"])
    if code != 0:
        return f"Failed to capture phone screen: {stderr}"

    code, _, _ = _run_device_adb(["pull", "/sdcard/temp_screen.png", str(temp_local_path)])
    if not temp_local_path.exists():
        return "Could not retrieve screen image from phone."

    try:
        import io
        from PIL import Image
        from google.genai import types
        from core.vision.screen_engine import get_gemini_client

        # Compress image to fast JPEG (~100KB)
        with Image.open(temp_local_path) as img:
            img = img.convert("RGB")
            # Downscale if large
            w, h = img.size
            if max(w, h) > 1024:
                scale = 1024.0 / max(w, h)
                img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=85)
            img_bytes = buf.getvalue()

        client = get_gemini_client()
        user_prompt = query or "Describe what is on my phone screen. If there is any OTP, verification code, bank alert, or message, extract it clearly."
        vision_prompt = f"""You are FRIDAY analyzing the user's Android phone screen.
User question: "{user_prompt}"

Instructions:
1. Provide a direct, concise 1-2 sentence description of what is on screen.
2. If there is an OTP, 2FA code, verification code, or PIN visible anywhere on screen, explicitly output a dedicated line:
OTP: <exact_code>
3. If no OTP is present, do not include the OTP line."""

        from core.vision.screen_engine import VISION_MODELS
        response = None
        last_err = None
        for m in VISION_MODELS:
            try:
                response = client.models.generate_content(
                    model=m,
                    contents=[
                        types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                        vision_prompt
                    ],
                    config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=200)
                )
                if response and response.text:
                    break
            except Exception as e:
                log.warning(f"Phone vision attempt with {m} failed: {e}")
                last_err = e
                continue

        if not response or not response.text:
            err_hint = f" ({str(last_err)[:80]})" if last_err else ""
            return f"Unable to analyze phone screen{err_hint}"

        raw_analysis = response.text.strip()

        # Check for OTP extraction
        otp_match = re.search(r"OTP:\s*([A-Za-z0-9\-_]{4,8})", raw_analysis, re.IGNORECASE)
        copied_note = ""
        if otp_match:
            otp_val = otp_match.group(1).strip()
            if _copy_to_pc_clipboard(otp_val):
                copied_note = f"\n\n📋 OTP '{otp_val}' automatically copied to your PC clipboard, Sir. Press Ctrl+V to paste."

        return f"{raw_analysis}{copied_note}"

    except Exception as e:
        log.error(f"Phone vision error: {e}")
        return f"Phone screen analysis error: {str(e)[:120]}"
    finally:
        # Clean up temp file safely
        try:
            if temp_local_path.exists():
                temp_local_path.unlink()
        except Exception:
            pass

def phone_find_my_phone() -> str:
    """
    'Find My Phone' Sonar Ping:
    - Overrides silent mode and maxes out volume by repeatedly sending VOLUME_UP.
    - Flashes phone flashlight (strobe beacon).
    - Plays audio alert / ringtone.
    """
    if not is_phone_connected():
        return "Sir, no phone is connected to locate."

    # 1. Boost volume to 100% (15 volume up events)
    for _ in range(12):
        _run_device_adb(["shell", "input", "keyevent", "24"])

    # 2. Strobe flashlight beacon (3 pulses)
    def _pulse_torch():
        for _ in range(3):
            _run_device_adb(["shell", "cmd", "torch", "on"])
            time.sleep(0.3)
            _run_device_adb(["shell", "cmd", "torch", "off"])
            time.sleep(0.2)

    import threading
    threading.Thread(target=_pulse_torch, daemon=True).start()

    # 3. Wake screen
    _run_device_adb(["shell", "input", "keyevent", "224"])

    # 4. Trigger audible tone via media session / notification stream
    _run_device_adb(["shell", "cmd", "media_session", "dispatch", "play"])

    return "🔊 Sonar Ping activated, Sir! Volume boosted to maximum and flashlight beacon pulsed."

def phone_vip_notifications(filter_type: str = "all") -> str:
    """
    VIP Sentinel: Filters phone notifications for high-priority events:
    - UPI & Banking (Google Pay, PhonePe, Paytm, HDFC, SBI, ICICI)
    - Deliveries & Rides (Swiggy, Zomato, Blinkit, Zepto, Uber, Ola)
    - VIP WhatsApp/SMS messages
    """
    if not is_phone_connected():
        return "Sir, no phone connected to scan notifications."

    code, stdout, _ = _run_device_adb(["shell", "dumpsys", "notification", "--noredact"])
    if code != 0 or not stdout:
        return "No notifications retrieved from phone."

    lines = stdout.splitlines()
    alerts: List[str] = []

    financial_keywords = ["upi", "gpay", "phonepe", "paytm", "cred", "sbi", "hdfc", "icici", "axis", "kotak", "debited", "credited", "inr", "rs.", "received"]
    delivery_keywords = ["swiggy", "zomato", "blinkit", "zepto", "uber", "ola", "rapido", "order", "arriving", "delivery", "delivered", "driver"]

    current_pkg = ""
    for line in lines:
        line_clean = line.strip()
        if "pkg=" in line_clean:
            match = re.search(r"pkg=([a-zA-Z0-9_\.]+)", line_clean)
            if match:
                current_pkg = match.group(1).lower()

        if "android.title=String" in line_clean or "android.text=String" in line_clean:
            match = re.search(r"String \((.+?)\)", line_clean)
            if match:
                content = match.group(1).strip()
                content_lower = content.lower()
                
                # Check for VIP matches
                is_fin = any(k in content_lower or k in current_pkg for k in financial_keywords)
                is_del = any(k in content_lower or k in current_pkg for k in delivery_keywords)
                is_wa = "whatsapp" in current_pkg

                if is_fin and (filter_type in ("all", "banking", "finance")):
                    alerts.append(f"💳 [Finance] {content}")
                elif is_del and (filter_type in ("all", "delivery", "rides")):
                    alerts.append(f"🛵 [Delivery/Ride] {content}")
                elif is_wa and (filter_type in ("all", "vip", "messages")):
                    alerts.append(f"💬 [WhatsApp] {content}")

    if not alerts:
        return "No VIP alerts detected, Sir. Notifications are all clear."

    unique_alerts = list(dict.fromkeys(alerts))[:5]
    summary = "\n".join(f"• {a}" for a in unique_alerts)
    return f"Sir, here are your high-priority mobile alerts:\n{summary}"

def phone_dial_call(target: str) -> str:
    """
    Places an outgoing voice call on the Android phone.
    - If contact name is given, resolves phone number from memory database.
    - Initiates call via CALL or DIAL intent.
    """
    if not is_phone_connected():
        return "Sir, no phone connected to place a call."

    clean_target = (target or "").strip()
    digits = re.sub(r"[^\d+]", "", clean_target)

    # Check memory and Stark Cortex Graph if contact name
    if len(digits) < 7 and clean_target:
        try:
            from core.memory.memory_manager import memory_engine
            cand = memory_engine.resolve_contact_phone(clean_target)
            if cand:
                candidate = re.sub(r"[^\d+]", "", cand)
                if len(candidate) >= 7:
                    digits = candidate
        except Exception as e:
            log.debug(f"Cortex dialer contact lookup: {e}")

    if len(digits) < 7:
        return f"Sir, I could not find a valid phone number for '{target}'."

    # Normalize
    if len(digits) == 10 and not digits.startswith("+"):
        digits = "+91" + digits

    code, _, stderr = _run_device_adb([
        "shell", "am", "start",
        "-a", "android.intent.action.CALL",
        "-d", f"tel:{digits}"
    ])
    if code != 0:
        # Fallback to DIAL if direct CALL permission isn't granted
        _run_device_adb([
            "shell", "am", "start",
            "-a", "android.intent.action.DIAL",
            "-d", f"tel:{digits}"
        ])
        return f"Dialer opened for {clean_target} ({digits}), Sir."

    return f"Calling {clean_target} ({digits}) on speakerphone, Sir."

def phone_sync_clipboard(direction: str = "pc_to_phone", content: str = "") -> str:
    """
    Cross-Device Clipboard Teleporter:
    - 'pc_to_phone': Reads PC clipboard and beams it to phone. If it's a URL, opens it on phone browser.
    - 'phone_to_pc': Copies content to PC clipboard.
    """
    direction = direction.strip().lower()

    if direction in ("pc_to_phone", "to_phone", "send"):
        text = content or _get_pc_clipboard()
        if not text:
            return "PC clipboard is empty, Sir."

        # If it's a web link, launch directly in phone browser
        if text.startswith("http://") or text.startswith("https://"):
            code, _, stderr = _run_device_adb([
                "shell", "am", "start",
                "-a", "android.intent.action.VIEW",
                "-d", f'"{text}"'
            ])
            if code == 0:
                return f"🌐 Beamed URL directly to your phone browser, Sir: {text}"
            return f"Failed to open URL on phone: {stderr}"

        # Otherwise type text into phone active field
        return phone_type(text)

    elif direction in ("phone_to_pc", "to_pc", "fetch"):
        if content:
            _copy_to_pc_clipboard(content)
            return f"Copied '{content}' to PC clipboard, Sir."
        return "Please specify content to copy to PC."

    return f"Unknown clipboard direction '{direction}'. Use 'pc_to_phone' or 'phone_to_pc'."

def phone_lockdown() -> str:
    """
    Stark Emergency Protocol:
    - Terminates all background phone apps (am kill-all)
    - Collapses notification shade
    - Powers down flashlight
    - Locks phone screen instantly
    """
    if not is_phone_connected():
        return "Sir, no phone connected to initiate lockdown."

    _run_device_adb(["shell", "am", "kill-all"])
    _run_device_adb(["shell", "cmd", "statusbar", "collapse"])
    _run_device_adb(["shell", "cmd", "torch", "off"])
    _run_device_adb(["shell", "input", "keyevent", "26"])

    return "🛡️ Stark Protocol Lockdown engaged: background tasks terminated, notification shades collapsed, and phone locked, Sir."

def get_phone_call_state() -> int:
    """
    Returns the current telephony call state of the connected Android phone:
    0 = IDLE (no active call)
    1 = RINGING (incoming call ringing)
    2 = OFFHOOK (active call in progress)
    -1 = No phone connected / error
    """
    if not is_phone_connected():
        return -1
    code, out, _ = _run_device_adb(["shell", "dumpsys", "telephony.registry"], timeout=2.0)
    if code != 0 or not out:
        return -1
    match = re.search(r"mCallState=(\d+)", out)
    if match:
        return int(match.group(1))
    return -1

