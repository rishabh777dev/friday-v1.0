import json
import sys
import subprocess
import traceback

def handle_request(req):
    method = req.get("method")
    params = req.get("params", {})
    
    if method == "initialize":
        return {"protocolVersion": "2.0", "capabilities": {}, "serverInfo": {"name": "android_adb_server", "version": "1.0.0"}}
        
    elif method == "tools/list":
        return {
            "tools": [
                {
                    "name": "phone_get_battery",
                    "description": "Get phone battery status",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "phone_get_notifications",
                    "description": "Get phone notifications",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "phone_launch_app",
                    "description": "Launch an app by package name",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"pkg": {"type": "string"}},
                        "required": ["pkg"]
                    }
                },
                {
                    "name": "phone_tap",
                    "description": "Tap at coordinates (x, y) or tap a UI element by text/name/ID",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "x": {"type": "integer"},
                            "y": {"type": "integer"},
                            "element": {"type": "string", "description": "Name or text of element to tap"}
                        }
                    }
                },
                {
                    "name": "phone_type",
                    "description": "Type text",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"]
                    }
                },
                {
                    "name": "phone_take_screenshot",
                    "description": "Take screenshot and save",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                        "required": ["path"]
                    }
                }
            ]
        }
        
    elif method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})
        
        try:
            # Check for adb devices using auto-detected adb executable
            try:
                from skills.hardware.phone_bridge import _find_adb_executable
                adb_bin = _find_adb_executable() or "adb"
            except Exception:
                adb_bin = "adb"

            devices = subprocess.run([adb_bin, "devices"], capture_output=True, text=True)
            if "device\n" not in devices.stdout and "\tdevice" not in devices.stdout:
                return {"result": {"error": "No Android device connected via ADB. Please enable USB Debugging or Wireless ADB on port 5555."}}
                
            if tool_name == "phone_get_battery":
                res = subprocess.run([adb_bin, "shell", "dumpsys", "battery"], capture_output=True, text=True)
                return {"result": {"output": res.stdout}}
            elif tool_name == "phone_get_notifications":
                res = subprocess.run([adb_bin, "shell", "dumpsys", "notification", "--noredact"], capture_output=True, text=True)
                return {"result": {"output": res.stdout[:2000] + "...(truncated)" if len(res.stdout)>2000 else res.stdout}}
            elif tool_name == "phone_launch_app":
                pkg = args.get("pkg")
                res = subprocess.run([adb_bin, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"], capture_output=True, text=True)
                return {"result": {"output": res.stdout}}
            elif tool_name == "phone_tap":
                element = args.get("element")
                if element:
                    from skills.hardware.phone_bridge import phone_tap_semantic
                    out = phone_tap_semantic(element)
                    return {"result": {"output": out}}
                x, y = args.get("x"), args.get("y")
                subprocess.run([adb_bin, "shell", "input", "tap", str(x), str(y)])
                return {"result": {"output": f"Tapped {x}, {y}"}}
            elif tool_name == "phone_type":
                text = args.get("text")
                subprocess.run([adb_bin, "shell", "input", "text", text])
                return {"result": {"output": f"Typed '{text}'"}}
            elif tool_name == "phone_take_screenshot":
                path = args.get("path")
                with open(path, "wb") as f:
                    subprocess.run([adb_bin, "exec-out", "screencap", "-p"], stdout=f)
                return {"result": {"output": f"Saved screenshot to {path}"}}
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
