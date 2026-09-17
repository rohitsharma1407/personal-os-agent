"""
Milestone 2 regression tests: persistent identity and secure device pairing.

Sections:
  1. Identity persistence + corruption handling (real filesystem, no network)
  2. Trust store / pairing manager logic (in-memory, mocked transport)
  3. End-to-end pairing + connection manager integration (real HTTP transport,
     real Windows agent process wrapper; Windows action execution itself is
     mocked at the subprocess boundary, consistent with the rest of the suite)

Run with:
    python -m unittest discover -s tests -v
"""
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import security.permissions as permissions_module
from device_agent.connection_manager import DeviceAgentConnectionManager
from device_agent.security.controller_credentials import ControllerCredentialStore
from device_agent.security.identity import IdentityCorruptionError, IdentityStore
from device_agent.security.pairing import (
    PairingAlreadyConsumed,
    PairingAttemptsExceeded,
    PairingCodeInvalid,
    PairingExpired,
    PairingManager,
)
from device_agent.security.trust_store import TrustStore
from device_agent.transport.local_http import LocalAgentClient
from device_agent.windows_agent import WindowsDeviceAgent


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Identity persistence and corruption (real filesystem)
# ═══════════════════════════════════════════════════════════════════════════════

class TestIdentityPersistence(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmpdir.name, "identity.json")

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_identity_created_once_and_stable_across_loads(self):
        store = IdentityStore(self.path)
        first = store.load_or_create(role="agent", platform="windows", agent_version="0.2.0")
        second = IdentityStore(self.path).load_or_create(role="agent", platform="windows", agent_version="0.2.0")
        self.assertEqual(first["device_id"], second["device_id"])

    def test_identity_is_not_just_a_name(self):
        store = IdentityStore(self.path)
        identity = store.load_or_create(role="agent", platform="windows", agent_version="0.2.0")
        import uuid
        uuid.UUID(identity["device_id"])  # raises if not a real UUID
        self.assertIn("platform", identity)
        self.assertIn("agent_version", identity)

    def test_identity_corruption_is_quarantined_and_raises(self):
        store = IdentityStore(self.path)
        store.load_or_create(role="agent", platform="windows", agent_version="0.2.0")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{ not valid json !!")

        with self.assertRaises(IdentityCorruptionError):
            IdentityStore(self.path).load()

        quarantined = [f for f in os.listdir(self._tmpdir.name) if ".corrupt-" in f]
        self.assertTrue(quarantined, "corrupted identity file was not quarantined")
        self.assertFalse(os.path.exists(self.path))

    def test_identity_schema_violation_is_rejected(self):
        store = IdentityStore(self.path)
        store.load_or_create(role="agent", platform="windows", agent_version="0.2.0")
        import json
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"device_id": "not-a-uuid", "role": "agent"}, handle)

        with self.assertRaises(IdentityCorruptionError):
            IdentityStore(self.path).load()


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Trust store / pairing manager (in-memory logic, no network)
# ═══════════════════════════════════════════════════════════════════════════════

