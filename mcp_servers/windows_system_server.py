import json
import sys
import psutil

def handle_request(req):
    method = req.get("method")
    params = req.get("params", {})
    
    if method == "initialize":
        return {"protocolVersion": "2.0", "capabilities": {}, "serverInfo": {"name": "windows_system_server", "version": "1.0.0"}}
        
    elif method == "tools/list":
        return {
            "tools": [
                {
                    "name": "system_vitals",
                    "description": "Get CPU, RAM, Disk vitals",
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
                    "description": "Kill process by PID",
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
        args = params.get("arguments", {})
        
        try:
            if tool_name == "system_vitals":
                return {"result": {
                    "cpu_percent": psutil.cpu_percent(interval=0.5),
                    "memory_percent": psutil.virtual_memory().percent,
                    "disk_percent": psutil.disk_usage('/').percent
                }}
            elif tool_name == "list_top_processes":
                n = args.get("n", 5)
                procs = []
                for p in psutil.process_iter(['pid', 'name', 'memory_info']):
                    try:
                        procs.append(p.info)
                    except psutil.NoSuchProcess:
                        pass
                procs = sorted(procs, key=lambda p: p['memory_info'].rss if p['memory_info'] else 0, reverse=True)[:n]
                return {"result": {"processes": [{"pid": p['pid'], "name": p['name'], "mem_mb": p['memory_info'].rss / (1024*1024)} for p in procs]}}
            elif tool_name == "kill_process_by_pid":
                pid = args.get("pid")
                p = psutil.Process(pid)
                p.terminate()
                return {"result": {"status": f"Terminated process {pid}"}}
            else:
                return {"error": {"code": -32601, "message": "Method not found"}}
                
        except Exception as e:
            return {"error": {"code": -32000, "message": str(e)}}

def main():
    while True:
        try:
            line = sys.stdin.readline()
            if not line:
                break
            req = json.loads(line)
            res = handle_request(req)
            if res:
                response = {"jsonrpc": "2.0", "id": req.get("id")}
                if "error" in res and "code" in res["error"]:
                    response["error"] = res["error"]
                else:
                    response["result"] = res
                sys.stdout.write(json.dumps(response) + "\\n")
                sys.stdout.flush()
        except Exception:
            pass

if __name__ == "__main__":
    main()
