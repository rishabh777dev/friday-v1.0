from typing import Any, Callable, Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class ToolRegistry:
    """Registry for managing available tools, both local and MCP-provided."""
    
    def __init__(self):
        self._tools: Dict[str, Dict[str, Any]] = {}
        
    def register_tool(self, name: str, func: Callable, description: str, parameters: Dict[str, Any]) -> None:
        """Register a new tool."""
        self._tools[name] = {
            "func": func,
            "description": description,
            "parameters": parameters
        }
        logger.info(f"Registered tool: {name}")

    def get_tool(self, name: str) -> Optional[Dict[str, Any]]:
        """Get a tool's details by name."""
        return self._tools.get(name)

    def list_tools(self) -> List[Dict[str, Any]]:
        """List all registered tools."""
        return [
            {
                "name": name, 
                "description": t["description"], 
                "parameters": t["parameters"]
            } 
            for name, t in self._tools.items()
        ]

    def call_tool(self, name: str, **kwargs) -> Any:
        """Call a registered tool with the given arguments."""
        if name not in self._tools:
            raise ValueError(f"Tool '{name}' not found in registry.")
        return self._tools[name]["func"](**kwargs)

# Global instance
tool_registry = ToolRegistry()
