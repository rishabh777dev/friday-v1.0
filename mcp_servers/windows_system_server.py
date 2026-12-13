import json
import os
import sys
import psutil

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

try:
    from core.guardrails.safety_engine import FORBIDDEN_PROCESSES
except Exception:
    FORBIDDEN_PROCESSES = {
        "explorer.exe", "explorer", "dwm.exe", "dwm", "csrss.exe",
        "smss.exe", "services.exe", "lsass.exe", "winlogon.exe", "system",
    }

def handle_request(req):
    method = req.get("method")
    params = req.get("params", {}) or {}

    if method == "initialize":
        return {"protocolVersion": "2.0", "capabilities": {}, "serverInfo": {"name": "windows_system_server", "version": "1.0.0"}}

    elif method == "notifications/initialized":
        return None

    elif method == "tools/list":
        return {
            "tools": [
                {
                    "name": "system_vitals",
                    "description": "Get CPU, RAM, and Windows Drive Disk vitals",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "list_top_processes",
                    "description": "List top N processes by memory",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"n": {"type": "integer"}},
                        "required": ["n"]
                    }
                },
                {
                    "name": "kill_process_by_pid",
                    "description": "Kill non-critical user process by PID",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"pid": {"type": "integer"}},
                        "required": ["pid"]
                    }
                }
            ]
        }

    elif method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {}) or {}

        try:
            if tool_name == "system_vitals":
                sys_drive = os.environ.get("SystemDrive", "C:") + "\\"
                disk_pct = psutil.disk_usage(sys_drive).percent
                return {"result": {
                    "cpu_percent": psutil.cpu_percent(interval=0.4),
                    "memory_percent": psutil.virtual_memory().percent,
                    "disk_percent": disk_pct,
                    "drive": sys_drive,
                }}
            elif tool_name == "list_top_processes":
                n = max(1, min(int(args.get("n", 5)), 30))
                procs = []
                for p in psutil.process_iter(["pid", "name", "memory_info"]):
                    try:
                        procs.append(p.info)
                    except psutil.NoSuchProcess:
                        pass
                procs = sorted(procs, key=lambda p: p["memory_info"].rss if p["memory_info"] else 0, reverse=True)[:n]
                return {"result": {"processes": [{"pid": p["pid"], "name": p["name"], "mem_mb": round(p["memory_info"].rss / (1024 * 1024), 1)} for p in procs]}}
            elif tool_name == "kill_process_by_pid":
                pid = int(args.get("pid"))
                p = psutil.Process(pid)
                pname = (p.name() or "").lower()
                if pid <= 4 or pname in FORBIDDEN_PROCESSES or pname.replace(".exe", "") in FORBIDDEN_PROCESSES:
                    return {"error": {"code": -32001, "message": f"Blocked termination of protected OS process '{pname}' (PID {pid})."}}
                p.terminate()
                return {"result": {"status": f"Terminated process {pname} ({pid})"}}
            else:
                return {"error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}}

        except Exception as e:
            return {"error": {"code": -32000, "message": str(e)}}

    if req.get("id") is not None:
        return {"error": {"code": -32601, "message": f"Method not found: {method}"}}
    return None

def main():
    while True:
        req = None
        try:
            line = sys.stdin.readline()
            if not line:
                break
            req = json.loads(line)
            res = handle_request(req)
            if res is not None and req.get("id") is not None:
                response = {"jsonrpc": "2.0", "id": req.get("id")}
                if "error" in res and "code" in res["error"]:
                    response["error"] = res["error"]
                else:
                    response["result"] = res
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        except Exception as e:
            try:
                req_id = req.get("id") if isinstance(req, dict) else None
                if req_id is not None or req is None:
                    err_resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32700, "message": str(e)}}
                    sys.stdout.write(json.dumps(err_resp) + "\n")
                    sys.stdout.flush()
            except Exception:
                pass

if __name__ == "__main__":
    main()
