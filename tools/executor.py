from security.permissions import build_permission_key, request_confirmation
from tools.action_registry import get_action
from tools.safe_actions import (
    open_task_manager,
    open_storage_settings,
    open_network_settings,
    open_laptop_app,
    agent_health_check,
)

# Actions that take no arguments
_NO_ARG_FUNCTIONS = {
    "open_task_manager":    open_task_manager,
    "open_storage_settings": open_storage_settings,
    "open_network_settings": open_network_settings,
    "agent_health_check":   agent_health_check,
}

# Actions that take a single string argument (action_id -> (function, arg_key))
_ARG_FUNCTIONS = {
    "open_laptop_app": (open_laptop_app, "app_name"),
}


def execute_action(action_id, permission_key=None, **kwargs):
    action = get_action(action_id)
    if not action:
        return {"success": False, "message": f"Unknown action: {action_id}"}

    # READ_ONLY actions are explicitly allowlisted as side-effect-free and
    # never prompt for confirmation. Every other risk tier is unaffected.
    if action["risk"] != "READ_ONLY":
        if permission_key is None:
            permission_key = build_permission_key("windows", action_id, kwargs)
        if not request_confirmation(action["name"], action["risk"], permission_key):
            return {"success": False, "message": "Action denied by user."}

    try:
        if action_id in _NO_ARG_FUNCTIONS:
            result = _NO_ARG_FUNCTIONS[action_id]()
        elif action_id in _ARG_FUNCTIONS:
            fn, arg_key = _ARG_FUNCTIONS[action_id]
            arg_value = kwargs.get(arg_key)
            if arg_value is None:
                return {"success": False, "message": f"Missing argument '{arg_key}' for action '{action_id}'."}
            result = fn(arg_value)
        else:
            return {"success": False, "message": "Action is registered but has no executor."}

        return {
            "success": result.get("success", False),
            "action": action["name"],
            "message": result.get("message", ""),
        }

    except Exception as error:
        return {"success": False, "action": action["name"], "message": f"Action failed: {error}"}
