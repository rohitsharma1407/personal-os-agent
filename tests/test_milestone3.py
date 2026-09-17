"""
Milestone 3 tests: controller transport switchover.

Covers agent.device_dispatch (device selection, capability validation,
execution-mode switching, error classification, no-silent-fallback) and a
real end-to-end path: tool_router -> device_dispatch -> a real, paired
DeviceAgentConnectionManager -> a real WindowsDeviceAgent HTTP transport ->
tools.executor. Only OS-level side effects (subprocess.Popen) and the
interactive confirmation prompt are mocked, consistent with the rest of
this suite; transport, auth, pairing, dispatch and the executor allowlist
are all real.

Run with:
    python -m unittest discover -s tests -v
"""
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import agent.device_dispatch as device_dispatch
import security.permissions as permissions_module
from agent import tool_router
from agent.execution_config import ExecutionMode, get_execution_mode
from devices import device_registry
from device_agent.connection_manager import DeviceAgentConnectionManager
from device_agent.windows_agent import WindowsDeviceAgent

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _StubConnectionManager:
    """Fake DeviceAgentConnectionManager for unit-level classification tests."""

    def __init__(self, result=None, exc=None):
        self._result = result
        self._exc = exc
        self.calls = []

    def execute(self, device_id, action_id, **kwargs):
        self.calls.append((device_id, action_id, kwargs))
        if self._exc:
            raise self._exc
        return self._result


# ═══════════════════════════════════════════════════════════════════════════════
# 1. Device selection
# ═══════════════════════════════════════════════════════════════════════════════

class TestDeviceSelection(unittest.TestCase):

    def tearDown(self):
        device_dispatch.configure_connection_manager(None)

    def test_missing_device_id_when_explicit_blank(self):
        result = device_dispatch.dispatch_device_action("open_task_manager", device_id="   ")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "missing_device_id")

    def test_default_device_resolves_to_laptop(self):
        with patch("agent.device_dispatch.execute_action") as mock_exec:
            mock_exec.return_value = {"success": True, "action": "x", "message": "ok"}
            result = device_dispatch.dispatch_device_action("open_task_manager")
        mock_exec.assert_called_once()
        self.assertTrue(result["success"])

    def test_unknown_device_rejected(self):
        result = device_dispatch.dispatch_device_action("open_task_manager", device_id="not_a_real_device")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "unknown_device")

    def test_explicit_device_id_takes_precedence_over_default(self):
        device_registry.register_device(
            "other_device", "windows", supported_actions=["open_task_manager"]
        )
        try:
            with patch("agent.device_dispatch.execute_action") as mock_exec:
                mock_exec.return_value = {"success": True, "action": "x", "message": "ok"}
                result = device_dispatch.dispatch_device_action("open_task_manager", device_id="other_device")
            self.assertTrue(result["success"])
        finally:
            device_registry.remove_device("other_device")


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Capability validation
# ═══════════════════════════════════════════════════════════════════════════════

class TestCapabilityValidation(unittest.TestCase):

    def test_unsupported_action_rejected(self):
        result = device_dispatch.dispatch_device_action("delete_everything", device_id="laptop")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "unsupported_action")


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Execution mode
# ═══════════════════════════════════════════════════════════════════════════════

class TestExecutionMode(unittest.TestCase):

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

    def tearDown(self):
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.clear_session()

    def test_default_mode_is_in_process(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEVICE_EXECUTION_MODE", None)
            self.assertEqual(get_execution_mode(), ExecutionMode.IN_PROCESS)

    def test_invalid_mode_raises(self):
        with patch.dict(os.environ, {"DEVICE_EXECUTION_MODE": "bogus"}):
            with self.assertRaises(ValueError):
                get_execution_mode()

    def test_explicit_in_process_mode_executes_locally(self):
        with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.IN_PROCESS):
            with patch("builtins.input", return_value="y"):
                with patch("tools.safe_actions.subprocess.Popen") as mock_popen:
                    result = device_dispatch.dispatch_device_action("open_task_manager", device_id="laptop")
        mock_popen.assert_called_once()
        self.assertTrue(result["success"])


# ═══════════════════════════════════════════════════════════════════════════════
# 4. Remote-agent device state handling (unpaired / revoked / no fallback)
# ═══════════════════════════════════════════════════════════════════════════════

