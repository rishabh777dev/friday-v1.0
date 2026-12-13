import asyncio
import logging
import json
from livekit.agents import function_tool, RunContext
from core.memory.memory_manager import memory_engine
from core.reflexion.reflexion_engine import reflexion_engine

log = logging.getLogger(__name__)

@function_tool()
async def remember_user_detail(context: RunContext, category: str, topic: str, detail: str) -> str:
    """
    Save a new fact, preference, contact, or piece of knowledge about Rishabh/Rishi to permanent memory.
    Categories: 'contact', 'preference', 'project', 'habit', 'personal', 'link'.
    Examples:
      - category="contact", topic="spidy", detail="9876543210"
      - category="link", topic="Ayush", detail="works on Project Friday"
      - category="preference", topic="music", detail="Loves Interstellar soundtrack when coding"
    """
    try:
        cat_clean = category.strip().lower()
        if cat_clean in ("link", "relation", "graph"):
            # Format: topic="Source", detail="RELATION_TYPE -> Target" or "RELATION Target"
            parts = detail.split("->") if "->" in detail else detail.split(" to ")
            if len(parts) == 2:
                rel = parts[0].strip()
                tgt = parts[1].strip()
                memory_engine.link_entities(topic, rel, tgt)
                return f"🕸️ Linked in Cortex Graph: {topic} ──[{rel}]──► {tgt}"
            else:
                memory_engine.link_entities("Rishi", "ASSOCIATED_WITH", topic, context=detail)
                return f"🕸️ Linked in Cortex Graph: Rishi ──[ASSOCIATED_WITH]──► {topic} ({detail})"

        res = memory_engine.remember_fact(category, topic, detail)
        log.info(f"[Memory] {res}")
        return res
    except Exception as e:
        log.error(f"[Memory] Failed to remember: {e}")
        return f"Failed to save detail to memory: {e}"

@function_tool()
async def recall_memory(context: RunContext, query: str) -> str:
    """
    Search your persistent memory database and Cortex Graph for saved contacts, preferences, relationships, or facts about Rishabh.
    """
    try:
        facts = memory_engine.recall_facts(query, limit=5)
        
        # Also query the Stark Cortex Graph for relational connections
        graph_ent = memory_engine.resolve_entity(query)
        related_entities = []
        if graph_ent:
            related_entities = memory_engine.query_related(graph_ent["id"], max_depth=2)

        if not facts and not related_entities:
            return f"No specific memory found matching '{query}'."
        
        result_lines = []
        if facts:
            result_lines.append(f"Found {len(facts)} memory facts:")
            for f in facts:
                result_lines.append(f"• [{f['category']}] {f['topic']}: {f['detail']}")

        if related_entities:
            result_lines.append(f"\nCortex Graph Connections for '{graph_ent['name']}':")
            for r in related_entities[:5]:
                extra = f" (Attrs: {r['attributes']})" if r['attributes'] else ""
                result_lines.append(f"• ──[{r['rel_type']}]──► {r['name']} [{r['entity_type']}]{extra}")

        return "\n".join(result_lines)
    except Exception as e:
        return f"Error recalling memory: {e}"

@function_tool()
async def diagnose_system_status(context: RunContext) -> str:
    """
    Run self-diagnostics to check system health, network, database integrity, credentials status, and error logs.
    """
    try:
        diag = await asyncio.to_thread(reflexion_engine.run_system_diagnostics)
        err_notes = ""
        recent = diag["checks"].get("recent_errors") or []
        if recent:
            err_notes = "\n- Recent Errors: " + "; ".join(
                f"{r.get('tool_name')}: {str(r.get('error_message') or '')[:80]}" for r in recent
            )
        return (
            f"Diagnostics Report:\n"
            f"- Status: {diag['status']}\n"
            f"- Network: {diag['checks']['network']}\n"
            f"- Database: {diag['checks']['memory_database']}\n"
            f"- Recent Tool Failures: {diag['checks']['recent_tool_failures']}{err_notes}"
        )
    except Exception as e:
        return f"Diagnostics failed: {e}"

@function_tool()
async def record_learned_lesson(context: RunContext, task_domain: str, problem: str, solution: str) -> str:
    """
    Record a self-improving lesson learned from an execution mistake or workaround.
    Example: task_domain="spotify", problem="Active device not found", solution="Launched desktop app via protocol and sent media key"
    """
    try:
        res = reflexion_engine.record_lesson(task_domain, problem, solution)
        return res
    except Exception as e:
        return f"Failed to record lesson: {e}"
