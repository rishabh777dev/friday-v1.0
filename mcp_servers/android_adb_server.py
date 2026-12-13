import json
import os
import sys
import subprocess
import traceback

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def _run_adb(cmd_args, **kwargs):
    return subprocess.run(
        cmd_args,
        timeout=kwargs.pop("timeout", 12),
        creationflags=_NO_WINDOW,
        **kwargs,
    )

def handle_request(req):
    method = req.get("method")
    params = req.get("params", {}) or {}

    if method == "initialize":
        return {"protocolVersion": "2.0", "capabilities": {}, "serverInfo": {"name": "android_adb_server", "version": "1.0.0"}}

    elif method == "notifications/initialized":
        return None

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
                    "description": "Launch an app by package name or app name",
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
        args = params.get("arguments", {}) or {}

        try:
            try:
                from skills.hardware.phone_bridge import _find_adb_executable
                adb_bin = _find_adb_executable() or "adb"
            except Exception:
                adb_bin = "adb"

            devices = _run_adb([adb_bin, "devices"], capture_output=True, text=True)
            if "device\n" not in devices.stdout and "\tdevice" not in devices.stdout:
                return {"result": {"error": "No Android device connected via ADB. Please enable USB Debugging or Wireless ADB on port 5555."}}

            if tool_name == "phone_get_battery":
                res = _run_adb([adb_bin, "shell", "dumpsys", "battery"], capture_output=True, text=True)
                return {"result": {"output": res.stdout}}
            elif tool_name == "phone_get_notifications":
                try:
                    from skills.hardware.phone_bridge import phone_get_notifications
                    return {"result": {"output": phone_get_notifications()}}
                except Exception:
                    res = _run_adb([adb_bin, "shell", "dumpsys", "notification", "--noredact"], capture_output=True, text=True)
                    return {"result": {"output": res.stdout[:2000] + "...(truncated)" if len(res.stdout) > 2000 else res.stdout}}
            elif tool_name == "phone_launch_app":
                pkg = args.get("pkg", "")
                try:
                    from skills.hardware.phone_bridge import phone_launch_app
                    return {"result": {"output": phone_launch_app(pkg)}}
                except Exception:
                    res = _run_adb([adb_bin, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"], capture_output=True, text=True)
                    return {"result": {"output": res.stdout}}
            elif tool_name == "phone_tap":
                element = args.get("element")
                if element:
                    from skills.hardware.phone_bridge import phone_tap_semantic
                    return {"result": {"output": phone_tap_semantic(element)}}
                x, y = args.get("x"), args.get("y")
                _run_adb([adb_bin, "shell", "input", "tap", str(x), str(y)])
                return {"result": {"output": f"Tapped {x}, {y}"}}
            elif tool_name == "phone_type":
                text = args.get("text", "")
                try:
                    from skills.hardware.phone_bridge import phone_type
                    return {"result": {"output": phone_type(text)}}
                except Exception:
                    escaped = text.replace("\\", "\\\\").replace(" ", "%s").replace('"', '\\"').replace("&", "\\&")
                    _run_adb([adb_bin, "shell", "input", "text", escaped])
                    return {"result": {"output": f"Typed '{text}'"}}
            elif tool_name == "phone_take_screenshot":
                path = args.get("path")
                with open(path, "wb") as f:
                    _run_adb([adb_bin, "exec-out", "screencap", "-p"], stdout=f, timeout=15)
                return {"result": {"output": f"Saved screenshot to {path}"}}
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
                err_resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32700, "message": str(e)}}
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
            except Exception:
                pass

if __name__ == "__main__":
    main()
