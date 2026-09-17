"""
Milestone 1 regression tests: Windows Device Agent local transport.

Covers manifest validation, token/replay-guard security primitives, raw
transport round-trips, and an end-to-end integration proving the new
transport is behavior-equivalent to calling tools.executor.execute_action
in-process (same allowlist, same permission gate, same result shape).

Run with:
    python -m unittest discover -s tests -v
"""
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import security.permissions as permissions_module
from device_agent.client import WindowsAgentClient
from device_agent.manifest import build_manifest, validate_manifest
from device_agent.security.tokens import ReplayGuard, constant_time_equals, generate_token
from device_agent.transport.base import TransportError
from device_agent.transport.local_http import LocalAgentClient, LocalAgentServer
from device_agent.windows_agent import WindowsDeviceAgent


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Manifest tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestManifest(unittest.TestCase):

    def test_build_manifest_valid(self):
        manifest = build_manifest("windows-agent", "windows", capabilities=["open_task_manager"])
        self.assertEqual(manifest["device_id"], "windows-agent")
        self.assertEqual(manifest["platform"], "windows")
        self.assertTrue(validate_manifest(manifest))

    def test_build_manifest_rejects_bad_platform(self):
        with self.assertRaises(ValueError):
            build_manifest("x", "ios")

    def test_build_manifest_rejects_empty_device_id(self):
        with self.assertRaises(ValueError):
            build_manifest("", "windows")

    def test_validate_manifest_rejects_missing_field(self):
        with self.assertRaises(ValueError):
            validate_manifest({"device_id": "x", "platform": "windows"})

    def test_validate_manifest_rejects_bad_version(self):
        manifest = build_manifest("x", "windows")
        manifest["package_version"] = "not-a-version"
        with self.assertRaises(ValueError):
            validate_manifest(manifest)


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Token and replay-guard tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestTokensAndReplay(unittest.TestCase):

    def test_generate_token_unique_and_hex(self):
        a, b = generate_token(), generate_token()
        self.assertNotEqual(a, b)
        int(a, 16)  # raises ValueError if not hex

    def test_constant_time_equals(self):
        self.assertTrue(constant_time_equals("abc", "abc"))
        self.assertFalse(constant_time_equals("abc", "abd"))
        self.assertFalse(constant_time_equals("", "abc"))

    def test_replay_guard_rejects_stale_timestamp(self):
        guard = ReplayGuard(window_seconds=5)
        ok, reason = guard.check("n1", time.time() - 100)
        self.assertFalse(ok)
        self.assertIn("timestamp", reason)

    def test_replay_guard_rejects_reused_nonce(self):
        guard = ReplayGuard(window_seconds=30)
        ok1, _ = guard.check("n1", time.time())
        ok2, reason = guard.check("n1", time.time())
        self.assertTrue(ok1)
        self.assertFalse(ok2)
        self.assertIn("nonce", reason)


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Raw transport round-trip tests (fake dispatch, no permission system involved)
# ═══════════════════════════════════════════════════════════════════════════════