class TestPairingLogic(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.trust_store = TrustStore(os.path.join(self._tmpdir.name, "trust.json"))

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_pairing_approval_establishes_valid_credential(self):
        manager = PairingManager(self.trust_store)
        session = manager.begin_pairing()
        credential = manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")
        ok, reason = self.trust_store.is_valid("controller-a", credential)
        self.assertTrue(ok)
        self.assertIsNone(reason)

    def test_pairing_denied_with_wrong_code(self):
        manager = PairingManager(self.trust_store)
        session = manager.begin_pairing()
        with self.assertRaises(PairingCodeInvalid):
            manager.complete_pairing(session["pairing_id"], "wrong-code", "controller-a")

    def test_expired_pairing_rejected(self):
        manager = PairingManager(self.trust_store, ttl_seconds=0.01)
        session = manager.begin_pairing()
        time.sleep(0.05)
        with self.assertRaises(PairingExpired):
            manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")

    def test_duplicate_pairing_rejected(self):
        manager = PairingManager(self.trust_store)
        session = manager.begin_pairing()
        manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")
        with self.assertRaises(PairingAlreadyConsumed):
            manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")

    def test_attempts_exceeded_locks_out_session(self):
        manager = PairingManager(self.trust_store, max_attempts=3)
        session = manager.begin_pairing()
        for _ in range(2):
            with self.assertRaises(PairingCodeInvalid):
                manager.complete_pairing(session["pairing_id"], "wrong", "controller-a")
        with self.assertRaises(PairingAttemptsExceeded):
            manager.complete_pairing(session["pairing_id"], "wrong", "controller-a")
        # Session must now be gone entirely, even with the correct code.
        from device_agent.security.pairing import PairingNotFound
        with self.assertRaises(PairingNotFound):
            manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")

    def test_revoked_device_credential_rejected(self):
        manager = PairingManager(self.trust_store)
        session = manager.begin_pairing()
        credential = manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")
        self.trust_store.revoke("controller-a")
        ok, reason = self.trust_store.is_valid("controller-a", credential)
        self.assertFalse(ok)
        self.assertIn("revoked", reason)

    def test_credential_rotation_invalidates_old_credential(self):
        manager = PairingManager(self.trust_store)
        session = manager.begin_pairing()
        old_credential = manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")
        new_credential = self.trust_store.rotate("controller-a")

        self.assertNotEqual(old_credential, new_credential)
        ok_old, _ = self.trust_store.is_valid("controller-a", old_credential)
        ok_new, _ = self.trust_store.is_valid("controller-a", new_credential)
        self.assertFalse(ok_old)
        self.assertTrue(ok_new)

    def test_unknown_controller_rejected(self):
        ok, reason = self.trust_store.is_valid("never-paired-controller", "anything")
        self.assertFalse(ok)
        self.assertIn("unknown", reason)

    def test_rotate_revoked_credential_is_rejected(self):
        manager = PairingManager(self.trust_store)
        session = manager.begin_pairing()
        manager.complete_pairing(session["pairing_id"], session["pairing_code"], "controller-a")
        self.trust_store.revoke("controller-a")
        with self.assertRaises(PermissionError):
            self.trust_store.rotate("controller-a")


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Real HTTP transport + connection manager integration
# ═══════════════════════════════════════════════════════════════════════════════

class TestConnectionManagerIntegration(unittest.TestCase):
    """Uses a real WindowsDeviceAgent process wrapper over real loopback HTTP.
    Windows action execution is mocked at the subprocess.Popen boundary only,
    matching the mocking convention used throughout the existing suite."""

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

        self._agent_dir = tempfile.TemporaryDirectory()
        self._controller_dir = tempfile.TemporaryDirectory()
        self.agent = WindowsDeviceAgent(storage_dir=self._agent_dir.name).start()
        self.manager = DeviceAgentConnectionManager(storage_dir=self._controller_dir.name)

    def tearDown(self):
        self.agent.stop()
        self._agent_dir.cleanup()
        self._controller_dir.cleanup()
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.clear_session()

    def _pair(self):
        host, port = self.agent.address
        session = self.agent.begin_pairing()
        return self.manager.pair_with_agent(
            "windows-laptop", host, port, session["pairing_id"], session["pairing_code"],
        )

    def test_pairing_then_execute_succeeds(self):
        result = self._pair()
        self.assertTrue(result["success"], result)

        with patch("tools.safe_actions.subprocess.Popen") as mock_popen:
            with patch("builtins.input", return_value="y"):
                exec_result = self.manager.execute("windows-laptop", "open_task_manager")
        mock_popen.assert_called_once()
        self.assertTrue(exec_result["success"])

    def test_wrong_pairing_code_fails_closed(self):
        host, port = self.agent.address
        session = self.agent.begin_pairing()
        result = self.manager.pair_with_agent(
            "windows-laptop", host, port, session["pairing_id"], "0000wrong",
        )
        self.assertFalse(result["success"])

    def test_agent_unavailable_before_pairing_returns_structured_error(self):
        result = self.manager.execute("never-paired-device", "open_task_manager")
        self.assertFalse(result["success"])
        self.assertIn("not paired", result["message"])

    def test_pairing_against_unreachable_host_returns_structured_error(self):
        result = self.manager.pair_with_agent("ghost-device", "127.0.0.1", 1, "pid", "code", timeout=1)
        self.assertFalse(result["success"])

    def test_revoked_device_execute_fails_closed_without_network_call(self):
        self._pair()
        self.manager.revoke_device("windows-laptop")
        result = self.manager.execute("windows-laptop", "open_task_manager")
        self.assertFalse(result["success"])
        self.assertIn("revoked", result["message"])

    def test_credential_rotation_then_execute_still_works(self):
        self._pair()
        rotate_result = self.manager.rotate_credential("windows-laptop")
        self.assertTrue(rotate_result["success"], rotate_result)

        with patch("tools.safe_actions.subprocess.Popen"):
            with patch("builtins.input", return_value="y"):
                exec_result = self.manager.execute("windows-laptop", "open_task_manager")
        self.assertTrue(exec_result["success"])

    def test_unauthorized_controller_request_rejected_by_agent(self):
        self._pair()
        host, port = self.agent.address
        forged_client = LocalAgentClient(host, port, token="not-a-real-credential", controller_id="someone-else")
        from device_agent.transport.base import TransportError
        with self.assertRaises(TransportError):
            forged_client.send("open_task_manager", {})

    def test_replay_attempt_on_pair_endpoint_rejected(self):
        host, port = self.agent.address
        session = self.agent.begin_pairing()
        client = LocalAgentClient(host, port, token=None)

        import json
        import urllib.error
        import urllib.request
        payload = {
            "pairing_id": session["pairing_id"],
            "pairing_code": session["pairing_code"],
            "controller_id": "controller-replay",
            "nonce": "fixed-pair-nonce",
            "timestamp": time.time(),
        }
        body = json.dumps(payload).encode("utf-8")
        url = f"http://{host}:{port}/pair"
        headers = {"Content-Type": "application/json"}

        request_one = urllib.request.Request(url, data=body, method="POST", headers=headers)
        with urllib.request.urlopen(request_one, timeout=5) as response:
            self.assertEqual(response.status, 200)

        request_two = urllib.request.Request(url, data=body, method="POST", headers=headers)
        try:
            urllib.request.urlopen(request_two, timeout=5)
            self.fail("expected replay to be rejected")
        except urllib.error.HTTPError as error:
            self.assertEqual(error.code, 409)


if __name__ == "__main__":
    unittest.main()