class TestRemoteAgentDeviceStates(unittest.TestCase):

    def setUp(self):
        device_registry.register_device(
            "remote_test_device", "windows", supported_actions=["open_task_manager"]
        )
        device_dispatch.configure_connection_manager(None)

    def tearDown(self):
        try:
            device_registry.remove_device("remote_test_device")
        except KeyError:
            pass
        device_dispatch.configure_connection_manager(None)

    def test_unpaired_device_rejected_in_remote_mode(self):
        with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
            result = device_dispatch.dispatch_device_action("open_task_manager", device_id="remote_test_device")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "device_not_paired")

    def test_revoked_device_rejected_in_remote_mode(self):
        device_registry.mark_paired("remote_test_device")
        device_registry.mark_revoked("remote_test_device")
        with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
            result = device_dispatch.dispatch_device_action("open_task_manager", device_id="remote_test_device")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "device_revoked")

    def test_no_silent_fallback_to_in_process_on_remote_failure(self):
        device_registry.mark_paired("remote_test_device")
        stub = _StubConnectionManager(exc=RuntimeError("boom"))
        device_dispatch.configure_connection_manager(stub)
        with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
            with patch("agent.device_dispatch.execute_action") as mock_local_exec:
                result = device_dispatch.dispatch_device_action("open_task_manager", device_id="remote_test_device")
        mock_local_exec.assert_not_called()
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "agent_unavailable")
        self.assertTrue(result["retryable"])


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Remote error classification (stubbed connection manager)
# ═══════════════════════════════════════════════════════════════════════════════

class TestRemoteErrorClassification(unittest.TestCase):

    def setUp(self):
        device_registry.register_device(
            "classify_device", "windows", supported_actions=["open_task_manager"]
        )
        device_registry.mark_paired("classify_device")

    def tearDown(self):
        try:
            device_registry.remove_device("classify_device")
        except KeyError:
            pass
        device_dispatch.configure_connection_manager(None)

    def _run(self, stub_result=None, stub_exc=None):
        stub = _StubConnectionManager(result=stub_result, exc=stub_exc)
        device_dispatch.configure_connection_manager(stub)
        with patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT):
            result = device_dispatch.dispatch_device_action("open_task_manager", device_id="classify_device")
        return result, stub

    def test_invalid_credentials_classified(self):
        result, _ = self._run({
            "success": False,
            "message": "Windows device agent unreachable: authentication rejected by device agent",
        })
        self.assertEqual(result["error_type"], "invalid_credentials")

    def test_agent_unavailable_classified(self):
        result, _ = self._run({
            "success": False,
            "message": "Windows device agent unreachable: unable to reach device agent: refused",
        })
        self.assertEqual(result["error_type"], "agent_unavailable")

    def test_connection_timeout_classified(self):
        result, _ = self._run({
            "success": False,
            "message": "Windows device agent unreachable: device agent request timed out",
        })
        self.assertEqual(result["error_type"], "connection_timeout")

    def test_malformed_response_handled(self):
        result, _ = self._run(stub_result="not-a-dict")
        self.assertFalse(result["success"])
        self.assertEqual(result["error_type"], "malformed_response")

    def test_permission_denied_preserved(self):
        result, _ = self._run({"success": False, "message": "Action denied by user."})
        self.assertFalse(result["success"])
        self.assertIn("denied", result["message"])

    def test_agent_side_execution_failure_preserved(self):
        result, _ = self._run({
            "success": False, "action": "Open Task Manager", "message": "Action failed: boom",
        })
        self.assertFalse(result["success"])
        self.assertIn("Action failed", result["message"])

    def test_remote_success_passthrough(self):
        result, stub = self._run({"success": True, "action": "Open Task Manager", "message": "opened"})
        self.assertTrue(result["success"])
        self.assertEqual(stub.calls[0][0], "classify_device")
        self.assertEqual(stub.calls[0][1], "open_task_manager")


# ═══════════════════════════════════════════════════════════════════════════════
# 6. Real end-to-end: tool_router -> device_dispatch -> real connection manager
#    -> real WindowsDeviceAgent transport -> real executor
# ═══════════════════════════════════════════════════════════════════════════════