class TestLocalTransportRoundTrip(unittest.TestCase):

    def setUp(self):
        self.token = generate_token()
        self.calls = []

        def dispatch(action_id, arguments):
            self.calls.append((action_id, arguments))
            return {"success": True, "message": f"ran {action_id}"}

        self.server = LocalAgentServer(dispatch=dispatch, token=self.token).start()
        self.client = LocalAgentClient("127.0.0.1", self.server.port, self.token)

    def tearDown(self):
        self.server.stop()

    def test_round_trip_success(self):
        result = self.client.send("open_task_manager", {})
        self.assertTrue(result["success"])
        self.assertEqual(self.calls, [("open_task_manager", {})])

    def test_round_trip_passes_arguments(self):
        self.client.send("open_laptop_app", {"app_name": "notepad"})
        self.assertEqual(self.calls[-1], ("open_laptop_app", {"app_name": "notepad"}))

    def test_wrong_token_rejected(self):
        bad_client = LocalAgentClient("127.0.0.1", self.server.port, "wrong-token")
        with self.assertRaises(TransportError):
            bad_client.send("open_task_manager", {})
        self.assertEqual(self.calls, [])

    def test_dispatch_exception_returns_failure_not_exception(self):
        def raising_dispatch(action_id, arguments):
            raise RuntimeError("boom")

        server = LocalAgentServer(dispatch=raising_dispatch, token=self.token).start()
        client = LocalAgentClient("127.0.0.1", server.port, self.token)
        try:
            result = client.send("anything", {})
            self.assertFalse(result["success"])
        finally:
            server.stop()

    def test_replay_rejected_on_second_identical_request(self):
        payload = {
            "action_id": "open_task_manager",
            "arguments": {},
            "nonce": "fixed-nonce",
            "timestamp": time.time(),
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"}
        url = f"http://127.0.0.1:{self.server.port}/execute"

        request_one = urllib.request.Request(url, data=body, method="POST", headers=headers)
        with urllib.request.urlopen(request_one, timeout=5) as response:
            self.assertEqual(response.status, 200)

        request_two = urllib.request.Request(url, data=body, method="POST", headers=headers)
        try:
            urllib.request.urlopen(request_two, timeout=5)
            self.fail("expected replay to be rejected")
        except urllib.error.HTTPError as error:
            self.assertEqual(error.code, 409)


# ═══════════════════════════════════════════════════════════════════════════════
# 4. End-to-end integration: real Windows agent process wrapper + real executor
# ═══════════════════════════════════════════════════════════════════════════════

class TestWindowsDeviceAgentIntegration(unittest.TestCase):
    """Proves the transport is behavior-equivalent to calling
    tools.executor.execute_action directly: same allowlist, same permission
    gate, same structured result shape. Pairs a fresh controller identity
    against the agent before exercising /execute, mirroring the real
    controller -> agent trust establishment flow."""

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

        self._tmpdir = tempfile.TemporaryDirectory()
        self.agent = WindowsDeviceAgent(storage_dir=self._tmpdir.name).start()
        host, port = self.agent.address

        self.controller_id = "test-controller-" + generate_token()[:8]
        session = self.agent.begin_pairing()
        pairing_client = LocalAgentClient(host, port, token=None)
        pair_result = pairing_client.pair(session["pairing_id"], session["pairing_code"], self.controller_id)
        self.assertTrue(pair_result["success"], pair_result)
        credential = pair_result["credential"]

        self.client = WindowsAgentClient(host, port, credential, controller_id=self.controller_id)

    def tearDown(self):
        self.agent.stop()
        self._tmpdir.cleanup()
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.clear_session()

    def test_allowlisted_action_executes_through_transport(self):
        with patch("tools.safe_actions.subprocess.Popen") as mock_popen:
            with patch("builtins.input", return_value="y"):
                result = self.client.execute_action("open_task_manager")
        mock_popen.assert_called_once()
        self.assertTrue(result["success"])

    def test_denied_action_returns_structured_failure_not_exception(self):
        with patch("builtins.input", return_value="n"):
            result = self.client.execute_action("open_task_manager")
        self.assertFalse(result["success"])

    def test_unknown_action_rejected_by_allowlist(self):
        result = self.client.execute_action("delete_everything")
        self.assertFalse(result["success"])

    def test_transport_unreachable_returns_failure_not_exception(self):
        dead_client = WindowsAgentClient("127.0.0.1", 1, "wrong-token", timeout=1)
        result = dead_client.execute_action("open_task_manager")
        self.assertFalse(result["success"])
        self.assertIn("unreachable", result["message"])

    def test_manifest_lists_allowlisted_capabilities_only(self):
        from tools.action_registry import list_actions
        self.assertEqual(set(self.agent.manifest["capabilities"]), set(list_actions().keys()))


if __name__ == "__main__":
    unittest.main()
