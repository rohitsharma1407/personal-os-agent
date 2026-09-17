"""Controller-side device selection and execution-mode dispatch.

This is the single place that decides whether a device action runs
in-process (tools.executor, same as before Milestone 3) or is routed to a
remote, paired Windows Device Agent through DeviceAgentConnectionManager.

It never falls back silently between the two modes: a REMOTE_AGENT failure
is always returned as a structured error and is never retried in-process.
It does not duplicate any allowlist/executor logic - IN_PROCESS calls the
existing tools.executor.execute_action, and REMOTE_AGENT calls the agent's
own tools.executor.execute_action indirectly, over the authenticated
transport, via DeviceAgentConnectionManager.
"""
import os

from agent.execution_config import ExecutionMode, get_execution_mode
from devices.device_registry import get_device, set_connection_state
from tools.executor import execute_action

DEFAULT_DEVICE_ID = os.getenv("DEFAULT_DEVICE_ID", "laptop")

_RETRYABLE_ERROR_TYPES = {"agent_unavailable", "connection_timeout"}

_connection_manager = None


def _get_connection_manager():
    global _connection_manager
    if _connection_manager is None:
        from device_agent.connection_manager import DeviceAgentConnectionManager
        _connection_manager = DeviceAgentConnectionManager()
    return _connection_manager


def configure_connection_manager(manager):
    """Inject (or reset, with None) the connection manager. Used by tests."""
    global _connection_manager
    _connection_manager = manager


def _error(error_type, device_id, action_id, message, retryable=False):
    return {
        "success": False,
        "error_type": error_type,
        "device_id": device_id,
        "action": action_id,
        "message": message,
        "retryable": retryable,
    }


def _classify_remote_error(message):
    msg = (message or "").lower()
    if "not paired" in msg:
        return "device_not_paired"
    if "revoked" in msg:
        return "device_revoked"
    if "authentication rejected" in msg or "unauthorized" in msg or "invalid credential" in msg:
        return "invalid_credentials"
    if "timed out" in msg or "timeout" in msg:
        return "connection_timeout"
    if "unreachable" in msg or "unable to reach" in msg:
        return "agent_unavailable"
    return "remote_execution_failed"


def dispatch_device_action(action_id, device_id=None, **kwargs):
    """Resolve a target device, validate its capability, and execute
    `action_id` either in-process or on a remote paired device agent,
    depending on the configured execution mode.

    device_id=None resolves to DEFAULT_DEVICE_ID. An explicit empty/blank
    device_id is treated as a missing-device-id error rather than silently
    falling back to the default.
    """
    kwargs = {k: v for k, v in kwargs.items() if v is not None}

    if device_id is not None and not str(device_id).strip():
        return _error("missing_device_id", device_id, action_id, "A device ID was provided but is empty.")
    resolved_device_id = device_id or DEFAULT_DEVICE_ID
    if not resolved_device_id:
        return _error("missing_device_id", resolved_device_id, action_id,
                      "No device ID was provided and no default device is configured.")

    device = get_device(resolved_device_id)
    if device is None:
        return _error("unknown_device", resolved_device_id, action_id,
                      f"Device '{resolved_device_id}' is not registered.")

    if action_id not in device.get("supported_actions", []):
        return _error("unsupported_action", resolved_device_id, action_id,
                      f"Device '{resolved_device_id}' does not support action '{action_id}'.")

    mode = get_execution_mode()

    if mode == ExecutionMode.IN_PROCESS:
        result = execute_action(action_id, **kwargs)
        if not isinstance(result, dict):
            return _error("malformed_response", resolved_device_id, action_id,
                          "Executor returned a malformed result.")
        return result

    return _dispatch_remote(resolved_device_id, action_id, device, kwargs)


def _dispatch_remote(device_id, action_id, device, kwargs):
    pairing_state = device.get("pairing_state")
    if pairing_state == "revoked":
        return _error("device_revoked", device_id, action_id,
                      f"Device '{device_id}' credential has been revoked.")
    if pairing_state != "paired":
        return _error("device_not_paired", device_id, action_id,
                      f"Device '{device_id}' is not paired. Pair it before using remote_agent mode.")

    manager = _get_connection_manager()
    try:
        result = manager.execute(device_id, action_id, **kwargs)
    except Exception:  # the connector must never raise into the controller
        return _error("agent_unavailable", device_id, action_id,
                      "Unable to reach the device agent.", retryable=True)

    if not isinstance(result, dict):
        return _error("malformed_response", device_id, action_id,
                      "Device agent returned a malformed response.")

    if result.get("success") is not True:
        message = result.get("message") or result.get("error") or "Remote action failed."
        error_type = _classify_remote_error(message)
        if error_type in _RETRYABLE_ERROR_TYPES:
            try:
                set_connection_state(device_id, "unreachable")
            except (KeyError, ValueError):
                pass
        return {
            **result,
            "success": False,
            "error_type": error_type,
            "device_id": device_id,
            "action": action_id,
            "message": message,
            "retryable": error_type in _RETRYABLE_ERROR_TYPES,
        }

    try:
        set_connection_state(device_id, "connected")
    except (KeyError, ValueError):
        pass
    return result