class TestRealRemoteAgentEndToEnd(unittest.TestCase):

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

        self._agent_tmp = tempfile.TemporaryDirectory()
        self._controller_tmp = tempfile.TemporaryDirectory()

        self.agent = WindowsDeviceAgent(storage_dir=self._agent_tmp.name).start()
        host, port = self.agent.address

        self.manager = DeviceAgentConnectionManager(storage_dir=self._controller_tmp.name)
        session = self.agent.begin_pairing()
        pair_result = self.manager.pair_with_agent(
            "remote_laptop", host, port, session["pairing_id"], session["pairing_code"]
        )
        self.assertTrue(pair_result["success"], pair_result)

        device_registry.register_device(
            "remote_laptop", "windows",
            capabilities=["open_task_manager", "open_storage_settings", "open_network_settings"],
            supported_actions=["open_task_manager", "open_storage_settings", "open_network_settings"],
        )
        device_registry.mark_paired("remote_laptop", host=host, port=port)

        device_dispatch.configure_connection_manager(self.manager)
        self._mode_patch = patch("agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT)
        self._mode_patch.start()

    def tearDown(self):
        self._mode_patch.stop()
        device_dispatch.configure_connection_manager(None)
        try:
            device_registry.remove_device("remote_laptop")
        except KeyError:
            pass
        self.agent.stop()
        self._agent_tmp.cleanup()
        self._controller_tmp.cleanup()
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.clear_session()

    def test_remote_action_executes_through_real_transport(self):
        with patch("tools.safe_actions.subprocess.Popen") as mock_popen:
            with patch("builtins.input", return_value="y"):
                result = tool_router.execute_tool("open_task_manager", {"device_id": "remote_laptop"})
        mock_popen.assert_called_once()
        self.assertTrue(result["success"])

    def test_remote_permission_denied_preserved_through_full_stack(self):
        with patch("builtins.input", return_value="n"):
            result = tool_router.execute_tool("open_task_manager", {"device_id": "remote_laptop"})
        self.assertFalse(result["success"])

    def test_unreachable_agent_after_stop_returns_structured_failure(self):
        self.agent.stop()
        result = tool_router.execute_tool("open_storage_settings", {"device_id": "remote_laptop"})
        self.assertFalse(result["success"])
        self.assertIn(result["result"]["error_type"], ("agent_unavailable", "connection_timeout"))

    def test_controller_side_revocation_rejected_without_contacting_agent(self):
        self.manager.revoke_device("remote_laptop")
        result = tool_router.execute_tool("open_task_manager", {"device_id": "remote_laptop"})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "device_revoked")

    def test_invalid_credential_rejected_by_real_agent(self):
        self.manager.credentials.set_credential("remote_laptop", "wrong-credential-value")
        result = tool_router.execute_tool("open_task_manager", {"device_id": "remote_laptop"})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "invalid_credentials")

    def test_unsupported_action_rejected_before_contacting_agent(self):
        device_registry.remove_device("remote_laptop")
        device_registry.register_device(
            "remote_laptop", "windows",
            # advertises the capability but does not list the action as supported,
            # so this exercises the supported_actions gate specifically (not capability_mismatch).
            capabilities=["open_task_manager", "open_network_settings"],
            supported_actions=["open_task_manager"],
        )
        device_registry.mark_paired("remote_laptop")
        result = tool_router.execute_tool("open_network_settings", {"device_id": "remote_laptop"})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "unsupported_action")

    def test_unknown_device_rejected(self):
        result = tool_router.execute_tool("open_task_manager", {"device_id": "no_such_device"})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "unknown_device")


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Genuine separate-OS-process end-to-end
#
# The agent runs via subprocess.Popen (tests/_subprocess_agent_runner.py), a
# real child process with its own PID, its own Python interpreter, and its
# own WindowsDeviceAgent instance that this test process never holds a
# reference to. The test process (acting as the controller) only ever
# learns the agent's host/port/pairing details by reading them back off the
# child's stdout, and only ever reaches it over a real 127.0.0.1 TCP
# connection - there is no shared memory or shared Python object between
# the two.
#
# The action used is `agent_health_check`: a READ_ONLY, side-effect-free
# diagnostic action (no subprocess, no filesystem writes, no OS window) that
# is explicitly allowlisted to skip the interactive confirmation prompt
# (tools/executor.py only skips confirmation for actions tagged
# risk="READ_ONLY" - every other action's confirmation gate is untouched).
# This lets the child process serve requests with stdin fully closed
# (stdin=DEVNULL), so there is no risk of it ever blocking on interactive
# input.
# ═══════════════════════════════════════════════════════════════════════════════

def _pump_lines(proc, line_queue):
    try:
        for line in proc.stdout:
            line_queue.put(line.rstrip("\n"))
    finally:
        line_queue.put(None)  # EOF sentinel


def _parse_kv(line):
    fields = line.split(" ")[1:]
    return dict(field.split("=", 1) for field in fields if "=" in field)


