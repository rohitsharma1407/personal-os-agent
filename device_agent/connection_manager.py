"""Controller-side device agent connection manager.

Maintains the controller's own persistent identity, the paired-device
credential store, and per-device transport clients. This is the only path
the controller uses to reach a device agent process: it never falls back
to in-process execution when a remote agent is configured, and it never
contacts a device agent that is not paired or has been revoked.
"""
import os

from device_agent.client import WindowsAgentClient
from device_agent.security.controller_credentials import ControllerCredentialStore
from device_agent.security.identity import IdentityStore
from device_agent.transport.base import TransportError
from device_agent.transport.local_http import LocalAgentClient

CONTROLLER_VERSION = "0.2.0"
_DEFAULT_STORAGE_DIR = os.path.join(os.path.dirname(__file__), "..", "logs", "device_agent_data", "controller")


class DeviceAgentConnectionManager:
    """Controller-side pairing and connection state for device agents."""

    def __init__(self, storage_dir=None):
        storage_dir = storage_dir or _DEFAULT_STORAGE_DIR
        self.identity_store = IdentityStore(os.path.join(storage_dir, "identity.json"))
        self.identity = self.identity_store.load_or_create(
            role="controller", platform="controller", agent_version=CONTROLLER_VERSION,
        )
        self.credentials = ControllerCredentialStore(os.path.join(storage_dir, "credentials.json"))

    @property
    def controller_id(self):
        return self.identity.device_id

    def pair_with_agent(self, device_id, host, port, pairing_id, pairing_code, timeout=10):
        """Complete pairing with an agent that already has a pairing window open.

        Returns a structured result; never raises for an expected pairing
        failure (expired code, wrong code, already consumed, unreachable
        agent) - those are reported as {"success": False, "message": ...}.
        """
        transport = LocalAgentClient(host, port, token=None, timeout=timeout)
        try:
            response = transport.pair(pairing_id, pairing_code, self.controller_id)
        except TransportError as error:
            return {"success": False, "message": f"Unable to reach device agent: {error}"}

        if not response.get("success"):
            return {"success": False, "message": response.get("error", "pairing failed")}

        credential = response["credential"]
        self.credentials.add(device_id, self.controller_id, credential, host, port)
        return {"success": True, "device_id": device_id}

    def revoke_device(self, device_id):
        """Stop trusting a paired device from the controller's side.

        This is enforced locally: once revoked, get_client()/execute() for
        this device fail closed without contacting the agent.
        """
        self.credentials.revoke(device_id)

    def rotate_credential(self, device_id):
        client = self.get_client(device_id)
        if isinstance(client, dict):
            return client  # structured error from get_client
        response = client.rotate_credential()
        if response.get("success"):
            self.credentials.set_credential(device_id, response["credential"])
            return {"success": True}
        return {"success": False, "message": response.get("message", response.get("error", "rotation failed"))}

    def get_client(self, device_id):
        """Return a connected WindowsAgentClient for device_id, or a
        structured {"success": False, ...} error if it cannot be reached."""
        usable, reason = self.credentials.is_usable(device_id)
        if not usable:
            return {"success": False, "message": f"Cannot connect to '{device_id}': {reason}"}

        entry = self.credentials.get(device_id)
        return WindowsAgentClient(
            entry["host"], entry["port"], entry["credential"], controller_id=self.controller_id,
        )

    def execute(self, device_id, action_id, **kwargs):
        """Execute an allowlisted action on a paired device agent.

        Never falls back to in-process execution. If the device is not
        paired, revoked, or unreachable, this returns an explicit failed
        result describing why.
        """
        client = self.get_client(device_id)
        if isinstance(client, dict):
            return client
        return client.execute_action(action_id, **kwargs)
