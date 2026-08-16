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
    Categories: 'contact', 'preference', 'project', 'habit', 'personal'.
    Examples:
      - category="contact", topic="spidy", detail="spidy77@gmail.com"
      - category="preference", topic="music", detail="Loves Interstellar soundtrack when coding"
    """
    try:
        res = memory_engine.remember_fact(category, topic, detail)
        log.info(f"[Memory] {res}")
        return res
    except Exception as e:
        log.error(f"[Memory] Failed to remember: {e}")
        return f"Failed to save detail to memory: {e}"

@function_tool()
async def recall_memory(context: RunContext, query: str) -> str:
    """
    Search your persistent memory database for saved contacts, preferences, project details, or facts about Rishabh.
    """
    try:
        facts = memory_engine.recall_facts(query, limit=5)
        if not facts:
            return f"No specific memory found matching '{query}'."
        
        result_lines = [f"Found {len(facts)} memory entries:"]
        for f in facts:
            result_lines.append(f"- [{f['category']}] {f['topic']}: {f['detail']}")
        return "\n".join(result_lines)
    except Exception as e:
        return f"Error recalling memory: {e}"

@function_tool()
async def diagnose_system_status(context: RunContext) -> str:
    """
    Run self-diagnostics to check system health, network, database integrity, credentials status, and error logs.
    """
    try:
        diag = reflexion_engine.run_system_diagnostics()
        return f"Diagnostics Report:\n- Status: {diag['status']}\n- Network: {diag['checks']['network']}\n- Database: {diag['checks']['memory_database']}\n- Recent Tool Failures: {diag['checks']['recent_tool_failures']}"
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
