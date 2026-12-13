import os
import sqlite3
import time
import socket
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

log = logging.getLogger(__name__)

DB_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DB_PATH = DB_DIR / "friday_reflexion.db"

class ReflexionEngine:
    """
    Hermes-inspired Self-Improving Reflexion & Diagnostics Engine.
    - Tracks tool execution trajectories, latencies, and failures.
    - Caches problem-solution lessons to avoid repeating mistakes.
    - Provides real-time system self-diagnostics.
    """
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # 1. Tool execution trajectory logs
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS execution_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tool_name TEXT NOT NULL,
                    arguments_preview TEXT,
                    status TEXT NOT NULL,
                    duration_ms REAL,
                    error_message TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # 2. Learned failure-remedy lessons (Self-Improvement)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS learned_lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_domain TEXT NOT NULL,
                    problem_description TEXT NOT NULL,
                    proven_solution TEXT NOT NULL,
                    success_count INTEGER DEFAULT 1,
                    last_observed TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()

    def log_execution(self, tool_name: str, args_preview: str, status: str, duration_ms: float, error_msg: Optional[str] = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO execution_logs (tool_name, arguments_preview, status, duration_ms, error_message)
                VALUES (?, ?, ?, ?, ?)
            """, (tool_name, args_preview[:200], status, duration_ms, error_msg))
            conn.commit()

    def record_lesson(self, task_domain: str, problem: str, solution: str) -> str:
        """Saves a self-correcting lesson learned from a failure."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO learned_lessons (task_domain, problem_description, proven_solution)
                VALUES (?, ?, ?)
            """, (task_domain.strip().lower(), problem.strip(), solution.strip()))
            conn.commit()
            return f"🧠 Lesson recorded: For [{task_domain}] '{problem}' -> '{solution}'"

    def get_lessons_for_domain(self, task_domain: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT problem_description, proven_solution, success_count
                FROM learned_lessons
                WHERE task_domain = ?
                ORDER BY success_count DESC LIMIT 5
            """, (task_domain.strip().lower(),))
            return [dict(row) for row in cursor.fetchall()]

    def run_system_diagnostics(self) -> Dict[str, Any]:
        """Performs a comprehensive, non-intrusive self-check of FRIDAY's operational state."""
        report = {
            "status": "HEALTHY",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "checks": {}
        }

        # 1. Internet / DNS check
        try:
            socket.create_connection(("1.1.1.1", 53), timeout=2)
            report["checks"]["network"] = "ONLINE (Connected)"
        except Exception:
            report["checks"]["network"] = "OFFLINE (No internet)"
            report["status"] = "DEGRADED"

        # 2. Database check
        try:
            with self._get_connection() as conn:
                conn.execute("SELECT 1")
            report["checks"]["memory_database"] = "OPERATIONAL"
        except Exception as e:
            report["checks"]["memory_database"] = f"ERROR: {e}"
            report["status"] = "DEGRADED"

        # 3. Environment keys check (Safe presence verify)
        keys = {
            "LIVEKIT_URL": bool(os.getenv("LIVEKIT_URL")),
            "LIVEKIT_API_KEY": bool(os.getenv("LIVEKIT_API_KEY")),
            "GOOGLE_API_KEY": bool(os.getenv("GOOGLE_API_KEY")),
            "SPOTIFY_CREDENTIALS": bool(os.getenv("SPOTIFY_CLIENT_ID")),
            "GMAIL_CONFIGURED": bool(os.getenv("GMAIL_USER") and os.getenv("GMAIL_APP_PASSWORD"))
        }
        report["checks"]["credentials"] = keys

        # 4. Recent Failure Count & Latest Errors (last 20 calls)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as count FROM (SELECT status FROM execution_logs ORDER BY id DESC LIMIT 20) WHERE status = 'FAILED'")
            failures = cursor.fetchone()["count"]
            report["checks"]["recent_tool_failures"] = failures
            cursor.execute(
                "SELECT tool_name, error_message, timestamp FROM execution_logs WHERE status = 'FAILED' ORDER BY id DESC LIMIT 3"
            )
            recent_errors = [dict(r) for r in cursor.fetchall()]
            if recent_errors:
                report["checks"]["recent_errors"] = recent_errors
                if failures >= 2:
                    report["status"] = "DEGRADED"

        return report

# Global Reflexion Engine Instance
reflexion_engine = ReflexionEngine()
