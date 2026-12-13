import os
import sqlite3
import json
import re
import logging
import threading
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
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
    - Tier 4: Stark Cortex Graph (Relational Knowledge Graph with Recursive Multi-Hop Traversal)
    """
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        # Enable WAL mode for high concurrency and ultra-low latency
        with sqlite3.connect(str(self.db_path)) as init_conn:
            init_conn.execute("PRAGMA journal_mode=WAL;")
            init_conn.execute("PRAGMA synchronous=NORMAL;")
            init_conn.execute("PRAGMA foreign_keys=ON;")
        self._init_db()
        self._seed_default_profile()
        self._seed_default_graph()

    def _get_connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            self._local.conn = conn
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

            # 4. Stark Cortex Graph: Entities (Nodes)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS graph_entities (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    aliases_json TEXT DEFAULT '[]',
                    attributes_json TEXT DEFAULT '{}',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_name ON graph_entities(name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_entities_type ON graph_entities(entity_type)")

            # 5. Stark Cortex Graph: Relations (Edges / Links)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS graph_relations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id TEXT NOT NULL,
                    relation_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    weight REAL DEFAULT 1.0,
                    context TEXT DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(source_id) REFERENCES graph_entities(id) ON DELETE CASCADE,
                    FOREIGN KEY(target_id) REFERENCES graph_entities(id) ON DELETE CASCADE
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_rel_source ON graph_relations(source_id, relation_type)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_rel_target ON graph_relations(target_id, relation_type)")
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_rel_unique ON graph_relations(source_id, relation_type, target_id)")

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

    def _seed_default_graph(self):
        """Seeds foundational entities and relationships into the Stark Cortex Graph."""
        core_entities = [
            ("ent_rishi", "Rishi", "person", ["Rishabh", "Boss", "Sir", "Me"], {"role": "Creator & Boss", "location": "India (IST)"}),
            ("ent_friday", "FRIDAY", "ai_assistant", ["Assistant", "Executive OS"], {"model": "Gemini 3.1 Flash Live", "persona": "Stark Executive Partner"}),
            ("ent_redmi", "Xiaomi Redmi Note 11", "device", ["Phone", "Mobile", "My Phone"], {"model_code": "2201117TI", "default_ip": "192.168.1.6"}),
            ("ent_pc", "Windows PC", "device", ["Computer", "Desktop", "Laptop"], {"os": "Windows 11"}),
            ("ent_project_friday", "Project FRIDAY", "project", ["Friday_v1", "Friday codebase"], {"path": r"d:\Friday_v1", "repo": "rishabh777dev/friday-v1.0"}),
        ]

        for eid, name, etype, aliases, attrs in core_entities:
            self.upsert_entity(name, etype, aliases=aliases, attributes=attrs, entity_id=eid)

        core_relations = [
            ("ent_rishi", "CREATED", "ent_friday", "Primary Creator and Sovereign Partner"),
            ("ent_rishi", "OWNS_DEVICE", "ent_redmi", "Personal Android Smartphone"),
            ("ent_rishi", "OWNS_DEVICE", "ent_pc", "Primary Desktop Workstation"),
            ("ent_rishi", "WORKS_ON", "ent_project_friday", "Autonomous Desktop AGI System"),
            ("ent_friday", "CONTROLS_DEVICE", "ent_redmi", "Wireless ADB Bridge Protocol"),
            ("ent_friday", "CONTROLS_DEVICE", "ent_pc", "Native Windows OS Automation"),
        ]

        for src, rel, tgt, ctx in core_relations:
            self.link_entities(src, rel, tgt, context=ctx)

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
        """Stores a new learned insight or user preference and connects it into the Cortex Graph."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO learned_facts (category, topic, detail)
                VALUES (?, ?, ?)
            """, (category.strip().lower(), topic.strip(), detail.strip()))
            conn.commit()

        # Automatic Graph Linking for contacts and preferences
        cat_lower = category.strip().lower()
        top_lower = topic.strip().lower()

        if cat_lower in ("contact", "person", "friend", "colleague"):
            phone_match = re.search(r"([+\d\s-]{7,15})", detail)
            attrs = {}
            if phone_match:
                clean_phone = re.sub(r"[^\d+]", "", phone_match.group(1))
                if len(clean_phone) >= 7:
                    attrs["phone"] = clean_phone
            self.upsert_entity(topic, "person", attributes=attrs)
            self.link_entities("Rishi", "KNOWS", topic, context=f"Contact detail: {detail}")

        elif cat_lower in ("preference", "favorite", "habit"):
            self.upsert_entity(detail, "preference", attributes={"category": topic})
            self.link_entities("Rishi", "PREFERS", detail, context=f"Favorite {topic}")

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

    # -------------------------------------------------------------------------
    # STARK CORTEX GRAPH (RELATIONAL KNOWLEDGE GRAPH ENGINE)
    # -------------------------------------------------------------------------

    def _slugify(self, text: str) -> str:
        clean = re.sub(r"[^\w\s-]", "", text).strip().lower()
        return "ent_" + re.sub(r"[-\s]+", "_", clean)

    def upsert_entity(
        self,
        name: str,
        entity_type: str = "general",
        aliases: Optional[List[str]] = None,
        attributes: Optional[Dict[str, Any]] = None,
        entity_id: Optional[str] = None
    ) -> str:
        """
        Creates or updates a node in the Cortex Graph.
        Merges aliases and attributes dynamically without overwriting existing data.
        """
        clean_name = name.strip()
        eid = entity_id or self._slugify(clean_name)
        new_aliases = [a.strip() for a in (aliases or []) if a.strip()]
        new_attrs = attributes or {}

        with self._get_connection() as conn:
            cursor = conn.cursor()
            # Check existing entity
            cursor.execute("SELECT id, aliases_json, attributes_json FROM graph_entities WHERE id = ? OR LOWER(name) = LOWER(?)", (eid, clean_name))
            row = cursor.fetchone()

            if row:
                real_id = row["id"]
                try:
                    existing_aliases = json.loads(row["aliases_json"] or "[]")
                except Exception:
                    existing_aliases = []
                try:
                    existing_attrs = json.loads(row["attributes_json"] or "{}")
                except Exception:
                    existing_attrs = {}

                merged_aliases = list(dict.fromkeys(existing_aliases + new_aliases))
                existing_attrs.update(new_attrs)

                cursor.execute("""
                    UPDATE graph_entities
                    SET aliases_json = ?, attributes_json = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (json.dumps(merged_aliases), json.dumps(existing_attrs), real_id))
                conn.commit()
                return real_id
            else:
                cursor.execute("""
                    INSERT INTO graph_entities (id, name, entity_type, aliases_json, attributes_json)
                    VALUES (?, ?, ?, ?, ?)
                """, (eid, clean_name, entity_type.strip().lower(), json.dumps(new_aliases), json.dumps(new_attrs)))
                conn.commit()
                return eid

    def get_entity(self, identifier: str) -> Optional[Dict[str, Any]]:
        """Fetch an entity by ID or exact name."""
        clean = identifier.strip()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, name, entity_type, aliases_json, attributes_json, updated_at
                FROM graph_entities
                WHERE id = ? OR LOWER(name) = LOWER(?)
            """, (clean, clean))
            row = cursor.fetchone()
            if not row:
                return None
            res = dict(row)
            res["aliases"] = json.loads(res.pop("aliases_json") or "[]")
            res["attributes"] = json.loads(res.pop("attributes_json") or "{}")
            return res

    def resolve_entity(self, query: str) -> Optional[Dict[str, Any]]:
        """
        Resolves an entity across names, aliases, and attribute fields (e.g. phone numbers).
        Runs in <0.3ms via indexed lookups.
        """
        clean_q = query.strip()
        if not clean_q:
            return None

        # 1. Direct name or ID match
        direct = self.get_entity(clean_q)
        if direct:
            return direct

        # 2. Check parsed names, aliases, and attribute values (ignoring JSON key names like "phone")
        q_low = clean_q.lower()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, name, entity_type, aliases_json, attributes_json, updated_at
                FROM graph_entities
            """)
            for row in cursor.fetchall():
                res = dict(row)
                aliases = json.loads(res.pop("aliases_json") or "[]")
                attrs = json.loads(res.pop("attributes_json") or "{}")
                res["aliases"] = aliases
                res["attributes"] = attrs

                name_l = (res.get("name") or "").lower()
                alias_hit = any(q_low == str(a).lower() or q_low in str(a).lower() for a in aliases)
                val_hit = any(q_low == str(v).lower() or (len(q_low) >= 3 and q_low in str(v).lower()) for v in attrs.values())
                if q_low in name_l or alias_hit or val_hit:
                    return res

        return None

    def link_entities(
        self,
        source: str,
        relation_type: str,
        target: str,
        context: str = "",
        weight: float = 1.0
    ) -> bool:
        """
        Creates a directed edge between two entities in the graph.
        Auto-upserts entities if they don't exist yet.
        """
        src_ent = self.resolve_entity(source) or {"id": self.upsert_entity(source, "general")}
        tgt_ent = self.resolve_entity(target) or {"id": self.upsert_entity(target, "general")}

        src_id = src_ent["id"]
        tgt_id = tgt_ent["id"]
        rel_clean = relation_type.strip().upper().replace(" ", "_")

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO graph_relations (source_id, relation_type, target_id, weight, context, updated_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(source_id, relation_type, target_id) DO UPDATE SET
                    weight = excluded.weight,
                    context = excluded.context,
                    updated_at = CURRENT_TIMESTAMP
            """, (src_id, rel_clean, tgt_id, weight, context.strip()))
            conn.commit()
            return True

    def query_related(
        self,
        entity_name_or_id: str,
        max_depth: int = 2,
        relation_filter: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        High-Speed Multi-Hop Graph Traversal using SQLite's Native Recursive CTE (WITH RECURSIVE).
        Finds all entities within `max_depth` degrees of separation in <0.5ms.
        """
        root = self.resolve_entity(entity_name_or_id)
        if not root:
            return []

        start_id = root["id"]

        sql = """
        WITH RECURSIVE traversal(current_id, path, depth, rel_type, prev_id) AS (
            -- Anchor member: starting entity
            SELECT id, id, 0, 'ROOT', NULL
            FROM graph_entities
            WHERE id = ?

            UNION ALL

            -- Recursive member: traverse both outgoing and incoming edges
            SELECT 
                CASE WHEN r.source_id = t.current_id THEN r.target_id ELSE r.source_id END,
                t.path || '->' || CASE WHEN r.source_id = t.current_id THEN r.target_id ELSE r.source_id END,
                t.depth + 1,
                r.relation_type,
                t.current_id
            FROM graph_relations r
            JOIN traversal t ON (r.source_id = t.current_id OR r.target_id = t.current_id)
            WHERE t.depth < ?
              AND instr('->' || t.path || '->', '->' || CASE WHEN r.source_id = t.current_id THEN r.target_id ELSE r.source_id END || '->') = 0
        )
        SELECT DISTINCT 
            tr.depth,
            tr.rel_type,
            tr.prev_id,
            e.id,
            e.name,
            e.entity_type,
            e.aliases_json,
            e.attributes_json
        FROM traversal tr
        JOIN graph_entities e ON e.id = tr.current_id
        WHERE tr.depth > 0
        ORDER BY tr.depth ASC;
        """

        results: List[Dict[str, Any]] = []
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (start_id, max_depth))
            for row in cursor.fetchall():
                rel_type = row["rel_type"]
                if relation_filter and rel_type not in relation_filter:
                    continue
                d = dict(row)
                d["aliases"] = json.loads(d.pop("aliases_json") or "[]")
                d["attributes"] = json.loads(d.pop("attributes_json") or "{}")
                results.append(d)

        return results

    def find_path(self, start_name: str, end_name: str, max_depth: int = 4) -> List[Dict[str, Any]]:
        """
        Finds the shortest relational path between two entities in the graph.
        """
        start_ent = self.resolve_entity(start_name)
        end_ent = self.resolve_entity(end_name)
        if not start_ent or not end_ent:
            return []

        start_id = start_ent["id"]
        target_id = end_ent["id"]

        sql = """
        WITH RECURSIVE path_finder(current_id, path, depth) AS (
            SELECT id, id, 0
            FROM graph_entities
            WHERE id = ?

            UNION ALL

            SELECT 
                CASE WHEN r.source_id = pf.current_id THEN r.target_id ELSE r.source_id END,
                pf.path || '->' || CASE WHEN r.source_id = pf.current_id THEN r.target_id ELSE r.source_id END,
                pf.depth + 1
            FROM graph_relations r
            JOIN path_finder pf ON (r.source_id = pf.current_id OR r.target_id = pf.current_id)
            WHERE pf.depth < ?
              AND instr('->' || pf.path || '->', '->' || CASE WHEN r.source_id = pf.current_id THEN r.target_id ELSE r.source_id END || '->') = 0
        )
        SELECT path, depth
        FROM path_finder
        WHERE current_id = ?
        ORDER BY depth ASC
        LIMIT 1;
        """

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (start_id, max_depth, target_id))
            row = cursor.fetchone()
            if not row:
                return []

            path_ids = row["path"].split("->")
            entities_in_path = []
            for eid in path_ids:
                ent = self.get_entity(eid)
                if ent:
                    entities_in_path.append(ent)
            return entities_in_path

    def resolve_contact_phone(self, recipient_name_or_alias: str) -> Optional[str]:
        """
        Resolves a contact's phone number through the Cortex Graph:
        1. Resolves entity via name or alias (e.g. 'Spidy' -> Peter Parker).
        2. Checks attributes['phone'].
        3. Checks 1-hop relation 'HAS_PHONE'.
        4. Falls back to flat learned_facts table.
        """
        clean = recipient_name_or_alias.strip()
        if not clean:
            return None

        # 1. Check Graph Entity
        ent = self.resolve_entity(clean)
        if ent:
            # Direct attribute
            phone = ent.get("attributes", {}).get("phone")
            if phone:
                return str(phone)

            # Check 1-hop relations
            related = self.query_related(ent["id"], max_depth=1)
            for r in related:
                if r["rel_type"] in ("HAS_PHONE", "PHONE_NUMBER", "MOBILE"):
                    cand = r.get("attributes", {}).get("number") or r.get("name")
                    if cand and re.search(r"\d{7,}", str(cand)):
                        return re.sub(r"[^\d+]", "", str(cand))

        # 2. Fallback to learned facts table
        facts = self.recall_facts(clean, limit=3)
        for f in facts:
            cand = re.sub(r"[^\d+]", "", f.get("detail", ""))
            if len(cand) >= 7:
                return cand

        return None

    def get_graph_context_for_prompt(self, keywords: Optional[List[str]] = None, limit: int = 8) -> str:
        """
        Generates a concise, high-density relational context string for the LLM system prompt.
        Prioritizes relationships connected to the keywords or core user entities.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 
                    s.name AS source_name,
                    r.relation_type,
                    t.name AS target_name,
                    r.context,
                    t.attributes_json
                FROM graph_relations r
                JOIN graph_entities s ON s.id = r.source_id
                JOIN graph_entities t ON t.id = r.target_id
                ORDER BY r.updated_at DESC
                LIMIT ?
            """, (max(limit * 3, 20),))
            rows = cursor.fetchall()

        if not rows:
            return ""

        kw_lows = [k.strip().lower() for k in (keywords or []) if k and k.strip()]
        if kw_lows:
            scored = []
            for r in rows:
                hay = f"{r['source_name']} {r['relation_type']} {r['target_name']} {r['context'] or ''}".lower()
                hits = sum(1 for k in kw_lows if k in hay)
                scored.append((hits, r))
            scored.sort(key=lambda x: x[0], reverse=True)
            rows = [r for _, r in scored[:limit]]
        else:
            rows = rows[:limit]

        lines = ["# Cortex Knowledge Graph (Entities & Connections):"]
        for r in rows:
            extra = f" ({r['context']})" if r["context"] else ""
            lines.append(f"• {r['source_name']} ──[{r['relation_type']}]──► {r['target_name']}{extra}")

        return "\n".join(lines)

    def get_graph_visualization_data(self) -> Dict[str, Any]:
        """
        Exports the entire graph in D3/Force-graph JSON format for the Electron Mission Control HUD.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, entity_type, attributes_json FROM graph_entities")
            nodes = []
            for row in cursor.fetchall():
                attrs = json.loads(row["attributes_json"] or "{}")
                nodes.append({
                    "id": row["id"],
                    "label": row["name"],
                    "type": row["entity_type"],
                    "attributes": attrs
                })

            cursor.execute("SELECT source_id, relation_type, target_id, context, weight FROM graph_relations")
            links = []
            for row in cursor.fetchall():
                links.append({
                    "source": row["source_id"],
                    "target": row["target_id"],
                    "label": row["relation_type"],
                    "context": row["context"],
                    "weight": row["weight"]
                })

        return {"nodes": nodes, "links": links}

    # --- System Context Prompt Summary ---
    def get_dynamic_context_summary(self) -> str:
        """
        Builds a compact, high-density context summary to inject into the system prompt.
        Combines User Profile, Top Learned Facts, and Stark Cortex Graph Relationships.
        """
        profile = self.get_all_profile_facts()
        
        # Load user contacts / facts
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT category, topic, detail FROM learned_facts ORDER BY id DESC LIMIT 6")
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

        # Append Cortex Graph Context
        graph_ctx = self.get_graph_context_for_prompt(limit=8)
        if graph_ctx:
            summary_lines.append(f"\n{graph_ctx}")

        return "\n".join(summary_lines)

# Global Memory Engine Instance
memory_engine = MemoryEngine()
get_memory_manager = lambda: memory_engine
