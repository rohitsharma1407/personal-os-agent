"""Central action -> capability/device requirement mapping.

Single source of truth for what an action needs before it is ever
dispatched: which capability tag a device must advertise, which device
types can run it, its risk tier, whether it requires interactive
confirmation, and its argument schema.

This does not replace or weaken tools.action_registry (the executor's own
allowlist), agent.tool_schema (the LLM-facing tool schema), or
devices.phone_node's existing ADB allowlist/permission checks. It is
consulted by agent.device_selector before any of those existing gates run,
purely to pick/validate *which device* is eligible - it never authorizes
an action by itself. A device advertising a capability is not proof the
action is safe or currently executable; supported_actions, pairing state,
and the real executor/ADB checks are still authoritative.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ActionRequirement:
    action_id: str
    required_capability: str
    supported_device_types: tuple
    risk: str
    requires_confirmation: bool
    argument_schema: dict = field(default_factory=dict)
    execution_constraints: str = ""


ACTION_REQUIREMENTS = {
    "open_task_manager": ActionRequirement(
        action_id="open_task_manager",
        required_capability="open_task_manager",
        supported_device_types=("windows",),
        risk="LOW",
        requires_confirmation=True,
        argument_schema={},
        execution_constraints="Executes locally (IN_PROCESS) or on a paired Windows device agent (REMOTE_AGENT).",
    ),
    "open_storage_settings": ActionRequirement(
        action_id="open_storage_settings",
        required_capability="open_storage_settings",
        supported_device_types=("windows",),
        risk="LOW",
        requires_confirmation=True,
        argument_schema={},
        execution_constraints="Executes locally (IN_PROCESS) or on a paired Windows device agent (REMOTE_AGENT).",
    ),
    "open_network_settings": ActionRequirement(
        action_id="open_network_settings",
        required_capability="open_network_settings",
        supported_device_types=("windows",),
        risk="LOW",
        requires_confirmation=True,
        argument_schema={},
        execution_constraints="Executes locally (IN_PROCESS) or on a paired Windows device agent (REMOTE_AGENT).",
    ),
    "open_laptop_app": ActionRequirement(
        action_id="open_laptop_app",
        required_capability="open_laptop_app",
        supported_device_types=("windows",),
        risk="LOW",
        requires_confirmation=True,
        argument_schema={"app_name": {"type": "string", "required": True}},
        execution_constraints="Only allowlisted apps in tools.safe_actions can be opened.",
    ),
    "agent_health_check": ActionRequirement(
        action_id="agent_health_check",
        required_capability="agent_health_check",
        supported_device_types=("windows",),
        risk="READ_ONLY",
        requires_confirmation=False,
        argument_schema={},
        execution_constraints="No OS-level side effects; skips interactive confirmation by design.",
    ),
    "open_app": ActionRequirement(
        action_id="open_app",
        required_capability="open_app",
        supported_device_types=("android",),
        risk="MEDIUM",
        requires_confirmation=True,
        argument_schema={"app_name": {"type": "string", "required": True}},
        execution_constraints=(
            "Requires a USB-authorized ('device' state) adb connection. "
            "Only apps in devices.phone_node.KNOWN_APPS are supported. "
            "No wireless, accessibility, device-owner, or silent-install control is implemented."
        ),
    ),
    "send_text": ActionRequirement(
        action_id="send_text",
        required_capability="send_text",
        supported_device_types=("android",),
        risk="MEDIUM",
        requires_confirmation=True,
        argument_schema={"text": {"type": "string", "required": True}},
        execution_constraints="Requires a USB-authorized adb connection; always paired with an open_app call.",
    ),
}


def get_action_requirement(action_id):
    return ACTION_REQUIREMENTS.get(action_id)


def list_action_ids():
    return list(ACTION_REQUIREMENTS.keys())
