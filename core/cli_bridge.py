import asyncio
import time
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class CLIBridge:
    """Bridge for running command line tools asynchronously."""
    
    async def run_command_async(self, command: str, cwd: Optional[str] = None, timeout: int = 120) -> Dict[str, Any]:
        """Runs a command asynchronously and captures its output."""
        start_time = time.time()
        
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd
            )
            
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            
            duration_ms = int((time.time() - start_time) * 1000)
            
            return {
                "exit_code": proc.returncode,
                "stdout": stdout.decode(errors="replace") if stdout else "",
                "stderr": stderr.decode(errors="replace") if stderr else "",
                "duration_ms": duration_ms
            }
        except asyncio.TimeoutError:
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": "Command timed out",
                "duration_ms": timeout * 1000
            }
        except Exception as e:
            return {
                "exit_code": -1,
                "stdout": "",
                "stderr": str(e),
                "duration_ms": int((time.time() - start_time) * 1000)
            }

# Global instance
cli_bridge = CLIBridge()
