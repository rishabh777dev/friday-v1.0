import os
import sqlite3
import json
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from pathlib import Path

log = logging.getLogger(__name__)

DB_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DB_PATH = DB_DIR / "friday_memory.db"

class MemoryEngine:
    """
    Multi-Tiered Persistent Memory Engine for FRIDAY.
    - Tier 1: User Profile (Facts, Contacts, Preferences)
    - Tier 2: Episodic Memory (Conversation Context, Important Milestones)
    - Tier 3: Learned Facts & Semantic Knowledge (Custom insights learned over time)
    """
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._seed_default_profile()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # 1. User Profile Key-Value Table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    category TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # 2. Episodic Conversations & Interactions
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS episodic_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    user_input TEXT,
                    agent_response TEXT,
                    context_summary TEXT,
                    mood_detected TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # 3. Learned Facts & Rules (Self-Improving Knowledge Base)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS learned_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    confidence REAL DEFAULT 1.0,
                    source TEXT DEFAULT 'conversation',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()

    def _seed_default_profile(self):
        """Seed base profile information for Rishabh (Rishi) if not already set."""
        defaults = [
            ("user_name", "Rishabh", "identity"),
            ("nickname", "Rishi", "identity"),
            ("creator_title", "Sir", "interaction"),
            ("role", "Software Engineer & Creator of FRIDAY", "professional"),
            ("location_context", "India (IST)", "context"),
            ("assistant_name", "FRIDAY", "identity"),
            ("personality_mode", "Iron Man inspired intelligent, witty, loyal companion and executive assistant", "persona")
        ]
        with self._get_connection() as conn:
            cursor = conn.cursor()
            for key, val, cat in defaults:
                cursor.execute("""
                    INSERT OR IGNORE INTO user_profile (key, value, category)
                    VALUES (?, ?, ?)
                """, (key, val, cat))
            conn.commit()

    # --- Profile Methods ---
    def set_profile_fact(self, key: str, value: str, category: str = "general") -> None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO user_profile (key, value, category, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET
                    value=excluded.value,
                    category=excluded.category,
                    updated_at=CURRENT_TIMESTAMP
            """, (key.strip().lower(), value.strip(), category.strip().lower()))
            conn.commit()

    def get_profile_fact(self, key: str) -> Optional[str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM user_profile WHERE key = ?", (key.strip().lower(),))
            row = cursor.fetchone()
            return row["value"] if row else None

    def get_all_profile_facts(self) -> Dict[str, str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT key, value FROM user_profile")
            return {row["key"]: row["value"] for row in cursor.fetchall()}

    # --- Learned Facts Methods ---
    def remember_fact(self, category: str, topic: str, detail: str) -> str:
        """Stores a new learned insight or user preference."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO learned_facts (category, topic, detail)
                VALUES (?, ?, ?)
            """, (category.strip().lower(), topic.strip(), detail.strip()))
            conn.commit()
            return f"✅ Saved to memory: [{category}] {topic}: {detail}"

    def recall_facts(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Search memory for relevant facts using keyword matching."""
        query_pattern = f"%{query.strip()}%"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT category, topic, detail, updated_at
                FROM learned_facts
                WHERE topic LIKE ? OR detail LIKE ? OR category LIKE ?
                ORDER BY updated_at DESC
                LIMIT ?
            """, (query_pattern, query_pattern, query_pattern, limit))
            return [dict(row) for row in cursor.fetchall()]

    # --- Episodic Memory Methods ---
    def log_interaction(self, user_input: str, agent_response: str, session_id: str = "default", mood: str = "neutral") -> None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO episodic_memory (session_id, user_input, agent_response, mood_detected)
                VALUES (?, ?, ?, ?)
            """, (session_id, user_input.strip(), agent_response.strip(), mood))
            conn.commit()

    def get_recent_episodes(self, limit: int = 3) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT user_input, agent_response, mood_detected, timestamp
                FROM episodic_memory
                ORDER BY id DESC
                LIMIT ?
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def get_dynamic_context_summary(self) -> str:
        """
        Builds a compact, high-density context summary to inject into the system prompt.
        Preserves minimal token overhead while giving FRIDAY deep knowledge of Rishi.
        """
        profile = self.get_all_profile_facts()
        
        # Load user contacts / facts
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT category, topic, detail FROM learned_facts ORDER BY id DESC LIMIT 10")
            facts = cursor.fetchall()

        summary_lines = [
            f"- Boss/Creator: {profile.get('user_name', 'Rishabh')} (Nickname: {profile.get('nickname', 'Rishi')})",
            f"- Relationship: Tony Stark's FRIDAY style — deeply loyal, witty, emotionally supportive, intelligent female companion & executive assistant.",
            f"- Address Boss as: '{profile.get('creator_title', 'Sir')}' or '{profile.get('nickname', 'Rishi')}'.",
            f"- Cultural Context: {profile.get('location_context', 'India (IST)')}"
        ]

        if facts:
            summary_lines.append("\n# Key Learned Preferences & Contacts:")
            for f in facts:
                summary_lines.append(f"  • [{f['category']}] {f['topic']}: {f['detail']}")

        return "\n".join(summary_lines)

# Global Memory Engine Instance
memory_engine = MemoryEngine()
