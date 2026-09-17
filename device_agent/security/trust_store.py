"""Agent-side trust store: controller_id -> paired credential.

Persisted so a paired controller remains trusted across agent restarts.
Credentials are opaque, high-entropy shared secrets (secrets.token_hex),
never derived from anything guessable and never logged in plaintext.
"""
from datetime import datetime, timezone

from device_agent.security.tokens import constant_time_equals, generate_token
from device_agent.storage.json_store import AtomicJSONStore, CorruptedStoreError


class TrustStoreCorruptionError(Exception):
    pass


def _validate_trust_store(data):
    if not isinstance(data, dict):
        return False
    for entry in data.values():
        if not isinstance(entry, dict):
            return False
        if not {"credential", "created_at", "rotated_at", "revoked"}.issubset(entry.keys()):
            return False
    return True


class TrustStore:
    """Persisted controller_id -> credential entry, keyed on the agent side."""

    def __init__(self, path):
        self._store = AtomicJSONStore(path)
        try:
            self._entries = self._store.read(validator=_validate_trust_store) or {}
        except CorruptedStoreError as error:
            raise TrustStoreCorruptionError(str(error)) from error

    def _save(self):
        self._store.write(self._entries)

    def add(self, controller_id, credential=None):
        credential = credential or generate_token()
        now = datetime.now(timezone.utc).isoformat()
        self._entries[controller_id] = {
            "credential": credential,
            "created_at": now,
            "rotated_at": now,
            "revoked": False,
        }
        self._save()
        return credential

    def get(self, controller_id):
        return self._entries.get(controller_id)

    def is_valid(self, controller_id, credential):
        """Return (ok, reason). reason is None when ok is True."""
        entry = self._entries.get(controller_id)
        if entry is None:
            return False, "unknown controller"
        if entry["revoked"]:
            return False, "credential revoked"
        if not constant_time_equals(credential, entry["credential"]):
            return False, "invalid credential"
        return True, None

    def revoke(self, controller_id):
        entry = self._entries.get(controller_id)
        if entry is None:
            raise KeyError(f"unknown controller: {controller_id}")
        entry["revoked"] = True
        self._save()

    def rotate(self, controller_id):
        entry = self._entries.get(controller_id)
        if entry is None:
            raise KeyError(f"unknown controller: {controller_id}")
        if entry["revoked"]:
            raise PermissionError(f"cannot rotate a revoked credential for {controller_id}")
        new_credential = generate_token()
        entry["credential"] = new_credential
        entry["rotated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        return new_credential

    def list_controllers(self):
        return list(self._entries.keys())
