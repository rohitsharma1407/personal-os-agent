from copy import deepcopy
from datetime import datetime, timezone

_VALID_TYPES = {"windows", "android"}
_VALID_STATUSES = {"online", "offline", "unauthorized", "unavailable", "error", "unknown"}
_VALID_PAIRING_STATES = {"unpaired", "pairing", "paired", "revoked"}
_VALID_CONNECTION_STATES = {"disconnected", "connecting", "connected", "unreachable"}

DEVICES = {
    "laptop": {
        "id": "laptop",
        "name": "Laptop",
        "type": "windows",
        "status": "unknown",
        "last_seen": None,
        "capabilities": [
            "system_diagnosis", "cpu_status", "ram_status",
            "storage_status", "network_status", "top_processes",
            "open_task_manager", "open_storage_settings", "open_network_settings",
            "open_laptop_app", "agent_health_check",
        ],
        "supported_actions": [
            "open_task_manager", "open_storage_settings", "open_network_settings", "open_laptop_app",
            "agent_health_check",
        ],
        "permissions": [],
        "metadata": {},
        "pairing_state": "unpaired",
        "connection_state": "disconnected",
        "agent_version": None,
        "last_heartbeat": None,
        "transport": {},
    },
    "phone": {
        "id": "phone",
        "name": "Phone",
        "type": "android",
        "status": "unknown",
        "last_seen": None,
        "capabilities": ["open_app", "send_text", "get_battery", "get_device_info", "get_storage"],
        "supported_actions": ["open_app", "send_text"],
        "permissions": [],
        "metadata": {},
        "pairing_state": "unpaired",
        "connection_state": "disconnected",
        "agent_version": None,
        "last_heartbeat": None,
        "transport": {},
    },
}


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def register_device(device_id, device_type, name=None, capabilities=None,
                    supported_actions=None, permissions=None, metadata=None):
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device_id must be a non-empty string.")
    if device_type not in _VALID_TYPES:
        raise ValueError(f"device_type must be one of: {', '.join(sorted(_VALID_TYPES))}")
    if device_id in DEVICES:
        raise ValueError(f"Device '{device_id}' is already registered.")

    DEVICES[device_id] = {
        "id": device_id,
        "name": name or device_id,
        "type": device_type,
        "status": "unknown",
        "last_seen": None,
        "capabilities": list(capabilities or []),
        "supported_actions": list(supported_actions or []),
        "permissions": list(permissions or []),
        "metadata": dict(metadata or {}),
        "pairing_state": "unpaired",
        "connection_state": "disconnected",
        "agent_version": None,
        "last_heartbeat": None,
        "transport": {},
    }
    return get_device(device_id)


def update_device(device_id, status=None, capabilities=None, metadata=None):
    device = DEVICES.get(device_id)
    if not device:
        raise KeyError(f"Unknown device: {device_id}")
    if status is not None:
        if status not in _VALID_STATUSES:
            raise ValueError(f"Invalid device status: {status}")
        device["status"] = status
        device["last_seen"] = _timestamp()
    if capabilities is not None:
        device["capabilities"] = list(capabilities)
    if metadata is not None:
        device["metadata"].update(metadata)
    return get_device(device_id)


def mark_paired(device_id, agent_version=None, host=None, port=None):
    """Record a successful pairing. Never stores raw credentials here -
    those live only in the security-layer trust/credential stores."""
    device = DEVICES.get(device_id)
    if not device:
        raise KeyError(f"Unknown device: {device_id}")
    device["pairing_state"] = "paired"
    device["connection_state"] = "connected"
    if agent_version is not None:
        device["agent_version"] = agent_version
    if host is not None or port is not None:
        device["transport"] = {"host": host, "port": port}
    device["last_seen"] = _timestamp()
    return get_device(device_id)


def mark_revoked(device_id):
    device = DEVICES.get(device_id)
    if not device:
        raise KeyError(f"Unknown device: {device_id}")
    device["pairing_state"] = "revoked"
    device["connection_state"] = "disconnected"
    return get_device(device_id)


def set_connection_state(device_id, connection_state):
    device = DEVICES.get(device_id)
    if not device:
        raise KeyError(f"Unknown device: {device_id}")
    if connection_state not in _VALID_CONNECTION_STATES:
        raise ValueError(f"Invalid connection_state: {connection_state}")
    device["connection_state"] = connection_state
    return get_device(device_id)


def record_heartbeat(device_id):
    device = DEVICES.get(device_id)
    if not device:
        raise KeyError(f"Unknown device: {device_id}")
    device["last_heartbeat"] = _timestamp()
    device["connection_state"] = "connected"
    return get_device(device_id)


def remove_device(device_id):
    """Remove a dynamically registered device. Built-in devices cannot be removed."""
    if device_id in ("laptop", "phone"):
        raise ValueError(f"Built-in device '{device_id}' cannot be removed.")
    if device_id not in DEVICES:
        raise KeyError(f"Unknown device: {device_id}")
    del DEVICES[device_id]


def get_device(device_id):
    device = DEVICES.get(device_id)
    return deepcopy(device) if device else None


def list_devices():
    return [get_device(did) for did in DEVICES]


def supports(device_id, capability):
    device = get_device(device_id)
    if not device:
        return False
    return capability in device.get("capabilities", [])
