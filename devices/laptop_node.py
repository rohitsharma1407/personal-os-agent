from agent.diagnostics import run_full_diagnosis
from system import verifier
from system.hardware import get_hardware_info

READ_ONLY_CAPABILITIES = {"system_diagnosis", "cpu_status", "ram_status",
                          "storage_status", "network_status", "top_processes"}

SAFE_ACTIONS = {"open_task_manager", "open_storage_settings", "open_network_settings"}


def get_system_diagnosis():
    data, analysis = run_full_diagnosis()
    return {"success": True, "data": data, "analysis": analysis}


def get_hardware():
    return {"success": True, "hardware": get_hardware_info()}


def execute_safe_action(action_id, permission_key=None, device_id=None):
    if action_id not in SAFE_ACTIONS:
        return {
            "success": False,
            "verified": False,
            "message": f"Laptop action '{action_id}' is not allowlisted.",
        }
    from agent.device_dispatch import dispatch_device_action
    result = dispatch_device_action(action_id, device_id=device_id, permission_key=permission_key)
    result["verified"] = False
    result["status"] = (
        "verification_failed" if result.get("success") else "failed"
    )
    if result.get("success"):
        result["message"] = (
            result.get("message", "")
            + " Launch request accepted, but completion was not verified."
        ).strip()
    return result


def verify_system():
    return verifier.verify_system()


def verify_task():
    return verify_system()
