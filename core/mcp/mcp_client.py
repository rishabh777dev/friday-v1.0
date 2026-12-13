import json
import sys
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
        self.load_config()

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _ensure_lock(self, name: str) -> asyncio.Lock:
        if not hasattr(self, "_locks"):
            self._locks = {}
        if name not in self._locks:
            self._locks[name] = asyncio.Lock()
        return self._locks[name]

    async def _drain_stderr(self, name: str, proc: asyncio.subprocess.Process) -> None:
        if not proc.stderr:
            return
        try:
            while True:
                line = await proc.stderr.readline()
                if not line:
                    break
                msg = line.decode(errors="replace").strip()
                if msg:
                    logger.debug(f"[MCP:{name} stderr] {msg}")
        except Exception:
            pass

    def load_config(self) -> None:
        """Loads MCP servers config from disk."""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                self.servers = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load MCP servers config: {e}")

    async def _start_single_server(self, name: str, config: Dict[str, Any]) -> None:
        if name in self.processes and self.processes[name].returncode is None:
            return
        try:
            exec_cmd = sys.executable if config.get("command") in ["python", "python3", "python.exe"] else config["command"]
            proc = await asyncio.create_subprocess_exec(
                exec_cmd,
                *config["args"],
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            self.processes[name] = proc
            asyncio.create_task(self._drain_stderr(name, proc))
            logger.info(f"Started MCP server {name}")

            # Standard MCP initialize handshake + initialized notification
            init_req = {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "friday-agent", "version": "1.0.0"},
                },
            }
            proc.stdin.write(json.dumps(init_req).encode() + b"\n")
            await proc.stdin.drain()

            resp_line = await asyncio.wait_for(proc.stdout.readline(), timeout=8.0)
            logger.info(f"Initialized {name}: {resp_line.decode(errors='replace').strip()}")

            notif_req = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            proc.stdin.write(json.dumps(notif_req).encode() + b"\n")
            await proc.stdin.drain()

            # Fetch tools
            tools_req = {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list", "params": {}}
            proc.stdin.write(json.dumps(tools_req).encode() + b"\n")
            await proc.stdin.drain()

            resp_line = await asyncio.wait_for(proc.stdout.readline(), timeout=8.0)
            tools_data = json.loads(resp_line.decode(errors="replace").strip())

            if "result" in tools_data and "tools" in tools_data["result"]:
                for t in tools_data["result"]["tools"]:
                    def create_caller(server_name: str, tool_name: str):
                        async def caller(**kwargs):
                            return await self.call_mcp_tool(server_name, tool_name, kwargs)
                        return caller

                    tool_registry.register_tool(
                        name=f"{name}_{t['name']}",
                        func=create_caller(name, t["name"]),
                        description=t.get("description", ""),
                        parameters=t.get("inputSchema", {}),
                    )
        except Exception as e:
            logger.error(f"Failed to start server {name}: {type(e).__name__}: {e}")

    async def start_all_servers(self) -> None:
        """Starts all servers defined in the config concurrently and registers their tools."""
        self.load_config()
        if self.servers:
            await asyncio.gather(*(self._start_single_server(name, cfg) for name, cfg in self.servers.items()))

    async def stop_all_servers(self) -> None:
        """Stops all running MCP server subprocesses cleanly."""
        for name, proc in list(self.processes.items()):
            try:
                if proc.returncode is None:
                    proc.terminate()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=1.5)
                    except asyncio.TimeoutError:
                        proc.kill()
                logger.info(f"Stopped MCP server {name}")
            except Exception as e:
                logger.error(f"Error stopping server {name}: {e}")
        self.processes.clear()

    async def call_mcp_tool(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Calls a tool on a specific MCP server with serialized I/O lock."""
        proc = self.processes.get(server_name)
        if not proc or not proc.stdin or not proc.stdout or proc.returncode is not None:
            raise ValueError(f"Server '{server_name}' is not running properly.")

        lock = self._ensure_lock(server_name)
        async with lock:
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

            resp_line = await asyncio.wait_for(proc.stdout.readline(), timeout=5.0)
            result = json.loads(resp_line.decode(errors="replace").strip())
            return result.get("result", result.get("error"))

    async def add_server(self, name: str, command: str, args: list, description: str = "") -> str:
        """Dynamically registers, saves, and starts a new MCP server."""
        self.servers[name] = {
            "command": command,
            "args": args,
            "description": description
        }
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.servers, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save {self.config_path}: {e}")

        # Start server subprocess
        try:
            exec_cmd = (sys.executable if command in ['python', 'python3', 'python.exe'] else command)
            proc = await asyncio.create_subprocess_exec(
                exec_cmd, *args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            self.processes[name] = proc
            asyncio.create_task(self._drain_stderr(name, proc))

            # Standard MCP initialize + initialized notification
            init_req = {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "friday-agent", "version": "1.0.0"},
                },
            }
            proc.stdin.write(json.dumps(init_req).encode() + b"\n")
            await proc.stdin.drain()
            await asyncio.wait_for(proc.stdout.readline(), timeout=3.0)

            notif_req = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            proc.stdin.write(json.dumps(notif_req).encode() + b"\n")
            await proc.stdin.drain()
            
            # Fetch and register tools
            tools_req = {"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list", "params": {}}
            proc.stdin.write(json.dumps(tools_req).encode() + b"\n")
            await proc.stdin.drain()
            resp_line = await asyncio.wait_for(proc.stdout.readline(), timeout=3.0)
            tools_data = json.loads(resp_line.decode().strip())
            
            registered_count = 0
            if "result" in tools_data and "tools" in tools_data["result"]:
                for t in tools_data["result"]["tools"]:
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
                    registered_count += 1
            return f"Connected MCP server '{name}' and registered {registered_count} tool(s)."
        except Exception as e:
            logger.error(f"Failed to start new server {name}: {e}")
            return f"Failed to connect MCP server '{name}': {e}"

    def list_connected_servers(self) -> Dict[str, Any]:
        """Lists all configured and currently running MCP servers."""
        status = {}
        for name, conf in self.servers.items():
            is_running = name in self.processes and self.processes[name].returncode is None
            status[name] = {
                "running": is_running,
                "description": conf.get("description", ""),
                "command": conf.get("command", "")
            }
        return status

# Global instance
mcp_manager = MCPClientManager()

