import json
import inspect
import logging
import os
from datetime import datetime

from agent.diagnostics import (
    run_full_diagnosis,
    analyze_ram,
    analyze_cpu,
    analyze_storage,
    analyze_network,
    analyze_processes,
)
from agent.device_dispatch import dispatch_device_action
from agent.device_selector import select_device
from devices.phone_node import (
    get_connected_devices,
    get_device_info,
    get_battery_info,
    get_storage_info as _phone_storage,
)
from devices.laptop_node import get_system_diagnosis as _laptop_diagnosis
from devices.device_registry import list_devices
from planner.task_planner import run_phone_task
from memory.shared_memory import get_recent_tasks
from agent.tool_schema import validate_arguments, TOOL_METADATA

_LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
os.makedirs(_LOG_DIR, exist_ok=True)
_audit_log = logging.getLogger("tool_audit")
if not _audit_log.handlers:
    _handler = logging.FileHandler(
        os.path.join(_LOG_DIR, "tool_audit.log"), encoding="utf-8"
    )
    _handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    _audit_log.addHandler(_handler)
    try:
        if os.name == "posix":
            os.chmod(_handler.baseFilename, 0o600)
    except OSError:
        pass
    _audit_log.setLevel(logging.INFO)


def _log(tool_name, arguments, success, error=None):
    safe_arguments = dict(arguments)
    if "search_text" in safe_arguments:
        safe_arguments["search_text"] = "[REDACTED]"
    _audit_log.info(
        "tool=%s args=%s success=%s%s",
        tool_name,
        json.dumps(safe_arguments, default=str),
        success,
        f" error={error}" if error else "",
    )


# ── tool implementations ──────────────────────────────────────────────────────

def _dispatch_with_selection(action_id, device_id=None, **kwargs):
    """Resolve the target device via the capability-based selector before
    handing off to dispatch_device_action. The selector only narrows down
    *which* device is eligible; dispatch_device_action still independently
    re-validates capability/pairing/mode before executing anything."""
    selection = select_device(action_id, device_id=device_id)
    if not selection["success"]:
        return selection
    return dispatch_device_action(action_id, device_id=selection["device_id"], **kwargs)


def get_system_diagnosis():
    _, analysis = run_full_diagnosis()
    return {"success": True, "analysis": analysis}


def get_ram_status():
    perf = analyze_ram()
    return {"success": True, "RAM Usage %": perf.get("RAM Usage %"),
            "RAM Used GB": perf.get("RAM Used GB"),
            "RAM Available GB": perf.get("RAM Available GB")}


def get_cpu_status():
    perf = analyze_cpu()
    return {"success": True, "CPU Usage %": perf.get("CPU Usage %")}


def get_storage_status():
    return {"success": True, "storage": analyze_storage()}


def get_network_status():
    return {"success": True, "network": analyze_network()}


def get_top_processes():
    return {"success": True, "processes": analyze_processes()}


def open_task_manager(device_id=None):
    return _dispatch_with_selection("open_task_manager", device_id=device_id)


def get_laptop_info():
    result = _laptop_diagnosis()
    hardware = result.get("data", {}).get("hardware", {})
    return {
        "success": True,
        "device": "laptop",
        "hardware": hardware,
    }


def get_phone_devices():
    result = get_connected_devices()
    # Refresh registry status based on live ADB query
    from devices.device_registry import update_device
    status = result.get("status", "unknown")
    try:
        update_device("phone", status=status)
    except (KeyError, ValueError):
        pass
    return {"success": bool(result.get("connected")), **result}


def get_phone_info():
    result = get_device_info()
    if result.get("success"):
        from devices.device_registry import update_device
        try:
            update_device("phone", status="online",
                          metadata={"model": result.get("model"),
                                    "android_version": result.get("android_version"),
                                    "manufacturer": result.get("manufacturer")})
        except (KeyError, ValueError):
            pass
    return result


def get_phone_battery():
    result = get_battery_info()
    if result.get("success"):
        from devices.device_registry import update_device
        try:
            update_device("phone", status="online")
        except (KeyError, ValueError):
            pass
    return result


def get_phone_storage():
    return _phone_storage()


def open_phone_app(app_name, search_text=None):
    return run_phone_task(app_name, search_text)


