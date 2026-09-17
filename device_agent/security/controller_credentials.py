"""Controller-side credential store: device_id -> paired credential + endpoint.

Mirrors device_agent.security.trust_store but keyed from the controller's
perspective, so the controller can look up "how do I authenticate to
device X" and "where do I reach device X" from persisted state instead of
an in-memory value that disappears on restart.
"""
from datetime import datetime, timezone

from device_agent.storage.json_store import AtomicJSONStore, CorruptedStoreError


class ControllerCredentialStoreCorruptionError(Exception):
    pass


def _validate(data):
    if not isinstance(data, dict):
        return False
    for entry in data.values():
        if not isinstance(entry, dict):
            return False
        required = {"controller_id", "credential", "host", "port", "created_at", "rotated_at", "revoked"}
        if not required.issubset(entry.keys()):
            return False
    return True


class ControllerCredentialStore:
    """Persisted device_id -> {controller_id, credential, endpoint, revoked}."""

    def __init__(self, path):
        self._store = AtomicJSONStore(path)
        try:
            self._entries = self._store.read(validator=_validate) or {}
        except CorruptedStoreError as error:
            raise ControllerCredentialStoreCorruptionError(str(error)) from error

    def _save(self):
        self._store.write(self._entries)

    def add(self, device_id, controller_id, credential, host, port):
        now = datetime.now(timezone.utc).isoformat()
        self._entries[device_id] = {
            "controller_id": controller_id,
            "credential": credential,
            "host": host,
            "port": port,
            "created_at": now,
            "rotated_at": now,
            "revoked": False,
        }
        self._save()

    def get(self, device_id):
        return self._entries.get(device_id)

    def set_credential(self, device_id, credential):
        entry = self._entries.get(device_id)
        if entry is None:
            raise KeyError(f"unknown device: {device_id}")
        entry["credential"] = credential
        entry["rotated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()

    def revoke(self, device_id):
        entry = self._entries.get(device_id)
        if entry is None:
            raise KeyError(f"unknown device: {device_id}")
        entry["revoked"] = True
        self._save()

    def is_usable(self, device_id):
        entry = self._entries.get(device_id)
        if entry is None:
            return False, "device is not paired"
        if entry["revoked"]:
            return False, "device credential is revoked"
        return True, None

    def list_devices(self):
        return list(self._entries.keys())
