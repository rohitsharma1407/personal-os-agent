"""Standalone Windows Device Agent process.

Wraps the existing allowlisted Windows executor (tools.executor) behind a
local, authenticated transport. Milestone 1 added the transport boundary;
Milestone 2 adds a persistent device identity, a trust store of paired
controller credentials, and an explicit pairing flow, replacing the
single-process static token as the agent's authentication model.
"""
import logging
import os

from device_agent.manifest import build_manifest
from device_agent.security.identity import IdentityStore
from device_agent.security.pairing import PairingManager
from device_agent.security.trust_store import TrustStore
from device_agent.transport.local_http import CredentialAuthenticator, LocalAgentServer
from tools.action_registry import list_actions
from tools.executor import execute_action

AGENT_VERSION = "0.2.0"

_LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
os.makedirs(_LOG_DIR, exist_ok=True)
_agent_log = logging.getLogger("windows_device_agent")
if not _agent_log.handlers:
    _handler = logging.FileHandler(os.path.join(_LOG_DIR, "windows_agent.log"), encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    _agent_log.addHandler(_handler)
    _agent_log.setLevel(logging.INFO)

_DEFAULT_STORAGE_DIR = os.path.join(os.path.dirname(__file__), "..", "logs", "device_agent_data", "windows_agent")


class WindowsDeviceAgent:
    """Local-transport wrapper around the existing allowlisted Windows executor,
    now backed by a persistent identity and a paired-controller trust store."""

    def __init__(self, host="127.0.0.1", port=0, storage_dir=None):
        storage_dir = storage_dir or _DEFAULT_STORAGE_DIR
        capabilities = list(list_actions().keys())

        self.identity_store = IdentityStore(os.path.join(storage_dir, "identity.json"))
        self.identity = self.identity_store.load_or_create(
            role="agent", platform="windows", agent_version=AGENT_VERSION,
        )
        self.trust_store = TrustStore(os.path.join(storage_dir, "trust_store.json"))
        self.pairing_manager = PairingManager(self.trust_store)

        self.manifest = build_manifest(
            device_id=self.identity.device_id, platform="windows", capabilities=capabilities,
        )
        self._server = LocalAgentServer(
            dispatch=self._dispatch,
            host=host,
            port=port,
            authenticator=CredentialAuthenticator(self.trust_store),
            pairing_manager=self.pairing_manager,
        )

    def _dispatch(self, action_id, arguments):
        _agent_log.info("dispatch action=%s", action_id)
        return execute_action(action_id, **arguments)

    def begin_pairing(self):
        """Open a pairing window. Must only be triggered by local agent operation
        (e.g. an operator running this on the agent's own machine), never by
        an incoming network request."""
        session = self.pairing_manager.begin_pairing()
        _agent_log.info("pairing window opened pairing_id=%s", session["pairing_id"])
        return session

    def revoke_controller(self, controller_id):
        self.trust_store.revoke(controller_id)
        _agent_log.info("controller revoked controller_id=%s", controller_id)

    def start(self):
        self._server.start()
        _agent_log.info("windows device agent listening on %s:%s device_id=%s",
                        self._server.host, self._server.port, self.identity.device_id)
        return self

    def stop(self):
        self._server.stop()

    @property
    def address(self):
        return (self._server.host, self._server.port)

    @property
    def device_id(self):
        return self.identity.device_id


def main():
    agent = WindowsDeviceAgent().start()
    host, port = agent.address
    print(f"Windows Device Agent listening on {host}:{port}")
    print(f"Device ID: {agent.device_id}")
    print("Type 'pair' to open a pairing window, or Ctrl+C to stop.")
    try:
        while True:
            command = input().strip().lower()
            if command == "pair":
                session = agent.begin_pairing()
                print(f"Pairing ID: {session['pairing_id']}")
                print(f"Pairing code: {session['pairing_code']} (expires in 5 minutes)")
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        agent.stop()


if __name__ == "__main__":
    main()
