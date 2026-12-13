import os
import subprocess
import logging
import sys
import asyncio
import shutil
import difflib
try:
    from fuzzywuzzy import process
except ImportError:
    process = None
import string

try:
    from livekit.agents import function_tool
except ImportError:
    def function_tool(func): 
        return func

try:
    import pygetwindow as gw
except ImportError:
    gw = None

import re
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
logger = logging.getLogger(__name__)

# -------------------------
# Detect available drives
# -------------------------
# -------------------------
# Detect common user locations
# -------------------------
def get_user_target_directories():
    user_home = os.path.expanduser("~")
    target_dirs = [
        os.path.join(user_home, "Desktop"),
        os.path.join(user_home, "Downloads"),
        os.path.join(user_home, "Documents"),
        os.path.join(user_home, "Music"),
        os.path.join(user_home, "Videos"),
        os.path.join(user_home, "Pictures"),
        os.getcwd()
    ]
    return [d for d in target_dirs if os.path.exists(d)]


# -------------------------
# Helpers
# -------------------------
async def focus_window(title_keyword: str) -> bool:
    """Bring window with keyword in title to focus."""
    if not gw:
        return False

    await asyncio.sleep(0.2)
    title_keyword = title_keyword.lower().strip()

    try:
        for window in gw.getAllWindows():
            if title_keyword in window.title.lower():
                if window.isMinimized:
                    window.restore()
                window.activate()
                return True
    except Exception:
        pass
    return False


def _sync_index_items(base_dirs, max_depth=2, max_items=1000):
    """Fast indexed scan of target user directories up to max_depth."""
    item_index = []
    for base_dir in base_dirs:
        base_depth = base_dir.rstrip(os.sep).count(os.sep)
        for root, dirs, files in os.walk(base_dir):
            current_depth = root.rstrip(os.sep).count(os.sep) - base_depth
            if current_depth >= max_depth:
                dirs.clear()  # Don't recurse deeper
            for d in dirs:
                item_index.append({"name": d, "path": os.path.join(root, d), "type": "folder"})
            for f in files:
                item_index.append({"name": f, "path": os.path.join(root, f), "type": "file"})
            if len(item_index) >= max_items:
                break
        if len(item_index) >= max_items:
            break
    logger.info(f"✅ Fast indexed {len(item_index)} items from target folders.")
    return item_index


async def index_items(base_dirs):
    return await asyncio.to_thread(_sync_index_items, base_dirs)


async def search_item(query, index, item_type):
    """Fuzzy match item from index with difflib fallback."""
    filtered = [item for item in index if item["type"] == item_type]
    choices = [item["name"] for item in filtered]
    if not choices:
        return None
    if process is not None:
        best_match, score = process.extractOne(query, choices)
        if score > 70:
            for item in filtered:
                if item["name"] == best_match:
                    return item
    else:
        matches = difflib.get_close_matches(query, choices, n=1, cutoff=0.5)
        if matches:
            for item in filtered:
                if item["name"] == matches[0]:
                    return item
    return None


# -------------------------
# File/folder actions
# -------------------------
async def open_folder(path):
    try:
        os.startfile(path)
        await focus_window(os.path.basename(path))
    except Exception as e:
        logger.error(f"❌ Error opening folder: {e}")


async def play_file(path):
    try:
        os.startfile(path)
        await focus_window(os.path.basename(path))
    except Exception as e:
        logger.error(f"❌ Error opening file: {e}")


async def create_folder(path):
    try:
        os.makedirs(path, exist_ok=True)
        return f"✅ Folder created: {path}"
    except Exception as e:
        return f"❌ Failed to create folder: {e}"


async def rename_item(old_path, new_path):
    try:
        os.rename(old_path, new_path)
        return f"✅ Renamed to {new_path}"
    except Exception as e:
        return f"❌ Failed to rename: {e}"


async def delete_item(path):
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
        return f"🗑️ Deleted: {path}"
    except Exception as e:
        return f"❌ Failed to delete: {e}"


# -------------------------
# Main Tool
# -------------------------
@function_tool()
async def folder_file(command: str) -> str:
    """
    Handles folder and file actions like open, create, rename, or delete.
    Example prompts:
    - "create folder Projects"
    - "rename OldName to NewName"
    - "delete xyz.mp3"
    - "open Music folder"
    - "play Resume.pdf"
    """

    target_dirs = get_user_target_directories()
    index = await index_items(target_dirs)
    command_lower = command.lower()

    if "create folder" in command_lower:
        folder_name = re.sub(r"create folder", "", command, flags=re.IGNORECASE).strip()
        if not folder_name:
            return "❌ Please specify folder name."
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
        path = os.path.join(desktop_dir, folder_name)
        return await create_folder(path)

    if "rename" in command_lower:
        stripped = re.sub(r"\brename\b", "", command, flags=re.IGNORECASE).strip()
        parts = re.split(r"\bto\b", stripped, maxsplit=1, flags=re.IGNORECASE)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            old_name = parts[0].strip()
            new_name = parts[1].strip()
            item = await search_item(old_name, index, "folder") or await search_item(old_name, index, "file")
            if item:
                new_path = os.path.join(os.path.dirname(item["path"]), new_name)
                return await rename_item(item["path"], new_path)
        return "❌ Invalid rename command."

    if "delete" in command_lower:
        target_name = re.sub(r"\bdelete\b", "", command, flags=re.IGNORECASE).strip()
        # Require exact or high-confidence match before irreversible deletion
        exact_matches = [it for it in index if target_name.lower() in it["name"].lower()]
        item = exact_matches[0] if exact_matches else None
        if item:
            return await delete_item(item["path"])
        return f"❌ Could not find exact match for '{target_name}' to delete."

    if "folder" in command_lower or "open folder" in command_lower:
        item = await search_item(command, index, "folder")
        if item:
            await open_folder(item["path"])
            return f"✅ Folder opened: {item['name']}"
        return "❌ Folder not found."

    item = await search_item(command, index, "file")
    if item:
        await play_file(item["path"])
        return f"✅ File opened: {item['name']}"

    return "⚠ No matches found."
