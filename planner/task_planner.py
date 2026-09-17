from agent.device_selector import select_device
from devices.device_registry import get_device, update_device
from devices.phone_node import (
    get_connected_devices,
    is_known_app,
    open_app,
    send_text,
    verify_app_open,
)
from memory.shared_memory import update_device_state, record_task
from security.permissions import build_permission_key, request_confirmation


def run_phone_task(app_name, search_text=None, device_id=None):
    instruction = f"Open {app_name} on phone"
    if search_text:
        instruction += f" and search '{search_text}'"

    # Capability-based device selection: picks/validates *which* android
    # device is eligible for 'open_app' (registered, advertises the
    # capability, lists the action as supported). It does not replace any
    # check below - ADB liveness, the KNOWN_APPS allowlist, and the
    # permission confirmation gate all still run exactly as before.
    selection = select_device("open_app", device_id=device_id)
    if not selection["success"]:
        record_task(device_id or "phone", instruction, selection)
        return selection
    resolved_device_id = selection["device_id"]

    status = get_connected_devices()
    update_device(
        resolved_device_id,
        status=status.get("status", "unknown"),
        metadata={"adb_devices": status.get("devices", [])},
    )
    update_device_state(resolved_device_id, status)

    if not status["connected"]:
        result = {
            "success": False,
            "status": "failed",
            "message": status.get("error") or "No phone connected via adb.",
        }
        record_task(resolved_device_id, instruction, result)
        return result

    if not is_known_app(app_name):
        result = {
            "success": False,
            "status": "failed",
            "message": f"'{app_name}' is not a recognized phone app.",
        }
        record_task(resolved_device_id, instruction, result)
        return result

    permission_key = build_permission_key(
        resolved_device_id, "open_app", {"app_name": app_name.lower().strip(), "search_text": search_text or ""}
    )
    if not request_confirmation(
        f"Open '{app_name}' on phone", "MEDIUM", permission_key
    ):
        result = {
            "success": False,
            "status": "failed",
            "message": "Action denied by user.",
        }
        record_task(resolved_device_id, instruction, result)
        return result

    open_result = open_app(app_name)
    if not open_result["success"]:
        open_result.setdefault("status", "failed")
        record_task(resolved_device_id, instruction, open_result)
        return open_result

    if not verify_app_open(app_name):
        result = {
            "success": False,
            "verified": False,
            "status": "verification_failed",
            "message": f"{app_name} launch was not verified on the phone.",
        }
        record_task(resolved_device_id, instruction, result)
        return result

    if search_text:
        text_result = send_text(search_text)
        if not text_result["success"]:
            text_result.setdefault("status", "failed")
            record_task(resolved_device_id, instruction, text_result)
            return text_result

    result = {
        "success": True,
        "verified": True,
        "status": "completed",
        "message": open_result["message"] + (
            f" Searched for '{search_text}'." if search_text else ""
        ),
    }
    record_task(resolved_device_id, instruction, result)
    return result


def run_laptop_task(action_id, device_id=None):
    """Execute an allowlisted laptop action with confirmation and task recording."""
    from devices.laptop_node import execute_safe_action

    instruction = f"Execute laptop action: {action_id}"

    if not get_device(device_id or "laptop"):
        return {
            "success": False,
            "status": "failed",
            "message": "Laptop device is not registered.",
        }

    permission_key = build_permission_key("laptop", action_id)
    if not request_confirmation(
        f"Laptop action: {action_id}", "LOW", permission_key
    ):
        result = {
            "success": False,
            "status": "failed",
            "message": "Action denied by user.",
        }
        record_task("laptop", instruction, result)
        return result

    result = execute_safe_action(action_id, permission_key=permission_key, device_id=device_id)
    record_task("laptop", instruction, result, action=action_id)
    return result
