"""Persistent device/controller identity.

Identity is a stable UUID plus role/platform/version metadata, never just a
human-readable name. It is created once and loaded on every subsequent
start; a corrupted identity file is quarantined and raises
IdentityCorruptionError rather than silently regenerating a new identity
(regenerating silently would let a tampered or destroyed identity file
silently mint a new trusted-looking device).
"""
import re
import uuid
from datetime import datetime, timezone

from device_agent.storage.json_store import AtomicJSONStore, CorruptedStoreError

_SUPPORTED_ROLES = {"agent", "controller"}
_SUPPORTED_PLATFORMS = {"windows", "android", "controller"}
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


class IdentityCorruptionError(Exception):
    """Raised when a persisted identity file cannot be trusted."""


def _validate_identity(data):
    if not isinstance(data, dict):
        return False
    required = {"device_id", "role", "platform", "agent_version", "created_at", "capabilities_hash"}
    if not required.issubset(data.keys()):
        return False
    try:
        uuid.UUID(data["device_id"])
    except (ValueError, TypeError, AttributeError):
        return False
    if data["role"] not in _SUPPORTED_ROLES:
        return False
    if data["platform"] not in _SUPPORTED_PLATFORMS:
        return False
    if not _SEMVER_RE.match(str(data.get("agent_version", ""))):
        return False
    return True


class DeviceIdentity(dict):
    """Read-only view of an identity record (dict subclass for JSON friendliness)."""

    @property
    def device_id(self):
        return self["device_id"]


class IdentityStore:
    """Loads or creates a persistent identity at a fixed path."""

    def __init__(self, path):
        self._store = AtomicJSONStore(path)

    def load(self):
        """Return the persisted identity, or None if none exists yet.

        Raises IdentityCorruptionError if a file exists but cannot be
        trusted; the file is quarantined before the error is raised.
        """
        try:
            data = self._store.read(validator=_validate_identity)
        except CorruptedStoreError as error:
            raise IdentityCorruptionError(str(error)) from error
        return DeviceIdentity(data) if data else None

    def load_or_create(self, role, platform, agent_version, capabilities_hash=""):
        identity = self.load()
        if identity is not None:
            return identity

        identity = DeviceIdentity({
            "device_id": str(uuid.uuid4()),
            "role": role,
            "platform": platform,
            "agent_version": agent_version,
            "capabilities_hash": capabilities_hash,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        self._store.write(dict(identity))
        return identity
