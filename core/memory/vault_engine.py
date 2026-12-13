import os
import re
import yaml
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

log = logging.getLogger(__name__)

DEFAULT_VAULT_ROOT = Path(r"D:\Friday_Vault")

class VaultEngine:
    r"""
    Karpathy AI-First Second Brain Engine for FRIDAY.
    Operates over D:\Friday_Vault using the standardized AI-First Note Spec:
    - YAML Frontmatter (date, type, tags, ai-first: true)
    - Standardized `## For future agent` 2-sentence preamble for ultra-fast scanning
    - Dated recency markers (as of YYYY-MM)
    - Self-rewriting and reconciliation
    """
    def __init__(self, vault_root: Optional[Path] = None):
        self.vault_root = vault_root or DEFAULT_VAULT_ROOT
        self._ensure_structure()

    def _ensure_structure(self):
        for sub in ["system", "entities", "sales", "projects", "daily"]:
            (self.vault_root / sub).mkdir(parents=True, exist_ok=True)

    def load_hermes_soul(self) -> str:
        """Loads the current soul.md persona definition."""
        path = self.vault_root / "system" / "soul.md"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")
            except Exception as e:
                log.error(f"Failed to read soul.md: {e}")
        return ""

    def load_hermes_user(self) -> str:
        """Loads the current user.md profile."""
        path = self.vault_root / "system" / "user.md"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")
            except Exception as e:
                log.error(f"Failed to read user.md: {e}")
        return ""

    def load_hermes_reflexions(self) -> str:
        """Loads operational reflexions and lessons learned."""
        path = self.vault_root / "system" / "reflexions.md"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")
            except Exception as e:
                log.error(f"Failed to read reflexions.md: {e}")
        return ""

    def update_user_profile(self, preference_or_fact: str) -> str:
        """Appends or updates a learned preference in user.md with a recency marker."""
        path = self.vault_root / "system" / "user.md"
        now_marker = datetime.now().strftime("%Y-%m")
        today = datetime.now().strftime("%Y-%m-%d")
        
        try:
            content = path.read_text(encoding="utf-8") if path.exists() else ""
            entry = f"- {preference_or_fact.strip()} (learned {today})\n"
            
            if "## Learned Preferences" in content:
                content = content.replace("## Learned Preferences", f"## Learned Preferences\n{entry}")
            else:
                content += f"\n## Learned Preferences\n{entry}"
                
            path.write_text(content, encoding="utf-8")
            return f"Updated user.md with: '{preference_or_fact}'"
        except Exception as e:
            log.error(f"Error updating user profile: {e}")
            return f"Failed to update user profile: {e}"

    def parse_note(self, file_path: Path) -> Dict[str, Any]:
        """Parses frontmatter, preamble, and body of an AI-first note."""
        try:
            raw = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return {}

        frontmatter = {}
        body = raw
        if raw.startswith("---"):
            parts = raw.split("---", 2)
            if len(parts) >= 3:
                try:
                    frontmatter = yaml.safe_load(parts[1]) or {}
                except Exception:
                    pass
                body = parts[2]

        # Extract ## For future agent preamble
        preamble = ""
        m = re.search(r"## For future agent\s*\n(.*?)(?=\n## |$)", body, re.DOTALL)
        if m:
            preamble = m.group(1).strip()

        return {
            "path": str(file_path),
            "filename": file_path.name,
            "title": file_path.stem,
            "frontmatter": frontmatter,
            "preamble": preamble,
            "body": body.strip()
        }

    def search_notes(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Fast scan across all markdown notes in the vault.
        Matches query against title, frontmatter tags, preamble, and body.
        """
        q = query.strip().lower()
        if not q:
            return []

        results = []
        for root, _, files in os.walk(self.vault_root):
            for f in files:
                if not f.endswith(".md"):
                    continue
                fpath = Path(root) / f
                note = self.parse_note(fpath)
                if not note:
                    continue

                # Score matches
                score = 0
                title_lower = note["title"].lower()
                preamble_lower = note["preamble"].lower()
                tags = [str(t).lower() for t in note.get("frontmatter", {}).get("tags", [])]
                
                if q in title_lower:
                    score += 10
                for t in tags:
                    if q in t:
                        score += 8
                if q in preamble_lower:
                    score += 6
                elif q in note["body"].lower():
                    score += 3

                if score > 0:
                    results.append({
                        "title": note["title"],
                        "path": note["path"],
                        "category": fpath.parent.name,
                        "preamble": note["preamble"],
                        "score": score,
                        "date": note.get("frontmatter", {}).get("date", "Unknown")
                    })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:limit]

    def read_note(self, title_or_path: str) -> str:
        """Reads full note content by filename, title, or relative path."""
        target = title_or_path.strip().replace(".md", "")
        for root, _, files in os.walk(self.vault_root):
            for f in files:
                if f.lower().replace(".md", "") == target.lower():
                    return (Path(root) / f).read_text(encoding="utf-8", errors="ignore")
        return f"Note '{title_or_path}' not found in vault."

    def save_note(self, title: str, content: str, note_type: str = "note", tags: Optional[List[str]] = None, folder: str = "daily", preamble: str = "") -> str:
        """
        Creates an AI-First standardized markdown note.
        Automatically formats YAML frontmatter and `## For future agent` preamble.
        """
        clean_title = re.sub(r'[^\w\-\s]', '', title).strip().replace(" ", "_")
        if not clean_title:
            clean_title = f"note_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        dest_dir = self.vault_root / folder
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / f"{clean_title}.md"

        today = datetime.now().strftime("%Y-%m-%d")
        tags_list = tags or [folder, note_type]
        if note_type not in tags_list:
            tags_list.append(note_type)

        # Generate preamble if omitted
        if not preamble:
            lines = [l.strip() for l in content.split("\n") if l.strip() and not l.startswith("#")]
            preamble = ". ".join(lines[:2]) if lines else f"Saved {note_type} on {today}."
            if not preamble.endswith("."):
                preamble += "."

        note_text = f"""---
date: {today}
type: {note_type}
tags: [{', '.join(tags_list)}]
ai-first: true
---

## For future agent
{preamble}

## Content
{content.strip()}
"""
        try:
            dest_file.write_text(note_text, encoding="utf-8")
            return f"Saved note '{clean_title}' in {folder}/ with AI-first preamble."
        except Exception as e:
            log.error(f"Error saving note: {e}")
            return f"Failed to save note: {e}"

    def reconcile_note(self, title: str, update_content: str) -> str:
        """
        Karpathy self-rewriting pattern:
        Finds existing note matching title and appends/reconciles updated facts with dated markers.
        """
        target = title.strip().replace(".md", "")
        dest_file = None
        for root, _, files in os.walk(self.vault_root):
            for f in files:
                if f.lower().replace(".md", "") == target.lower():
                    dest_file = Path(root) / f
                    break
            if dest_file:
                break

        if not dest_file:
            # Note doesn't exist yet, save as new inside valid vault folder
            return self.save_note(title=title, content=update_content, note_type="note", folder="daily")

        today = datetime.now().strftime("%Y-%m-%d")
        try:
            existing = dest_file.read_text(encoding="utf-8")
            update_block = f"\n\n### Update ({today})\n{update_content.strip()}\n"
            new_text = existing + update_block
            dest_file.write_text(new_text, encoding="utf-8")
            return f"Reconciled and updated note '{dest_file.name}' with new facts (as of {today})."
        except Exception as e:
            log.error(f"Error reconciling note {dest_file}: {e}")
            return f"Failed to reconcile note: {e}"

# Global instance
vault_engine = VaultEngine()
