"""Capability-based device selection.

Sits upstream of agent.device_dispatch (Windows) and
planner.task_planner.run_phone_task (Android). Its only job is to decide
*which device* is eligible to attempt an action - it never authorizes the
action itself and never executes anything. Execution-time checks
(pairing/trust/mode in agent.device_dispatch, ADB/permission checks in
run_phone_task) remain fully in effect and are the real authorization
boundary; this module is a filtering layer in front of them, not a
replacement for them.

Device selection rules:
  - An explicit device_id is always respected: if it fails validation, that
    specific failure is returned - this module never substitutes a
    different device.
  - With no explicit device_id, the type-appropriate default device
    (agent.device_dispatch.DEFAULT_DEVICE_ID for windows,
    DEFAULT_ANDROID_DEVICE_ID for android) is preferred if it is eligible.
  - Otherwise, if exactly one registered device is eligible, it is selected.
  - If zero devices are eligible, or more than one is eligible and neither
    is the default, selection fails closed with a structured result rather
    than guessing.
"""
import os

import agent.device_dispatch as device_dispatch
from agent.action_capabilities import get_action_requirement
from agent.execution_config import ExecutionMode
from devices.device_registry import get_device, list_devices

DEFAULT_ANDROID_DEVICE_ID = os.getenv("DEFAULT_ANDROID_DEVICE_ID", "phone")

_DEFAULT_DEVICE_BY_TYPE = {
    "windows": lambda: device_dispatch.DEFAULT_DEVICE_ID,
    "android": lambda: DEFAULT_ANDROID_DEVICE_ID,
}

_RETRYABLE_ERROR_TYPES = {"device_unavailable"}


def _error(error_type, device_id, action_id, message, **extra):
    result = {
        "success": False,
        "error_type": error_type,
        "device_id": device_id,
        "action": action_id,
        "message": message,
        "retryable": error_type in _RETRYABLE_ERROR_TYPES,
    }
    result.update(extra)
    return result


def _success(device_id, device):
    return {"success": True, "device_id": device_id, "device": device}


def _pairing_ok(device, device_type):
    """Android has no pairing/trust model - real availability is checked at
    execution time by the existing ADB liveness query, not invented here."""
    if device_type != "windows":
        return True, None

    # Ask the dispatcher for the mode it will actually execute under, so
    # selection and execution never disagree about what "available" means.
    mode = device_dispatch.get_execution_mode()
    if mode == ExecutionMode.IN_PROCESS:
        return True, None

    pairing_state = device.get("pairing_state")
    if pairing_state == "revoked":
        return False, "device_revoked"
    if pairing_state != "paired":
        return False, "device_not_paired"
    if device.get("connection_state") == "unreachable":
        return False, "device_unavailable"
    return True, None


def _validate_candidate(device, action_id, requirement):
    device_id = device["id"]

    if device["type"] not in requirement.supported_device_types:
        return False, _error(
            "capability_mismatch", device_id, action_id,
            f"Device '{device_id}' is a '{device['type']}' device; "
            f"'{action_id}' requires one of {list(requirement.supported_device_types)}.",
        )

    if requirement.required_capability not in device.get("capabilities", []):
        return False, _error(
            "capability_mismatch", device_id, action_id,
            f"Device '{device_id}' does not advertise the '{requirement.required_capability}' capability.",
        )

    if action_id not in device.get("supported_actions", []):
        return False, _error(
            "unsupported_action", device_id, action_id,
            f"Device '{device_id}' does not list '{action_id}' as a supported action.",
        )

    ok, reason = _pairing_ok(device, device["type"])
    if not ok:
        messages = {
            "device_revoked": f"Device '{device_id}' credential has been revoked.",
            "device_not_paired": f"Device '{device_id}' is not paired. Pair it before using remote_agent mode.",
            "device_unavailable": f"Device '{device_id}' is currently unreachable.",
        }
        return False, _error(reason, device_id, action_id, messages[reason])

    return True, None


def select_device(action_id, device_id=None):
    """Resolve exactly one target device for action_id, or return a
    structured, non-raising failure. Capability metadata alone never
    authorizes execution - callers must still go through the existing
    dispatch/executor/ADB authorization path."""
    requirement = get_action_requirement(action_id)
    if requirement is None:
        return _error(
            "unsupported_action", device_id, action_id,
            f"Action '{action_id}' is not defined in the capability registry.",
        )

    if device_id is not None and not str(device_id).strip():
        return _error("missing_device_id", device_id, action_id, "A device ID was provided but is empty.")

    if device_id:
        return _select_explicit(device_id, action_id, requirement)

    return _select_automatic(action_id, requirement)


def _select_explicit(device_id, action_id, requirement):
    device = get_device(device_id)
    if device is None:
        return _error("unknown_device", device_id, action_id, f"Device '{device_id}' is not registered.")

    ok, error = _validate_candidate(device, action_id, requirement)
    if not ok:
        return error
    return _success(device_id, device)


def _select_automatic(action_id, requirement):
    candidates = []
    for device in list_devices():
        ok, _ = _validate_candidate(device, action_id, requirement)
        if ok:
            candidates.append(device)

    if not candidates:
        return _error(
            "no_matching_device", None, action_id,
            f"No registered device is eligible to run '{action_id}'.",
        )

    default_getter = _DEFAULT_DEVICE_BY_TYPE.get(requirement.supported_device_types[0])
    default_id = default_getter() if default_getter else None
    for candidate in candidates:
        if candidate["id"] == default_id:
            return _success(default_id, candidate)

    if len(candidates) == 1:
        only = candidates[0]
        return _success(only["id"], only)

    candidate_ids = [c["id"] for c in candidates]
    return _error(
        "ambiguous_device", None, action_id,
        f"Multiple devices can run '{action_id}': {candidate_ids}. Specify device_id explicitly.",
        candidates=candidate_ids,
    )
