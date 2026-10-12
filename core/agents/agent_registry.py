import uuid
import asyncio
import logging
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

class SubAgentRegistry:
    """Registry to track background sub-agents and their tasks."""
    
    def __init__(self):
        self._tasks: Dict[str, Dict[str, Any]] = {}
        
    def spawn_agent(self, agent_type: str, task_prompt: str, agent_func) -> str:
        """Spawns an agent in the background to handle a task."""
        task_id = str(uuid.uuid4())
        
        self._tasks[task_id] = {
            "type": agent_type,
            "prompt": task_prompt,
            "status": "pending",
            "result": None,
            "task_obj": None
        }
        
        async def wrapper():
            self._tasks[task_id]["status"] = "running"
            try:
                result = await agent_func(task_prompt)
                self._tasks[task_id]["result"] = result
                self._tasks[task_id]["status"] = "completed"
            except Exception as e:
                logger.error(f"Agent task {task_id} failed: {e}")
                self._tasks[task_id]["result"] = str(e)
                self._tasks[task_id]["status"] = "failed"
                
        task = asyncio.create_task(wrapper())
        self._tasks[task_id]["task_obj"] = task
        logger.info(f"Spawned agent task {task_id} of type {agent_type}")
        
        return task_id

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Gets the current status and result of a task."""
        task_info = self._tasks.get(task_id)
        if not task_info:
            return None
            
        return {
            "id": task_id,
            "type": task_info["type"],
            "status": task_info["status"],
            "result": task_info["result"]
        }

    def list_active_tasks(self) -> List[Dict[str, Any]]:
        """Lists all tasks that are pending or running."""
        return [
            {"id": tid, "type": t["type"], "status": t["status"]}
            for tid, t in self._tasks.items() if t["status"] in ("pending", "running")
        ]

    def cancel_task(self, task_id: str) -> bool:
        """Cancels a running or pending task."""
        task_info = self._tasks.get(task_id)
        if not task_info:
            return False
            
        if task_info["status"] in ("pending", "running"):
            task_info["task_obj"].cancel()
            task_info["status"] = "failed"
            task_info["result"] = "Cancelled by user"
            logger.info(f"Cancelled agent task {task_id}")
            return True
            
        return False

# Global instance
agent_registry = SubAgentRegistry()
subagent_registry = agent_registry