class TestSeparateOSProcessRemoteAgent(unittest.TestCase):
    """Proves the controller can pair with and execute an action on a
    WindowsDeviceAgent running in a genuinely separate OS process."""

    DEVICE_ID = "separate_process_laptop"

    def setUp(self):
        self._orig_ni = permissions_module.NON_INTERACTIVE
        permissions_module.NON_INTERACTIVE = False
        permissions_module.clear_session()

        self.proc = None
        self._mode_patch = None
        self._agent_tmp = tempfile.TemporaryDirectory()
        self._controller_tmp = tempfile.TemporaryDirectory()

        try:
            self._start_agent_process()
            self._pair_with_agent_process()
        except Exception:
            self._terminate_process()
            raise

    def tearDown(self):
        if self._mode_patch is not None:
            self._mode_patch.stop()
        device_dispatch.configure_connection_manager(None)
        try:
            device_registry.remove_device(self.DEVICE_ID)
        except KeyError:
            pass
        self._terminate_process()
        self._agent_tmp.cleanup()
        self._controller_tmp.cleanup()
        permissions_module.NON_INTERACTIVE = self._orig_ni
        permissions_module.clear_session()

    # ── setup helpers ────────────────────────────────────────────────────

    def _start_agent_process(self):
        self.proc = subprocess.Popen(
            [
                sys.executable, "-m", "tests._subprocess_agent_runner",
                "--storage-dir", self._agent_tmp.name,
                "--host", "127.0.0.1",
                "--port", "0",
            ],
            cwd=_REPO_ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self._line_queue = queue.Queue()
        self._reader_thread = threading.Thread(
            target=_pump_lines, args=(self.proc, self._line_queue), daemon=True,
        )
        self._reader_thread.start()

        ready = _parse_kv(self._read_line("READY", timeout=15))
        self.host = ready["host"]
        self.port = int(ready["port"])
        self.agent_device_id = ready["device_id"]

        pairing = _parse_kv(self._read_line("PAIRING", timeout=15))
        self._pairing_id = pairing["pairing_id"]
        self._pairing_code = pairing["pairing_code"]

    def _read_line(self, prefix, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                self.fail(f"Agent subprocess exited early (code={self.proc.returncode}) "
                          f"before printing a line starting with {prefix!r}.")
            remaining = max(0.1, deadline - time.monotonic())
            try:
                line = self._line_queue.get(timeout=remaining)
            except queue.Empty:
                break
            if line is None:
                break
            if line.startswith(prefix):
                return line
        self.fail(f"Timed out waiting for a line starting with {prefix!r} from the agent subprocess.")

    def _pair_with_agent_process(self):
        self.manager = DeviceAgentConnectionManager(storage_dir=self._controller_tmp.name)
        pair_result = self.manager.pair_with_agent(
            self.DEVICE_ID, self.host, self.port, self._pairing_id, self._pairing_code,
        )
        self.assertTrue(pair_result["success"], pair_result)

        device_registry.register_device(
            self.DEVICE_ID, "windows",
            capabilities=["agent_health_check"],
            supported_actions=["agent_health_check"],
        )
        device_registry.mark_paired(self.DEVICE_ID, host=self.host, port=self.port)

        device_dispatch.configure_connection_manager(self.manager)
        self._mode_patch = patch(
            "agent.device_dispatch.get_execution_mode", return_value=ExecutionMode.REMOTE_AGENT,
        )
        self._mode_patch.start()

    def _terminate_process(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)

    # ── tests ────────────────────────────────────────────────────────────

    def test_agent_runs_in_a_different_os_process(self):
        self.assertIsNotNone(self.proc.pid)
        self.assertNotEqual(self.proc.pid, os.getpid())
        self.assertIsNone(self.proc.poll())  # still alive, never touched by this process

    def test_execute_authenticated_action_crosses_real_process_boundary(self):
        result = tool_router.execute_tool("agent_health_check", {"device_id": self.DEVICE_ID})
        self.assertTrue(result["success"], result)
        self.assertEqual(result["result"]["message"], "Device agent executor is reachable.")

    def test_agent_process_termination_proves_boundary_dependency(self):
        # First prove success while the child is alive...
        result = tool_router.execute_tool("agent_health_check", {"device_id": self.DEVICE_ID})
        self.assertTrue(result["success"], result)

        # ...then kill the real OS process and prove the same call now fails,
        # showing the prior success genuinely depended on that separate,
        # live process rather than any in-process code path.
        self._terminate_process()
        result = tool_router.execute_tool("agent_health_check", {"device_id": self.DEVICE_ID})
        self.assertFalse(result["success"])
        self.assertIn(result["result"]["error_type"], ("agent_unavailable", "connection_timeout"))

    def test_invalid_credential_rejected_by_separate_process(self):
        self.manager.credentials.set_credential(self.DEVICE_ID, "wrong-credential-value")
        result = tool_router.execute_tool("agent_health_check", {"device_id": self.DEVICE_ID})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "invalid_credentials")
        # the agent process itself was never touched - the rejection came from its real auth check
        self.assertIsNone(self.proc.poll())

    def test_revoked_credential_rejected_without_contacting_agent(self):
        self.manager.revoke_device(self.DEVICE_ID)
        result = tool_router.execute_tool("agent_health_check", {"device_id": self.DEVICE_ID})
        self.assertFalse(result["success"])
        self.assertEqual(result["result"]["error_type"], "device_revoked")
        self.assertIsNone(self.proc.poll())  # controller-side check short-circuits before any network call


if __name__ == "__main__":
    unittest.main()