def open_laptop_app(app_name, device_id=None):
    return _dispatch_with_selection("open_laptop_app", device_id=device_id, app_name=app_name)


def _list_devices():
    return {"success": True, "devices": list_devices()}


def get_task_history(limit=None):
    n = 10
    if limit is not None:
        try:
            n = int(limit)
        except (ValueError, TypeError):
            return {"success": False, "error": "limit must be a number."}
        if not (1 <= n <= 50):
            return {"success": False, "error": "limit must be between 1 and 50."}
    tasks = get_recent_tasks(n)
    return {"success": True, "count": len(tasks), "tasks": tasks}


def open_storage_settings(device_id=None):
    return _dispatch_with_selection("open_storage_settings", device_id=device_id)


def open_network_settings(device_id=None):
    return _dispatch_with_selection("open_network_settings", device_id=device_id)


def agent_health_check(device_id=None):
    return _dispatch_with_selection("agent_health_check", device_id=device_id)


def compare_storage():
    """Collect laptop and phone storage and return a unified comparison."""
    from system.storage import get_storage_info as _laptop_storage
    laptop_drives = _laptop_storage()
    phone_result = _phone_storage()

    laptop_summary = [
        {
            "drive": d.get("drive"),
            "total_gb": d.get("total_gb"),
            "used_gb": d.get("used_gb"),
            "free_gb": d.get("free_gb"),
            "use_percent": d.get("usage_percent"),
        }
        for d in laptop_drives
    ]

    phone_summary = None
    phone_error = None
    if phone_result.get("success"):
        phone_summary = phone_result.get("storage", [])
    else:
        phone_error = phone_result.get("message", "Phone storage unavailable.")

    return {
        "success": True,
        "laptop": laptop_summary,
        "phone": phone_summary,
        "phone_error": phone_error,
    }


# ── dispatch table ────────────────────────────────────────────────────────────

TOOL_FUNCTIONS = {
    "get_system_diagnosis": get_system_diagnosis,
    "get_ram_status":       get_ram_status,
    "get_cpu_status":       get_cpu_status,
    "get_storage_status":   get_storage_status,
    "get_network_status":   get_network_status,
    "get_top_processes":    get_top_processes,
    "open_task_manager":    open_task_manager,
    "get_laptop_info":      get_laptop_info,
    "get_phone_devices":    get_phone_devices,
    "get_phone_info":       get_phone_info,
    "get_phone_battery":    get_phone_battery,
    "get_phone_storage":    get_phone_storage,
    "open_phone_app":       open_phone_app,
    "open_laptop_app":      open_laptop_app,
    "compare_storage":          compare_storage,
    "list_devices":             _list_devices,
    "get_task_history":         get_task_history,
    "open_storage_settings":    open_storage_settings,
    "open_network_settings":    open_network_settings,
    "agent_health_check":       agent_health_check,
}


def execute_tool(tool_name, arguments=None):
    arguments = arguments or {}

    # 1. Allowlist check
    function = TOOL_FUNCTIONS.get(tool_name)
    if not function:
        _log(tool_name, arguments, False, "not allowed")
        return {"success": False, "error": f"Tool '{tool_name}' is not allowed."}

    # 2. Schema validation
    try:
        validate_arguments(tool_name, arguments)
    except ValueError as err:
        _log(tool_name, arguments, False, str(err))
        return {"success": False, "error": str(err)}

    # 3. Execute
    try:
        params = inspect.signature(function).parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            call_args = arguments
        else:
            call_args = {k: v for k, v in arguments.items() if k in params}

        result = function(**call_args)
        if not isinstance(result, dict):
            error = "Tool returned a malformed result; expected an object."
            _log(tool_name, arguments, False, error)
            return {"success": False, "error": error}
        if result.get("success") is not True:
            error = result.get("error") or result.get("message") or "Tool reported failure."
            _log(tool_name, arguments, False, error)
            return {"success": False, "result": result, "error": error}
        _log(tool_name, arguments, True)
        return {"success": True, "result": result}

    except Exception as error:
        _log(tool_name, arguments, False, str(error))
        return {"success": False, "error": str(error)}


def serialize_tool_result(result):
    try:
        return json.dumps(result, default=str)
    except Exception:
        return json.dumps({"success": False, "error": "Unable to serialize tool result."})
