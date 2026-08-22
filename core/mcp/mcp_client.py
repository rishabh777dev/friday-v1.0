import json
import asyncio
import logging
from typing import Dict, Any, Optional
from core.mcp.tool_registry import tool_registry

logger = logging.getLogger(__name__)

class MCPClientManager:
    """Manages MCP server subprocesses and JSON-RPC communication."""
    
    def __init__(self, config_path: str = "d:\\Friday_v1\\mcp_servers.json"):
        self.config_path = config_path
        self.servers: Dict[str, Any] = {}
        self.processes: Dict[str, asyncio.subprocess.Process] = {}
        self._request_id = 0

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    async def start_all_servers(self) -> None:
        """Starts all servers defined in the config and registers their tools."""
        try:
            with open(self.config_path, "r") as f:
                self.servers = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load MCP servers config: {e}")
            return

        for name, config in self.servers.items():
            try:
                proc = await asyncio.create_subprocess_exec(
                    config["command"], *config["args"],
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                self.processes[name] = proc
                logger.info(f"Started MCP server {name}")
                
                # Send initialize
                init_req = {"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize", "params": {}}
                proc.stdin.write(json.dumps(init_req).encode() + b"\n")
                await proc.stdin.drain()
                
                resp_line = await proc.stdout.readline()
                logger.info(f"Initialized {name}: {resp_line.decode().strip()}")
                
                # Fetch tools
                tools_req = {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list", "params": {}}
                proc.stdin.write(json.dumps(tools_req).encode() + b"\n")
                await proc.stdin.drain()
                
                resp_line = await proc.stdout.readline()
                tools_data = json.loads(resp_line.decode().strip())
                
                if "result" in tools_data and "tools" in tools_data["result"]:
                    for t in tools_data["result"]["tools"]:
                        # Register in tool registry
                        def create_caller(server_name: str, tool_name: str):
                            async def caller(**kwargs):
                                return await self.call_mcp_tool(server_name, tool_name, kwargs)
                            return caller
                        
                        tool_registry.register_tool(
                            name=f"{name}_{t['name']}",
                            func=create_caller(name, t['name']),
                            description=t.get("description", ""),
                            parameters=t.get("inputSchema", {})
                        )
            except Exception as e:
                logger.error(f"Failed to start server {name}: {e}")

    async def stop_all_servers(self) -> None:
        """Stops all running MCP server subprocesses."""
        for name, proc in self.processes.items():
            try:
                proc.terminate()
                logger.info(f"Stopped MCP server {name}")
            except Exception as e:
                logger.error(f"Error stopping server {name}: {e}")
        self.processes.clear()

    async def call_mcp_tool(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Calls a tool on a specific MCP server."""
        proc = self.processes.get(server_name)
        if not proc or not proc.stdin or not proc.stdout:
            raise ValueError(f"Server '{server_name}' is not running properly.")
        
        req = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments
            }
        }
        proc.stdin.write(json.dumps(req).encode() + b"\n")
        await proc.stdin.drain()
        
        resp_line = await proc.stdout.readline()
        result = json.loads(resp_line.decode().strip())
        return result.get("result", result.get("error"))

# Global instance
mcp_manager = MCPClientManager()
